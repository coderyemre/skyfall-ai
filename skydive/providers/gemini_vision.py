"""Gemini Vision fast iterative Computer-Use provider (supports mid-task steering & offline voice)."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable

from google import genai
from google.genai import types

from skydive.config import SkydiveConfig
from skydive.models.actions import ActionType, DesktopAction
from skydive.providers.base import (
    build_desktop_system_prompt,
    get_gemini_desktop_tools,
    tool_call_to_desktop_action,
)
from skydive.vision.screen_capture import CapturedFrame, ScreenCapturer


class GeminiVisionProvider:
    """Fast screenshot + tool-calling loop for Gemini 2.5 / 3 Flash & Pro models."""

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

    async def run_task(self, instruction: str) -> None:
        api_key = self.config.gemini_api_key.strip()
        if not api_key:
            self.on_error("Gemini API anahtarı eksik! Lütfen Ayarlar'dan API anahtarınızı girin.")
            return

        self._stop_requested = False
        while not self._steering_queue.empty():
            self._steering_queue.get_nowait()

        client = genai.Client(api_key=api_key)
        gen_cfg = types.GenerateContentConfig(
            system_instruction=build_desktop_system_prompt(self.config.custom_instructions),
            tools=get_gemini_desktop_tools(),
            temperature=0.15,
        )

        history: list[types.Content] = []
        current_goal = instruction.strip()

        for step in range(1, self.config.max_agent_steps + 1):
            if self._stop_requested:
                return

            # Drain any real-time steering messages injected mid-run
            steered_notes: list[str] = []
            while not self._steering_queue.empty():
                note = self._steering_queue.get_nowait()
                steered_notes.append(note)
                self.on_transcript("user", f"[Yönlendirme] {note}")

            frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
            prompt_text = (
                f"Hedef: {current_goal}\nAdım {step}/{self.config.max_agent_steps}. "
                "Güncel ekran görüntüsüne bakarak sıradaki aksiyon aracını çağır."
            )
            if steered_notes:
                joined = " | ".join(steered_notes)
                current_goal = f"{current_goal} (Yeni kullanıcı yönlendirmesi: {joined})"
                prompt_text += f"\nÖNEMLİ YENİ KULLANICI YÖNLENDİRMESİ: {joined}"

            # Keep history lean: keep recent text/tool turns and attach fresh screenshot on current turn
            turn_parts = [
                types.Part.from_bytes(data=frame.jpeg_bytes, mime_type="image/jpeg"),
                types.Part.from_text(text=prompt_text),
            ]
            contents = history[-8:] + [types.Content(role="user", parts=turn_parts)]

            try:
                resp = await client.aio.models.generate_content(
                    model=self.config.gemini_vision_model,
                    contents=contents,
                    config=gen_cfg,
                )
            except Exception as exc:
                self.on_error(f"Gemini Vision hatası: {exc}")
                return

            if self._stop_requested:
                return

            fn_calls = getattr(resp, "function_calls", None) or []
            text_reply = ""
            if getattr(resp, "candidates", None):
                cand_content = resp.candidates[0].content
                if cand_content and cand_content.parts:
                    for p in cand_content.parts:
                        if getattr(p, "text", None):
                            text_reply += p.text.strip() + " "

            if text_reply.strip():
                self.on_transcript("assistant", text_reply.strip())

            if not fn_calls:
                # Model answered conversationally without calling further tools -> finished
                done_action = DesktopAction(
                    action=ActionType.DONE,
                    text=text_reply.strip() or "Görev tamamlandı.",
                )
                await self.on_action(done_action)
                return

            executed_summaries: list[str] = []
            for fc in fn_calls:
                if self._stop_requested:
                    return
                action = tool_call_to_desktop_action(fc.name, fc.args)
                result = await self.on_action(action)
                executed_summaries.append(f"{fc.name} -> {result.get('status', 'ok')}: {action.summary_tr()}")
                if action.action in (ActionType.DONE, ActionType.ASK_USER):
                    return
                if result.get("status") == "cancelled":
                    return

            # Record compact text summary of step in rolling history (avoids resending old 500KB JPEGs)
            history.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=f"Adım {step} ekranı incelendi.")],
                )
            )
            history.append(
                types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(
                            text="Uygulanan aksiyonlar: " + "; ".join(executed_summaries)
                        )
                    ],
                )
            )
            await asyncio.sleep(0.18)
