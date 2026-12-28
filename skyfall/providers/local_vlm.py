"""Local VLM provider supporting Ollama, LM Studio, vLLM, llama.cpp, and SSB EVREN endpoints."""

from __future__ import annotations

import asyncio
import json
from typing import Any, Awaitable, Callable, Optional

import httpx

from skyfall.config import SkyfallConfig
from skyfall.models.actions import ActionType, DesktopAction
from skyfall.platform.win32_utils import get_active_window_title
from skyfall.providers.action_parser import parse_vlm_response
from skyfall.providers.base import build_desktop_system_prompt
from skyfall.providers.rate_limiter import compute_inter_action_delay
from skyfall.vision.screen_capture import CapturedFrame, ScreenCapturer


def _root_server_url(base_url: str) -> str:
    cleaned = base_url.strip().rstrip("/")
    if cleaned.endswith("/chat/completions"):
        cleaned = cleaned[: -len("/chat/completions")]
    if cleaned.endswith("/v1"):
        cleaned = cleaned[:-3]
    return cleaned.rstrip("/")


def chat_completions_url(base_url: str) -> str:
    base = base_url.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return f"{base}/chat/completions"
    return f"{base}/v1/chat/completions"


async def discover_local_models(
    base_url: str,
    api_key: str = "",
    timeout: float = 4.0,
) -> list[str]:
    """Auto-detect installed models from Ollama (/api/tags) or LM Studio/vLLM/EVREN (/v1/models)."""
    cleaned = base_url.strip().rstrip("/")
    root_url = _root_server_url(cleaned)
    discovered: list[str] = []

    headers: dict[str, str] = {}
    if api_key and api_key.strip():
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    async with httpx.AsyncClient(timeout=timeout) as client:
        # 1. OpenAI-compatible /v1/models (Ollama, LM Studio, vLLM, llama.cpp, SSB EVREN)
        for url in (f"{root_url}/v1/models", f"{cleaned}/models"):
            try:
                resp = await client.get(url, headers=headers)
                if resp.status_code == 200:
                    payload = resp.json()
                    for item in payload.get("data", []):
                        mid = item.get("id")
                        if mid and str(mid) not in discovered:
                            discovered.append(str(mid))
            except Exception:
                pass

        # 2. Ollama native /api/tags fallback
        try:
            resp = await client.get(f"{root_url}/api/tags", headers=headers)
            if resp.status_code == 200:
                payload = resp.json()
                for item in payload.get("models", []):
                    name = item.get("name")
                    if name and str(name) not in discovered:
                        discovered.append(str(name))
        except Exception:
            pass

    return discovered


async def pull_ollama_model(
    base_url: str,
    model_tag: str,
    on_progress: Callable[[str, int], None],
    cancel_check: Optional[Callable[[], bool]] = None,
) -> bool:
    """Stream-download a model into local Ollama via POST /api/pull with Turkish progress updates."""
    tag = model_tag.strip()
    if not tag:
        on_progress("Geçersiz model etiketi.", 0)
        return False

    pull_url = f"{_root_server_url(base_url)}/api/pull"
    on_progress(f"Ollama'dan '{tag}' indiriliyor...", 0)

    status_tr_map = {
        "pulling manifest": "Model bildirimi alınıyor",
        "verifying sha256 digest": "Dosya bütünlüğü doğrulanıyor (SHA-256)",
        "writing manifest": "Model kaydı yazılıyor",
        "removing any unused layers": "Kullanılmayan katmanlar temizleniyor",
        "success": "İndirme başarıyla tamamlandı!",
    }

    try:
        async with httpx.AsyncClient(timeout=None) as client:
            async with client.stream(
                "POST",
                pull_url,
                json={"name": tag, "stream": True},
            ) as resp:
                if resp.status_code >= 400:
                    body = (await resp.aread()).decode("utf-8", errors="replace")
                    on_progress(f"Ollama indirme hatası ({resp.status_code}): {body[:160]}", 0)
                    return False

                last_pct = 0
                async for line in resp.aiter_lines():
                    if cancel_check and cancel_check():
                        on_progress("İndirme kullanıcı tarafından iptal edildi.", last_pct)
                        return False
                    if not line.strip():
                        continue
                    try:
                        event = json.loads(line)
                    except json.JSONDecodeError:
                        continue

                    if event.get("error"):
                        on_progress(f"İndirme hatası: {event['error']}", last_pct)
                        return False

                    raw_status = str(event.get("status") or "").strip()
                    lower_status = raw_status.lower()
                    label = status_tr_map.get(lower_status, raw_status or "İndiriliyor...")

                    completed = event.get("completed")
                    total = event.get("total")
                    if isinstance(completed, (int, float)) and isinstance(total, (int, float)) and total > 0:
                        pct = max(0, min(100, int((completed / total) * 100)))
                        last_pct = pct
                        mb_done = completed / (1024 * 1024)
                        mb_total = total / (1024 * 1024)
                        on_progress(
                            f"{label} ({mb_done:.0f} / {mb_total:.0f} MB — %{pct})",
                            pct,
                        )
                    elif lower_status == "success":
                        on_progress(f"✅ '{tag}' kuruldu ve kullanıma hazır!", 100)
                        return True
                    else:
                        on_progress(label, last_pct)

        on_progress(f"✅ '{tag}' kuruldu ve kullanıma hazır!", 100)
        return True
    except httpx.ConnectError:
        on_progress(
            "Ollama sunucusuna bağlanılamadı (localhost:11434). Lütfen Ollama'nın açık olduğundan emin olun.",
            0,
        )
        return False
    except Exception as exc:
        on_progress(f"İndirme sırasında hata: {exc}", 0)
        return False


def _is_vision_unsupported_error(status_code: int, body_text: str) -> bool:
    if status_code not in (400, 422):
        return False
    low = body_text.lower()
    tokens = (
        "vision",
        "image",
        "multimodal",
        "does not support image",
        "image_url",
        "content must be a string",
        "not a vision model",
        "mmproj",
    )
    return any(tok in low for tok in tokens)


class LocalVLMProvider:
    """Runs desktop control loops against local vision models (Qwen3-VL, Qwen2.5-VL, UI-TARS, Gemma 3)."""

    def __init__(
        self,
        config: SkyfallConfig,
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

    def _chat_completions_url(self) -> str:
        return chat_completions_url(self.config.local_base_url)

    async def run_task(self, instruction: str) -> None:
        self._stop_requested = False
        while not self._steering_queue.empty():
            self._steering_queue.get_nowait()

        url = self._chat_completions_url()
        saver = self.config.request_saver_mode
        sys_prompt = build_desktop_system_prompt(
            self.config.custom_instructions,
            for_local_vlm=True,
            request_saver_mode=saver,
            ui_language=self.config.ui_language,
        )
        step_history: list[str] = []
        current_goal = instruction.strip()
        task_blueprint = ""
        text_only_mode = False

        headers = {
            "Content-Type": "application/json",
            "Authorization": f"Bearer {(self.config.local_api_key or 'ollama').strip()}",
        }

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

                frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
                b64_img = frame.base64_jpeg
                active_title = get_active_window_title()
                win_line = f"Aktif Pencere: {active_title}\n" if active_title else ""

                recent_steps_str = (
                    "\nÖnceki adımlar:\n" + "\n".join(step_history[-8:])
                    if step_history
                    else ""
                )
                blueprint_str = (
                    f"\n📌 Hazır Plan ve İçerik Taslağı:\n{task_blueprint}\n"
                    if (saver and task_blueprint)
                    else ""
                )
                action_hint = (
                    "Şimdi ekran görüntüsüne bakarak planı ve öngörülebilen tüm ardışık aksiyonları JSON (`plan` + `actions` dizisi) formatında üret."
                    if saver
                    else "Şimdi ekran görüntüsüne bakarak bir sonraki aksiyonu JSON formatında üret."
                )
                user_text = (
                    f"Kullanıcı Görevi: {current_goal}\n"
                    f"{win_line}"
                    f"Adım: {step}/{self.config.max_agent_steps} "
                    f"(Görüntü boyutu: {frame.bounds.image_width}x{frame.bounds.image_height})."
                    f"{blueprint_str}"
                    f"{recent_steps_str}\n"
                )
                if text_only_mode:
                    user_text += (
                        "Not: Bu model görüntü desteklemediği için metin/klavye kipindesin. "
                        "Ekran tıklaması yerine klavye kısayolları (hotkey), press_key, type_text, scroll "
                        "veya görev bittiyse done aksiyonlarını JSON formatında üret."
                    )
                else:
                    user_text += action_hint

                if self.config.local_disable_thinking:
                    user_text += " /no_think"

                user_content: Any = (
                    user_text
                    if text_only_mode
                    else [
                        {"type": "text", "text": user_text},
                        {
                            "type": "image_url",
                            "image_url": {"url": f"data:image/jpeg;base64,{b64_img}"},
                        },
                    ]
                )

                payload = {
                    "model": self.config.local_model,
                    "temperature": 0.1,
                    "max_tokens": 2048 if saver else 1024,
                    "messages": [
                        {"role": "system", "content": sys_prompt},
                        {"role": "user", "content": user_content},
                    ],
                }

                try:
                    resp = await client.post(url, headers=headers, json=payload)
                    if not text_only_mode and _is_vision_unsupported_error(resp.status_code, resp.text):
                        text_only_mode = True
                        self.on_transcript(
                            "system",
                            f"ℹ️ '{self.config.local_model}' görüntüsüz (metin) bir model olduğu için "
                            "klavye/kısayol kipine geçildi. Görsel tıklama için '🇹🇷 Yerli Hibrit' modunu öneriyoruz.",
                        )
                        retry_payload = {
                            "model": self.config.local_model,
                            "temperature": 0.1,
                            "max_tokens": 1024,
                            "messages": [
                                {"role": "system", "content": sys_prompt},
                                {
                                    "role": "user",
                                    "content": (
                                        user_text
                                        + "\nNot: Bu model görüntü desteklemiyor; klavye kısayolları "
                                        "(hotkey/press_key/type_text) veya done döndür."
                                    ),
                                },
                            ],
                        }
                        resp = await client.post(url, headers=headers, json=retry_payload)

                    if resp.status_code >= 400:
                        self.on_error(
                            f"Yerel model sunucu hatası ({resp.status_code}): {resp.text[:240]}"
                        )
                        return
                    data = resp.json()
                except httpx.ConnectError:
                    self.on_error(
                        f"Yerel model sunucusuna bağlanılamadı ({self.config.local_base_url}). "
                        "Ollama veya LM Studio'nun açık olduğundan emin olun."
                    )
                    return
                except Exception as exc:
                    self.on_error(f"Yerel model hatası: {exc}")
                    return

                if self._stop_requested:
                    return

                choice = (data.get("choices") or [{}])[0]
                msg = choice.get("message") or {}
                raw_content = msg.get("content") or ""

                # Support native OpenAI tool_calls if local server returned them
                tool_calls = msg.get("tool_calls") or []
                if tool_calls:
                    raw_content = json.dumps(
                        [tc.get("function", {}) for tc in tool_calls],
                        ensure_ascii=False,
                    )

                actions = parse_vlm_response(
                    raw_content, self.config.local_coordinate_format
                )

                if saver and actions and actions[0].thought.startswith("[Plan] "):
                    first_lines = actions[0].thought.split("\n", 1)
                    extracted_plan = first_lines[0][len("[Plan] ") :].strip()
                    if extracted_plan:
                        task_blueprint = extracted_plan[:3000]

                total_in_batch = len(actions)
                for idx, action in enumerate(actions):
                    if self._stop_requested:
                        return
                    if idx > 0 and not self._steering_queue.empty():
                        step_history.append("- [Yeni yönlendirme geldiği için kalan toplu adımlar kesildi]")
                        break

                    if action.thought:
                        self.on_transcript("assistant", action.thought)
                    elif action.action == ActionType.DONE and action.text:
                        self.on_transcript("assistant", action.text)

                    result = await self.on_action(action)
                    status_str = result.get("status", "ok")
                    step_history.append(
                        f"- Adım {step}.{idx + 1}: {action.summary_tr()} ({status_str})"
                        if total_in_batch > 1
                        else f"- Adım {step}: {action.summary_tr()} ({status_str})"
                    )

                    if action.action in (ActionType.DONE, ActionType.ASK_USER):
                        return
                    if status_str == "cancelled":
                        return
                    if status_str == "interrupted_by_user_mouse":
                        break

                    if idx < total_in_batch - 1:
                        settle_s = compute_inter_action_delay(action, actions[idx + 1])
                        if settle_s > 0:
                            await asyncio.sleep(settle_s)

                await asyncio.sleep(0.2)
