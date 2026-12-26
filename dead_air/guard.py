"""What an application can fix from its own side, using only the SDK's public API."""

import asyncio
import functools
import inspect
import json
import logging
from collections.abc import Callable
from datetime import date, datetime, time
from decimal import Decimal
from typing import Any
from uuid import UUID

from elevenlabs.conversational_ai.conversation import ClientTools

logger = logging.getLogger("dead_air")


class ToolError(Exception):
    """A tool failure whose message is safe for the agent to read to the caller."""


def _encode(value: Any) -> str:
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    # Anything else fails: str(object) could send internal details to the agent.
    raise TypeError(f"{type(value).__name__} cannot be sent to the agent")


class GuardedClientTools(ClientTools):
    """ClientTools that always answers the agent, with the real value or a safe error."""

    def __init__(self, loop: asyncio.AbstractEventLoop | None = None, *, timeout: float = 20) -> None:
        if timeout <= 0:
            raise ValueError("timeout must be positive")
        super().__init__(loop)
        self.timeout = timeout

    async def handle(self, tool_name: str, parameters: dict) -> Any:
        if not self.is_registered(tool_name):
            raise ToolError("This tool is not available.")
        # wait() instead of wait_for(): a TimeoutError raised by the tool itself is an ordinary failure.
        task = asyncio.ensure_future(super().handle(tool_name, parameters))
        done, _ = await asyncio.wait({task}, timeout=self.timeout)
        if not done:
            task.cancel()
            logger.error("Tool %s did not finish in %s s", tool_name, self.timeout)
            raise ToolError("The tool did not finish in time. It may still complete, so check before repeating it.")
        try:
            result = task.result()
            # None keeps the SDK's "called successfully" text. Other values become text, as the protocol
            # requires, so that 0, False and [] are not mistaken for "no result".
            if result is None or (isinstance(result, str) and result):
                return result
            return json.dumps(result, default=_encode, ensure_ascii=False)
        except ToolError:
            raise
        except Exception:
            logger.exception("Tool %s failed", tool_name)
            raise ToolError("The tool failed.") from None


def keep_call_alive(callback: Callable) -> Callable:
    """Log an exception from a conversation callback instead of letting it end the call."""
    if inspect.iscoroutinefunction(callback):

        @functools.wraps(callback)
        async def async_wrapper(*args: Any) -> None:
            try:
                await callback(*args)
            except Exception:
                logger.exception("Callback %s failed", getattr(callback, "__name__", callback))

        return async_wrapper

    @functools.wraps(callback)
    def wrapper(*args: Any) -> None:
        try:
            callback(*args)
        except Exception:
            logger.exception("Callback %s failed", getattr(callback, "__name__", callback))

    return wrapper
