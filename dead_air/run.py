"""Run every scenario against the installed SDK, with and without the guard."""

import json
import logging
import sys
from importlib.metadata import version
from pathlib import Path

from .harness import play
from .scenarios import SCENARIOS, Scenario

RESULTS = Path(__file__).parent.parent / "docs" / "results.json"


def run(scenario: Scenario, *, guarded: bool, use_async: bool) -> dict:
    call = play(
        scenario.script, tools=scenario.tools, callbacks=scenario.callbacks, guarded=guarded, use_async=use_async
    )
    return {"ok": bool(scenario.check(call)), "trace": call.trace}


def main() -> None:
    logging.disable(logging.CRITICAL)  # the failures are the point; the table reports them
    rows = []
    print(f"elevenlabs {version('elevenlabs')}\n\n{'':47}{'SDK alone':>18}{'with guard':>18}")
    print(f"{'':47}{'sync':>9}{'async':>9}{'sync':>9}{'async':>9}")
    for scenario in SCENARIOS:
        runs = {
            f"{'guard' if guarded else 'sdk'}-{'async' if use_async else 'sync'}": run(
                scenario, guarded=guarded, use_async=use_async
            )
            for guarded in (False, True)
            for use_async in (False, True)
        }
        marks = "".join(f"{'ok' if result['ok'] else 'FAILS':>9}" for result in runs.values())
        print(f"{scenario.title[:46]:47}{marks}")
        rows.append(
            {
                "id": scenario.id,
                "title": scenario.title,
                "expected": scenario.expected,
                "control": scenario.control,
                "reported": scenario.reported,
                "runs": runs,
            }
        )
    if "--save" in sys.argv:
        RESULTS.write_text(
            json.dumps({"sdk": version("elevenlabs"), "scenarios": rows}, indent=1) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    main()
