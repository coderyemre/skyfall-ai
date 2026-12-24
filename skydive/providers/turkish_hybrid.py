"""Turkish Hybrid Provider: Turkish/Domestic Planner LLM + Local Visual Grounding VLM."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable, Optional

import httpx

from skydive.config import SkydiveConfig
from skydive.models.actions import ActionType, DesktopAction
from skydive.platform.win32_utils import get_active_window_title
from skydive.providers.action_parser import (
    _extract_json_candidates,
    _normalize_turkish_json_obj,
    _tr_lower_key,
    parse_vlm_response,
    strip_thinking_blocks,
)
from skydive.providers.local_vlm import chat_completions_url
from skydive.vision.screen_capture import CapturedFrame, ScreenCapturer


def _build_planner_system_prompt(custom_instructions: str = "") -> str:
    base = (
        "Sen Skydive Yerli Hibrit Planlayıcısısın. Kullanıcıyla Türkçe düşünür ve Windows masaüstü görevlerini planlarsın.\n"
        "Doğrudan klavye kısayolları, yazma, kaydırma veya bekleme adımlarını kendin verebilirsin.\n"
        "Ekranda bir simge, buton veya metin kutusunun YERİNİ bulup tıklaman gerektiğinde `visual_ground` aksiyonunu çağır; "
        "yardımcı görsel model (VLM) senin yerine koordinatları bulup tıklayacaktır.\n\n"
        "SADECE TEK BİR GEÇERLİ JSON NESNESİ DÖNDÜR:\n"
        "1) Klavye/kısayol/sistem adımı:\n"
        '   {"thought": "Kısa Türkçe düşünce", "action": "hotkey", "keys": ["win", "s"], "label": "Arama aç"}\n'
        '   {"thought": "...", "action": "press_key", "keys": ["enter"]}\n'
        '   {"thought": "...", "action": "type_text", "text": "aranacak metin", "press_enter": true}\n'
        '   {"thought": "...", "action": "scroll", "scroll_dy": -5}\n'
        '   {"thought": "...", "action": "wait", "duration_sec": 1.0}\n'
        "2) Görsel hedefe tıklama / sürükleme / işaretleme (VLM yardımıyla):\n"
        '   {"thought": "Kısa Türkçe düşünce", "action": "visual_ground", "sub_action": "click | double_click | right_click | drag | type_text | annotate", "target": "Ekran üzerindeki öğenin net Türkçe açıklaması", "text": "", "press_enter": false, "requires_confirmation": false}\n'
        "3) Kullanıcıya sorma / Bitirme:\n"
        '   {"thought": "...", "action": "ask_user", "text": "Soru"}\n'
        '   {"thought": "...", "action": "done", "text": "Tamamlandı özeti"}\n\n'
        "GÜVENLİK: Silme, ödeme, şifre gönderme veya sistemi kapatma gibi kritik işlemlerde mutlaka requires_confirmation=true gönder. "
        "CAPTCHA veya insan doğrulama ekranında asla tıklama; ask_user çağır."
    )
    if custom_instructions.strip():
        base += f"\n\nKULLANICI ÖZEL TALİMATLARI:\n{custom_instructions.strip()}\n"
    return base


def _build_grounder_system_prompt() -> str:
    return (
        "You are a precise desktop UI visual grounding assistant.\n"
        "Given a screenshot and a target description (often in Turkish), locate the CENTER of the target UI element.\n"
        "Coordinates MUST be normalized integers from 0 to 1000 ((0,0)=top-left, (1000,1000)=bottom-right).\n"
        "Return ONLY valid JSON:\n"
        '{"action": "click", "x": 500, "y": 320, "label": "short label"}'
    )


class TurkishHybridProvider:
    """Pairs a strong Turkish/domestic LLM Planner with a local Vision Grounder VLM."""

    def __init__(
        self,
        config: SkydiveConfig,
        capturer: ScreenCapturer,
        on_action: Callable[[DesktopAction], Awaitable[dict[str, Any]]],
        on_transcript: Callable[[str, str], None],
        on_error: Callable[[str], None],
    ) -> None:
        self.config = config
        self.capturer = capturer
        self.on_action = on_action
        self.on_transcript = on_transcript
        self.on_error = on_error
        self._steering_queue: asyncio.Queue[str] = asyncio.Queue()
        self._stop_requested = False

    def push_steering_text(self, text: str) -> None:
        if text.strip():
            self._steering_queue.put_nowait(text.strip())

    def request_stop(self) -> None:
        self._stop_requested = True

    def _planner_url(self) -> str:
        return chat_completions_url(self.config.turkish_planner_base_url)

    def _grounder_url(self) -> str:
        return chat_completions_url(self.config.local_base_url)

    def _parse_planner_step(
        self, raw_content: str
    ) -> tuple[Optional[dict[str, Any]], Optional[DesktopAction]]:
        """Inspect raw planner text; return (grounding_request, None) or (None, direct_action)."""
        cleaned, extracted_thought = strip_thinking_blocks(raw_content)
        source = cleaned if cleaned else raw_content
        _plan_text, candidates = _extract_json_candidates(source)

        for raw_obj in candidates:
            obj = _normalize_turkish_json_obj(raw_obj)
            act_str = _tr_lower_key(str(obj.get("action") or ""))
            thought = str(obj.get("thought") or "").strip() or (extracted_thought[:220] if extracted_thought else "")
            has_xy = obj.get("x") is not None and obj.get("y") is not None
            has_coord = isinstance(obj.get("coordinate") or obj.get("point"), (list, tuple))

            # Explicit visual_ground request
            if act_str in ("visual_ground", "gorsel_bul", "görsel_bul", "ekranda_bul", "ground"):
                sub = _tr_lower_key(str(obj.get("sub_action") or "click"))
                target = str(obj.get("target") or obj.get("label") or obj.get("text") or "Hedef öğe").strip()
                return (
                    {
                        "sub_action": sub,
                        "target": target,
                        "text": str(obj.get("text") or ""),
                        "press_enter": bool(obj.get("press_enter", False)),
                        "clear_before_typing": bool(obj.get("clear_before_typing", False)),
                        "thought": thought,
                        "requires_confirmation": bool(obj.get("requires_confirmation", False)),
                    },
                    None,
                )

            # Implicit visual grounding: Planner asked to click/double_click/right_click/drag WITHOUT coords
            if (
                act_str
                in (
                    "click",
                    "double_click",
                    "right_click",
                    "drag",
                    "tıkla",
                    "tikla",
                    "sol_tık",
                    "sol_tıkla",
                    "çift_tık",
                    "çift_tıkla",
                    "cift_tikla",
                    "sağ_tık",
                    "sağ_tıkla",
                    "sag_tikla",
                    "sürükle",
                    "surukle",
                )
                and not has_xy
                and not has_coord
            ):
                target = str(obj.get("target") or obj.get("label") or obj.get("text") or thought or "Hedef öğe").strip()
                sub_map = {
                    "double_click": "double_click",
                    "çift_tık": "double_click",
                    "çift_tıkla": "double_click",
                    "cift_tikla": "double_click",
                    "right_click": "right_click",
                    "sağ_tık": "right_click",
                    "sağ_tıkla": "right_click",
                    "sag_tikla": "right_click",
                    "drag": "drag",
                    "sürükle": "drag",
                    "surukle": "drag",
                }
                return (
                    {
                        "sub_action": sub_map.get(act_str, "click"),
                        "target": target,
                        "text": str(obj.get("text") or ""),
                        "press_enter": bool(obj.get("press_enter", False)),
                        "clear_before_typing": bool(obj.get("clear_before_typing", False)),
                        "thought": thought,
                        "requires_confirmation": bool(obj.get("requires_confirmation", False)),
                    },
                    None,
                )

        # Otherwise parse directly through universal parser
        parsed = parse_vlm_response(raw_content, self.config.local_coordinate_format)
        return None, parsed[0] if parsed else None

    async def _ground_with_vlm(
        self,
        client: httpx.AsyncClient,
        ground_req: dict[str, Any],
        frame: CapturedFrame,
    ) -> Optional[DesktopAction]:
        sub = ground_req["sub_action"]
        target = ground_req["target"]
        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {(self.config.local_api_key or 'ollama').strip()}",
        }
        prompt = (
            f"Locate this UI target on screen: \"{target}\"\n"
            f"Image size: {frame.bounds.image_width}x{frame.bounds.image_height}.\n"
            "Return JSON with x, y normalized to 0..1000."
        )
        if self.config.local_disable_thinking:
            prompt += " /no_think"

        payload = {
            "model": self.config.local_model,
            "temperature": 0.05,
            "max_tokens": 512,
            "messages": [
                {"role": "system", "content": _build_grounder_system_prompt()},
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{frame.base64_jpeg}"},
                        },
                    ],
                },
            ],
        }

        try:
            resp = await client.post(self._grounder_url(), headers=headers, json=payload)
            if resp.status_code >= 400:
                self.on_error(
                    f"Görsel konumlandırma (VLM) hatası ({resp.status_code}): {resp.text[:220]}"
                )
                return None
            data = resp.json()
        except httpx.ConnectError:
            self.on_error(
                f"Görsel konumlandırma sunucusuna bağlanılamadı ({self.config.local_base_url}). "
                "Ayarlar → Yerel Görsel (VLM) bölümünü kontrol edin."
            )
            return None
        except Exception as exc:
            self.on_error(f"Görsel konumlandırma hatası: {exc}")
            return None

        choice = (data.get("choices") or [{}])[0]
        msg = choice.get("message") or {}
        raw_content = msg.get("content") or ""
        tool_calls = msg.get("tool_calls") or []
        if tool_calls:
            raw_content = json.dumps(
                [tc.get("function", {}) for tc in tool_calls],
                ensure_ascii=False,
            )

        parsed = parse_vlm_response(raw_content, self.config.local_coordinate_format)
        if not parsed:
            return None
        grounded = parsed[0]

        sub_action_map = {
            "click": ActionType.CLICK,
            "double_click": ActionType.DOUBLE_CLICK,
            "right_click": ActionType.RIGHT_CLICK,
            "drag": ActionType.DRAG,
            "type_text": ActionType.TYPE_TEXT,
            "annotate": ActionType.ANNOTATE,
            "move": ActionType.MOVE,
        }
        desired_type = sub_action_map.get(sub, ActionType.CLICK)

        return DesktopAction(
            action=desired_type,
            x=grounded.x,
            y=grounded.y,
            end_x=grounded.end_x,
            end_y=grounded.end_y,
            width=grounded.width,
            height=grounded.height,
            text=ground_req["text"] or grounded.text,
            press_enter=ground_req["press_enter"],
            clear_before_typing=ground_req["clear_before_typing"],
            label=target,
            thought=ground_req["thought"] or grounded.thought,
            requires_confirmation=ground_req["requires_confirmation"] or grounded.requires_confirmation,
            coordinate_space=grounded.coordinate_space,
        )

    async def run_task(self, instruction: str) -> None:
        self._stop_requested = False
        while not self._steering_queue.empty():
            self._steering_queue.get_nowait()

        planner_url = self._planner_url()
        planner_sys = _build_planner_system_prompt(self.config.custom_instructions)
        planner_headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {(self.config.turkish_planner_api_key or 'ollama').strip()}",
        }

        step_history: list[str] = []
        current_goal = instruction.strip()

        async with httpx.AsyncClient(timeout=90.0) as client:
            for step in range(1, self.config.max_agent_steps + 1):
                if self._stop_requested:
                    return

                steered: list[str] = []
                while not self._steering_queue.empty():
                    note = self._steering_queue.get_nowait()
                    steered.append(note)
                    self.on_transcript("user", f"[Yönlendirme] {note}")

                if steered:
                    current_goal = f"{current_goal} | Yeni yönlendirme: {' ; '.join(steered)}"

                active_title = get_active_window_title()
                win_line = f"Aktif Pencere: {active_title}\n" if active_title else ""
                history_str = (
                    "\nÖnceki adımlar:\n" + "\n".join(step_history[-8:])
                    if step_history
                    else ""
                )
                user_text = (
                    f"Kullanıcı Görevi: {current_goal}\n"
                    f"{win_line}"
                    f"Adım: {step}/{self.config.max_agent_steps}."
                    f"{history_str}\n"
                    "Bir sonraki tek adımı JSON olarak döndür."
                )
                if self.config.local_disable_thinking:
                    user_text += " /no_think"

                planner_payload = {
                    "model": self.config.turkish_planner_model,
                    "temperature": 0.15,
                    "max_tokens": 1024,
                    "messages": [
                        {"role": "system", "content": planner_sys},
                        {"role": "user", "content": user_text},
                    ],
                }

                try:
                    resp = await client.post(
                        planner_url, headers=planner_headers, json=planner_payload
                    )
                    if resp.status_code >= 400:
                        self.on_error(
                            f"Yerli Planlayıcı hatası ({resp.status_code}): {resp.text[:240]}"
                        )
                        return
                    data = resp.json()
                except httpx.ConnectError:
                    self.on_error(
                        f"Yerli Planlayıcı sunucusuna bağlanılamadı ({self.config.turkish_planner_base_url}). "
                        "Ollama / LM Studio veya EVREN bağlantınızı kontrol edin."
                    )
                    return
                except Exception as exc:
                    self.on_error(f"Yerli Planlayıcı hatası: {exc}")
                    return

                if self._stop_requested:
                    return

                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                raw_content = msg.get("content") or ""
                if msg.get("tool_calls"):
                    raw_content = json.dumps(
                        [tc.get("function", {}) for tc in msg["tool_calls"]],
                        ensure_ascii=False,
                    )

                ground_req, action = self._parse_planner_step(raw_content)

                if ground_req is not None:
                    self.on_transcript(
                        "system",
                        f"👁 VLM konumlandırıyor: {ground_req['target']}",
                    )
                    frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
                    action = await self._ground_with_vlm(client, ground_req, frame)
                    if action is None:
                        return

                if action is None:
                    return

                if action.thought:
                    self.on_transcript("assistant", action.thought)
                elif action.action == ActionType.DONE and action.text:
                    self.on_transcript("assistant", action.text)

                result = await self.on_action(action)
                step_history.append(
                    f"- Adım {step}: {action.summary_tr()} ({result.get('status', 'ok')})"
                )

                if action.action in (ActionType.DONE, ActionType.ASK_USER):
                    return
                if result.get("status") == "cancelled":
                    return

                await asyncio.sleep(0.18)
