"""Each scenario states what should happen before anything is run."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal

from .harness import Call, speech

ISSUES = "https://github.com/elevenlabs/elevenlabs-python"
NEXT = "Is there anything else?"
SECRET = "connection to db.internal failed for user billing"


def tool_call(name: str, **parameters: object) -> dict:
    return {
        "type": "client_tool_call",
        "client_tool_call": {
            "tool_name": name,
            "tool_call_id": "call_1",
            "parameters": parameters,
            "event_id": 2,
            "expects_response": True,
        },
    }


def said(text: str) -> dict:
    return {"type": "user_transcript", "user_transcription_event": {"user_transcript": text}}


def fail(message: str) -> Callable:
    def handler(_: object) -> None:
        raise RuntimeError(message)

    return handler


def answered(expected: str) -> Callable[[Call], bool]:
    """The agent got exactly one successful result, for the right call, with this text."""
    return lambda call: (
        [(r["tool_call_id"], r["result"], r["is_error"]) for r in call.tool_results()] == [("call_1", expected, False)]
    )


def told_of_failure(call: Call) -> bool:
    results = call.tool_results()
    return len(results) == 1 and results[0]["is_error"] and SECRET not in results[0]["result"]


def heard(*lines: str) -> Callable[[Call], bool]:
    return lambda call: call.heard == list(lines) and call.ended_early is None


@dataclass(frozen=True)
class Scenario:
    id: str
    title: str
    expected: str
    script: list
    check: Callable[[Call], bool]
    tools: dict = field(default_factory=dict)
    callbacks: dict = field(default_factory=dict)
    control: bool = False
    reported: str | None = None  # where the SDK's tracker or docs already cover it


SCENARIOS = [
    Scenario(
        "plain-turn",
        "An ordinary turn",
        "The caller hears both sentences.",
        [speech("Hello.", 1), said("Hi"), speech(NEXT, 2)],
        heard("Hello.", NEXT),
        control=True,
    ),
    Scenario(
        "text-result",
        "A tool returns text",
        "The agent gets that text.",
        [tool_call("balance")],
        answered("42.10 euros"),
        tools={"balance": lambda _: "42.10 euros"},
        control=True,
    ),
    Scenario(
        "old-audio",
        "Leftover audio after an interruption",
        "The caller does not hear the old sentence.",
        [{"type": "interruption", "interruption_event": {"event_id": 5}}, speech("Old sentence.", 4), speech(NEXT, 6)],
        heard(NEXT),
        control=True,
    ),
    Scenario(
        "decimal-date",
        "A tool returns a Decimal and a datetime",
        "The agent gets the values.",
        [tool_call("invoice")],
        answered('{"due": "2027-01-04T09:00:00", "total": "42.10"}'),
        tools={"invoice": lambda _: {"due": datetime(2027, 1, 4, 9), "total": Decimal("42.10")}},
    ),
    Scenario(
        "zero",
        "A tool returns 0",
        "The agent gets 0.",
        [tool_call("seats_left")],
        answered("0"),
        tools={"seats_left": lambda _: 0},
        reported=f"{ISSUES}/pull/883",
    ),
    Scenario(
        "empty-list",
        "A tool finds nothing and returns []",
        "The agent gets an empty list.",
        [tool_call("find_bookings")],
        answered("[]"),
        tools={"find_bookings": lambda _: []},
        reported=f"{ISSUES}/pull/883",
    ),
    Scenario(
        "private-error",
        "A tool fails with a private message",
        "The agent learns it failed, without the message.",
        [tool_call("refund")],
        told_of_failure,
        tools={"refund": fail(SECRET)},
        reported="https://elevenlabs.io/docs/eleven-agents/customization/tools/client-tools",
    ),
    Scenario(
        "stuck-tool",
        "A tool never finishes",
        "The agent is told within the time limit.",
        [tool_call("lookup")],
        told_of_failure,
        tools={"lookup": lambda _: time.sleep(1.2)},
    ),
    Scenario(
        "callback-error",
        "The app's transcript handler raises",
        "The call continues.",
        [speech("Hello.", 1), said("Hi"), speech(NEXT, 2)],
        heard("Hello.", NEXT),
        callbacks={"callback_user_transcript": fail("disk full")},
    ),
    Scenario(
        "id-parameter",
        "A tool has a parameter named tool_call_id",
        "The answer goes to the right call.",
        [tool_call("transcript", tool_call_id="phone-77")],
        answered("found"),
        tools={"transcript": lambda _: "found"},
    ),
    Scenario(
        "ping",
        "A ping without the optional ping_ms",
        "The call continues.",
        [{"type": "ping", "ping_event": {"event_id": 1}}, speech(NEXT, 2)],
        heard(NEXT),
        callbacks={"callback_latency_measurement": lambda _: None},
        reported=f"{ISSUES}/pull/895",
    ),
    Scenario(
        "same-id",
        "A reply shares its id with the interruption before it",
        "The caller hears the reply.",
        [{"type": "interruption", "interruption_event": {"event_id": 87}}, speech("I see a red cup.", 87)],
        heard("I see a red cup."),
        reported=f"{ISSUES}/issues/829",
    ),
    Scenario(
        "null-frame",
        "A frame that is valid JSON but not an object",
        "The call continues.",
        ["null", speech(NEXT, 2)],
        heard(NEXT),
    ),
]
