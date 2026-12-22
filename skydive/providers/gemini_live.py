"""Gemini Multimodal Live API provider: real-time bidirectional voice + live screen video + instant tool calls."""

from __future__ import annotations

import asyncio
from typing import Any, Awaitable, Callable, Optional

from google import genai
from google.genai import types

from skydive.config import SkydiveConfig
from skydive.models.actions import DesktopAction
from skydive.providers.base import (
    build_desktop_system_prompt,
    get_gemini_desktop_tools,
    tool_call_to_desktop_action,
)
from skydive.vision.screen_capture import CapturedFrame, ScreenCapturer


class GeminiLiveProvider:
    """Persistent bidirectional WebSocket session streaming mic + screen to Gemini Live."""

    def __init__(
        self,
        config: SkydiveConfig,
        capturer: ScreenCapturer,
        on_action: Callable[[DesktopAction], Awaitable[dict[str, Any]]],
        on_audio_out: Callable[[bytes], None],
        on_interrupted: Callable[[], None],
        on_transcript: Callable[[str, str], None],  # (role: "user"|"assistant", text)
        on_error: Callable[[str], None],
    ) -> None:
        self.config = config
        self.capturer = capturer
        self.on_action = on_action
        self.on_audio_out = on_audio_out
        self.on_interrupted = on_interrupted
        self.on_transcript = on_transcript
        self.on_error = on_error

        self._session: Optional[Any] = None
        self._audio_in_queue: asyncio.Queue[bytes] = asyncio.Queue(maxsize=64)
        self._text_in_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=32)
        self._stop_event = asyncio.Event()
        self._running = False

    @property
    def is_running(self) -> bool:
        return self._running

    def push_mic_pcm(self, pcm_16khz_bytes: bytes) -> None:
        """Thread-safe non-blocking push of 16kHz 16-bit mono PCM audio from microphone."""
        if not self._running:
            return
        try:
            self._audio_in_queue.put_nowait(pcm_16khz_bytes)
        except asyncio.QueueFull:
            try:
                _ = self._audio_in_queue.get_nowait()
                self._audio_in_queue.put_nowait(pcm_16khz_bytes)
            except Exception:
                pass

    def push_steering_text(self, text: str) -> None:
        """Send mid-session typed instruction while Live session is active."""
        if not text.strip():
            return
        try:
            self._text_in_queue.put_nowait(text.strip())
        except asyncio.QueueFull:
            pass

    def request_stop(self) -> None:
        self._stop_event.set()

    async def run_session(self, initial_prompt: Optional[str] = None) -> None:
        """Connect to Gemini Live API and run concurrent audio, screen, and tool-call loops."""
        api_key = self.config.gemini_api_key.strip()
        if not api_key:
            self.on_error("Gemini API anahtarı eksik! Lütfen Ayarlar menüsünden API anahtarınızı girin.")
            return

        self._stop_event.clear()
        self._running = True

        client = genai.Client(
            api_key=api_key,
            http_options={"api_version": "v1beta"},
        )

        live_cfg = types.LiveConnectConfig(
            response_modalities=[types.Modality.AUDIO],
            system_instruction=types.Content(
                parts=[
                    types.Part.from_text(
                        text=build_desktop_system_prompt(self.config.custom_instructions)
                    )
                ]
            ),
            tools=get_gemini_desktop_tools(),
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(
                        voice_name=self.config.gemini_voice or "Aoede"
                    )
                )
            ),
            input_audio_transcription=types.AudioTranscriptionConfig(),
            output_audio_transcription=types.AudioTranscriptionConfig(),
            context_window_compression=types.ContextWindowCompressionConfig(
                sliding_window=types.SlidingWindow()
            ),
        )

        try:
            async with client.aio.live.connect(
                model=self.config.gemini_live_model,
                config=live_cfg,
            ) as session:
                self._session = session

                if initial_prompt and initial_prompt.strip():
                    self.push_steering_text(initial_prompt.strip())

                tasks = [
                    asyncio.create_task(self._audio_sender_loop(session)),
                    asyncio.create_task(self._screen_sender_loop(session)),
                    asyncio.create_task(self._text_sender_loop(session)),
                    asyncio.create_task(self._receiver_loop(session)),
                    asyncio.create_task(self._stop_watcher()),
                ]
                done, pending = await asyncio.wait(
                    tasks, return_when=asyncio.FIRST_COMPLETED
                )
                for p in pending:
                    p.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                for d in done:
                    exc = d.exception()
                    if exc and not isinstance(exc, asyncio.CancelledError):
                        self.on_error(f"Gemini Live oturum hatası: {exc}")
        except asyncio.CancelledError:
            pass
        except Exception as exc:
            self.on_error(f"Gemini Live bağlantı hatası: {exc}")
        finally:
            self._session = None
            self._running = False

    async def _stop_watcher(self) -> None:
        await self._stop_event.wait()

    async def _audio_sender_loop(self, session: Any) -> None:
        while not self._stop_event.is_set():
            pcm = await self._audio_in_queue.get()
            await session.send_realtime_input(
                audio=types.Blob(data=pcm, mime_type="audio/pcm;rate=16000")
            )

    async def _screen_sender_loop(self, session: Any) -> None:
        interval = 1.0 / max(0.3, min(5.0, self.config.live_screen_fps))
        last_sent_ts = 0.0
        while not self._stop_event.is_set():
            frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
            now = frame.timestamp
            # Stream immediately if screen visually changed, or every 2.0s as heartbeat
            if frame.diff_score >= 0.008 or (now - last_sent_ts) >= 2.0:
                await session.send_realtime_input(
                    video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
                )
                last_sent_ts = now
            await asyncio.sleep(interval)

    async def _text_sender_loop(self, session: Any) -> None:
        while not self._stop_event.is_set():
            text = await self._text_in_queue.get()
            # Always pair steering text with a fresh screenshot so model sees latest state
            frame: CapturedFrame = await asyncio.to_thread(self.capturer.capture)
            await session.send_realtime_input(
                video=types.Blob(data=frame.jpeg_bytes, mime_type="image/jpeg")
            )
            await session.send_realtime_input(text=text)
            self.on_transcript("user", text)

    async def _receiver_loop(self, session: Any) -> None:
        while not self._stop_event.is_set():
            async for response in session.receive():
                if self._stop_event.is_set():
                    return

                server_content = getattr(response, "server_content", None)
                if server_content is not None:
                    if getattr(server_content, "interrupted", False):
                        self.on_interrupted()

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
                                self.on_audio_out(inline.data)
                            elif getattr(part, "text", None):
                                self.on_transcript("assistant", part.text)

                tool_call = getattr(response, "tool_call", None)
                if tool_call and getattr(tool_call, "function_calls", None):
                    fn_responses: list[types.FunctionResponse] = []
                    for fc in tool_call.function_calls:
                        action = tool_call_to_desktop_action(fc.name, fc.args)
                        exec_result = await self.on_action(action)

                        # Stream fresh screen frame right after executing desktop action
                        fresh: CapturedFrame = await asyncio.to_thread(
                            self.capturer.capture
                        )
                        await session.send_realtime_input(
                            video=types.Blob(
                                data=fresh.jpeg_bytes, mime_type="image/jpeg"
                            )
                        )
                        fn_responses.append(
                            types.FunctionResponse(
                                id=fc.id,
                                name=fc.name,
                                response=exec_result,
                            )
                        )
                    if fn_responses:
                        await session.send_tool_response(
                            function_responses=fn_responses
                        )
