"""Tests for SafetyMonitor (Double-Esc, Human Mouse Takeover, Auto-Resume), Offline VAD, and Config."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from skydive.audio.local_voice import OfflineVoiceEngine
from skydive.config import ProviderMode, SkydiveConfig
from skydive.control.safety_monitor import SafetyMonitor


def test_double_esc_kill_switch() -> None:
    stops: list[bool] = []
    mon = SafetyMonitor(
        double_esc_window_ms=800,
        on_emergency_stop=lambda: stops.append(True),
    )

    # Single Esc does not stop
    assert mon.record_esc_press(now=10.0) is False
    assert len(stops) == 0

    # Second Esc 1.2s later (> 800ms) does not stop
    assert mon.record_esc_press(now=11.2) is False
    assert len(stops) == 0

    # Rapid second Esc 0.35s later triggers emergency stop!
    assert mon.record_esc_press(now=11.55) is True
    assert len(stops) == 1


def test_human_mouse_takeover_and_auto_resume() -> None:
    cursor = [500, 500]
    events: list[str] = []

    mon = SafetyMonitor(
        takeover_enabled=True,
        takeover_distance_px=40,
        auto_resume_enabled=True,
        auto_resume_delay_sec=2.0,
        on_human_takeover=lambda: events.append("takeover"),
        on_human_resume=lambda: events.append("resume"),
        cursor_provider=lambda: (cursor[0], cursor[1]),
    )

    mon.set_agent_executing(True)
    assert mon.poll_cursor_once(now=1.0) is None

    # Agent moves cursor synthetically -> NO takeover
    cursor[:] = [750, 420]
    mon.notify_agent_cursor(750, 420)
    assert mon.poll_cursor_once(now=1.1) is None
    assert not mon.in_takeover

    # Human grabs physical mouse and moves 120px away -> TAKEOVER!
    cursor[:] = [880, 510]
    assert mon.poll_cursor_once(now=1.2) == "takeover"
    assert mon.in_takeover is True
    assert events == ["takeover"]

    # Human holds mouse steady for 1.5s (< 2.0s) -> still waiting
    assert mon.poll_cursor_once(now=2.7) is None
    assert mon.in_takeover is True

    # Human holds mouse steady past 2.0s -> AUTO RESUME!
    assert mon.poll_cursor_once(now=3.3) == "resume"
    assert mon.in_takeover is False
    assert events == ["takeover", "resume"]


def test_offline_vad_utterance_segmentation() -> None:
    cfg = SkydiveConfig(vad_energy_threshold=0.02, vad_silence_duration_sec=0.15)
    started_count = [0]
    engine = OfflineVoiceEngine(
        config=cfg,
        on_speech_recognized=lambda txt: None,
        on_speech_started=lambda: started_count.__setitem__(0, started_count[0] + 1),
    )
    engine._running = True  # Test VAD state machine without starting Whisper worker thread

    # Feed quiet background noise -> should stay idle
    quiet = (np.zeros(1600, dtype=np.int16)).tobytes()
    engine.feed_pcm_chunk(quiet)
    assert started_count[0] == 0

    # Feed 0.5s of 440Hz speech-level tone -> triggers speech start
    t = np.linspace(0, 0.5, 8000, endpoint=False)
    loud = (np.sin(2 * np.pi * 440 * t) * 12000).astype(np.int16).tobytes()
    engine.feed_pcm_chunk(loud)
    assert started_count[0] == 1
    assert engine._speaking is True


def test_config_persistence_roundtrip(tmp_path: Path) -> None:
    cfg_file = tmp_path / "config.json"
    cfg = SkydiveConfig(
        provider=ProviderMode.LOCAL_VLM,
        local_model="ui-tars:7b",
        gemini_api_key="test-key-123",
    )
    cfg.save(cfg_file)

    loaded = SkydiveConfig.load(cfg_file)
    assert loaded.provider == ProviderMode.LOCAL_VLM
    assert loaded.local_model == "ui-tars:7b"
    assert loaded.gemini_api_key == "test-key-123"


def test_local_vlm_provider_mock_end_to_end() -> None:
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from PIL import Image
    import io

    from skydive.models.actions import MonitorBounds
    from skydive.providers.local_vlm import LocalVLMProvider
    from skydive.vision.screen_capture import CapturedFrame

    # Build a synthetic JPEG frame so test works without X11
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), color=(20, 30, 50)).save(buf, format="JPEG")
    fake_frame = CapturedFrame(
        jpeg_bytes=buf.getvalue(),
        bounds=MonitorBounds(width=1920, height=1080, image_width=640, image_height=360),
        timestamp=1.0,
        diff_score=1.0,
    )

    fake_capturer = MagicMock()
    fake_capturer.capture.return_value = fake_frame

    executed: list[str] = []
    transcripts: list[tuple[str, str]] = []
    errors: list[str] = []

    async def _on_action(act):
        executed.append(act.action.value)
        return {"status": "ok"}

    cfg = SkydiveConfig(
        provider=ProviderMode.LOCAL_VLM,
        local_base_url="http://localhost:11434/v1",
        local_model="qwen2.5vl:7b",
        max_agent_steps=5,
    )
    provider = LocalVLMProvider(
        config=cfg,
        capturer=fake_capturer,
        on_action=_on_action,
        on_transcript=lambda r, t: transcripts.append((r, t)),
        on_error=lambda e: errors.append(e),
    )

    responses = [
        {
            "choices": [
                {
                    "message": {
                        "content": '{"thought": "Not defterine tıklıyorum", "action": "click", "x": 300, "y": 400}'
                    }
                }
            ]
        },
        {
            "choices": [
                {
                    "message": {
                        "content": '{"thought": "İşlem tamamlandı", "action": "done", "text": "Not defteri açıldı."}'
                    }
                }
            ]
        },
    ]

    mock_resp_objs = []
    for payload in responses:
        r = MagicMock()
        r.status_code = 200
        r.json.return_value = payload
        mock_resp_objs.append(r)

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=mock_resp_objs)):
        asyncio.run(provider.run_task("Not defterini aç"))

    assert errors == []
    assert executed == ["click", "done"]
    assert any("Not defterine" in t[1] for t in transcripts)
