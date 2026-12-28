"""Ultra-fast, thread-safe screen capture with perceptual frame diffing."""

from __future__ import annotations

import base64
import io
import threading
import time
from dataclasses import dataclass
from typing import Optional

import mss
import numpy as np
from PIL import Image

from skyfall.models.actions import MonitorBounds


@dataclass
class CapturedFrame:
    """Single downscaled JPEG frame with physical monitor geometry and delta score."""

    jpeg_bytes: bytes
    bounds: MonitorBounds
    timestamp: float
    diff_score: float = 1.0

    @property
    def base64_jpeg(self) -> str:
        return base64.b64encode(self.jpeg_bytes).decode("ascii")


class ScreenCapturer:
    """Thread-safe mss screen capturer (safe across Windows GDI worker threads)."""

    def __init__(
        self,
        monitor_index: int = 1,
        max_dimension: int = 1366,
        jpeg_quality: int = 78,
    ) -> None:
        self.monitor_index = monitor_index
        self.max_dimension = max(640, max_dimension)
        self.jpeg_quality = max(40, min(95, jpeg_quality))
        self._tls = threading.local()
        self._prev_thumb: Optional[np.ndarray] = None
        self._thumb_lock = threading.Lock()
        self._last_bounds = MonitorBounds()

    def _get_sct(self) -> mss.base.MSSBase:
        sct = getattr(self._tls, "sct", None)
        if sct is None:
            factory = getattr(mss, "MSS", None) or mss.mss
            sct = factory()
            self._tls.sct = sct
        return sct

    @property
    def last_bounds(self) -> MonitorBounds:
        return self._last_bounds

    def list_monitors(self) -> list[dict]:
        """List physical monitors available on the system."""
        try:
            sct = self._get_sct()
            monitors = []
            for idx, m in enumerate(sct.monitors):
                if idx == 0:
                    continue
                monitors.append(
                    {
                        "index": idx,
                        "left": int(m["left"]),
                        "top": int(m["top"]),
                        "width": int(m["width"]),
                        "height": int(m["height"]),
                        "label": f"Display {idx} ({m['width']}x{m['height']})",
                    }
                )
            return monitors
        except Exception:
            return [
                {
                    "index": 1,
                    "left": 0,
                    "top": 0,
                    "width": 1920,
                    "height": 1080,
                    "label": "Display 1 (1920x1080)",
                }
            ]

    def get_monitor_bounds(self) -> MonitorBounds:
        try:
            sct = self._get_sct()
            monitors = sct.monitors
            idx = self.monitor_index if 0 < self.monitor_index < len(monitors) else 1
            mon = monitors[idx] if len(monitors) > 1 else monitors[0]
            return MonitorBounds(
                left=int(mon["left"]),
                top=int(mon["top"]),
                width=int(mon["width"]),
                height=int(mon["height"]),
                image_width=int(mon["width"]),
                image_height=int(mon["height"]),
            )
        except Exception:
            return self._last_bounds

    def capture(self) -> CapturedFrame:
        """Grab current monitor frame, resize preserving aspect ratio, and compute delta score."""
        ts = time.monotonic()
        sct = self._get_sct()
        monitors = sct.monitors
        idx = self.monitor_index if 0 < self.monitor_index < len(monitors) else 1
        mon = monitors[idx] if len(monitors) > 1 else monitors[0]

        raw = sct.grab(mon)
        img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
        orig_w, orig_h = img.size

        # Downscale cleanly if larger than max_dimension
        if max(orig_w, orig_h) > self.max_dimension:
            scale = self.max_dimension / float(max(orig_w, orig_h))
            new_w = max(1, int(round(orig_w * scale)))
            new_h = max(1, int(round(orig_h * scale)))
            img_resized = img.resize((new_w, new_h), Image.Resampling.BILINEAR)
        else:
            new_w, new_h = orig_w, orig_h
            img_resized = img

        # Compute perceptual frame diff on tiny 64x36 grayscale thumbnail (~0.15ms)
        thumb = np.asarray(
            img_resized.resize((64, 36), Image.Resampling.NEAREST).convert("L"),
            dtype=np.float32,
        )
        with self._thumb_lock:
            if self._prev_thumb is None or self._prev_thumb.shape != thumb.shape:
                diff_score = 1.0
            else:
                diff_score = float(np.mean(np.abs(thumb - self._prev_thumb)) / 255.0)
            self._prev_thumb = thumb

        buf = io.BytesIO()
        img_resized.save(buf, format="JPEG", quality=self.jpeg_quality, optimize=False)
        jpeg_bytes = buf.getvalue()

        bounds = MonitorBounds(
            left=int(mon["left"]),
            top=int(mon["top"]),
            width=int(mon["width"]),
            height=int(mon["height"]),
            image_width=new_w,
            image_height=new_h,
        )
        self._last_bounds = bounds

        return CapturedFrame(
            jpeg_bytes=jpeg_bytes,
            bounds=bounds,
            timestamp=ts,
            diff_score=diff_score,
        )
