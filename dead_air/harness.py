"""A local stand-in for the agent server, and a real SDK client connected to it."""

import asyncio
import base64
import json
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from elevenlabs.client import AsyncElevenLabs, ElevenLabs
from elevenlabs.conversational_ai.conversation import (
    AsyncAudioInterface,
    AsyncConversation,
    AudioInterface,
    ClientTools,
    Conversation,
)
from websockets.exceptions import ConnectionClosed
from websockets.sync.server import serve

from .guard import GuardedClientTools, keep_call_alive

STEP = 0.05  # seconds between two server messages
METADATA = {
    "type": "conversation_initiation_metadata",
    "conversation_initiation_metadata_event": {
        "conversation_id": "conv_local",
        "agent_output_audio_format": "pcm_16000",
        "user_input_audio_format": "pcm_16000",
    },
}


@dataclass
class Call:
    """What happened in one call. `trace` holds (seconds, who, kind, detail)."""

    trace: list = field(default_factory=list)
    replies: list = field(default_factory=list)
    heard: list = field(default_factory=list)
    transcripts: list = field(default_factory=list)
    ended_early: str | None = None
    _start: float = field(default_factory=time.monotonic)

    def note(self, who: str, kind: str, detail: str = "") -> None:
        self.trace.append((round(time.monotonic() - self._start, 2), who, kind, detail))

    def tool_results(self) -> list:
        return [r for r in self.replies if r.get("type") == "client_tool_result"]


def speech(text: str, event_id: int) -> dict:
    """An audio event. The harness carries readable text where a real server sends sound."""
    return {
        "type": "audio",
        "audio_event": {"event_id": event_id, "audio_base_64": base64.b64encode(text.encode()).decode()},
    }


def play(
    script: list,
    *,
    tools: dict | None = None,
    callbacks: dict | None = None,
    guarded: bool = False,
    share_loop: bool = False,
    use_async: bool = False,
    loop_factory: Callable | None = asyncio.SelectorEventLoop,
    hold: float = 0.6,
) -> Call:
    """Run one scripted call through the SDK and return what each side saw.

    Async calls use a selector loop by default, because the SDK can freeze on Windows' default loop
    after a tool call. `dead_air.freeze` measures that separately with loop_factory=None.
    `share_loop` gives plain ClientTools the conversation's loop, which GuardedClientTools always gets here.
    """
    call = Call()
    finished = threading.Event()

    def agent(ws: Any) -> None:
        def listen() -> None:
            try:
                for raw in ws:
                    message = json.loads(raw)
                    if message.get("type") == "conversation_initiation_client_data":
                        continue
                    call.replies.append(message)
                    call.note("app", *_describe(message))
            except ConnectionClosed:
                pass

        threading.Thread(target=listen, daemon=True).start()
        try:
            ws.send(json.dumps(METADATA))
            for message in script:
                time.sleep(STEP)
                call.note("agent", *_describe(message))
                ws.send(message if isinstance(message, str) else json.dumps(message))
            time.sleep(hold)
        except ConnectionClosed:
            pass
        finished.set()

    def on_disconnect(details: Any) -> None:
        if details.reason != "user" and not finished.is_set():
            call.ended_early = details.message or details.reason
            call.note("app", "call ended", call.ended_early)

    def hear(audio: bytes) -> None:
        call.heard.append(audio.decode())
        call.note("caller", "hears", audio.decode())

    def make_tools(loop: asyncio.AbstractEventLoop | None = None) -> ClientTools:
        client_tools = GuardedClientTools(loop, timeout=0.3) if guarded else ClientTools(loop if share_loop else None)
        for name, handler in (tools or {}).items():
            client_tools.register(name, handler)
        return client_tools

    wrap: Callable = keep_call_alive if guarded else (lambda callback: callback)
    callbacks = {"callback_user_transcript": call.transcripts.append, **(callbacks or {})}

    with serve(agent, "127.0.0.1", 0) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.socket.getsockname()[1]}"
        if use_async:
            with asyncio.Runner(loop_factory=loop_factory) as runner:
                runner.run(_async_call(url, make_tools, callbacks, wrap, hear, on_disconnect, finished))
        else:
            conversation = Conversation(
                ElevenLabs(api_key="local", base_url=url),
                "agent_local",
                requires_auth=False,
                client_tools=make_tools(),
                audio_interface=_Speaker(hear),
                callback_disconnect=on_disconnect,
                **{name: wrap(callback) for name, callback in callbacks.items()},
            )
            conversation.start_session()
            finished.wait(10)
            conversation.end_session()
            conversation.wait_for_session_end()
        server.shutdown()
    return call


async def _async_call(
    url: str,
    make_tools: Callable,
    callbacks: dict,
    wrap: Callable,
    hear: Callable,
    on_disconnect: Callable,
    finished: threading.Event,
) -> None:
    def to_async(callback: Callable) -> Callable:
        async def run(*args: Any) -> None:
            callback(*args)

        return run

    async def disconnect(details: Any) -> None:
        on_disconnect(details)

    conversation = AsyncConversation(
        AsyncElevenLabs(api_key="local", base_url=url),  # type: ignore[arg-type]
        "agent_local",
        requires_auth=False,
        client_tools=make_tools(asyncio.get_running_loop()),
        audio_interface=_AsyncSpeaker(hear),
        callback_disconnect=disconnect,
        **{name: wrap(to_async(callback)) for name, callback in callbacks.items()},
    )
    await conversation.start_session()
    await asyncio.to_thread(finished.wait, 10)
    await conversation.end_session()
    await conversation.wait_for_session_end()


def _describe(message: Any) -> tuple:
    if isinstance(message, str):
        return "raw frame", message
    kind = message["type"]
    if kind == "audio":
        return "speaks", base64.b64decode(message["audio_event"]["audio_base_64"]).decode()
    if kind == "client_tool_call":
        tool_call = message["client_tool_call"]
        return f"calls a tool, id {tool_call['tool_call_id']}", tool_call["tool_name"]
    if kind == "client_tool_result":
        return f"answers id {message['tool_call_id']}", str(message["result"])
    if kind == "user_transcript":
        return "transcript", message["user_transcription_event"]["user_transcript"]
    return kind, ""


class _Speaker(AudioInterface):
    def __init__(self, hear: Callable) -> None:
        self.output = hear  # type: ignore[method-assign]

    def start(self, input_callback: Callable) -> None: ...
    def stop(self) -> None: ...
    def output(self, audio: bytes) -> None: ...
    def interrupt(self) -> None: ...


class _AsyncSpeaker(AsyncAudioInterface):
    def __init__(self, hear: Callable) -> None:
        self._hear = hear

    async def start(self, input_callback: Callable) -> None: ...
    async def stop(self) -> None: ...
    async def interrupt(self) -> None: ...

    async def output(self, audio: bytes) -> None:
        self._hear(audio)
