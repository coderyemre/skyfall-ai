"""Tests for coordinate mapping, risky intent guardrails, Gemini tools, and Local VLM action parsing."""

from __future__ import annotations

from skyfall.config import CoordinateFormat
from skyfall.models.actions import (
    ActionType,
    DesktopAction,
    MonitorBounds,
    contains_risky_intent,
)
from skyfall.providers.action_parser import parse_vlm_response
from skyfall.providers.base import tool_call_to_desktop_action


def test_coordinate_resolution_norm1000_and_multimonitor() -> None:
    bounds = MonitorBounds(
        left=-1920,
        top=0,
        width=1920,
        height=1080,
        image_width=1280,
        image_height=720,
    )
    act = DesktopAction(action=ActionType.CLICK, x=500, y=500)
    assert act.resolve_primary_xy(bounds) == (-960, 540)

    # Clamping near edges avoids 0,0 corner fail-safe
    corner = DesktopAction(action=ActionType.CLICK, x=0, y=0)
    assert corner.resolve_primary_xy(bounds) == (-1919, 1)


def test_coordinate_resolution_image_px_and_norm1() -> None:
    bounds = MonitorBounds(
        left=0,
        top=0,
        width=2560,
        height=1440,
        image_width=1280,
        image_height=720,
    )
    act_px = DesktopAction(
        action=ActionType.CLICK, x=640, y=360, coordinate_space="image_px"
    )
    assert act_px.resolve_primary_xy(bounds) == (1280, 720)

    act_f = DesktopAction(
        action=ActionType.CLICK, x=0.25, y=0.5, coordinate_space="norm_1"
    )
    assert act_f.resolve_primary_xy(bounds) == (640, 720)


def test_risky_action_guardrail() -> None:
    safe = DesktopAction(action=ActionType.TYPE_TEXT, text="Merhaba nasılsın?")
    assert not contains_risky_intent(safe)

    risky_cmd = DesktopAction(action=ActionType.TYPE_TEXT, text="rm -rf /tmp/important")
    assert contains_risky_intent(risky_cmd)

    risky_tr = DesktopAction(action=ActionType.CLICK, x=400, y=600, label="Siparişi Onayla ve Ödeme Yap")
    assert contains_risky_intent(risky_tr)


def test_gemini_tool_call_conversion() -> None:
    c = tool_call_to_desktop_action(
        "click_screen",
        {"x": 250, "y": 750, "button": "right", "label": "Dosya menüsü"},
    )
    assert c.action == ActionType.RIGHT_CLICK
    assert (c.x, c.y) == (250.0, 750.0)

    hk = tool_call_to_desktop_action("press_hotkey", {"keys": ["ctrl", "shift", "n"]})
    assert hk.action == ActionType.HOTKEY
    assert hk.keys == ["ctrl", "shift", "n"]

    sc = tool_call_to_desktop_action("scroll_screen", {"direction": "down", "amount": 6})
    assert sc.action == ActionType.SCROLL
    assert sc.scroll_dy == -6


def test_parse_vlm_fenced_json_and_auto_coord_space() -> None:
    raw = """
    Ekranı inceledim, arama çubuğuna tıklıyorum:
    ```json
    {
      "thought": "Arama çubuğuna tıklayıp metin gireceğim",
      "action": "type_text",
      "x": 1150,
      "y": 420,
      "text": "İstanbul hava durumu",
      "press_enter": true
    }
    ```
    """
    actions = parse_vlm_response(raw, CoordinateFormat.AUTO)
    assert len(actions) == 1
    act = actions[0]
    assert act.action == ActionType.TYPE_TEXT
    assert act.text == "İstanbul hava durumu"
    assert act.press_enter is True
    # Since x=1150 > 1000, auto-detector switches to image_px!
    assert act.coordinate_space == "image_px"


def test_parse_uitars_and_qwenvl_dsl() -> None:
    dsl_click = "Thought: Başlat menüsünü açıyorum.\nAction: click(start_box='(100, 960, 140, 990)')"
    acts = parse_vlm_response(dsl_click)
    assert len(acts) == 1
    assert acts[0].action == ActionType.CLICK
    assert (acts[0].x, acts[0].y) == (120.0, 975.0)
    assert "Başlat" in acts[0].thought

    dsl_type = "Thought: Not yazıyorum\nAction: type(content='ğüşıöç Türkçe test\\n')"
    acts_t = parse_vlm_response(dsl_type)
    assert acts_t[0].action == ActionType.TYPE_TEXT
    assert acts_t[0].text == "ğüşıöç Türkçe test"
    assert acts_t[0].press_enter is True


def test_request_saver_batch_expansion_and_vlm_plan_envelope() -> None:
    from types import SimpleNamespace
    from skyfall.providers.base import expand_gemini_tool_calls

    fake_fc = SimpleNamespace(
        name="execute_action_batch",
        args={
            "plan_and_content": (
                "Sunum Başlığı: Yapay Zeka Geleceği | Tema: Koyu Modern | "
                "Slayt 1: Giriş ve Tanım | Slayt 2: Sektörel Uygulamalar"
            ),
            "actions": [
                {"tool": "press_hotkey", "keys": ["win"], "label": "Başlat menüsü"},
                {"tool": "wait_seconds", "seconds": 0.7, "reason": "Arama açılışı"},
                {
                    "tool": "type_text",
                    "text": "PowerPoint",
                    "press_enter": True,
                    "label": "Uygulama ara",
                },
                {"tool": "wait_seconds", "seconds": 2.5, "reason": "PowerPoint yüklenmesi"},
            ],
        },
    )
    blueprint, pairs = expand_gemini_tool_calls([fake_fc])
    assert "Yapay Zeka Geleceği" in blueprint
    assert len(pairs) == 4
    assert pairs[0][1].action == ActionType.PRESS_KEY
    assert pairs[1][1].action == ActionType.WAIT
    assert pairs[1][1].duration_sec == 0.7
    assert pairs[2][1].action == ActionType.TYPE_TEXT
    assert pairs[2][1].press_enter is True
    assert pairs[3][1].duration_sec == 2.5

    # Local VLM Request Saver {"plan": ..., "actions": [...]} envelope
    raw_vlm_batch = """
    ```json
    {
      "plan": "Başlık: Yenilenebilir Enerji, Tema: Yeşil Doğa, Slayt 1-3 hazır.",
      "actions": [
        {"thought": "Başlık kutusuna yaz", "action": "type_text", "x": 500, "y": 340, "text": "Yenilenebilir Enerji"},
        {"action": "type_text", "x": 500, "y": 540, "text": "2027 Strateji Sunumu"},
        {"action": "hotkey", "keys": ["ctrl", "m"]}
      ]
    }
    ```
    """
    vlm_acts = parse_vlm_response(raw_vlm_batch, CoordinateFormat.AUTO)
    assert len(vlm_acts) == 3
    assert "[Plan] Başlık: Yenilenebilir Enerji" in vlm_acts[0].thought
    assert vlm_acts[0].action == ActionType.TYPE_TEXT
    assert vlm_acts[1].text == "2027 Strateji Sunumu"
    assert vlm_acts[2].action == ActionType.HOTKEY
    assert vlm_acts[2].keys == ["ctrl", "m"]


def test_request_rate_limiter_sliding_window_and_inter_action_delay() -> None:
    from skyfall.providers.rate_limiter import (
        RequestRateLimiter,
        compute_inter_action_delay,
    )

    limiter = RequestRateLimiter()
    # First request in empty window should never wait
    assert limiter.compute_wait_seconds(rpm_limit=14, now=100.0) == 0.0

    # Fill 7 requests spaced 2s apart (t = 100..112): at half budget (7/14), smooth pacing activates
    for i in range(7):
        limiter._timestamps.append(100.0 + i * 2.0)
    wait_mid = limiter.compute_wait_seconds(rpm_limit=14, now=113.0)
    # Target gap is 60.5 / 14 ~= 4.32s, elapsed since 112.0 is 1.0s -> ~3.32s wait
    assert 3.0 < wait_mid < 3.6

    # Fill all 14 slots up to t = 126.0 -> hard ceiling waits until oldest (100.0) + 60.5 = 160.5
    for i in range(7, 14):
        limiter._timestamps.append(100.0 + i * 2.0)
    wait_full = limiter.compute_wait_seconds(rpm_limit=14, now=130.0)
    assert abs(wait_full - 30.5) < 0.05

    # After 60.5s passes from oldest (now = 161.0), oldest expires!
    assert limiter.requests_in_window(now=161.0) == 13

    # Inter-action delay checks
    a_type_enter = DesktopAction(action=ActionType.TYPE_TEXT, text="calc", press_enter=True)
    a_wait = DesktopAction(action=ActionType.WAIT, duration_sec=1.0)
    a_click = DesktopAction(action=ActionType.CLICK, x=200, y=300)
    assert compute_inter_action_delay(a_type_enter, a_wait) == 0.0
    assert compute_inter_action_delay(a_type_enter, a_click) >= 0.4
    assert 0.1 < compute_inter_action_delay(a_click, a_click) < 0.25


def test_live_max_performance_prompt_takes_priority() -> None:
    from skyfall.providers.base import build_desktop_system_prompt

    prompt = build_desktop_system_prompt(
        request_saver_mode=True,
        live_max_performance=True,
    )
    assert "MAKSİMUM PERFORMANS MODU" in prompt
    assert "REQUEST TASARRUFU" not in prompt


def test_live_observer_and_max_perf_configs() -> None:
    from google.genai import types
    from skyfall.config import SkyfallConfig
    from skyfall.providers.base import build_live_observer_system_prompt
    from skyfall.providers.gemini_live import GeminiLiveProvider
    from skyfall.vision.screen_capture import ScreenCapturer

    obs_prompt = build_live_observer_system_prompt()
    assert "MÜDAHALESİZ MOD" in obs_prompt
    assert "ASLA müdahale etmezsin" in obs_prompt

    cap = ScreenCapturer()
    cfg = SkyfallConfig(live_max_performance_mode=True)

    obs_provider = GeminiLiveProvider(
        cfg, cap, None, None, None, None, None, observer_only=True
    )
    obs_lc = obs_provider._build_live_config()
    obs_dumped = obs_lc.model_dump(exclude_none=True)
    assert "tools" not in obs_dumped
    assert "thinking_config" not in obs_dumped
    assert obs_dumped.get("media_resolution") == types.MediaResolution.MEDIA_RESOLUTION_HIGH
    assert "proactivity" in obs_dumped
    assert "session_resumption" in obs_dumped

    ctrl_provider = GeminiLiveProvider(
        cfg, cap, None, None, None, None, None, observer_only=False
    )
    ctrl_lc = ctrl_provider._build_live_config()
    ctrl_dumped = ctrl_lc.model_dump(exclude_none=True)
    assert "tools" in ctrl_dumped and len(ctrl_dumped["tools"][0]["function_declarations"]) >= 11
    assert "thinking_config" not in ctrl_dumped
    assert ctrl_dumped.get("media_resolution") == types.MediaResolution.MEDIA_RESOLUTION_HIGH
    assert "proactivity" in ctrl_dumped
    assert "session_resumption" in ctrl_dumped


def test_game_key_hold_and_win32_scancodes() -> None:
    from skyfall.platform.win32_utils import IS_WINDOWS, _vk_to_scancode_info

    # hold_seconds wired through tool_call_to_desktop_action
    held_key = tool_call_to_desktop_action(
        "press_hotkey", {"keys": ["w"], "hold_seconds": 1.2}
    )
    assert held_key.action == ActionType.PRESS_KEY
    assert held_key.duration_sec == 1.2

    held_combo = tool_call_to_desktop_action(
        "press_hotkey", {"keys": ["shift", "w"], "hold_seconds": 0.8}
    )
    assert held_combo.action == ActionType.HOTKEY
    assert held_combo.duration_sec == 0.8

    # Common game keys resolve to non-zero hardware scancodes and proper extended flags
    for key in ("w", "a", "s", "d", "space", "enter", "esc", "up", "shift", "ctrl", "f1"):
        info = _vk_to_scancode_info(key)
        assert info is not None, f"Missing scancode for {key}"
        scan, _ext = info
        assert scan > 0, f"Zero scancode for {key}"

    if IS_WINDOWS:
        for ext_key in ("up", "delete", "win"):
            info = _vk_to_scancode_info(ext_key)
            assert info is not None and info[1] is True, f"Expected extended flag for {ext_key}"
