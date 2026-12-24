"""Turkish & Offline Voice Engine: VAD + Faster-Whisper STT and Edge Neural / Piper / SAPI5 TTS."""

from __future__ import annotations

import asyncio
import collections
import ctypes
import queue
import re
import shutil
import subprocess
import threading
import time
import zipfile
from pathlib import Path
from typing import Callable, Optional

import httpx
import numpy as np

from skydive.config import DEFAULT_CONFIG_DIR, LocalTTSEngine, SkydiveConfig
from skydive.platform.win32_utils import IS_WINDOWS
from skydive.providers.model_catalog import get_piper_voice_preset

PIPER_WINDOWS_ZIP_URL = (
    "https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip"
)

_HALLUCINATION_PHRASES: tuple[str, ...] = (
    "altyazı m.k.",
    "altyazi m.k.",
    "altyazı:",
    "izlediğiniz için teşekkürler",
    "izlediginiz icin tesekkurler",
    "izlediğiniz için teşekkür ederim",
    "abone olmayı unutmayın",
    "abone olmayi unutmayin",
    "kanalımıza abone olun",
    "beğenmeyi unutmayın",
    "bir sonraki videoda görüşmek üzere",
    "thank you for watching",
    "thanks for watching",
    "please subscribe",
    "subtitles by",
    "amara.org",
    "mbc뉴스",
)


def is_whisper_hallucination_tr(text: str) -> bool:
    """Return True if Whisper output is likely a silence hallucination or punctuation noise."""
    if not text:
        return True
    cleaned = (
        text.replace("İ", "i")
        .replace("I", "ı")
        .lower()
        .replace("\u0307", "")
        .strip()
    )
    if not cleaned:
        return True
    # Only punctuation / symbols / whitespace
    if not re.search(r"[a-zçğıöşü0-9]", cleaned):
        return True
    for phrase in _HALLUCINATION_PHRASES:
        if phrase in cleaned:
            return True
    # Single stray dot/ellipsis or repetitive "evet evet evet evet"
    tokens = cleaned.split()
    if len(tokens) >= 4 and len(set(tokens)) == 1:
        return True
    return False


async def download_piper_turkish_voice(
    preset_id: str,
    dest_dir: Optional[Path] = None,
    on_progress: Optional[Callable[[str], None]] = None,
) -> tuple[str, str]:
    """Download a verified Turkish Piper ONNX voice (and piper.exe on Windows if missing).

    Returns (piper_executable_path, onnx_model_path).
    """
    preset = get_piper_voice_preset(preset_id)
    if preset is None:
        raise ValueError(f"Bilinmeyen Piper ses paketi: {preset_id}")

    base_dir = dest_dir or (DEFAULT_CONFIG_DIR / "piper")
    voices_dir = base_dir / "voices"
    voices_dir.mkdir(parents=True, exist_ok=True)

    onnx_path = voices_dir / f"{preset.filename_stem}.onnx"
    json_path = voices_dir / f"{preset.filename_stem}.onnx.json"

    def _notify(msg: str) -> None:
        if on_progress:
            on_progress(msg)

    async with httpx.AsyncClient(timeout=180.0, follow_redirects=True) as client:
        # 1. Download ONNX voice file + JSON config
        for url, target, label in (
            (preset.onnx_url, onnx_path, f"{preset.filename_stem}.onnx"),
            (preset.json_url, json_path, f"{preset.filename_stem}.onnx.json"),
        ):
            if target.exists() and target.stat().st_size > 128:
                continue
            _notify(f"İndiriliyor: {label}...")
            tmp_target = target.with_suffix(target.suffix + ".part")
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                total = int(resp.headers.get("content-length") or 0)
                downloaded = 0
                with tmp_target.open("wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=131072):
                        fh.write(chunk)
                        downloaded += len(chunk)
                        if total > 0 and on_progress:
                            pct = int((downloaded / total) * 100)
                            if pct % 10 == 0:
                                _notify(f"{label} indiriliyor... (%{pct})")
            tmp_target.replace(target)

        # 2. On Windows, ensure piper.exe binary is present
        exe_path = base_dir / "piper" / "piper.exe"
        if not exe_path.exists():
            alt_exe = base_dir / "piper.exe"
            if alt_exe.exists():
                exe_path = alt_exe

        if IS_WINDOWS and not exe_path.exists():
            zip_path = base_dir / "piper_windows_amd64.zip"
            _notify("Piper Windows çalıştırılabilir paketi indiriliyor...")
            async with client.stream("GET", PIPER_WINDOWS_ZIP_URL) as resp:
                resp.raise_for_status()
                with zip_path.open("wb") as fh:
                    async for chunk in resp.aiter_bytes(chunk_size=131072):
                        fh.write(chunk)
            _notify("Piper arşivi çıkartılıyor...")
            with zipfile.ZipFile(zip_path, "r") as zf:
                zf.extractall(base_dir)
            try:
                zip_path.unlink(missing_ok=True)
            except Exception:
                pass
            if not exe_path.exists():
                found = list(base_dir.rglob("piper.exe"))
                if found:
                    exe_path = found[0]
        elif not IS_WINDOWS and not exe_path.exists():
            sys_piper = shutil.which("piper")
            if sys_piper:
                exe_path = Path(sys_piper)

    _notify(f"✅ Türkçe Piper sesi hazır: {preset.label}")
    return str(exe_path), str(onnx_path)


class LocalTTSSpeaker:
    """Thread-isolated TTS supporting Edge Neural Turkish, Piper ONNX, and Windows SAPI5 (pyttsx3)."""

    def __init__(self, config: SkydiveConfig) -> None:
        self.config = config
        self._queue: queue.Queue[Optional[str]] = queue.Queue()
        self._running = False
        self._worker: Optional[threading.Thread] = None
        self._engine = None
        self._piper_proc: Optional[subprocess.Popen] = None
        self._media_proc: Optional[subprocess.Popen] = None
        self._stop_playback_event = threading.Event()
        self._mci_alias: Optional[str] = None
        self._mci_lock = threading.Lock()

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._worker = threading.Thread(
            target=self._loop, name="SkydiveLocalTTS", daemon=True
        )
        self._worker.start()

    def speak(self, text: str) -> None:
        if (
            not text.strip()
            or self.config.local_tts_engine == LocalTTSEngine.DISABLED
        ):
            return
        self._stop_playback_event.clear()
        self.start()
        self._queue.put(text.strip())

    def stop_current(self) -> None:
        self._stop_playback_event.set()
        # Drain queued utterances
        while not self._queue.empty():
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        if self._engine is not None:
            try:
                self._engine.stop()
            except Exception:
                pass
        if self._piper_proc is not None:
            try:
                self._piper_proc.terminate()
            except Exception:
                pass
        if self._media_proc is not None:
            try:
                self._media_proc.terminate()
            except Exception:
                pass
        with self._mci_lock:
            if IS_WINDOWS and self._mci_alias:
                try:
                    mci = ctypes.windll.winmm.mciSendStringW
                    mci(f"stop {self._mci_alias}", None, 0, None)
                    mci(f"close {self._mci_alias}", None, 0, None)
                except Exception:
                    pass
                self._mci_alias = None

    def shutdown(self) -> None:
        self.stop_current()
        self._running = False
        self._queue.put(None)

    def _loop(self) -> None:
        while self._running:
            text = self._queue.get()
            if text is None or not self._running:
                break
            self._stop_playback_event.clear()
            mode = self.config.local_tts_engine
            if mode == LocalTTSEngine.DISABLED:
                continue
            if mode == LocalTTSEngine.EDGE_NEURAL:
                self._speak_edge_neural(text)
            elif mode == LocalTTSEngine.PIPER and self.config.piper_executable_path:
                self._speak_piper(text)
            else:
                self._speak_pyttsx3(text)

    def _play_mp3_interruptible(self, mp3_path: Path) -> bool:
        """Play MP3 with instant cancellation support; returns True if played."""
        if IS_WINDOWS:
            alias = f"skydive_tts_{int(time.monotonic() * 1000)}"
            try:
                mci = ctypes.windll.winmm.mciSendStringW
                with self._mci_lock:
                    self._mci_alias = alias
                    err = mci(f'open "{mp3_path}" type mpegvideo alias {alias}', None, 0, None)
                    if err != 0:
                        self._mci_alias = None
                        return False
                    mci(f"play {alias}", None, 0, None)

                status_buf = ctypes.create_unicode_buffer(64)
                while not self._stop_playback_event.is_set() and self._running:
                    with self._mci_lock:
                        if self._mci_alias != alias:
                            break
                        mci(f"status {alias} mode", status_buf, 64, None)
                    if status_buf.value.strip().lower() not in ("playing", "seeking"):
                        break
                    time.sleep(0.04)
                return True
            except Exception:
                return False
            finally:
                with self._mci_lock:
                    if self._mci_alias == alias:
                        try:
                            mci = ctypes.windll.winmm.mciSendStringW
                            mci(f"stop {alias}", None, 0, None)
                            mci(f"close {alias}", None, 0, None)
                        except Exception:
                            pass
                        self._mci_alias = None

        ffplay = shutil.which("ffplay")
        if not ffplay:
            return False
        try:
            self._media_proc = subprocess.Popen(
                [ffplay, "-nodisp", "-autoexit", "-loglevel", "quiet", str(mp3_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            while self._media_proc.poll() is None:
                if self._stop_playback_event.is_set() or not self._running:
                    self._media_proc.terminate()
                    break
                time.sleep(0.04)
            return True
        except Exception:
            return False
        finally:
            self._media_proc = None

    def _speak_edge_neural(self, text: str) -> None:
        """Speak natural Turkish neural voice using edge-tts with offline fallback."""
        mp3_path: Optional[Path] = None
        try:
            import edge_tts

            cache_dir = DEFAULT_CONFIG_DIR / "cache" / "tts"
            cache_dir.mkdir(parents=True, exist_ok=True)
            mp3_path = cache_dir / f"edge_{int(time.time() * 1000)}.mp3"
            voice = (self.config.edge_tts_voice or "tr-TR-EmelNeural").strip()

            async def _synthesize() -> None:
                comm = edge_tts.Communicate(text=text, voice=voice)
                await comm.save(str(mp3_path))

            asyncio.run(_synthesize())
            if self._stop_playback_event.is_set() or not self._running:
                return
            if mp3_path.exists() and mp3_path.stat().st_size > 0:
                played = self._play_mp3_interruptible(mp3_path)
                if played:
                    return
        except Exception:
            pass
        finally:
            if mp3_path is not None:
                try:
                    mp3_path.unlink(missing_ok=True)
                except Exception:
                    pass

        # Offline or playback fallback: Piper if configured, else Windows SAPI5 pyttsx3
        if self._stop_playback_event.is_set() or not self._running:
            return
        if self.config.piper_executable_path and self.config.piper_model_path:
            self._speak_piper(text)
        else:
            self._speak_pyttsx3(text)

    def _speak_pyttsx3(self, text: str) -> None:
        try:
            import pyttsx3

            if self._engine is None:
                self._engine = pyttsx3.init()
                self._engine.setProperty("rate", 185)
                # Prefer Turkish voice (e.g. Microsoft Tolga) if installed on Windows
                voices = self._engine.getProperty("voices") or []
                for v in voices:
                    v_meta = f"{getattr(v, 'name', '')} {getattr(v, 'id', '')}".lower()
                    if "turkish" in v_meta or "tr_tr" in v_meta or "tr-tr" in v_meta or "tolga" in v_meta:
                        self._engine.setProperty("voice", v.id)
                        break

            self._engine.say(text)
            self._engine.runAndWait()
        except Exception:
            self._engine = None

    def _speak_piper(self, text: str) -> None:
        exe = Path(self.config.piper_executable_path)
        model = Path(self.config.piper_model_path)
        if not exe.exists() or not model.exists():
            self._speak_pyttsx3(text)
            return
        try:
            import sounddevice as sd

            self._piper_proc = subprocess.Popen(
                [str(exe), "--model", str(model), "--output-raw"],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
            raw_pcm, _ = self._piper_proc.communicate(
                input=text.encode("utf-8"), timeout=20
            )
            if raw_pcm and not self._stop_playback_event.is_set():
                samples = np.frombuffer(raw_pcm, dtype=np.int16)
                sd.play(samples, samplerate=22050, blocking=True)
        except Exception:
            pass
        finally:
            self._piper_proc = None


class OfflineVoiceEngine:
    """Hands-free energy VAD + Faster-Whisper offline speech recognition."""

    SAMPLE_RATE = 16000
    MAX_UTTERANCE_SEC = 18.0

    def __init__(
        self,
        config: SkydiveConfig,
        on_speech_recognized: Callable[[str], None],
        on_speech_started: Optional[Callable[[], None]] = None,
        on_status_note: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.on_speech_recognized = on_speech_recognized
        self.on_speech_started = on_speech_started
        self.on_status_note = on_status_note
        self.on_error = on_error

        self._preroll: collections.deque[bytes] = collections.deque(maxlen=6)  # ~380ms pre-speech
        self._speech_buf = bytearray()
        self._speaking = False
        self._speech_start_ts = 0.0
        self._last_voice_ts = 0.0

        self._transcribe_queue: queue.Queue[Optional[bytes]] = queue.Queue()
        self._whisper_model = None
        self._loaded_model_key: str = ""
        self._running = False
        self._worker: Optional[threading.Thread] = None

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._reset_vad()
        self._worker = threading.Thread(
            target=self._transcribe_worker, name="SkydiveWhisperSTT", daemon=True
        )
        self._worker.start()

    def stop(self) -> None:
        self._running = False
        self._reset_vad()
        while not self._transcribe_queue.empty():
            try:
                self._transcribe_queue.get_nowait()
            except queue.Empty:
                break
        self._transcribe_queue.put(None)

    def _reset_vad(self) -> None:
        self._preroll.clear()
        self._speech_buf.clear()
        self._speaking = False

    def feed_pcm_chunk(self, pcm_16khz_int16: bytes) -> None:
        """Feed 16kHz 16-bit mono PCM chunk into VAD state machine."""
        if not self._running or not pcm_16khz_int16:
            return

        samples = np.frombuffer(pcm_16khz_int16, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size == 0:
            return
        rms = float(np.sqrt(np.mean(np.square(samples))))
        now = time.monotonic()
        is_voiced = rms >= self.config.vad_energy_threshold

        if not self._speaking:
            self._preroll.append(pcm_16khz_int16)
            if is_voiced:
                self._speaking = True
                self._speech_start_ts = now
                self._last_voice_ts = now
                self._speech_buf.clear()
                for pre in self._preroll:
                    self._speech_buf.extend(pre)
                if self.on_speech_started:
                    self.on_speech_started()
        else:
            self._speech_buf.extend(pcm_16khz_int16)
            if is_voiced:
                self._last_voice_ts = now

            silence_elapsed = now - self._last_voice_ts
            total_elapsed = now - self._speech_start_ts

            if (
                silence_elapsed >= self.config.vad_silence_duration_sec
                or total_elapsed >= self.MAX_UTTERANCE_SEC
            ):
                utterance = bytes(self._speech_buf)
                self._reset_vad()
                # Ignore ultra-short clicks/pops (< 0.35s)
                min_bytes = int(self.SAMPLE_RATE * 2 * 0.35)
                if len(utterance) >= min_bytes:
                    self._transcribe_queue.put(utterance)

    def _ensure_model(self):
        desired_key = f"{self.config.whisper_model_size}:{self.config.whisper_device}"
        if self._whisper_model is not None and self._loaded_model_key == desired_key:
            return self._whisper_model

        try:
            from faster_whisper import WhisperModel
        except ImportError:
            if self.on_error:
                self.on_error(
                    "Çevrimdışı ses tanıma için 'faster-whisper' paketi kurulu değil. "
                    "`pip install faster-whisper` komutunu çalıştırın."
                )
            return None

        if self.on_status_note:
            self.on_status_note(
                f"Faster-Whisper ({self.config.whisper_model_size}) yerel ses modeli yükleniyor..."
            )

        device = self.config.whisper_device or "auto"
        compute_type = "int8" if device == "cpu" else "default"
        try:
            self._whisper_model = WhisperModel(
                self.config.whisper_model_size,
                device=device,
                compute_type=compute_type,
            )
            self._loaded_model_key = desired_key
            return self._whisper_model
        except Exception as exc:
            # Automatic CPU int8 fallback if CUDA DLLs are missing on Windows
            if device != "cpu":
                try:
                    self._whisper_model = WhisperModel(
                        self.config.whisper_model_size,
                        device="cpu",
                        compute_type="int8",
                    )
                    self._loaded_model_key = desired_key
                    return self._whisper_model
                except Exception as inner_exc:
                    exc = inner_exc
            if self.on_error:
                self.on_error(f"Faster-Whisper yüklenemedi: {exc}")
            return None

    def _transcribe_worker(self) -> None:
        while self._running:
            pcm_bytes = self._transcribe_queue.get()
            if pcm_bytes is None or not self._running:
                break

            model = self._ensure_model()
            if model is None:
                continue

            try:
                audio_f32 = (
                    np.frombuffer(pcm_bytes, dtype=np.int16).astype(np.float32)
                    / 32768.0
                )
                lang = (self.config.language or "").strip() or None
                init_prompt = (self.config.whisper_initial_prompt or "").strip() or None
                segments, _ = model.transcribe(
                    audio_f32,
                    language=lang,
                    beam_size=2,
                    vad_filter=True,
                    initial_prompt=init_prompt,
                    condition_on_previous_text=False,
                )
                text = " ".join(seg.text.strip() for seg in segments).strip()
                if text and not is_whisper_hallucination_tr(text):
                    self.on_speech_recognized(text)
            except Exception as exc:
                if self.on_error:
                    self.on_error(f"Ses çözümleme hatası: {exc}")
