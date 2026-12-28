"""Universal action parser for Turkish LLMs & Local VLMs (JSON, <think> stripping, Qwen3-VL computer_use, UI-TARS DSL)."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Optional

from skyfall.config import CoordinateFormat
from skyfall.models.actions import ActionType, DesktopAction


def _tr_lower_key(value: str) -> str:
    """Turkish-safe lowercase normalization for dictionary keys and action names."""
    return (
        value.replace("İ", "i")
        .replace("I", "ı")
        .lower()
        .replace("\u0307", "")
        .strip()
    )


def strip_thinking_blocks(raw: str) -> tuple[str, str]:
    """Strip <think>...</think> and <düşünce>...</düşünce> reasoning blocks.

    Also handles unclosed <think> blocks when followed by a fenced JSON block or Action: line.
    Returns (cleaned_output, extracted_thought).
    """
    if not raw:
        return "", ""

    thoughts: list[str] = []

    def _collect(match: re.Match[str]) -> str:
        inner = match.group(1).strip()
        if inner:
            thoughts.append(inner)
        return ""

    cleaned = re.sub(
        r"<(?:think|düşünce|dusunce|reasoning)>(.*?)</(?:think|düşünce|dusunce|reasoning)>",
        _collect,
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )

    # Handle unclosed opening tag if model hit token limit or skipped closing tag
    open_match = re.search(
        r"<(?:think|düşünce|dusunce|reasoning)>(.*)$",
        cleaned,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if open_match:
        tail = open_match.group(1)
        # Keep fenced JSON block or Action: line if it appears inside the unclosed tail
        json_fence = re.search(r"(```(?:json)?\s*[\{\[].*?[\}\]]\s*```)", tail, flags=re.DOTALL)
        action_line = re.search(r"(Action:\s*[a-zA-Z_]+\(.*\))", tail, flags=re.DOTALL | re.IGNORECASE)
        if json_fence:
            thoughts.append(tail[: json_fence.start()].strip())
            cleaned = cleaned[: open_match.start()] + "\n" + json_fence.group(1)
        elif action_line:
            thoughts.append(tail[: action_line.start()].strip())
            cleaned = cleaned[: open_match.start()] + "\n" + action_line.group(1)
        else:
            # No recoverable payload inside unclosed think block; strip tag marker only
            thoughts.append(tail.strip())
            cleaned = cleaned[: open_match.start()]

    extracted = " ".join(t for t in thoughts if t).strip()
    return cleaned.strip(), extracted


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


_TURKISH_KEY_MAP: dict[str, str] = {
    "eylem": "action",
    "aksiyon": "action",
    "işlem": "action",
    "islem": "action",
    "komut": "action",
    "düşünce": "thought",
    "dusunce": "thought",
    "akıl_yürütme": "thought",
    "etiket": "label",
    "açıklama": "label",
    "aciklama": "label",
    "hedef": "target",
    "metin": "text",
    "içerik": "text",
    "icerik": "text",
    "yazı": "text",
    "yazi": "text",
    "özet": "summary",
    "ozet": "summary",
    "tuşlar": "keys",
    "tuslar": "keys",
    "kısayol": "keys",
    "kisayol": "keys",
    "tuş": "keys",
    "tus": "keys",
    "onay_gerekli": "requires_confirmation",
    "onay": "requires_confirmation",
    "bitiş_x": "end_x",
    "bitis_x": "end_x",
    "bitiş_y": "end_y",
    "bitis_y": "end_y",
    "koordinat": "coordinate",
    "nokta": "point",
    "kutu": "bbox",
    "alt_eylem": "sub_action",
    "enter_bas": "press_enter",
    "önce_temizle": "clear_before_typing",
    "once_temizle": "clear_before_typing",
    "kaydırma": "scroll_dy",
    "kaydirma": "scroll_dy",
    "süre": "duration_sec",
    "sure": "duration_sec",
}

_ACTION_KEYS_SET = {"action", "name", "tool", "eylem", "aksiyon", "işlem", "islem", "komut"}


def _normalize_turkish_json_obj(obj: dict[str, Any]) -> dict[str, Any]:
    """Map Turkish JSON keys to canonical Skyfall field names without overwriting explicit English keys."""
    normalized: dict[str, Any] = dict(obj)
    for k, v in obj.items():
        lk = _tr_lower_key(str(k))
        canonical = _TURKISH_KEY_MAP.get(lk)
        if canonical and canonical not in normalized:
            normalized[canonical] = v
    return normalized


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
            elif any(_tr_lower_key(str(k)) in _ACTION_KEYS_SET for k in parsed.keys()):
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


def _parse_point_tag(raw: str, coord_fmt: CoordinateFormat) -> Optional[DesktopAction]:
    """Parse Qwen/OS-Atlas <point>x y</point> or <point>(x, y)</point> tags."""
    m = re.search(r"<point>\s*([^<]+?)\s*</point>", raw, flags=re.IGNORECASE)
    if not m:
        return None
    pt = _parse_box_coords(m.group(1))
    if not pt:
        return None
    space = _infer_coordinate_space([pt[0], pt[1]], coord_fmt)
    return DesktopAction(
        action=ActionType.CLICK,
        x=pt[0],
        y=pt[1],
        coordinate_space=space,
    )


def _parse_computer_use_tool(
    raw_args: dict[str, Any],
    coord_fmt: CoordinateFormat,
    fallback_thought: str = "",
) -> Optional[DesktopAction]:
    """Parse Qwen2.5-VL / Qwen3-VL native computer_use tool call arguments."""
    a = _normalize_turkish_json_obj(raw_args)
    cu_action = _tr_lower_key(str(a.get("action") or ""))
    coord = a.get("coordinate") or a.get("point")
    end_coord = a.get("coordinate2") or a.get("end_coordinate")

    fx: Optional[float] = None
    fy: Optional[float] = None
    if isinstance(coord, (list, tuple)) and len(coord) >= 2:
        fx, fy = float(coord[0]), float(coord[1])
    elif a.get("x") is not None and a.get("y") is not None:
        fx, fy = float(a["x"]), float(a["y"])

    fex: Optional[float] = None
    fey: Optional[float] = None
    if isinstance(end_coord, (list, tuple)) and len(end_coord) >= 2:
        fex, fey = float(end_coord[0]), float(end_coord[1])
    elif a.get("end_x") is not None and a.get("end_y") is not None:
        fex, fey = float(a["end_x"]), float(a["end_y"])

    space = _infer_coordinate_space([fx, fy, fex, fey], coord_fmt)
    thought = str(a.get("thought") or fallback_thought or "")
    label = str(a.get("label") or "")
    req_confirm = bool(a.get("requires_confirmation", False))

    if cu_action in ("left_click", "click", "single_click"):
        return DesktopAction(
            action=ActionType.CLICK,
            x=fx,
            y=fy,
            label=label,
            thought=thought,
            requires_confirmation=req_confirm,
            coordinate_space=space,
        )
    if cu_action in ("double_click", "left_double"):
        return DesktopAction(
            action=ActionType.DOUBLE_CLICK,
            x=fx,
            y=fy,
            label=label,
            thought=thought,
            requires_confirmation=req_confirm,
            coordinate_space=space,
        )
    if cu_action in ("right_click", "right_single"):
        return DesktopAction(
            action=ActionType.RIGHT_CLICK,
            x=fx,
            y=fy,
            label=label,
            thought=thought,
            requires_confirmation=req_confirm,
            coordinate_space=space,
        )
    if cu_action in ("mouse_move", "move"):
        return DesktopAction(
            action=ActionType.MOVE,
            x=fx,
            y=fy,
            label=label,
            thought=thought,
            coordinate_space=space,
        )
    if cu_action in ("left_click_drag", "drag"):
        return DesktopAction(
            action=ActionType.DRAG,
            x=fx,
            y=fy,
            end_x=fex,
            end_y=fey,
            label=label,
            thought=thought,
            requires_confirmation=req_confirm,
            coordinate_space=space,
        )
    if cu_action in ("type", "type_text"):
        return DesktopAction(
            action=ActionType.TYPE_TEXT,
            x=fx,
            y=fy,
            text=str(a.get("text") or ""),
            press_enter=bool(a.get("press_enter", False)),
            label=label,
            thought=thought,
            requires_confirmation=req_confirm,
            coordinate_space=space,
        )
    if cu_action in ("key", "press_key", "hotkey"):
        raw_keys = a.get("keys")
        if isinstance(raw_keys, str):
            keys = [k for k in re.split(r"[\s+]+", raw_keys.strip()) if k]
        elif isinstance(raw_keys, list):
            keys = [str(k) for k in raw_keys if str(k).strip()]
        elif a.get("text"):
            keys = [k for k in re.split(r"[\s+]+", str(a["text"]).strip()) if k]
        else:
            keys = []
        return DesktopAction(
            action=ActionType.HOTKEY if len(keys) > 1 else ActionType.PRESS_KEY,
            keys=keys,
            text=keys[0] if keys else "",
            label=label,
            thought=thought,
            requires_confirmation=req_confirm,
        )
    if cu_action == "scroll":
        pixels = a.get("pixels")
        if pixels is not None:
            dy = max(-15, min(15, int(round(float(pixels) / 100.0)))) or (-4 if float(pixels) < 0 else 4)
        else:
            dy = int(a.get("scroll_dy", -4) or -4)
        return DesktopAction(
            action=ActionType.SCROLL,
            x=fx,
            y=fy,
            scroll_dy=dy,
            label=label,
            thought=thought,
            coordinate_space=space,
        )
    if cu_action == "wait":
        return DesktopAction(
            action=ActionType.WAIT,
            duration_sec=float(a.get("time") or a.get("duration_sec") or 1.0),
            thought=thought,
        )
    if cu_action in ("terminate", "done", "finish"):
        return DesktopAction(
            action=ActionType.DONE,
            text=str(a.get("status") or a.get("text") or thought or "Görev tamamlandı."),
            thought=thought,
        )
    return None


def _parse_uitars_dsl(raw: str, coord_fmt: CoordinateFormat) -> Optional[DesktopAction]:
    """Parse UI-TARS / Qwen-VL GUI agent DSL like: Thought: ... Action: click(start_box='(420, 310)')."""
    thought_match = re.search(
        r"(?:Thought|Düşünce|Dusunce):\s*(.+?)(?:\n(?:Action|Eylem):|$)",
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )
    thought = thought_match.group(1).strip() if thought_match else ""

    act_match = re.search(
        r"(?:Action|Eylem):\s*([a-zA-Z_çğıöşüÇĞİÖŞÜ]+)\((.*)\)",
        raw,
        flags=re.DOTALL | re.IGNORECASE,
    )
    if not act_match:
        return None

    fn_name = _tr_lower_key(act_match.group(1))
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

    if fn_name in ("click", "left_single", "left_click", "tıkla", "tikla"):
        return DesktopAction(action=ActionType.CLICK, x=x, y=y, thought=thought, coordinate_space=space)
    if fn_name in ("left_double", "double_click", "çift_tıkla", "cift_tikla"):
        return DesktopAction(action=ActionType.DOUBLE_CLICK, x=x, y=y, thought=thought, coordinate_space=space)
    if fn_name in ("right_single", "right_click", "sağ_tıkla", "sag_tikla"):
        return DesktopAction(action=ActionType.RIGHT_CLICK, x=x, y=y, thought=thought, coordinate_space=space)
    if fn_name in ("drag", "select", "sürükle", "surukle"):
        return DesktopAction(
            action=ActionType.DRAG, x=x, y=y, end_x=ex, end_y=ey, thought=thought, coordinate_space=space
        )
    if fn_name in ("type", "yaz"):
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
    if fn_name in ("hotkey", "key", "press", "kısayol", "kisayol", "tuş"):
        key_str = _get_kw("key") or _get_kw("hotkey") or ""
        keys = [k for k in re.split(r"[\s+]+", key_str.strip()) if k]
        return DesktopAction(
            action=ActionType.HOTKEY if len(keys) > 1 else ActionType.PRESS_KEY,
            keys=keys,
            text=keys[0] if keys else "",
            thought=thought,
        )
    if fn_name in ("scroll", "kaydır", "kaydir"):
        direction = _tr_lower_key(_get_kw("direction") or "down")
        dy = 5 if ("up" in direction or "yukarı" in direction or "yukari" in direction) else -5
        return DesktopAction(
            action=ActionType.SCROLL, x=x, y=y, scroll_dy=dy, thought=thought, coordinate_space=space
        )
    if fn_name in ("wait", "bekle"):
        return DesktopAction(action=ActionType.WAIT, duration_sec=1.2, thought=thought)
    if fn_name in ("finished", "done", "complete", "bitti", "tamam"):
        content = _get_kw("content") or thought or "Görev tamamlandı."
        return DesktopAction(action=ActionType.DONE, text=content, thought=thought)
    if fn_name in ("call_user", "ask_user", "sor"):
        content = _get_kw("content") or thought or "Kullanıcı müdahalesi gerekiyor."
        return DesktopAction(action=ActionType.ASK_USER, text=content, thought=thought)

    return None


def _short_thought(extracted: str, limit: int = 220) -> str:
    compact = re.sub(r"\s+", " ", extracted).strip()
    if len(compact) <= limit:
        return compact
    return compact[: limit - 3].rstrip() + "..."


def parse_vlm_response(
    raw_text: str,
    coord_fmt: CoordinateFormat = CoordinateFormat.AUTO,
) -> list[DesktopAction]:
    """Parse Local/Turkish LLM or VLM output (thinking tags, JSON, computer_use, DSL, point tags)."""
    if not raw_text or not raw_text.strip():
        return [DesktopAction(action=ActionType.WAIT, duration_sec=0.8, label="Boş model yanıtı")]

    cleaned_text, extracted_thought = strip_thinking_blocks(raw_text)
    parse_source = cleaned_text if cleaned_text else raw_text
    fallback_thought = _short_thought(extracted_thought) if extracted_thought else ""

    # 1. Try JSON extraction first
    plan_text, objs = _extract_json_candidates(parse_source)
    actions: list[DesktopAction] = []
    action_aliases = {
        "left_click": ActionType.CLICK,
        "single_click": ActionType.CLICK,
        "click_screen": ActionType.CLICK,
        "tıkla": ActionType.CLICK,
        "tikla": ActionType.CLICK,
        "sol_tık": ActionType.CLICK,
        "sol_tik": ActionType.CLICK,
        "sol_tıkla": ActionType.CLICK,
        "sol_tikla": ActionType.CLICK,
        "double": ActionType.DOUBLE_CLICK,
        "çift_tık": ActionType.DOUBLE_CLICK,
        "cift_tik": ActionType.DOUBLE_CLICK,
        "çift_tıkla": ActionType.DOUBLE_CLICK,
        "cift_tikla": ActionType.DOUBLE_CLICK,
        "right": ActionType.RIGHT_CLICK,
        "move_cursor": ActionType.MOVE,
        "drag_screen": ActionType.DRAG,
        "sağ_tık": ActionType.RIGHT_CLICK,
        "sag_tik": ActionType.RIGHT_CLICK,
        "sağ_tıkla": ActionType.RIGHT_CLICK,
        "sag_tikla": ActionType.RIGHT_CLICK,
        "taşı": ActionType.MOVE,
        "tasi": ActionType.MOVE,
        "sürükle": ActionType.DRAG,
        "surukle": ActionType.DRAG,
        "type": ActionType.TYPE_TEXT,
        "write": ActionType.TYPE_TEXT,
        "yaz": ActionType.TYPE_TEXT,
        "metin_yaz": ActionType.TYPE_TEXT,
        "key": ActionType.PRESS_KEY,
        "tuş": ActionType.PRESS_KEY,
        "tus": ActionType.PRESS_KEY,
        "tuşa_bas": ActionType.PRESS_KEY,
        "tusa_bas": ActionType.PRESS_KEY,
        "press_hotkey": ActionType.HOTKEY,
        "scroll_screen": ActionType.SCROLL,
        "annotate_screen": ActionType.ANNOTATE,
        "wait_seconds": ActionType.WAIT,
        "kısayol": ActionType.HOTKEY,
        "kisayol": ActionType.HOTKEY,
        "kaydır": ActionType.SCROLL,
        "kaydir": ActionType.SCROLL,
        "işaretle": ActionType.ANNOTATE,
        "isaretle": ActionType.ANNOTATE,
        "vurgula": ActionType.ANNOTATE,
        "bekle": ActionType.WAIT,
        "sor": ActionType.ASK_USER,
        "kullanıcıya_sor": ActionType.ASK_USER,
        "kullaniciya_sor": ActionType.ASK_USER,
        "finish": ActionType.DONE,
        "finish_task": ActionType.DONE,
        "complete": ActionType.DONE,
        "bitti": ActionType.DONE,
        "tamam": ActionType.DONE,
        "tamamlandı": ActionType.DONE,
        "tamamlandi": ActionType.DONE,
    }

    for raw_obj in objs:
        obj = _normalize_turkish_json_obj(raw_obj)

        # Handle {"name": "...", "arguments": {...}} format from local tool-call models (incl. Qwen computer_use)
        if "name" in obj and ("arguments" in obj or "args" in obj) and "action" not in obj:
            raw_args = obj.get("arguments") or obj.get("args") or {}
            if isinstance(raw_args, str):
                try:
                    raw_args = json.loads(raw_args)
                except Exception:
                    raw_args = {}
            tool_name = _tr_lower_key(str(obj["name"]))
            if tool_name == "execute_action_batch":
                from types import SimpleNamespace
                from skyfall.providers.base import expand_gemini_tool_calls

                bp, pairs = expand_gemini_tool_calls([SimpleNamespace(name="execute_action_batch", args=raw_args)])
                if bp and not plan_text:
                    plan_text = bp
                for _, sub_act in pairs:
                    sub_act.coordinate_space = _infer_coordinate_space(
                        [sub_act.x, sub_act.y, sub_act.end_x, sub_act.end_y], coord_fmt
                    )
                    if not sub_act.thought and fallback_thought:
                        sub_act.thought = fallback_thought
                    actions.append(sub_act)
                continue
            if tool_name == "computer_use" and isinstance(raw_args, dict):
                cu_act = _parse_computer_use_tool(raw_args, coord_fmt, fallback_thought)
                if cu_act is not None:
                    actions.append(cu_act)
                    continue

            from skyfall.providers.base import tool_call_to_desktop_action
            act = tool_call_to_desktop_action(str(obj["name"]), raw_args)
            act.coordinate_space = _infer_coordinate_space([act.x, act.y, act.end_x, act.end_y], coord_fmt)
            if not act.thought and fallback_thought:
                act.thought = fallback_thought
            actions.append(act)
            continue

        raw_act = _tr_lower_key(str(obj.get("action") or obj.get("tool") or "done"))
        if raw_act in action_aliases:
            act_type = action_aliases[raw_act]
        else:
            try:
                act_type = ActionType(raw_act)
            except ValueError:
                continue

        # Handle point / coordinate / bbox arrays
        x = obj.get("x")
        y = obj.get("y")
        coord = obj.get("coordinate") or obj.get("point")
        if (x is None or y is None) and isinstance(coord, (list, tuple)) and len(coord) >= 2:
            x, y = coord[0], coord[1]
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
        thought_val = str(obj.get("thought") or "").strip() or fallback_thought
        label_val = str(obj.get("label") or obj.get("target") or obj.get("reason") or "")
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
                label=label_val,
                thought=thought_val,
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
    dsl_act = _parse_uitars_dsl(parse_source, coord_fmt)
    if dsl_act is not None:
        if not dsl_act.thought and fallback_thought:
            dsl_act.thought = fallback_thought
        return [dsl_act]

    # 3. Try <point>x y</point> tags
    pt_act = _parse_point_tag(parse_source, coord_fmt)
    if pt_act is not None:
        if fallback_thought:
            pt_act.thought = fallback_thought
        return [pt_act]

    # 4. Fallback: treat plain conversational answer as completed response
    return [
        DesktopAction(
            action=ActionType.DONE,
            text=parse_source.strip()[:300],
            thought=fallback_thought,
        )
    ]
