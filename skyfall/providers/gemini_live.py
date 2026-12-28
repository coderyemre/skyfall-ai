"""Gemini Multimodal Live API provider: real-time bidirectional voice + live screen video + instant tool calls."""

from __future__ import annotations

import asyncio
import time
from typing import Any, Awaitable, Callable, Optional

from google import genai
from google.genai import types

from skyfall.config import SkyfallConfig
from skyfall.models.actions import DesktopAction
from skyfall.providers.base import (
    build_desktop_system_prompt,
    build_live_observer_system_prompt,
    expand_gemini_tool_calls,
    get_gemini_desktop_tools,
)
from skyfall.providers.rate_limiter import compute_inter_action_delay
from skyfall.vision.screen_capture import CapturedFrame, ScreenCapturer


class GeminiLiveProvider:
    """Persistent bidirectional WebSocket session streaming mic + screen to Gemini Live."""

    def __init__(
        self,
        config: SkyfallConfig,
        capturer: ScreenCapturer,
        on_action: Callable[[DesktopAction], Awaitable[dict[str, Any]]],
        on_audio_out: Callable[[bytes], None],
        on_interrupted: Callable[[], None],
        on_transcript: Callable[[str, str], None],  # (role: "user"|"assistant"|"system", text)
        on_error: Callable[[str], None],
        on_status: Optional[Callable[[str], None]] = None,
        on_turn_complete: Optional[Callable[[], None]] = None,
        observer_only: bool = False,
    ) -> None:
        self.config = config
        self.capturer = capturer
        self.on_action = on_action
        self.on_audio_out = on_audio_out
        self.on_interrupted = on_interrupted
        self.on_transcript = on_transcript
        self.on_error = on_error
        self.on_status = on_status
        self.on_turn_complete = on_turn_complete
        self.observer_only = observer_only

        self._session: Optional[Any] = None
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._last_audio_out_ts: float = 0.0
        self._audio_in_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)
        self._text_in_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=32)
        self._tool_call_queue: asyncio.Queue[list[Any]] = asyncio.Queue(maxsize=32)
        self._cancelled_tool_ids: set[str] = set()
        self._stop_event = asyncio.Event()
        self._reconnect_event = asyncio.Event()
        self._resume_handle: Optional[str] = None
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def _enqueue_audio_on_loop(self, pcm_16khz_bytes: bytes) -> None:
        try:
            self._audio_in_queue.put_nowait(pcm_16khz_bytes)
        except asyncio.QueueFull:
            try:
                _ = self._audio_in_queue.get_nowait()
                self._audio_in_queue.put_nowait(pcm_16khz_bytes)
            except Exception:
                pass

    def _enqueue_text_on_loop(self, text: str) -> None:
        try:
            self._text_in_queue.put_nowait(text)
        except asyncio.QueueFull:
            pass

    def push_mic_pcm(self, pcm_16khz_bytes: bytes) -> None:
        """Thread-safe non-blocking push of 16kHz 16-bit mono PCM audio from PortAudio thread."""
        if not self._running:
            return
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(self._enqueue_audio_on_loop, pcm_16khz_bytes)
                return
            except RuntimeError:
                pass
        self._enqueue_audio_on_loop(pcm_16khz_bytes)

    def push_steering_text(self, text: str) -> None:
        """Thread-safe send of mid-session typed instruction while Live session is active."""
        clean = text.strip()
        if not clean:
            return
        loop = self._loop
        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(self._enqueue_text_on_loop, clean)
                return
            except RuntimeError:
                pass
        self._enqueue_text_on_loop(clean)

    def request_stop(self) -> None:
        self._stop_event.set()
        self._reconnect_event.set()

    def _build_live_config(self, resume_handle: Optional[str] = None) -> types.LiveConnectConfig:
        """Build LiveConnectConfig with reliable fast native tool calling and optional observer-only mode."""
        max_perf = self.config.live_max_performance_mode
        saver_for_live = (not max_perf) and (not self.observer_only) and self.config.request_saver_mode

        sys_text = (
            build_live_observer_system_prompt(
                self.config.custom_instructions,
                ui_language=self.config.ui_language,
            )
            if self.observer_only
            else build_desktop_system_prompt(
                self.config.custom_instructions,
                request_saver_mode=saver_for_live,
                live_max_performance=max_perf,
                ui_language=self.config.ui_language,
            )
        )

        cfg_kwargs: dict[str, Any] = {
            "response_modalities": [types.Modality.AUDIO],
            "system_instruction": types.Content(
                parts=[types.Part.from_text(text=sys_text)]
            ),
            "speech_config": types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=self.config.gemini_voice or "Aoede"
                    )
                )
            ),
            "input_audio_transcription": types.AudioTranscriptionConfig(),
            "output_audio_transcription": types.AudioTranscriptionConfig(),
            "context_window_compression": types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            ),
        }

        if not self.observer_only:
            # Keep Gemini 4 Live in fast native mode (no thinking_level / NON_BLOCKING) so tool calling works reliably
            cfg_kwargs["tools"] = get_gemini_desktop_tools(
                request_saver_mode=saver_for_live,
                non_blocking=False,
            )

        optional_keys: list[str] = []

        if max_perf:
            # 1. High-detail visual token allocation per screen frame
            media_res_cls = getattr(types, "MediaResolution", None)
            if media_res_cls is not None and hasattr(media_res_cls, "MEDIA_RESOLUTION_HIGH"):
                cfg_kwargs["media_resolution"] = media_res_cls.MEDIA_RESOLUTION_HIGH
                optional_keys.append("media_resolution")

            # 2. Proactive Video so Gemini 4 Live proactively notices important screen changes
            proact_cls = getattr(types, "ProactivityConfig", None)
            if proact_cls is not None:
                try:
                    cfg_kwargs["proactivity"] = proact_cls(proactive_video=True)
                    optional_keys.append("proactivity")
                except Exception:
                    pass

        # 3. Session resumption for seamless long-running Live sessions across ~10 min server refreshes
        resump_cls = getattr(types, "SessionResumptionConfig", None)
        if resump_cls is not None and (max_perf or resume_handle is not None):
            try:
                cfg_kwargs["session_resumption"] = resump_cls(handle=resume_handle)
                optional_keys.append("session_resumption")
            except Exception:
                pass

        # Construct defensively in case the installed google-genai SDK lacks one of the newer optional fields
        while True:
            try:
                return types.LiveConnectConfig(**cfg_kwargs)
            except Exception:
                if not optional_keys:
                    raise
                drop_key = optional_keys.pop()
                cfg_kwargs.pop(drop_key, None)

    async def run_session(self, initial_prompt: Optional[str] = None) -> None:
        """Connect to Gemini Live API and run concurrent audio, screen, and async tool-call loops."""
        api_key = self.config.gemini_api_key.strip()
        if not api_key:
            self.on_error("Gemini API anahtarı eksik! Lütfen Ayarlar menüsünden API anahtarınızı girin.")
            return

        self._loop = asyncio.get_running_loop()
        self._last_audio_out_ts = 0.0
        self._stop_event.clear()
        self._reconnect_event.clear()
        self._cancelled_tool_ids.clear()
        self._resume_handle = None
        self._running = True

        max_perf = self.config.live_max_performance_mode
        orig_max_dim = self.capturer.max_dimension
        orig_jpeg_q = self.capturer.jpeg_quality

        if max_perf:
            # Crisp 1600p / JPEG 84 avoids 500KB+ frames choking incoming WebSocket voice chunks
            self.capturer.max_dimension = max(1600, orig_max_dim)
            self.capturer.jpeg_quality = max(84, orig_jpeg_q)

        client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"},
        )

        pending_initial = initial_prompt.strip() if initial_prompt and initial_prompt.strip() else None

        try:
            reconnect_attempts = 0
            while not self._stop_event.is_set():
                self._reconnect_event.clear()
                while not self._tool_call_queue.empty():
                    try:
                        self._tool_call_queue.get_nowait()
                    except Exception:
                        break

                live_cfg = self._build_live_config(resume_handle=self._resume_handle)

                try:
                    async with client.aio.live.connect(
                        model=self.config.gemini_live_model,
                        config=live_cfg,
                    ) as session:
                        self._session = session
                        reconnect_attempts = 0

                        if self.on_status:
                            if self.observer_only:
                                status_msg = (
                                    "💬 Live Sohbet (Müdahalesiz — Full HD • Proaktif)"
                                    if max_perf
                                    else "💬 Live Sohbet (Müdahalesiz — İzle & Konuş)"
                                )
                            elif max_perf:
                                status_msg = "🔥 Gemini 4 Live Maksimum Performans (Full HD • 3+ FPS • Proaktif)"
                            else:
                                status_msg = "Gemini Live Aktif — Konuşun veya yazın"
                            self.on_status(status_msg)

                        if pending_initial:
                            self.push_steering_text(pending_initial)
                            pending_initial = None

                        tasks = [
                            asyncio.create_task(self._audio_sender_loop(session)),
                            asyncio.create_task(self._screen_sender_loop(session)),
                            asyncio.create_task(self._text_sender_loop(session)),
                            asyncio.create_task(self._receiver_loop(session)),
                            asyncio.create_task(self._tool_worker_loop(session)),
                            asyncio.create_task(self._stop_or_reconnect_watcher()),
                        ]
                        done, pending = await asyncio.wait(
                            tasks, return_when=asyncio.FIRST_COMPLETED
                        )
                        for p in pending:
                            p.cancel()
                        await asyncio.gather(*pending, return_exceptions=True)

                        fatal_exc: Optional[BaseException] = None
                        for d in done:
                            exc = d.exception()
                            if exc and not isinstance(exc, asyncio.CancelledError):
                                fatal_exc = exc

                        if self._stop_event.is_set():
                            break

                        if self._reconnect_event.is_set() and self._resume_handle:
                            self.on_transcript(
                                "system",
                                "🔄 Gemini Live oturumu kesintisiz yenileniyor (Session Resumption)...",
                            )
                            await asyncio.sleep(0.25)
                            continue

                        if fatal_exc is not None:
                            if max_perf and self._resume_handle and reconnect_attempts < 2:
                                reconnect_attempts += 1
                                self.on_transcript(
                                    "system",
                                    f"🔄 Canlı bağlantı geçici koptu, otomatik yeniden bağlanılıyor ({reconnect_attempts}/2)...",
                                )
                                await asyncio.sleep(0.6)
                                continue
                            self.on_error(f"Gemini Live oturum hatası: {fatal_exc}")
                            break
                        break
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    if (
                        not self._stop_event.is_set()
                        and max_perf
                        and self._resume_handle
                        and reconnect_attempts < 2
                    ):
                        reconnect_attempts += 1
                        await asyncio.sleep(0.8)
                        continue
                    self.on_error(f"Gemini Live bağlantı hatası: {exc}")
                    break
        finally:
            self.capturer.max_dimension = orig_max_dim
            self.capturer.jpeg_quality = orig_jpeg_q
            self._session = None
            self._loop = None
            self._running = False

    async def _stop_or_reconnect_watcher(self) -> None:
        stop_wait = asyncio.create_task(self._stop_event.wait())
        rec_wait = asyncio.create_task(self._reconnect_event.wait())
        _, pending = await asyncio.wait(
            [stop_wait, rec_wait], return_when=asyncio.FIRST_COMPLETED
        )
        for p in pending:
            p.cancel()

    async def _audio_sender_loop(self, session: Any) -> None:
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            pcm = await self._audio_in_queue.get()
            await session.send_realtime_input(
                audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000")
            )

    async def _screen_sender_loop(self, session: Any) -> None:
        max_perf = self.config.live_max_performance_mode
        if max_perf:
            effective_fps = max(2.0, min(3.0, self.config.live_screen_fps))
            diff_threshold = 0.006
            heartbeat_sec = 1.5
        elif self.config.request_saver_mode:
            effective_fps = min(1.0, self.config.live_screen_fps)
            diff_threshold = 0.020
            heartbeat_sec = 5.0
        else:
            effective_fps = self.config.live_screen_fps
            diff_threshold = 0.008
            heartbeat_sec = 2.0

        interval = 1.0 / max(0.3, min(5.0, effective_fps))
        last_sent_ts = 0.0
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
            now = frame.timestamp
            speaking_now = (
                self._last_audio_out_ts > 0.0
                and (time.monotonic() - self._last_audio_out_ts) < 0.6
            )
            # While AI voice is streaming in, throttle large JPEG uploads so audio stays buttery smooth
            if speaking_now and (now - last_sent_ts) < 1.2:
                await asyncio.sleep(interval)
                continue
            # Stream immediately if screen visually changed, or on heartbeat interval
            if frame.diff_score >= diff_threshold or (now - last_sent_ts) >= heartbeat_sec:
                await session.send_realtime_input(
                    video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
                )
                last_sent_ts = now
            await asyncio.sleep(interval)

    async def _text_sender_loop(self, session: Any) -> None:
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            text = await self._text_in_queue.get()
            # Always pair steering text with a fresh screenshot so model sees latest state
            frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
            await session.send_realtime_input(
                video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
            )
            await session.send_realtime_input(text=text)
            self.on_transcript("user", text)

    async def _tool_worker_loop(self, session: Any) -> None:
        """Execute desktop tools asynchronously so incoming audio playback & barge-in never stall."""
        max_perf = self.config.live_max_performance_mode
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            function_calls = await self._tool_call_queue.get()
            fn_responses: list[types.FunctionResponse] = []

            for fc in function_calls:
                if self._stop_event.is_set() or self._reconnect_event.is_set():
                    break
                fc_id = getattr(fc, "id", None)
                if fc_id and fc_id in self._cancelled_tool_ids:
                    self._cancelled_tool_ids.discard(fc_id)
                    continue

                bp, pairs = expand_gemini_tool_calls([fc])
                if bp:
                    preview = bp if len(bp) <= 320 else bp[:317] + "..."
                    self.on_transcript("assistant", f"📋 Plan & İçerik: {preview}")

                step_results: list[dict[str, Any]] = []
                for idx, (_, action) in enumerate(pairs):
                    if self._stop_event.is_set() or self._reconnect_event.is_set():
                        break
                    res = await self.on_action(action)
                    step_results.append(res)
                    if res.get("status") in ("cancelled", "interrupted_by_user_mouse"):
                        break
                    if idx < len(pairs) - 1:
                        settle_s = compute_inter_action_delay(action, pairs[idx + 1][1])
                        if settle_s > 0:
                            await asyncio.sleep(settle_s)

                if max_perf:
                    # Brief settle so OS UI paints the click/menu result before verification frame
                    await asyncio.sleep(0.14)

                # Stream fresh screen frame right after executing desktop action/batch
                fresh: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
                await session.send_realtime_input(
                    video=types.Blob(data=fresh.jpeg_bytes, mime_type="image/jpeg")
                )
                exec_payload: dict[str, Any] = (
                    step_results[0]
                    if len(step_results) == 1
                    else {"status": "ok", "executed_steps": step_results}
                )
                fn_responses.append(
                    types.FunctionResponse(
                        id=fc_id,
                        name=fc.name,
                        response=exec_payload,
                    )
                )

            if fn_responses and not self._stop_event.is_set() and not self._reconnect_event.is_set():
                await session.send_tool_response(function_responses=fn_responses)

    async def _receiver_loop(self, session: Any) -> None:
        max_perf = self.config.live_max_performance_mode
        while not self._stop_event.is_set() and not self._reconnect_event.is_set():
            async for response in session.receive():
                if self._stop_event.is_set() or self._reconnect_event.is_set():
                    return

                # Track session resumption handle for seamless long-lived sessions
                resump_upd = getattr(response, "session_resumption_update", None)
                if resump_upd is not None:
                    if getattr(resump_upd, "resumable", False) and getattr(
                        resump_upd, "new_handle", None
                    ):
                        self._resume_handle = resump_upd.new_handle

                # Handle server GoAway gracefully by reconnecting with saved handle
                if getattr(response, "go_away", None) is not None and self._resume_handle:
                    self._reconnect_event.set()
                    return

                # Handle async tool-call cancellation from server (e.g., on user barge-in)
                tc_cancel = getattr(response, "tool_call_cancellation", None)
                if tc_cancel and getattr(tc_cancel, "ids", None):
                    for cid in tc_cancel.ids:
                        if cid:
                            self._cancelled_tool_ids.add(str(cid))

                server_content = getattr(response, "server_content", None)
                if server_content is not None:
                    if getattr(server_content, "interrupted", False):
                        self.on_interrupted()

                    # Monitor Gemini 4 Live interaction_status
                    if max_perf and self.on_status is not None:
                        ist = getattr(server_content, "interaction_status", None)
                        if ist is not None:
                            ist_str = str(getattr(ist, "value", ist)).upper()
                            if "IN_PROGRESS" in ist_str:
                                self.on_status(
                                    "💬 Live Sohbet Yanıtlıyor (Full HD • Proaktif)"
                                    if self.observer_only
                                    else "⚡ Gemini 4 Live Aktif & İşlem Yapıyor [Maks. Performans]"
                                )
                            elif "IDLE" in ist_str:
                                self.on_status(
                                    "💬 Live Sohbet (Müdahalesiz — Full HD • Proaktif)"
                                    if self.observer_only
                                    else "🔥 Gemini 4 Live Hazır (Full HD • 3+ FPS • Proaktif)"
                                )

                    in_tr = getattr(server_content, "input_transcription", None)
                    if in_tr and getattr(in_tr, "text", None):
                        self.on_transcript("user", in_tr.text)

                    out_tr = getattr(server_content, "output_transcription", None)
                    if out_tr and getattr(out_tr, "text", None):
                        self.on_transcript("assistant", out_tr.text)

                    model_turn = getattr(server_content, "model_turn", None)
                    if model_turn and getattr(model_turn, "parts", None):
                        for part in model_turn.parts:
                            inline = getattr(part, "inline_data", None)
                            if inline and getattr(inline, "data", None):
                                self._last_audio_out_ts = time.monotonic()
                                self.on_audio_out(inline.data)
                            elif getattr(part, "text", None):
                                self.on_transcript("assistant", part.text)

                    if getattr(server_content, "turn_complete", False) and self.on_turn_complete:
                        self.on_turn_complete()

                tool_call = getattr(response, "tool_call", None)
                if not self.observer_only and tool_call and getattr(tool_call, "function_calls", None):
                    await self._tool_call_queue.put(list(tool_call.function_calls))
