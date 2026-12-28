"""Tests for SafetyMonitor (Double-Esc, Human Mouse Takeover, Auto-Resume), Offline VAD, and Config."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from skyfall.audio.local_voice import OfflineVoiceEngine
from skyfall.config import ProviderMode, SkyfallConfig
from skyfall.control.safety_monitor import SafetyMonitor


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
    cfg = SkyfallConfig(vad_energy_threshold=0.02, vad_silence_duration_sec=0.15)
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
    cfg = SkyfallConfig(
        provider=ProviderMode.LOCAL_VLM,
        local_model="ui-tars:7b",
        gemini_api_key="test-key-123",
    )
    cfg.save(cfg_file)

    loaded = SkyfallConfig.load(cfg_file)
    assert loaded.provider == ProviderMode.LOCAL_VLM
    assert loaded.local_model == "ui-tars:7b"
    assert loaded.gemini_api_key == "test-key-123"


def test_local_vlm_provider_mock_end_to_end() -> None:
    import asyncio
    from unittest.mock import AsyncMock, MagicMock, patch

    from PIL import Image
    import io

    from skyfall.models.actions import MonitorBounds
    from skyfall.providers.local_vlm import LocalVLMProvider
    from skyfall.vision.screen_capture import CapturedFrame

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

    cfg = SkyfallConfig(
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


def test_audio_jitter_prebuffer_and_tail_release() -> None:
    from skyfall.audio.audio_io import RealtimeAudioIO

    audio = RealtimeAudioIO(echo_protection_enabled=True)
    # Mark speaker active manually so enqueue doesn't open real hardware device
    audio._speaker_active = True

    small = b"\x01\x00" * 1000  # 2000 bytes (< PREBUFFER_BYTES = 6720)
    audio.enqueue_speaker_pcm(small)
    # Still pre-buffering -> outputs silence without dropping queued bytes
    out1 = audio._read_speaker_chunk(2400, now=audio._last_enqueue_ts + 0.02)
    assert out1 == b"\x00" * 2400
    assert audio._out_buffered_bytes == 2000

    # Push enough to cross PREBUFFER_BYTES -> starts streaming real audio
    more = b"\x02\x00" * 3000  # 6000 bytes (total 8000 >= 6720)
    audio.enqueue_speaker_pcm(more)
    out2 = audio._read_speaker_chunk(2400, now=audio._last_enqueue_ts + 0.02)
    assert any(b != 0 for b in out2)
    assert audio._out_buffered_bytes == 5600

    # Flush resets buffer cleanly
    audio.flush_speaker()
    assert audio._out_buffered_bytes == 0
    assert audio._buffering is True

    # Short utterance released immediately on turn_complete via release_prebuffer()
    audio.enqueue_speaker_pcm(b"\x10\x00" * 500)  # 1000 bytes
    audio.release_prebuffer()
    out3 = audio._read_speaker_chunk(2400, now=audio._last_enqueue_ts + 0.01)
    assert any(b != 0 for b in out3)
    assert audio._out_buffered_bytes == 0


def test_audio_echo_protection_and_barge_in() -> None:
    from skyfall.audio.audio_io import RealtimeAudioIO

    audio = RealtimeAudioIO(echo_protection_enabled=True)
    pcm = b"\x20\x00" * 1024

    # When speaker is idle, mic audio always passes through
    out, gated = audio.filter_mic_pcm(pcm, mic_rms=0.05, now=10.0)
    assert not gated and out == pcm

    # Simulate active speaker output
    audio._last_speaker_active_ts = 10.0
    audio._last_speaker_rms = 0.25

    # Low/moderate echo during playback is gated to silence
    out_echo, gated_echo = audio.filter_mic_pcm(pcm, mic_rms=0.18, now=10.05)
    assert gated_echo and out_echo == b"\x00" * len(pcm)

    # Single loud spike is suppressed (avoids cough/click self-interrupt)
    _, gated_s1 = audio.filter_mic_pcm(pcm, mic_rms=0.55, now=10.10)
    assert gated_s1 is True

    # Second consecutive loud chunk counts as intentional user barge-in and passes!
    out_s2, gated_s2 = audio.filter_mic_pcm(pcm, mic_rms=0.55, now=10.16)
    assert not gated_s2 and out_s2 == pcm

    # Disabled echo protection passes everything untouched
    audio.echo_protection_enabled = False
    out_off, gated_off = audio.filter_mic_pcm(pcm, mic_rms=0.05, now=10.18)
    assert not gated_off and out_off == pcm
