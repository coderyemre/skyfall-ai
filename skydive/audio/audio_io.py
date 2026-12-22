"""Real-time 16kHz PCM microphone capture and 24kHz PCM speaker output with instant barge-in flush."""

from __future__ import annotations

import collections
import threading
from typing import Callable, Optional

import numpy as np


class RealtimeAudioIO:
    """Low-latency full-duplex PCM audio handler for Gemini Live and Faster-Whisper."""

    MIC_SAMPLE_RATE = 16000
    MIC_CHUNK_FRAMES = 1024  # ~64ms at 16kHz
    OUT_SAMPLE_RATE = 24000
    OUT_CHUNK_FRAMES = 1200  # 50ms at 24kHz

    def __init__(
        self,
        on_mic_pcm: Optional[Callable[[bytes, float], None]] = None,
        on_speaker_level: Optional[Callable[[float], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.on_mic_pcm = on_mic_pcm
        self.on_speaker_level = on_speaker_level
        self.on_error = on_error

        self._in_stream = None
        self._out_stream = None
        self._out_buffer = bytearray()
        self._out_lock = threading.Lock()
        self._mic_active = False
        self._speaker_active = False

    @property
    def mic_active(self) -> bool:
        return self._mic_active

    @staticmethod
    def compute_rms_level(pcm_int16_bytes: bytes) -> float:
        if not pcm_int16_bytes:
            return 0.0
        samples = np.frombuffer(pcm_int16_bytes, dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return 0.0
        rms = float(np.sqrt(np.mean(np.square(samples / 32768.0))))
        return min(1.0, rms * 4.2)

    def start_microphone(self) -> bool:
        if self._mic_active:
            return True
        try:
            import sounddevice as sd

            def _in_callback(indata: bytes, frames: int, time_info, status) -> None:
                raw = bytes(indata)
                level = self.compute_rms_level(raw)
                if self.on_mic_pcm:
                    self.on_mic_pcm(raw, level)

            self._in_stream = sd.RawInputStream(
                samplerate=self.MIC_SAMPLE_RATE,
                blocksize=self.MIC_CHUNK_FRAMES,
                dtype="int16",
                channels=1,
                callback=_in_callback,
            )
            self._in_stream.start()
            self._mic_active = True
            return True
        except Exception as exc:
            self._mic_active = False
            if self.on_error:
                self.on_error(
                    f"Mikrofon açılamadı: {exc}. Windows Mikrofon izinlerini kontrol edin."
                )
            return False

    def stop_microphone(self) -> None:
        self._mic_active = False
        if self._in_stream is not None:
            try:
                self._in_stream.stop()
                self._in_stream.close()
            except Exception:
                pass
            self._in_stream = None

    def start_speaker(self, sample_rate: int = OUT_SAMPLE_RATE) -> bool:
        if self._speaker_active:
            return True
        try:
            import sounddevice as sd

            def _out_callback(outdata, frames: int, time_info, status) -> None:
                needed = frames * 2  # int16 = 2 bytes per sample
                with self._out_lock:
                    if len(self._out_buffer) >= needed:
                        chunk = bytes(self._out_buffer[:needed])
                        del self._out_buffer[:needed]
                    elif len(self._out_buffer) > 0:
                        avail = len(self._out_buffer)
                        chunk = bytes(self._out_buffer) + (b"\x00" * (needed - avail))
                        self._out_buffer.clear()
                    else:
                        chunk = b"\x00" * needed

                outdata[:] = chunk
                if self.on_speaker_level:
                    lvl = self.compute_rms_level(chunk)
                    if lvl > 0.005:
                        self.on_speaker_level(lvl)

            self._out_stream = sd.RawOutputStream(
                samplerate=sample_rate,
                blocksize=self.OUT_CHUNK_FRAMES,
                dtype="int16",
                channels=1,
                callback=_out_callback,
            )
            self._out_stream.start()
            self._speaker_active = True
            return True
        except Exception as exc:
            self._speaker_active = False
            if self.on_error:
                self.on_error(f"Ses çıkış cihazı başlatılamadı: {exc}")
            return False

    def enqueue_speaker_pcm(self, pcm_24khz_bytes: bytes) -> None:
        if not pcm_24khz_bytes:
            return
        if not self._speaker_active:
            self.start_speaker()
        with self._out_lock:
            self._out_buffer.extend(pcm_24khz_bytes)

    def flush_speaker(self) -> None:
        """Immediately silence buffered AI speech when user interrupts or presses Stop."""
        with self._out_lock:
            self._out_buffer.clear()

    def stop_speaker(self) -> None:
        self.flush_speaker()
        self._speaker_active = False
        if self._out_stream is not None:
            try:
                self._out_stream.stop()
                self._out_stream.close()
            except Exception:
                pass
            self._out_stream = None

    def stop_all(self) -> None:
        self.stop_microphone()
        self.stop_speaker()
