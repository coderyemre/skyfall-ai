"""Gemini Vision fast iterative Computer-Use provider (supports mid-task steering & offline voice)."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Optional

from google import genai
from google.genai import types

from skyfall.config import SkyfallConfig
from skyfall.models.actions import ActionType, DesktopAction
from skyfall.providers.base import (
    build_desktop_system_prompt,
    expand_gemini_tool_calls,
    get_gemini_desktop_tools,
)
from skyfall.providers.rate_limiter import (
    SHARED_GEMINI_RATE_LIMITER,
    compute_inter_action_delay,
)
from skyfall.vision.screen_capture import CapturedFrame, ScreenCapturer


def _is_rate_limit_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(
        tok in msg
        for tok in ("429", "resource_exhausted", "rate limit", "quota", "too many requests")
    )


class GeminiVisionProvider:
    """Fast screenshot + tool-calling loop for Gemini 3.5+ / 4 models."""

    def __init__(
        self,
        config: SkyfallConfig,
        capturer: ScreenCapturer,
        on_action: Callable[[DesktopAction], Awaitable[dict[str, Any]]],
        on_transcript: Callable[[str, str], None],
        on_error: Callable[[str], None],
        on_status: Optional[Callable[[str], None]] = None,
    ) -> None:
        self.config = config
        self.capturer = capturer
        self.on_action = on_action
        self.on_transcript = on_transcript
        self.on_error = on_error
        self.on_status = on_status
        self._steering_queue: asyncio.Queue[str] = asyncio.Queue()
        self._stop_requested = False

    def push_steering_text(self, text: str) -> None:
        if text.strip():
            self._steering_queue.put_nowait(text.strip())

    def request_stop(self) -> None:
        self._stop_requested = True

    async def _sleep_interruptible(self, duration_sec: float) -> None:
        if duration_sec <= 0:
            return
        deadline = time.monotonic() + duration_sec
        while not self._stop_requested:
            rem = deadline - time.monotonic()
            if rem <= 0:
                break
            await asyncio.sleep(min(0.1, rem))

    async def run_task(self, instruction: str) -> None:
        api_key = self.config.gemini_api_key.strip()
        if not api_key:
            self.on_error("Gemini API anahtarı eksik! Lütfen Ayarlar'dan API anahtarınızı girin.")
            return

        self._stop_requested = False
        while not self._steering_queue.empty():
            self._steering_queue.get_nowait()

        saver = self.config.request_saver_mode
        rpm_limit = self.config.request_saver_rpm_limit

        client = genai.Client(api_key=api_key)
        gen_cfg = types.GenerateContentConfig(
            system_instruction=build_desktop_system_prompt(
                self.config.custom_instructions,
                request_saver_mode=saver,
                ui_language=self.config.ui_language,
            ),
            tools=get_gemini_desktop_tools(request_saver_mode=saver),
            temperature=0.15,
        )

        history: list[types.Content] = []
        current_goal = instruction.strip()
        task_blueprint = ""

        for step in range(1, self.config.max_agent_steps + 1):
            if self._stop_requested:
                return

            # Respect sliding-window RPM quota before taking screenshot so capture is 100% fresh when sent
            if saver:
                await SHARED_GEMINI_RATE_LIMITER.acquire(
                    rpm_limit=rpm_limit,
                    stop_check=lambda: self._stop_requested,
                    on_wait=(
                        lambda w: self.on_status(
                            f"⏳ Request Tasarrufu ({rpm_limit} RPM koruma): {w:.1f} sn dengeleniyor..."
                        )
                        if self.on_status
                        else None
                    ),
                )
                if self._stop_requested:
                    return

            # Drain any real-time steering messages injected mid-run
            steered_notes: list[str] = []
            while not self._steering_queue.empty():
                note = self._steering_queue.get_nowait()
                steered_notes.append(note)
                self.on_transcript("user", f"[Yönlendirme] {note}")

            frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)

            if saver:
                if not task_blueprint:
                    prompt_text = (
                        f"Hedef: {current_goal}\n"
                        f"İstek {step}/{self.config.max_agent_steps} [Request Tasarrufu Modu Aktif].\n"
                        "1) Görevin uçtan uca planını VE görevde kullanılacak tüm içerik verilerini "
                        "(örn. sunum başlığı, alt başlığı, tema seçimi, tüm slayt metinleri veya yazılacak belge/form verileri) "
                        "şimdi tek seferde hazırla.\n"
                        "2) `execute_action_batch` kullanarak mevcut ekrandan güvenle öngörülebilen tüm ardışık adımları "
                        "(2-8 aksiyon) tek istekte zincirle."
                    )
                else:
                    prompt_text = (
                        f"Hedef: {current_goal}\n"
                        f"İstek {step}/{self.config.max_agent_steps} [Request Tasarrufu Modu Aktif].\n"
                        f"📌 HAZIR PLAN VE İÇERİK TASLAĞI:\n{task_blueprint}\n\n"
                        "Güncel ekran görüntüsüne bakarak plandaki sıradaki adımları `execute_action_batch` ile "
                        "olabildiğince çoklu aksiyon zinciri halinde uygula."
                    )
            else:
                prompt_text = (
                    f"Hedef: {current_goal}\nAdım {step}/{self.config.max_agent_steps}. "
                    "Güncel ekran görüntüsüne bakarak sıradaki aksiyon aracını çağır."
                )

            if steered_notes:
                joined = " | ".join(steered_notes)
                current_goal = f"{current_goal} (Yeni kullanıcı yönlendirmesi: {joined})"
                prompt_text += (
                    f"\nÖNEMLİ YENİ KULLANICI YÖNLENDİRMESİ: {joined}"
                    + (" (Gerekirse planı ve içerik taslağını buna göre güncelle.)" if saver else "")
                )

            if self.on_status:
                mode_tag = " [Tasarruf Modu]" if saver else ""
                self.on_status(
                    f"Gemini Vision düşünüyor ({self.config.gemini_vision_model}){mode_tag}..."
                )

            # Keep history lean: keep recent text/tool turns and attach fresh screenshot on current turn
            turn_parts = [
                types.Part.from_bytes(data=frame.jpeg_bytes, mime_type="image/jpeg"),
                types.Part.from_text(text=prompt_text),
            ]
            contents = history[-8:] + [types.Content(role="user", parts=turn_parts)]

            resp = None
            max_attempts = 3 if saver else 2
            for attempt in range(1, max_attempts + 1):
                try:
                    resp = await client.aio.models.generate_content(
                        model=self.config.gemini_vision_model,
                        contents=contents,
                        config=gen_cfg,
                    )
                    break
                except Exception as exc:
                    if _is_rate_limit_error(exc) and attempt < max_attempts:
                        cooldown = 6.0 * attempt
                        SHARED_GEMINI_RATE_LIMITER.penalize_429(rpm_limit, cooldown_sec=cooldown)
                        wait_msg = (
                            f"⏳ API istek sınırı (429 RPM) doldu — {cooldown:.0f} sn bekleyip "
                            "kaldığı yerden otomatik devam ediliyor..."
                        )
                        if self.on_status:
                            self.on_status(wait_msg)
                        self.on_transcript("system", wait_msg)
                        await self._sleep_interruptible(cooldown)
                        if self._stop_requested:
                            return
                        continue
                    self.on_error(f"Gemini Vision hatası: {exc}")
                    return

            if resp is None or self._stop_requested:
                return

            fn_calls = getattr(resp, "function_calls", None) or []
            text_reply = ""
            if getattr(resp, "candidates", None):
                cand_content = resp.candidates[0].content
                if cand_content and cand_content.parts:
                    for p in cand_content.parts:
                        if getattr(p, "text", None):
                            text_reply += p.text.strip() + " "

            batch_blueprint, action_pairs = expand_gemini_tool_calls(fn_calls)

            if saver:
                new_bp = batch_blueprint or (text_reply.strip() if not task_blueprint else "")
                if new_bp and new_bp != task_blueprint:
                    task_blueprint = new_bp[:3500]
                    if batch_blueprint and not text_reply.strip():
                        preview = batch_blueprint if len(batch_blueprint) <= 360 else batch_blueprint[:357] + "..."
                        self.on_transcript("assistant", f"📋 Plan & İçerik: {preview}")

            if text_reply.strip():
                self.on_transcript("assistant", text_reply.strip())

            if not action_pairs:
                # Model answered conversationally without calling further tools -> finished
                done_action = DesktopAction(
                    action=ActionType.DONE,
                    text=text_reply.strip() or "Görev tamamlandı.",
                )
                await self.on_action(done_action)
                return

            executed_summaries: list[str] = []
            total_in_batch = len(action_pairs)
            for idx, (tool_name, action) in enumerate(action_pairs):
                if self._stop_requested:
                    return

                # If user injected mid-batch steering, abort remaining queued actions and re-plan on fresh frame
                if idx > 0 and not self._steering_queue.empty():
                    executed_summaries.append(
                        "[Yeni kullanıcı yönlendirmesi geldiği için kalan toplu adımlar kesildi]"
                    )
                    break

                if total_in_batch > 1 and not action.label:
                    action.label = f"Toplu Adım {idx + 1}/{total_in_batch}"

                result = await self.on_action(action)
                status_str = result.get("status", "ok")
                executed_summaries.append(
                    f"{tool_name} -> {status_str}: {action.summary_tr()}"
                )
                if action.action in (ActionType.DONE, ActionType.ASK_USER):
                    return
                if status_str == "cancelled":
                    return
                if status_str == "interrupted_by_user_mouse":
                    # Human moved the mouse; break remaining batch so next turn inspects new screen state
                    break

                if idx < total_in_batch - 1:
                    settle_s = compute_inter_action_delay(action, action_pairs[idx + 1][1])
                    await self._sleep_interruptible(settle_s)

            # Record compact text summary of step in rolling history (avoids resending old 500KB JPEGs)
            history.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=f"İstek {step} ekranı incelendi.")],
                )
            )
            history.append(
                types.Content(
                    role="model",
                    parts=[
                        types.Part.from_text(
                            text=f"Uygulanan aksiyonlar ({len(executed_summaries)} adet): "
                            + "; ".join(executed_summaries)
                        )
                    ],
                )
            )
            await self._sleep_interruptible(0.18)
