import asyncio
import json
import logging
import time
from datetime import date
from decimal import Decimal
from uuid import UUID

import pytest

from dead_air import GuardedClientTools, ToolError, keep_call_alive


def ask(handler, *, is_async=False, timeout=1.0):
    """Run one tool the way the SDK does and return the message it would send."""

    async def main():
        tools = GuardedClientTools(asyncio.get_running_loop(), timeout=timeout)
        tools.register("tool", handler, is_async=is_async)
        tools.start()
        answer = asyncio.get_running_loop().create_future()
        tools.execute_tool("tool", {"tool_call_id": "c1"}, answer.set_result)
        try:
            return await asyncio.wait_for(answer, 5)
        finally:
            tools.stop()

    return asyncio.run(main())


@pytest.mark.parametrize(
    "value, text",
    [
        (0, "0"),
        (False, "false"),
        ([], "[]"),
        ({}, "{}"),
        ("", '""'),
        ("déjà vu", "déjà vu"),
        ({"city": "Tunis"}, '{"city": "Tunis"}'),
        (Decimal("0.10"), '"0.10"'),
        ([date(2027, 1, 4)], '["2027-01-04"]'),
        (UUID(int=1), '"00000000-0000-0000-0000-000000000001"'),
    ],
)
def test_the_agent_gets_the_value_the_tool_returned(value, text):
    answer = ask(lambda _: value)
    assert (answer["result"], answer["is_error"]) == (text, False)
    json.dumps(answer)


def test_a_tool_with_no_return_value_is_still_reported_as_done():
    assert ask(lambda _: None)["result"] == "Client tool: tool called successfully."


def test_an_object_that_cannot_be_encoded_is_an_error_and_its_repr_is_not_sent():
    class Account:
        def __repr__(self):
            return "Account(password='hunter2')"

    answer = ask(lambda _: {"account": Account()})
    assert (answer["result"], answer["is_error"]) == ("The tool failed.", True)


def test_a_private_error_is_logged_but_not_sent(caplog):
    def handler(_):
        raise RuntimeError("db.internal refused user billing")

    with caplog.at_level(logging.ERROR, "dead_air"):
        answer = ask(handler)
    assert (answer["result"], answer["is_error"]) == ("The tool failed.", True)
    assert "db.internal" in caplog.text


def test_a_tool_error_is_sent_as_written():
    def handler(_):
        raise ToolError("That card was declined.")

    assert ask(handler)["result"] == "That card was declined."


@pytest.mark.parametrize("is_async", [False, True])
def test_a_slow_tool_is_answered_at_the_limit(is_async):
    async def slow_async(_):
        await asyncio.sleep(0.8)

    start = time.monotonic()
    answer = ask(slow_async if is_async else lambda _: time.sleep(0.8), is_async=is_async, timeout=0.1)
    assert answer["is_error"] and "may still complete" in answer["result"]
    # asyncio.run waits for the sync tool's thread, so only the async case returns early.
    assert not is_async or time.monotonic() - start < 0.7


def test_a_timeout_inside_the_tool_is_not_reported_as_our_limit():
    def handler(_):
        raise TimeoutError("upstream")

    assert ask(handler)["result"] == "The tool failed."


def test_an_unknown_tool_is_refused():
    async def main():
        await GuardedClientTools(asyncio.get_running_loop()).handle("missing", {})

    with pytest.raises(ToolError):
        asyncio.run(main())


def test_the_limit_must_be_positive():
    with pytest.raises(ValueError):
        GuardedClientTools(timeout=0)


def test_callbacks_log_exceptions_and_pass_arguments(caplog):
    seen = []

    def broken(text):
        seen.append(text)
        raise RuntimeError("disk full")

    async def broken_async(text):
        broken(text)

    keep_call_alive(broken)("a")
    asyncio.run(keep_call_alive(broken_async)("b"))
    assert seen == ["a", "b"]
    assert len(caplog.records) == 2 and "disk full" in caplog.text


def test_a_callback_can_still_stop_the_program():
    def stop():
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        keep_call_alive(stop)()
