"""Tests for v1.1.0 Turkish domestic models, fast router, thinking-tag parser, Hybrid & fallback providers."""

from __future__ import annotations

import asyncio
import io
from unittest.mock import AsyncMock, MagicMock, patch

from PIL import Image

from skydive.audio.local_voice import is_whisper_hallucination_tr
from skydive.config import ProviderMode, SkydiveConfig
from skydive.control.turkish_commands import TurkishFastRouter, tr_lower
from skydive.models.actions import ActionType, MonitorBounds
from skydive.providers.action_parser import parse_vlm_response, strip_thinking_blocks
from skydive.providers.local_vlm import LocalVLMProvider
from skydive.providers.model_catalog import (
    CATALOG_MODELS,
    EDGE_TURKISH_VOICES,
    TURKISH_PIPER_VOICES,
    TURKISH_WHISPER_PRESETS,
    find_catalog_model,
    get_server_preset,
)
from skydive.providers.turkish_hybrid import TurkishHybridProvider
from skydive.vision.screen_capture import CapturedFrame


def _make_fake_frame() -> CapturedFrame:
    buf = io.BytesIO()
    Image.new("RGB", (640, 360), color=(25, 35, 55)).save(buf, format="JPEG")
    return CapturedFrame(
        jpeg_bytes=buf.getvalue(),
        bounds=MonitorBounds(width=1920, height=1080, image_width=640, image_height=360),
        timestamp=1.0,
        diff_score=1.0,
    )


def test_tr_lower_and_turkish_fast_router() -> None:
    assert tr_lower("İPTAL ET ve IĞDIR") == "iptal et ve ığdır"
    assert tr_lower("Dosya Gezginini Aç!") == "dosya gezginini aç"

    acts = TurkishFastRouter.match_fast_command("Yeni sekme aç lütfen")
    assert acts is not None and len(acts) == 1
    assert acts[0].action == ActionType.HOTKEY
    assert acts[0].keys == ["ctrl", "t"]

    # Sensitive command requires confirmation
    lock_acts = TurkishFastRouter.match_fast_command("Ekranı kilitle")
    assert lock_acts is not None and lock_acts[0].requires_confirmation is True

    # Compound / multi-step Turkish instructions must NOT be intercepted
    assert TurkishFastRouter.match_fast_command("Yeni sekme aç ve YouTube ara") is None
    assert TurkishFastRouter.match_fast_command("Ayarları aç sonra Wi-Fi tıkla") is None
    assert TurkishFastRouter.match_fast_command("Not defterine merhaba yazıp kaydet") is None


def test_strip_thinking_blocks_and_turkish_json_parsing() -> None:
    raw = (
        '<think>Önce {"ornek": 1} düşündüm, şimdi sağ üstteki kapatma butonuna basacağım.</think>\n'
        '```json\n'
        '{"eylem": "sağ_tıkla", "koordinat": [420, 310], "etiket": "Dosya menüsü", "onay_gerekli": false}\n'
        '```'
    )
    cleaned, thought = strip_thinking_blocks(raw)
    assert "düşündüm" in thought
    assert "<think>" not in cleaned

    actions = parse_vlm_response(raw)
    assert len(actions) == 1
    act = actions[0]
    assert act.action == ActionType.RIGHT_CLICK
    assert (act.x, act.y) == (420.0, 310.0)
    assert act.label == "Dosya menüsü"
    assert "düşündüm" in act.thought

    # Unclosed <think> followed by fenced JSON should still recover
    unclosed = (
        '<düşünce>Hesaplama yapıyorum...\n'
        '```json\n{"eylem": "bitti", "özet": "Tamamlandı"}\n```'
    )
    recovered = parse_vlm_response(unclosed)
    assert recovered[0].action == ActionType.DONE
    assert recovered[0].text == "Tamamlandı"


def test_qwen3_vl_computer_use_and_point_tag() -> None:
    cu_raw = '{"name": "computer_use", "arguments": {"action": "left_click", "coordinate": [640, 280], "label": "Ara"}}'
    acts = parse_vlm_response(cu_raw)
    assert len(acts) == 1
    assert acts[0].action == ActionType.CLICK
    assert (acts[0].x, acts[0].y) == (640.0, 280.0)

    pt_raw = "Hedef buton bulundu: <point>250 750</point>"
    pt_acts = parse_vlm_response(pt_raw)
    assert len(pt_acts) == 1
    assert pt_acts[0].action == ActionType.CLICK
    assert (pt_acts[0].x, pt_acts[0].y) == (250.0, 750.0)


def test_model_catalog_verified_entries() -> None:
    assert find_catalog_model("tubitak-bilge-9b") is not None
    assert find_catalog_model("ytu-turkish-gemma-9b-t1") is not None
    assert find_catalog_model("vngrs-kumru-2b") is not None
    assert find_catalog_model("trendyol-llm-8b-t1") is not None
    assert find_catalog_model("qwen3-vl:8b") is not None
    assert len(CATALOG_MODELS) >= 15

    evren = get_server_preset("evren")
    assert evren is not None
    assert evren.base_url == "https://evren-llmapi.ssyz.org.tr/v1"
    assert evren.requires_api_key is True

    assert any("faster-whisper-small-tr" in p.model_name for p in TURKISH_WHISPER_PRESETS)
    assert len(TURKISH_PIPER_VOICES) >= 2
    assert any(v[0] == "tr-TR-EmelNeural" for v in EDGE_TURKISH_VOICES)


def test_turkish_hybrid_provider_direct_and_visual_grounding() -> None:
    fake_capturer = MagicMock()
    fake_capturer.capture.return_value = _make_fake_frame()

    executed: list[tuple[str, float | None, float | None]] = []
    transcripts: list[tuple[str, str]] = []
    errors: list[str] = []

    async def _on_action(act):
        executed.append((act.action.value, act.x, act.y))
        return {"status": "ok"}

    cfg = SkydiveConfig(
        provider=ProviderMode.TURKISH_HYBRID,
        turkish_planner_model="hf.co/DenizDius/Bilge-9B-Talimat-GGUF:Q4_K_M",
        local_model="qwen3-vl:8b",
        max_agent_steps=6,
    )
    provider = TurkishHybridProvider(
        config=cfg,
        capturer=fake_capturer,
        on_action=_on_action,
        on_transcript=lambda r, t: transcripts.append((r, t)),
        on_error=lambda e: errors.append(e),
    )

    payloads = [
        # Step 1: Direct keyboard shortcut from Turkish Planner
        {"choices": [{"message": {"content": '{"thought": "Başlat açılıyor", "action": "hotkey", "keys": ["win", "s"]}'}}]},
        # Step 2: Planner requests visual grounding -> triggers VLM call
        {"choices": [{"message": {"content": '{"thought": "Arama kutusuna tıklanacak", "action": "visual_ground", "sub_action": "click", "target": "Arama kutusu"}'}}]},
        # Step 2b: Local VLM returns coordinates
        {"choices": [{"message": {"content": '{"action": "click", "x": 510, "y": 240, "label": "Arama kutusu"}'}}]},
        # Step 3: Done
        {"choices": [{"message": {"content": '{"thought": "Tamamlandı", "action": "done", "text": "İşlem bitti"}'}}]},
    ]
    mock_resps = []
    for p in payloads:
        r = MagicMock()
        r.status_code = 200
        r.json.return_value = p
        mock_resps.append(r)

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=mock_resps)):
        asyncio.run(provider.run_task("Arama kutusuna tıkla"))

    assert errors == []
    assert executed == [("hotkey", None, None), ("click", 510.0, 240.0), ("done", None, None)]
    assert any("VLM konumlandırıyor" in t[1] for t in transcripts)


def test_local_vlm_text_only_fallback_on_http_400() -> None:
    fake_capturer = MagicMock()
    fake_capturer.capture.return_value = _make_fake_frame()

    executed: list[str] = []
    transcripts: list[tuple[str, str]] = []
    errors: list[str] = []

    async def _on_action(act):
        executed.append(act.action.value)
        return {"status": "ok"}

    cfg = SkydiveConfig(
        provider=ProviderMode.LOCAL_VLM,
        local_model="alibayram/kumru",
        max_agent_steps=3,
    )
    provider = LocalVLMProvider(
        config=cfg,
        capturer=fake_capturer,
        on_action=_on_action,
        on_transcript=lambda r, t: transcripts.append((r, t)),
        on_error=lambda e: errors.append(e),
    )

    err_resp = MagicMock()
    err_resp.status_code = 400
    err_resp.text = "this model does not support image inputs (vision)"

    ok_resp = MagicMock()
    ok_resp.status_code = 200
    ok_resp.json.return_value = {
        "choices": [{"message": {"content": '{"thought": "Klavyeden bitti", "action": "done", "text": "Tamam"}'}}]
    }

    with patch("httpx.AsyncClient.post", new=AsyncMock(side_effect=[err_resp, ok_resp])):
        asyncio.run(provider.run_task("Test"))

    assert errors == []
    assert executed == ["done"]
    assert any("klavye/kısayol kipine geçildi" in t[1] for t in transcripts)


def test_whisper_hallucination_filter_tr() -> None:
    assert is_whisper_hallucination_tr("Altyazı M.K.") is True
    assert is_whisper_hallucination_tr("İzlediğiniz için teşekkürler.") is True
    assert is_whisper_hallucination_tr("   ...  ") is True
    assert is_whisper_hallucination_tr("evet evet evet evet") is True
    assert is_whisper_hallucination_tr("Dosya gezginini aç") is False
    assert is_whisper_hallucination_tr("Chrome'da yeni sekme aç") is False
