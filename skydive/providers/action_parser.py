"""Universal action parser for Local VLMs (JSON, fenced JSON, Qwen-VL, UI-TARS, Gemma 3)."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Optional

from skydive.config import CoordinateFormat
from skydive.models.actions import ActionType, DesktopAction


def _infer_coordinate_space(
    coords: list[Optional[float]],
    fmt: CoordinateFormat,
) -> Literal["norm_1000", "norm_1", "image_px", "screen_px"]:
    if fmt == CoordinateFormat.NORM_1000:
        return "norm_1000"
    if fmt == CoordinateFormat.NORM_1:
        return "norm_1"
    if fmt == CoordinateFormat.IMAGE_PX:
        return "image_px"

    valid = [c for c in coords if c is not None]
    if not valid:
        return "norm_1000"
    if any(c > 1000.0 for c in valid):
        return "image_px"
    if all(0.0 < c <= 1.0 for c in valid):
        return "norm_1"
    return "norm_1000"


def _extract_json_candidates(raw: str) -> tuple[str, list[dict[str, Any]]]:
    """Extract optional top-level plan text and action JSON objects from markdown or raw text."""
    results: list[dict[str, Any]] = []
    plan_notes: list[str] = []

    def _ingest(parsed: Any) -> None:
        if isinstance(parsed, dict):
            # Unwrap Request Saver {"plan": "...", "actions": [...]} envelope
            if isinstance(parsed.get("actions"), list):
                p = str(parsed.get("plan") or parsed.get("plan_and_content") or parsed.get("thought") or "").strip()
                if p:
                    plan_notes.append(p)
                for item in parsed["actions"]:
                    if isinstance(item, dict):
                        results.append(item)
            elif "action" in parsed or "name" in parsed or "tool" in parsed:
                results.append(parsed)
        elif isinstance(parsed, list):
            for item in parsed:
                _ingest(item)

    # 1. Markdown ```json ... ``` blocks
    for match in re.finditer(r"```(?:json)?\s*(\{.*?\}|\[.*?\])\s*```", raw, flags=re.DOTALL):
        snippet = match.group(1)
        try:
            _ingest(json.loads(snippet))
        except Exception:
            pass
    if results:
        return ("\n".join(plan_notes).strip(), results)

    # 2. Try direct full-string JSON parse (handles raw top-level `[...]` arrays cleanly)
    stripped = raw.strip()
    if (stripped.startswith("[") and stripped.endswith("]")) or (
        stripped.startswith("{") and stripped.endswith("}")
    ):
        try:
            _ingest(json.loads(stripped))
            if results:
                return ("\n".join(plan_notes).strip(), results)
        except Exception:
            pass

    # 3. Non-overlapping balanced brace scan across raw response (extracts all sibling `{...}` objects)
    cursor = 0
    n = len(raw)
    while cursor < n:
        start = raw.find("{", cursor)
        if start == -1:
            break
        depth = 0
        in_str = False
        esc = False
        end_idx = -1
        for idx in range(start, n):
            ch = raw[idx]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end_idx = idx
                    break
        if end_idx == -1:
            break
        candidate = raw[start : end_idx + 1]
        try:
            _ingest(json.loads(candidate))
        except Exception:
            pass
        cursor = end_idx + 1

    return ("\n".join(plan_notes).strip(), results)


def _parse_box_coords(box_str: str) -> Optional[tuple[float, float]]:
    """Parse '(450, 320)', '[100, 200, 300, 400]', or '<point>450 320</point>' into center (x, y)."""
    nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", box_str)]
    if len(nums) == 2:
        return (nums[0], nums[1])
    if len(nums) >= 4:
        return ((nums[0] + nums[2]) / 2.0, (nums[1] + nums[3]) / 2.0)
    return None


def _parse_uitars_dsl(raw: str, coord_fmt: CoordinateFormat) -> Optional[DesktopAction]:
    """Parse UI-TARS / Qwen-VL GUI agent DSL like: Thought: ... Action: click(start_box='(420, 310)')."""
    thought_match = re.search(r"Thought:\s*(.+?)(?:\nAction:|$)", raw, flags=re.DOTALL | re.IGNORECASE)
    thought = thought_match.group(1).strip() if thought_match else ""

    act_match = re.search(r"Action:\s*([a-zA-Z_]+)\((.*)\)", raw, flags=re.DOTALL | re.IGNORECASE)
    if not act_match:
        return None

    fn_name = act_match.group(1).strip().lower()
    arg_blob = act_match.group(2).strip()

    def _get_kw(key: str) -> Optional[str]:
        m = re.search(rf"{key}\s*=\s*['\"](.*?)['\"]", arg_blob, flags=re.DOTALL)
        return m.group(1) if m else None

    start_str = _get_kw("start_box") or _get_kw("point") or _get_kw("box")
    end_str = _get_kw("end_box")
    pt = _parse_box_coords(start_str) if start_str else None
    end_pt = _parse_box_coords(end_str) if end_str else None

    x, y = (pt[0], pt[1]) if pt else (None, None)
    ex, ey = (end_pt[0], end_pt[1]) if end_pt else (None, None)
    space = _infer_coordinate_space([x, y, ex, ey], coord_fmt)

    if fn_name in ("click", "left_single", "left_click"):
        return DesktopAction(action=ActionType.CLICK, x=x, y=y, thought=thought, coordinate_space=space)
    if fn_name in ("left_double", "double_click"):
        return DesktopAction(action=ActionType.DOUBLE_CLICK, x=x, y=y, thought=thought, coordinate_space=space)
    if fn_name in ("right_single", "right_click"):
        return DesktopAction(action=ActionType.RIGHT_CLICK, x=x, y=y, thought=thought, coordinate_space=space)
    if fn_name in ("drag", "select"):
        return DesktopAction(
            action=ActionType.DRAG, x=x, y=y, end_x=ex, end_y=ey, thought=thought, coordinate_space=space
        )
    if fn_name == "type":
        content = _get_kw("content") or _get_kw("text") or ""
        press_enter = content.endswith("\\n") or content.endswith("\n")
        clean_text = content.rstrip("\n")
        if clean_text.endswith("\\n"):
            clean_text = clean_text[:-2]
        return DesktopAction(
            action=ActionType.TYPE_TEXT,
            x=x,
            y=y,
            text=clean_text,
            press_enter=press_enter,
            thought=thought,
            coordinate_space=space,
        )
    if fn_name in ("hotkey", "key", "press"):
        key_str = _get_kw("key") or _get_kw("hotkey") or ""
        keys = [k for k in re.split(r"[\s+]+", key_str.strip()) if k]
        return DesktopAction(
            action=ActionType.HOTKEY if len(keys) > 1 else ActionType.PRESS_KEY,
            keys=keys,
            text=keys[0] if keys else "",
            thought=thought,
        )
    if fn_name == "scroll":
        direction = (_get_kw("direction") or "down").lower()
        dy = 5 if "up" in direction else -5
        return DesktopAction(
            action=ActionType.SCROLL, x=x, y=y, scroll_dy=dy, thought=thought, coordinate_space=space
        )
    if fn_name == "wait":
        return DesktopAction(action=ActionType.WAIT, duration_sec=1.2, thought=thought)
    if fn_name in ("finished", "done", "complete"):
        content = _get_kw("content") or thought or "Görev tamamlandı."
        return DesktopAction(action=ActionType.DONE, text=content, thought=thought)
    if fn_name in ("call_user", "ask_user"):
        content = _get_kw("content") or thought or "Kullanıcı müdahalesi gerekiyor."
        return DesktopAction(action=ActionType.ASK_USER, text=content, thought=thought)

    return None


def parse_vlm_response(
    raw_text: str,
    coord_fmt: CoordinateFormat = CoordinateFormat.AUTO,
) -> list[DesktopAction]:
    """Parse Local VLM output (JSON or UI-TARS/Qwen-VL DSL) into DesktopAction objects."""
    if not raw_text or not raw_text.strip():
        return [DesktopAction(action=ActionType.WAIT, duration_sec=0.8, label="Boş model yanıtı")]

    # 1. Try JSON extraction first
    plan_text, objs = _extract_json_candidates(raw_text)
    actions: list[DesktopAction] = []
    action_aliases = {
        "left_click": ActionType.CLICK,
        "single_click": ActionType.CLICK,
        "click_screen": ActionType.CLICK,
        "double": ActionType.DOUBLE_CLICK,
        "right": ActionType.RIGHT_CLICK,
        "move_cursor": ActionType.MOVE,
        "drag_screen": ActionType.DRAG,
        "type": ActionType.TYPE_TEXT,
        "write": ActionType.TYPE_TEXT,
        "key": ActionType.PRESS_KEY,
        "press_hotkey": ActionType.HOTKEY,
        "scroll_screen": ActionType.SCROLL,
        "annotate_screen": ActionType.ANNOTATE,
        "wait_seconds": ActionType.WAIT,
        "finish": ActionType.DONE,
        "finish_task": ActionType.DONE,
        "complete": ActionType.DONE,
    }

    for obj in objs:
        # Handle {"name": "...", "arguments": {...}} format from local tool-call models
        if "name" in obj and ("arguments" in obj or "args" in obj) and "action" not in obj:
            from skydive.providers.base import expand_gemini_tool_calls, tool_call_to_desktop_action

            raw_args = obj.get("arguments") or obj.get("args") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}
            if str(obj["name"]) == "execute_action_batch":
                from types import SimpleNamespace

                bp, pairs = expand_gemini_tool_calls([SimpleNamespace(name="execute_action_batch", args=raw_args)])
                if bp and not plan_text:
                    plan_text = bp
                for _, sub_act in pairs:
                    sub_act.coordinate_space = _infer_coordinate_space(
                        [sub_act.x, sub_act.y, sub_act.end_x, sub_act.end_y], coord_fmt
                    )
                    actions.append(sub_act)
                continue
            act = tool_call_to_desktop_action(str(obj["name"]), raw_args)
            act.coordinate_space = _infer_coordinate_space([act.x, act.y, act.end_x, act.end_y], coord_fmt)
            actions.append(act)
            continue

        raw_act = str(obj.get("action") or obj.get("tool") or "done").strip().lower()
        if raw_act in action_aliases:
            act_type = action_aliases[raw_act]
        else:
            try:
                act_type = ActionType(raw_act)
            except ValueError:
                continue

        # Handle point / bbox arrays if model returned "point": [x, y] or "bbox": [x1, y1, x2, y2]
        x = obj.get("x")
        y = obj.get("y")
        if (x is None or y is None) and isinstance(obj.get("point"), (list, tuple)) and len(obj["point"]) >= 2:
            x, y = obj["point"][0], obj["point"][1]
        if (x is None or y is None) and isinstance(obj.get("bbox"), (list, tuple)) and len(obj["bbox"]) >= 4:
            b = obj["bbox"]
            x, y = (float(b[0]) + float(b[2])) / 2.0, (float(b[1]) + float(b[3])) / 2.0

        fx = float(x) if x is not None else None
        fy = float(y) if y is not None else None
        fex = float(obj["end_x"]) if obj.get("end_x") is not None else None
        fey = float(obj["end_y"]) if obj.get("end_y") is not None else None

        space = _infer_coordinate_space([fx, fy, fex, fey], coord_fmt)

        raw_keys = obj.get("keys")
        if isinstance(raw_keys, str):
            keys = [k for k in re.split(r"[\s+]+", raw_keys.strip()) if k]
        elif isinstance(raw_keys, list):
            keys = [str(k) for k in raw_keys]
        else:
            keys = None

        raw_dur = obj.get("duration_sec") if obj.get("duration_sec") is not None else obj.get("seconds")
        actions.append(
            DesktopAction(
                action=act_type,
                x=fx,
                y=fy,
                end_x=fex,
                end_y=fey,
                width=float(obj["width"]) if obj.get("width") is not None else None,
                height=float(obj["height"]) if obj.get("height") is not None else None,
                text=str(obj.get("text") or obj.get("summary") or obj.get("question") or "") or None,
                keys=keys,
                press_enter=bool(obj.get("press_enter", False)),
                clear_before_typing=bool(obj.get("clear_before_typing", False)),
                scroll_dx=int(obj.get("scroll_dx", 0) or 0),
                scroll_dy=int(obj.get("scroll_dy", -4 if act_type == ActionType.SCROLL else 0) or 0),
                duration_sec=float(raw_dur if raw_dur is not None else 0.6),
                label=str(obj.get("label") or obj.get("reason") or ""),
                thought=str(obj.get("thought") or ""),
                requires_confirmation=bool(obj.get("requires_confirmation", False)),
                coordinate_space=space,
            )
        )

    if actions:
        if plan_text:
            if actions[0].thought:
                actions[0].thought = f"[Plan] {plan_text}\n{actions[0].thought}"
            else:
                actions[0].thought = f"[Plan] {plan_text}"
        return actions

    # 2. Try UI-TARS / Qwen-VL DSL format
    dsl_act = _parse_uitars_dsl(raw_text, coord_fmt)
    if dsl_act is not None:
        return [dsl_act]

    # 3. Fallback: treat plain conversational answer as completed response
    return [
        DesktopAction(
            action=ActionType.DONE,
            text=raw_text.strip()[:300],
        )
    ]
