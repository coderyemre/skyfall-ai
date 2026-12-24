"""Adaptive sliding-window RPM rate limiter and inter-action batch pacing helpers."""

from __future__ import annotations

import asyncio
import time
from collections import deque
from typing import Callable, Optional

from skydive.models.actions import ActionType, DesktopAction


class RequestRateLimiter:
    """Keeps API calls strictly below an RPM ceiling while preserving snappy burst responsiveness.

    Uses a hybrid policy over a 60.5-second rolling window:
    - First half of the minute's budget runs with minimal spacing so short tasks feel instant.
    - Second half smoothly paces requests (~60.5 / rpm_limit seconds apart) to avoid hitting a sudden wall.
    - At 100% of rpm_limit inside the rolling window, strictly waits until the oldest call expires.
    """

    WINDOW_SEC: float = 60.5

    def __init__(self) -> None:
        self._timestamps: deque[float] = deque()

    def _prune(self, now: float) -> None:
        while self._timestamps and (now - self._timestamps[0]) >= self.WINDOW_SEC:
            self._timestamps.popleft()

    def requests_in_window(self, now: Optional[float] = None) -> int:
        t = time.monotonic() if now is None else now
        self._prune(t)
        return len(self._timestamps)

    def compute_wait_seconds(self, rpm_limit: int, now: Optional[float] = None) -> float:
        limit = max(1, int(rpm_limit))
        t = time.monotonic() if now is None else now
        self._prune(t)

        if not self._timestamps:
            return 0.0

        wait_sec = 0.0

        # 1. Hard rolling-window ceiling: mathematically prevents exceeding `limit` per minute
        if len(self._timestamps) >= limit:
            oldest = self._timestamps[0]
            wait_sec = max(wait_sec, (oldest + self.WINDOW_SEC) - t)

        # 2. Smooth adaptive pacing so marathon tasks cruise steadily instead of bursting then freezing
        since_last = t - self._timestamps[-1]
        half_budget = max(2, limit // 2)
        if len(self._timestamps) >= half_budget:
            target_gap = self.WINDOW_SEC / float(limit)
            wait_sec = max(wait_sec, target_gap - since_last)
        else:
            light_gap = min(1.5, (self.WINDOW_SEC / float(limit)) * 0.35)
            wait_sec = max(wait_sec, light_gap - since_last)

        return max(0.0, wait_sec)

    async def acquire(
        self,
        rpm_limit: int,
        stop_check: Optional[Callable[[], bool]] = None,
        on_wait: Optional[Callable[[float], None]] = None,
    ) -> float:
        """Wait if needed to stay within `rpm_limit`, then record the new request timestamp."""
        wait_sec = self.compute_wait_seconds(rpm_limit)
        waited = 0.0

        if wait_sec > 0.05:
            if on_wait is not None and wait_sec >= 0.75:
                on_wait(wait_sec)
            deadline = time.monotonic() + wait_sec
            while True:
                if stop_check is not None and stop_check():
                    return waited
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                step = min(0.12, remaining)
                await asyncio.sleep(step)
                waited += step

        if stop_check is not None and stop_check():
            return waited

        now = time.monotonic()
        self._prune(now)
        self._timestamps.append(now)
        return waited

    def penalize_429(self, rpm_limit: int, cooldown_sec: float = 6.0) -> None:
        """Backfill synthetic pressure when an external 429 quota error is observed."""
        now = time.monotonic()
        self._prune(now)
        limit = max(1, int(rpm_limit))
        synthetic_oldest = now - (self.WINDOW_SEC - max(1.0, cooldown_sec))
        while len(self._timestamps) < limit:
            self._timestamps.appendleft(synthetic_oldest)


def compute_inter_action_delay(current: DesktopAction, nxt: DesktopAction) -> float:
    """Compute a small OS UI settle pause between two chained actions in a single batch."""
    if current.action == ActionType.WAIT or nxt.action == ActionType.WAIT:
        return 0.0
    if current.action in (ActionType.ANNOTATE, ActionType.CLEAR_ANNOTATIONS):
        return 0.05

    # Give slightly more settle time after app/menu/slide/tab-opening shortcuts or Enter submissions
    if current.action == ActionType.TYPE_TEXT and current.press_enter:
        return 0.45
    if current.action == ActionType.PRESS_KEY and (current.text or "").lower() in (
        "enter",
        "return",
        "win",
    ):
        return 0.45
    if current.action == ActionType.HOTKEY:
        lowered = {k.lower() for k in (current.keys or [])}
        if lowered & {"win", "alt", "n", "m", "t", "l", "s", "o"}:
            return 0.42
        return 0.22

    return 0.18


SHARED_GEMINI_RATE_LIMITER = RequestRateLimiter()
