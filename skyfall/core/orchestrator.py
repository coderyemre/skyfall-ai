"""Central Skyfall Orchestrator bridging PySide6 UI, Safety, Audio/Offline Voice, and AI Providers."""

from __future__ import annotations

import asyncio
import threading
from typing import Any, Optional

from PySide6.QtCore import QObject, Signal

from skyfall.audio.audio_io import RealtimeAudioIO
from skyfall.audio.local_voice import LocalTTSSpeaker, OfflineVoiceEngine
from skyfall.config import ProviderMode, SkyfallConfig
from skyfall.control.input_controller import ActionInterruptedError, InputController
from skyfall.control.safety_monitor import SafetyMonitor
from skyfall.control.turkish_commands import TurkishFastRouter
from skyfall.models.actions import (
    ActionType,
    AgentStatus,
    DesktopAction,
    MonitorBounds,
    ScreenAnnotation,
    contains_risky_intent,
)
from skyfall.providers.gemini_live import GeminiLiveProvider
from skyfall.providers.gemini_vision import GeminiVisionProvider
from skyfall.providers.local_vlm import LocalVLMProvider
from skyfall.providers.turkish_hybrid import TurkishHybridProvider
from skyfall.i18n import tr
from skyfall.vision.screen_capture import ScreenCapturer


class SkyfallOrchestrator(QObject):
    """Thread-safe Qt signal bridge driving real-time voice, vision, and desktop control."""

    status_changed = Signal(str, str)  # (AgentStatus.value, human_readable_detail)
    transcript_added = Signal(str, str)  # (role: "user"|"assistant"|"system", text)
    action_logged = Signal(str)  # summary_tr
    annotation_requested = Signal(object)  # ScreenAnnotation
    annotations_cleared = Signal()
    audio_level_changed = Signal(float)
    mic_state_changed = Signal(bool)
    confirmation_requested = Signal(object)  # DesktopAction
    toggle_hud_requested = Signal()
    error_occurred = Signal(str)

    def __init__(
        self,
        config: Optional[SkyfallConfig] = None,
        dry_run: bool = False,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.config = config or SkyfallConfig.load()
        self.dry_run = dry_run

        self._status = AgentStatus.IDLE
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(
            target=self._run_async_loop, name="SkyfallAsyncLoop", daemon=True
        )
        self._loop_thread.start()

        self.capturer = ScreenCapturer(
            monitor_index=self.config.monitor_index,
            max_dimension=self.config.capture_max_dimension,
            jpeg_quality=self.config.capture_jpeg_quality,
        )

        self.safety_monitor = SafetyMonitor(
            double_esc_window_ms=self.config.double_esc_window_ms,
            takeover_enabled=self.config.human_takeover_enabled,
            takeover_distance_px=self.config.takeover_distance_px,
            auto_resume_enabled=self.config.auto_resume_after_takeover,
            auto_resume_delay_sec=self.config.auto_resume_delay_sec,
            toggle_hotkey=self.config.toggle_hotkey,
            on_emergency_stop=self.emergency_stop,
            on_human_takeover=self._handle_human_takeover,
            on_human_resume=self._handle_human_resume,
            on_toggle_hud=lambda: self.toggle_hud_requested.emit(),
        )

        self.input_controller = InputController(
            mouse_speed=self.config.mouse_speed,
            safety_monitor=self.safety_monitor,
            dry_run=self.dry_run,
        )

        self.audio_io = RealtimeAudioIO(
            on_mic_pcm=self._on_mic_chunk,
            on_speaker_level=lambda lvl: self.audio_level_changed.emit(lvl),
            on_error=lambda msg: self.error_occurred.emit(msg),
            echo_protection_enabled=self.config.echo_protection_enabled,
        )

        self.local_tts = LocalTTSSpeaker(self.config)
        self.offline_voice = OfflineVoiceEngine(
            config=self.config,
            on_speech_recognized=self._on_offline_speech_text,
            on_speech_started=lambda: self.local_tts.stop_current(),
            on_status_note=lambda note: self.transcript_added.emit("system", note),
            on_error=lambda msg: self.error_occurred.emit(msg),
        )

        self._live_provider: Optional[GeminiLiveProvider] = None
        self._vision_provider: Optional[GeminiVisionProvider] = None
        self._local_provider: Optional[LocalVLMProvider] = None
        self._hybrid_provider: Optional[TurkishHybridProvider] = None
        self._active_task: Optional[asyncio.Future] = None
        self._shutdown_called = False

        self._takeover_resume_event: Optional[asyncio.Event] = None
        self._confirm_future: Optional[asyncio.Future] = None
        self._manual_paused = False

    def _run_async_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    @property
    def status(self) -> AgentStatus:
        return self._status

    def _set_status(self, status: AgentStatus, detail: str = "") -> None:
        self._status = status
        self.status_changed.emit(status.value, detail)

    def start_services(self) -> None:
        self.safety_monitor.start()

    def set_hud_hwnd(self, hwnd: Optional[int]) -> None:
        """Register Skyfall HUD window handle so agent mouse clicks pass straight through it."""
        self.input_controller.set_protected_hwnd(hwnd)

    def shutdown(self) -> None:
        if self._shutdown_called:
            return
        self._shutdown_called = True
        self.emergency_stop()
        self.safety_monitor.stop()
        self.offline_voice.stop()
        self.local_tts.shutdown()
        self.audio_io.stop_all()
        if self._loop.is_running():
            self._loop.call_soon_threadsafe(self._loop.stop)

    def apply_config(self, new_cfg: SkyfallConfig) -> None:
        """Apply updated settings dynamically without restarting the app."""
        self.config = new_cfg
        self.config.save()
        self.capturer.monitor_index = new_cfg.monitor_index
        self.capturer.max_dimension = new_cfg.capture_max_dimension
        self.capturer.jpeg_quality = new_cfg.capture_jpeg_quality
        self.input_controller.mouse_speed = new_cfg.mouse_speed
        self.safety_monitor.double_esc_window_ms = new_cfg.double_esc_window_ms
        self.safety_monitor.takeover_enabled = new_cfg.human_takeover_enabled
        self.safety_monitor.takeover_distance_px = new_cfg.takeover_distance_px
        self.safety_monitor.auto_resume_enabled = new_cfg.auto_resume_after_takeover
        self.safety_monitor.auto_resume_delay_sec = new_cfg.auto_resume_delay_sec
        self.local_tts.config = new_cfg
        self.offline_voice.config = new_cfg
        self.audio_io.echo_protection_enabled = new_cfg.echo_protection_enabled

    def set_provider_mode(self, mode: ProviderMode) -> None:
        if self.config.provider == mode:
            return
        if self.audio_io.mic_active or self._is_task_running():
            self.emergency_stop()
        self.config.provider = mode
        self.config.save()
        L = self.config.ui_language
        labels = {
            ProviderMode.GEMINI_LIVE: tr("mode_label_live", L),
            ProviderMode.GEMINI_LIVE_CHAT: tr("mode_label_chat", L),
            ProviderMode.GEMINI_VISION: tr("mode_label_vision", L),
            ProviderMode.TURKISH_HYBRID: tr(
                "mode_label_hybrid",
                L,
                planner=self.config.turkish_planner_model,
                vlm=self.config.local_model,
            ),
            ProviderMode.LOCAL_VLM: tr("mode_label_local", L, model=self.config.local_model),
        }
        self.transcript_added.emit(
            "system",
            tr("mode_changed", L, label=labels.get(mode, mode.value)),
        )

    def _is_task_running(self) -> bool:
        return self._active_task is not None and not self._active_task.done()

    # ------------------------------------------------------------------
    # Microphone & Voice Control
    # ------------------------------------------------------------------
    def toggle_microphone(self) -> None:
        if self.audio_io.mic_active:
            self.stop_voice()
        else:
            self.start_voice()

    def start_voice(self) -> None:
        L = self.config.ui_language
        if self.config.provider in (ProviderMode.GEMINI_LIVE, ProviderMode.GEMINI_LIVE_CHAT):
            is_observer = self.config.provider == ProviderMode.GEMINI_LIVE_CHAT
            if not self.config.gemini_api_key.strip():
                self.error_occurred.emit(tr("err_live_api_key", L))
                return
            if not self.audio_io.start_microphone():
                return
            self.audio_io.start_speaker()
            self.mic_state_changed.emit(True)
            self._set_status(
                AgentStatus.CONNECTING,
                tr("status_chat_connecting" if is_observer else "status_live_connecting", L),
            )
            self._active_task = asyncio.run_coroutine_threadsafe(
                self._run_gemini_live_session(observer_only=is_observer), self._loop
            )
        else:
            # Offline Faster-Whisper VAD voice mode for Gemini Vision & Local Ollama/LM Studio!
            if not self.audio_io.start_microphone():
                return
            self.offline_voice.start()
            self.mic_state_changed.emit(True)
            self._set_status(
                AgentStatus.LISTENING,
                tr("status_offline_listening", L, model=self.config.whisper_model_size),
            )

    def stop_voice(self) -> None:
        self.audio_io.stop_microphone()
        self.offline_voice.stop()
        self.mic_state_changed.emit(False)
        if self._live_provider and self._live_provider.is_running:
            self._live_provider.request_stop()
        self.audio_io.stop_speaker()
        if not self._is_task_running():
            self._set_status(AgentStatus.IDLE, tr("status_ready", self.config.ui_language))

    def _on_mic_chunk(self, pcm_bytes: bytes, level: float) -> None:
        self.audio_level_changed.emit(level)
        if self.config.provider in (ProviderMode.GEMINI_LIVE, ProviderMode.GEMINI_LIVE_CHAT):
            if self._live_provider and self._live_provider.is_running:
                self._live_provider.push_mic_pcm(pcm_bytes)
        else:
            self.offline_voice.feed_pcm_chunk(pcm_bytes)

    def _on_offline_speech_text(self, text: str) -> None:
        """Called when Faster-Whisper finishes transcribing a spoken Turkish command."""
        self.submit_text_instruction(text)

    # ------------------------------------------------------------------
    # Text / Steering Submission
    # ------------------------------------------------------------------
    def submit_text_instruction(self, text: str) -> None:
        clean = text.strip()
        if not clean:
            return

        # 1. If Gemini Live WebSocket is open, steer it live!
        if self._live_provider and self._live_provider.is_running:
            self._live_provider.push_steering_text(clean)
            return

        # 2. If iterative Vision / Local VLM / Hybrid loop is mid-flight, inject real-time steering!
        if self._is_task_running():
            if self._vision_provider:
                self._vision_provider.push_steering_text(clean)
                return
            if self._local_provider:
                self._local_provider.push_steering_text(clean)
                return
            if self._hybrid_provider:
                self._hybrid_provider.push_steering_text(clean)
                return

        # 3. Start a new desktop execution task
        self.transcript_added.emit("user", clean)
        self.input_controller.reset_cancel()
        self._manual_paused = False

        if self.config.provider == ProviderMode.GEMINI_LIVE_CHAT:
            L = self.config.ui_language
            if not self.config.gemini_api_key.strip():
                self.error_occurred.emit(tr("err_chat_api_key", L))
                return
            self.audio_io.start_speaker()
            self._set_status(AgentStatus.CONNECTING, tr("status_chat_connecting", L))
            self._active_task = asyncio.run_coroutine_threadsafe(
                self._run_gemini_live_session(observer_only=True, initial_prompt=clean),
                self._loop,
            )
            return

        # Zero-latency Turkish fast command shortcut path (independent of active AI backend)
        if self.config.fast_turkish_router_enabled:
            fast_actions = TurkishFastRouter.match_fast_command(clean)
            if fast_actions:
                self._active_task = asyncio.run_coroutine_threadsafe(
                    self._run_fast_turkish_actions(fast_actions), self._loop
                )
                return

        if self.config.provider == ProviderMode.TURKISH_HYBRID:
            self._active_task = asyncio.run_coroutine_threadsafe(
                self._run_turkish_hybrid_task(clean), self._loop
            )
        elif self.config.provider == ProviderMode.LOCAL_VLM:
            self._active_task = asyncio.run_coroutine_threadsafe(
                self._run_local_vlm_task(clean), self._loop
            )
        else:
            # Both GEMINI_VISION and text-only GEMINI_LIVE (when mic is off) run ultra-fast GeminiVision loop
            self._active_task = asyncio.run_coroutine_threadsafe(
                self._run_gemini_vision_task(clean), self._loop
            )

    # ------------------------------------------------------------------
    # Pause / Resume / Human Takeover / Confirmation / Emergency Stop
    # ------------------------------------------------------------------
    def toggle_pause(self) -> None:
        if self._status in (AgentStatus.PAUSED, AgentStatus.HUMAN_TAKEOVER):
            self.resume_execution()
        elif self._is_task_running() or (self._live_provider and self._live_provider.is_running):
            self._manual_paused = True
            self.input_controller.cancel_current()
            self._set_status(AgentStatus.PAUSED, tr("status_paused_detail", self.config.ui_language))

    def resume_execution(self) -> None:
        self._manual_paused = False
        self.safety_monitor.clear_takeover()
        self.input_controller.reset_cancel()
        if self._takeover_resume_event is not None:
            self._loop.call_soon_threadsafe(self._takeover_resume_event.set)
        next_status = AgentStatus.LISTENING if self.audio_io.mic_active else AgentStatus.ACTING
        self._set_status(next_status, tr("status_resuming", self.config.ui_language))

    def resolve_confirmation(self, approved: bool) -> None:
        if self._confirm_future is not None and not self._confirm_future.done():
            self._loop.call_soon_threadsafe(self._confirm_future.set_result, approved)

    def emergency_stop(self) -> None:
        """Immediate kill-switch (Double-Esc or Stop button)."""
        self.input_controller.cancel_current()
        self.safety_monitor.set_agent_executing(False)
        self.audio_io.flush_speaker()
        self.local_tts.stop_current()

        if self._live_provider:
            self._live_provider.request_stop()
        if self._vision_provider:
            self._vision_provider.request_stop()
        if self._local_provider:
            self._local_provider.request_stop()
        if self._hybrid_provider:
            self._hybrid_provider.request_stop()
        if self._confirm_future and not self._confirm_future.done():
            self._loop.call_soon_threadsafe(self._confirm_future.set_result, False)
        if self._takeover_resume_event:
            self._loop.call_soon_threadsafe(self._takeover_resume_event.set)
        if self._active_task and not self._active_task.done():
            self._active_task.cancel()

        if self.audio_io.mic_active:
            self.audio_io.stop_microphone()
            self.offline_voice.stop()
            self.mic_state_changed.emit(False)
        self.audio_io.stop_speaker()

        self.annotations_cleared.emit()
        self._manual_paused = False
        self._set_status(AgentStatus.IDLE, tr("status_stopped", self.config.ui_language))

    def _handle_human_takeover(self) -> None:
        self.input_controller.cancel_current()
        self._set_status(
            AgentStatus.HUMAN_TAKEOVER,
            tr("status_takeover_detail", self.config.ui_language),
        )

    def _handle_human_resume(self) -> None:
        if not self._manual_paused:
            self.input_controller.reset_cancel()
            if self._takeover_resume_event is not None:
                self._loop.call_soon_threadsafe(self._takeover_resume_event.set)
            self._set_status(AgentStatus.ACTING, tr("status_takeover_resumed", self.config.ui_language))

    # ------------------------------------------------------------------
    # Provider Execution Coroutines
    # ------------------------------------------------------------------
    async def _run_gemini_live_session(
        self,
        observer_only: bool = False,
        initial_prompt: Optional[str] = None,
    ) -> None:
        self._takeover_resume_event = asyncio.Event()
        self._takeover_resume_event.set()

        self._live_provider = GeminiLiveProvider(
            config=self.config,
            capturer=self.capturer,
            on_action=self._execute_action_pipeline,
            on_audio_out=self.audio_io.enqueue_speaker_pcm,
            on_interrupted=self.audio_io.flush_speaker,
            on_transcript=lambda role, txt: self.transcript_added.emit(role, txt),
            on_error=lambda err: self.error_occurred.emit(err),
            on_status=lambda detail: self._set_status(AgentStatus.LISTENING, detail),
            on_turn_complete=self.audio_io.release_prebuffer,
            observer_only=observer_only,
        )
        L = self.config.ui_language
        if observer_only:
            initial_live_detail = tr(
                "live_chat_max_perf" if self.config.live_max_performance_mode else "live_chat_active", L
            )
        elif self.config.live_max_performance_mode:
            initial_live_detail = tr("live_max_perf_active", L)
        else:
            initial_live_detail = tr("live_active", L)
        self._set_status(AgentStatus.LISTENING, initial_live_detail)
        try:
            await self._live_provider.run_session(initial_prompt=initial_prompt)
        except Exception as exc:
            err_msg = tr("err_live_unexpected", L, err=exc)
            self._set_status(AgentStatus.ERROR, err_msg)
            self.error_occurred.emit(err_msg)
        finally:
            self._live_provider = None
            self.safety_monitor.set_agent_executing(False)
            if self.audio_io.mic_active:
                self.audio_io.stop_microphone()
                self.mic_state_changed.emit(False)
            self.audio_io.stop_speaker()
            if self._status != AgentStatus.ERROR:
                self._set_status(AgentStatus.IDLE, tr("status_ready", L))

    async def _run_gemini_vision_task(self, instruction: str) -> None:
        self._takeover_resume_event = asyncio.Event()
        self._takeover_resume_event.set()

        def _on_tr(role: str, txt: str) -> None:
            self.transcript_added.emit(role, txt)
            if role == "assistant" and self.audio_io.mic_active:
                self.local_tts.speak(txt)

        self._vision_provider = GeminiVisionProvider(
            config=self.config,
            capturer=self.capturer,
            on_action=self._execute_action_pipeline,
            on_transcript=_on_tr,
            on_error=lambda err: self.error_occurred.emit(err),
            on_status=lambda detail: self._set_status(AgentStatus.THINKING, detail),
        )
        L = self.config.ui_language
        saver_tag = tr("vision_saver_tag", L) if self.config.request_saver_mode else ""
        self._set_status(
            AgentStatus.THINKING,
            tr("vision_thinking", L, model=self.config.gemini_vision_model, tag=saver_tag),
        )
        try:
            await self._vision_provider.run_task(instruction)
        except Exception as exc:
            err_msg = tr("err_vision_unexpected", L, err=exc)
            self._set_status(AgentStatus.ERROR, err_msg)
            self.error_occurred.emit(err_msg)
        finally:
            self._vision_provider = None
            self.safety_monitor.set_agent_executing(False)
            if self._status != AgentStatus.ERROR:
                if self.audio_io.mic_active:
                    self._set_status(AgentStatus.LISTENING, tr("status_offline_listening_short", L))
                else:
                    self._set_status(AgentStatus.IDLE, tr("status_ready", L))

    async def _run_local_vlm_task(self, instruction: str) -> None:
        self._takeover_resume_event = asyncio.Event()
        self._takeover_resume_event.set()

        def _on_tr(role: str, txt: str) -> None:
            self.transcript_added.emit(role, txt)
            if role == "assistant" and self.audio_io.mic_active:
                self.local_tts.speak(txt)

        self._local_provider = LocalVLMProvider(
            config=self.config,
            capturer=self.capturer,
            on_action=self._execute_action_pipeline,
            on_transcript=_on_tr,
            on_error=lambda err: self.error_occurred.emit(err),
        )
        L = self.config.ui_language
        saver_tag = tr("vision_saver_tag", L) if self.config.request_saver_mode else ""
        self._set_status(
            AgentStatus.THINKING,
            tr("local_thinking", L, model=self.config.local_model, tag=saver_tag),
        )
        try:
            await self._local_provider.run_task(instruction)
        except Exception as exc:
            err_msg = tr("err_local_unexpected", L, err=exc)
            self._set_status(AgentStatus.ERROR, err_msg)
            self.error_occurred.emit(err_msg)
        finally:
            self._local_provider = None
            self.safety_monitor.set_agent_executing(False)
            if self._status != AgentStatus.ERROR:
                if self.audio_io.mic_active:
                    self._set_status(AgentStatus.LISTENING, tr("status_offline_listening_short", L))
                else:
                    self._set_status(AgentStatus.IDLE, tr("status_ready", L))

    async def _run_turkish_hybrid_task(self, instruction: str) -> None:
        self._takeover_resume_event = asyncio.Event()
        self._takeover_resume_event.set()

        def _on_tr(role: str, txt: str) -> None:
            self.transcript_added.emit(role, txt)
            if role == "assistant" and self.audio_io.mic_active:
                self.local_tts.speak(txt)

        self._hybrid_provider = TurkishHybridProvider(
            config=self.config,
            capturer=self.capturer,
            on_action=self._execute_action_pipeline,
            on_transcript=_on_tr,
            on_error=lambda err: self.error_occurred.emit(err),
        )
        L = self.config.ui_language
        self._set_status(
            AgentStatus.THINKING,
            tr("hybrid_thinking", L, model=self.config.turkish_planner_model),
        )
        try:
            await self._hybrid_provider.run_task(instruction)
        except Exception as exc:
            err_msg = tr("err_hybrid_unexpected", L, err=exc)
            self._set_status(AgentStatus.ERROR, err_msg)
            self.error_occurred.emit(err_msg)
        finally:
            self._hybrid_provider = None
            self.safety_monitor.set_agent_executing(False)
            if self._status != AgentStatus.ERROR:
                if self.audio_io.mic_active:
                    self._set_status(AgentStatus.LISTENING, tr("status_offline_listening_short", L))
                else:
                    self._set_status(AgentStatus.IDLE, tr("status_ready", L))

    async def _run_fast_turkish_actions(self, actions: list[DesktopAction]) -> None:
        self._takeover_resume_event = asyncio.Event()
        self._takeover_resume_event.set()
        L = self.config.ui_language
        try:
            for action in actions:
                self.transcript_added.emit(
                    "system",
                    f"{tr('fast_cmd_prefix', L)} {action.summary(L)}",
                )
                res = await self._execute_action_pipeline(action)
                if res.get("status") == "cancelled":
                    break
        finally:
            self.safety_monitor.set_agent_executing(False)
            if self.audio_io.mic_active:
                self._set_status(AgentStatus.LISTENING, tr("status_offline_listening_short", L))
            else:
                self._set_status(AgentStatus.IDLE, tr("status_ready", L))

    async def _execute_action_pipeline(self, action: DesktopAction) -> dict[str, Any]:
        """Unified execution pipeline: Takeover Pause -> Confirmation Guard -> Screen Overlay -> OS Input."""
        # 1. Wait if user manually paused or physically took over the mouse
        while self._manual_paused or self.safety_monitor.in_takeover:
            if self._takeover_resume_event is None:
                self._takeover_resume_event = asyncio.Event()
            self._takeover_resume_event.clear()
            await self._takeover_resume_event.wait()

        L = self.config.ui_language
        # 2. Destructive / Risky Action Confirmation Gate
        if self.config.confirm_destructive_actions and contains_risky_intent(action):
            self._confirm_future = self._loop.create_future()
            act_sum = action.summary(L)
            self._set_status(
                AgentStatus.WAITING_CONFIRMATION,
                tr("status_confirm_detail", L, summary=act_sum),
            )
            self.confirmation_requested.emit(action)
            approved = await self._confirm_future
            self._confirm_future = None
            if not approved:
                self.action_logged.emit(tr("action_cancelled", L, summary=act_sum))
                return {"status": "cancelled", "reason": tr("action_cancelled_reason", L)}

        bounds: MonitorBounds = self.capturer.last_bounds

        # 3. Emit transparent screen annotations (ripples, boxes, drag arrows)
        if self.config.annotations_enabled:
            self._emit_overlay_for_action(action, bounds)

        # 4. Handle terminal / meta actions
        if action.action == ActionType.CLEAR_ANNOTATIONS:
            self.annotations_cleared.emit()
            self.action_logged.emit(action.summary(L))
            return {"status": "ok"}

        if action.action == ActionType.ANNOTATE:
            self.action_logged.emit(action.summary(L))
            return {"status": "ok"}

        if action.action == ActionType.ASK_USER:
            msg = action.text or tr("ask_user_default", L)
            self.transcript_added.emit("assistant", f"❓ {msg}")
            if self.audio_io.mic_active and self.config.provider not in (
                ProviderMode.GEMINI_LIVE,
                ProviderMode.GEMINI_LIVE_CHAT,
            ):
                self.local_tts.speak(msg)
            self.action_logged.emit(action.summary(L))
            return {"status": "waiting_for_user", "question": msg}

        if action.action == ActionType.DONE:
            summary = action.text or tr("done_default", L)
            self.action_logged.emit(f"✅ {summary}")
            return {"status": "completed", "summary": summary}

        # 5. Execute physical mouse/keyboard action
        self._set_status(AgentStatus.ACTING, action.summary(L))
        self.safety_monitor.set_agent_executing(True)
        self.input_controller.reset_cancel()
        try:
            summary = await asyncio.to_thread(
                self.input_controller.execute, action, bounds
            )
            self.action_logged.emit(f"⚡ {action.summary(L)}")
            return {"status": "ok", "executed": summary}
        except ActionInterruptedError as interrupted:
            # If interrupted by human mouse takeover, wait cleanly until human releases mouse
            if self.safety_monitor.in_takeover:
                self.action_logged.emit(tr("action_takeover_wait", L))
                if self._takeover_resume_event is None:
                    self._takeover_resume_event = asyncio.Event()
                self._takeover_resume_event.clear()
                await self._takeover_resume_event.wait()
                return {
                    "status": "interrupted_by_user_mouse",
                    "note": tr("action_takeover_note", L),
                }
            return {"status": "cancelled", "reason": str(interrupted)}
        finally:
            if not self.safety_monitor.in_takeover:
                self.safety_monitor.set_agent_executing(False)
            if self._live_provider and self._live_provider.is_running:
                if self._live_provider.observer_only:
                    live_lbl = tr(
                        "live_chat_max_perf" if self.config.live_max_performance_mode else "live_chat_active",
                        L,
                    )
                elif self.config.live_max_performance_mode:
                    live_lbl = tr("live_max_perf_active", L)
                else:
                    live_lbl = tr("live_active_short", L)
                self._set_status(AgentStatus.LISTENING, live_lbl)

    def _emit_overlay_for_action(self, action: DesktopAction, bounds: MonitorBounds) -> None:
        if action.action in (
            ActionType.CLICK,
            ActionType.DOUBLE_CLICK,
            ActionType.RIGHT_CLICK,
        ) and action.x is not None and action.y is not None:
            px, py = action.resolve_primary_xy(bounds)
            color = (
                "#F59E0B"
                if action.action == ActionType.RIGHT_CLICK
                else "#A855F7"
                if action.action == ActionType.DOUBLE_CLICK
                else "#38BDF8"
            )
            self.annotation_requested.emit(
                ScreenAnnotation(
                    kind="ripple",
                    x=px,
                    y=py,
                    label=action.label or "",
                    color=color,
                    ttl_sec=1.6,
                )
            )
        elif action.action == ActionType.DRAG and action.x is not None and action.end_x is not None:
            sx, sy = action.resolve_primary_xy(bounds)
            ex, ey = action.resolve_end_xy(bounds)
            self.annotation_requested.emit(
                ScreenAnnotation(
                    kind="arrow",
                    x=sx,
                    y=sy,
                    end_x=ex,
                    end_y=ey,
                    label=action.label or "Sürükle",
                    color="#22D3EE",
                    ttl_sec=2.2,
                )
            )
        elif action.action == ActionType.ANNOTATE and action.x is not None and action.y is not None:
            px, py = action.resolve_primary_xy(bounds)
            bw, bh = action.resolve_box_size(bounds)
            self.annotation_requested.emit(
                ScreenAnnotation(
                    kind="box",
                    x=px,
                    y=py,
                    width=bw,
                    height=bh,
                    label=action.label or action.thought or "",
                    color=action.color or "#38BDF8",
                    ttl_sec=4.0,
                )
            )
