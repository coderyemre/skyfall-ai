"""Tests for coordinate mapping, risky intent guardrails, Gemini tools, and Local VLM action parsing."""

from __future__ import annotations

from skydive.config import CoordinateFormat
from skydive.models.actions import (
    ActionType,
    DesktopAction,
    MonitorBounds,
    contains_risky_intent,
)
from skydive.providers.action_parser import parse_vlm_response
from skydive.providers.base import tool_call_to_desktop_action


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
