"""Offline Voice Engine: VAD + Faster-Whisper STT and Local TTS (Windows SAPI5 pyttsx3 & Piper)."""

from __future__ import annotations

import collections
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from skydive.config import LocalTTSEngine, SkydiveConfig


class LocalTTSSpeaker:
    """Thread-isolated offline TTS supporting Windows SAPI5 (pyttsx3) and Piper neural TTS."""

    def __init__(self, config: SkydiveConfig) -> None:
        self.config = config
        self._queue: queue.Queue[Optional[str]] = queue.Queue()
        self._running = False
        self._worker: Optional[threading.Thread] = None
        self._engine = None
        self._piper_proc: Optional[subprocess.Popen] = None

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
        self.start()
        self._queue.put(text.strip())

    def stop_current(self) -> None:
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

    def shutdown(self) -> None:
        self.stop_current()
        self._running = False
        self._queue.put(None)

    def _loop(self) -> None:
        while self._running:
            text = self._queue.get()
            if text is None or not self._running:
                break
            mode = self.config.local_tts_engine
            if mode == LocalTTSEngine.DISABLED:
                continue
            if mode == LocalTTSEngine.PIPER and self.config.piper_executable_path:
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
            if raw_pcm:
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
                segments, _ = model.transcribe(
                    audio_f32,
                    language=lang,
                    beam_size=2,
                    vad_filter=True,
                )
                text = " ".join(seg.text.strip() for seg in segments).strip()
                if text:
                    self.on_speech_recognized(text)
            except Exception as exc:
                if self.on_error:
                    self.on_error(f"Ses çözümleme hatası: {exc}")
