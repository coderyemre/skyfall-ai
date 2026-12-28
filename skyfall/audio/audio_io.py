"""Real-time 16kHz PCM microphone capture and 24kHz PCM speaker output with jitter buffer & echo protection."""

from __future__ import annotations

import collections
import threading
import time
from typing import Callable, Optional

import numpy as np


def _apply_linear_fade(pcm_bytes: bytes, fade_in: bool = False, fade_out: bool = False, fade_samples: int = 72) -> bytes:
    """Apply a subtle ~3ms fade-in/fade-out (at 24kHz int16) to eliminate clicks/pops at chunk boundaries."""
    if not pcm_bytes or (not fade_in and not fade_out):
        return pcm_bytes
    usable = (len(pcm_bytes) // 2) * 2
    if usable < 4:
        return pcm_bytes
    samples = np.frombuffer(pcm_bytes[:usable], dtype=np.int16).astype(np.float32).copy()
    n = samples.size
    k = min(fade_samples, n // 2 if (fade_in and fade_out) else n)
    if k > 0:
        if fade_in:
            samples[:k] *= np.linspace(0.0, 1.0, k, dtype=np.float32)
        if fade_out:
            samples[-k:] *= np.linspace(1.0, 0.0, k, dtype=np.float32)
    return np.clip(samples, -32768.0, 32767.0).astype(np.int16).tobytes()


class RealtimeAudioIO:
    """Low-latency full-duplex PCM audio handler with jitter pre-buffer and speaker echo gating."""

    MIC_SAMPLE_RATE = 16000
    MIC_CHUNK_FRAMES = 1024  # ~64ms at 16kHz
    OUT_SAMPLE_RATE = 24000
    OUT_CHUNK_FRAMES = 1200  # 50ms at 24kHz
    # ~140ms pre-buffer at 24kHz mono int16 (2 bytes/sample) absorbs WebSocket jitter cleanly
    PREBUFFER_BYTES = int(OUT_SAMPLE_RATE * 2 * 0.14)
    PREBUFFER_IDLE_FLUSH_SEC = 0.18
    ECHO_HANGOVER_SEC = 0.28
    BARGE_IN_MIN_RMS = 0.32
    BARGE_IN_SPEAKER_MULT = 1.45
    BARGE_IN_CONSECUTIVE_CHUNKS = 2

    def __init__(
        self,
        on_mic_pcm: Optional[Callable[[bytes, float], None]] = None,
        on_speaker_level: Optional[Callable[[float], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        echo_protection_enabled: bool = True,
    ) -> None:
        self.on_mic_pcm = on_mic_pcm
        self.on_speaker_level = on_speaker_level
        self.on_error = on_error
        self.echo_protection_enabled = echo_protection_enabled

        self._in_stream = None
        self._out_stream = None

        # O(1) ring-like chunk queue for jitter-buffered speaker playback
        self._out_chunks: collections.deque[bytes] = collections.deque()
        self._out_head_offset: int = 0
        self._out_buffered_bytes: int = 0
        self._out_lock = threading.Lock()
        self._buffering: bool = True
        self._last_enqueue_ts: float = 0.0
        self._force_play_tail: bool = False
        self._needs_fade_in: bool = False

        # Speaker activity tracking for adaptive acoustic echo gating
        self._last_speaker_active_ts: float = 0.0
        self._last_speaker_rms: float = 0.0
        self._loud_mic_streak: int = 0

        self._mic_active = False
        self._speaker_active = False

    @property
    def mic_active(self) -> bool:
        return self._mic_active

    @staticmethod
    def compute_rms_level(pcm_int16_bytes: bytes) -> float:
        if not pcm_int16_bytes:
            return 0.0
        usable = (len(pcm_int16_bytes) // 2) * 2
        if usable == 0:
            return 0.0
        samples = np.frombuffer(pcm_int16_bytes[:usable], dtype=np.int16).astype(np.float32)
        if samples.size == 0:
            return 0.0
        rms = float(np.sqrt(np.mean(np.square(samples / 32768.0))))
        return min(1.0, rms * 4.2)

    def is_speaker_playing(self, now: Optional[float] = None) -> bool:
        """Return True if speaker is actively outputting audio or within echo hangover window."""
        t = time.monotonic() if now is None else now
        return (
            self._last_speaker_active_ts > 0.0
            and (t - self._last_speaker_active_ts) < self.ECHO_HANGOVER_SEC
        )

    def filter_mic_pcm(
        self,
        raw_pcm: bytes,
        mic_rms: float,
        now: Optional[float] = None,
    ) -> tuple[bytes, bool]:
        """Suppress speaker-to-mic acoustic echo while letting loud consecutive user barge-in pass.

        Returns (possibly_silenced_pcm, was_gated).
        """
        if not self.echo_protection_enabled or not self.is_speaker_playing(now):
            self._loud_mic_streak = 0
            return (raw_pcm, False)

        threshold = max(self.BARGE_IN_MIN_RMS, self._last_speaker_rms * self.BARGE_IN_SPEAKER_MULT)
        if mic_rms >= threshold:
            self._loud_mic_streak += 1
            if self._loud_mic_streak >= self.BARGE_IN_CONSECUTIVE_CHUNKS:
                return (raw_pcm, False)
        else:
            self._loud_mic_streak = 0

        return (b"\x00" * len(raw_pcm), True)

    def release_prebuffer(self) -> None:
        """Allow short final utterances (e.g. 'Tamam.') to play immediately without waiting for pre-buffer."""
        with self._out_lock:
            if self._out_buffered_bytes > 0:
                self._force_play_tail = True

    def _read_speaker_chunk(self, needed: int, now: Optional[float] = None) -> bytes:
        """Pull `needed` bytes from the O(1) jitter buffer with smooth fade-in/out on transitions."""
        t = time.monotonic() if now is None else now
        fade_in = False
        fade_out = False

        with self._out_lock:
            avail = self._out_buffered_bytes
            if avail == 0:
                self._buffering = True
                self._force_play_tail = False
                return b"\x00" * needed

            if self._buffering:
                idle_ready = (
                    self._last_enqueue_ts > 0.0
                    and (t - self._last_enqueue_ts) >= self.PREBUFFER_IDLE_FLUSH_SEC
                )
                if avail >= self.PREBUFFER_BYTES or self._force_play_tail or idle_ready:
                    self._buffering = False
                    self._force_play_tail = False
                    fade_in = self._needs_fade_in
                    self._needs_fade_in = False
                else:
                    return b"\x00" * needed

            parts: list[bytes] = []
            remaining = needed
            while remaining > 0 and self._out_chunks:
                head = self._out_chunks[0]
                head_rem = len(head) - self._out_head_offset
                if head_rem <= remaining:
                    parts.append(head[self._out_head_offset :] if self._out_head_offset else head)
                    self._out_chunks.popleft()
                    self._out_head_offset = 0
                    self._out_buffered_bytes -= head_rem
                    remaining -= head_rem
                else:
                    end = self._out_head_offset + remaining
                    parts.append(head[self._out_head_offset : end])
                    self._out_head_offset = end
                    self._out_buffered_bytes -= remaining
                    remaining = 0

            if remaining > 0:
                # Buffer underrun at end of burst: re-enter pre-buffer and fade tail softly
                self._buffering = True
                self._force_play_tail = False
                self._needs_fade_in = True
                fade_out = True
                raw = b"".join(parts)
                chunk = _apply_linear_fade(raw, fade_in=fade_in, fade_out=True) + (b"\x00" * remaining)
            else:
                chunk = _apply_linear_fade(b"".join(parts), fade_in=fade_in, fade_out=fade_out)

        return chunk

    def start_microphone(self) -> bool:
        if self._mic_active:
            return True
        try:
            import sounddevice as sd

            def _in_callback(indata: bytes, frames: int, time_info, status) -> None:
                raw = bytes(indata)
                level = self.compute_rms_level(raw)
                filtered, was_gated = self.filter_mic_pcm(raw, level)
                if self.on_mic_pcm:
                    self.on_mic_pcm(filtered, 0.0 if was_gated else level)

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
        self._loud_mic_streak = 0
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
                chunk = self._read_speaker_chunk(needed)
                outdata[:] = chunk
                lvl = self.compute_rms_level(chunk)
                if lvl > 0.008:
                    self._last_speaker_active_ts = time.monotonic()
                    self._last_speaker_rms = lvl
                    if self.on_speaker_level:
                        self.on_speaker_level(lvl)

            self._out_stream = sd.RawOutputStream(
                samplerate=sample_rate,
                blocksize=self.OUT_CHUNK_FRAMES,
                dtype="int16",
                channels=1,
                latency=0.08,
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
            self._out_chunks.append(pcm_24khz_bytes)
            self._out_buffered_bytes += len(pcm_24khz_bytes)
            self._last_enqueue_ts = time.monotonic()

    def flush_speaker(self) -> None:
        """Immediately silence buffered AI speech when user interrupts or presses Stop."""
        with self._out_lock:
            self._out_chunks.clear()
            self._out_head_offset = 0
            self._out_buffered_bytes = 0
            self._buffering = True
            self._force_play_tail = False
            self._needs_fade_in = False
        self._last_speaker_active_ts = 0.0
        self._last_speaker_rms = 0.0
        self._loud_mic_streak = 0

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
