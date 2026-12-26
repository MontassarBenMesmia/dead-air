"""Count how often a process freezes after one async call with one tool result.

Each trial is a separate process on the platform's default event loop, so a freeze cannot
affect the next trial. A process still running after LIMIT seconds counts as frozen.
"""

import json
import platform
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from importlib.metadata import version
from pathlib import Path
from typing import Any

LIMIT = 20
SETUPS: dict[str, dict[str, Any]] = {
    "sdk": {},
    "sdk with the conversation's loop": {"share_loop": True},
    "guard with the conversation's loop": {"guarded": True},
}
RESULTS = Path(__file__).parent.parent / "docs" / "freeze.json"


def trial(setup: str) -> str:
    try:
        child = subprocess.run([sys.executable, "-m", "dead_air.freeze", "child", setup], timeout=LIMIT, check=False)
    except subprocess.TimeoutExpired:
        return "frozen"
    return "finished" if child.returncode == 0 else "error"


def main(trials: int) -> None:
    counts = {}
    with ThreadPoolExecutor(4) as pool:
        for name in SETUPS:
            outcomes = list(pool.map(trial, [name] * trials))
            counts[name] = {outcome: outcomes.count(outcome) for outcome in ("finished", "frozen", "error")}
            print(name, counts[name], flush=True)
    if "--save" in sys.argv:
        details = {"sdk": version("elevenlabs"), "python": platform.python_version(), "system": platform.system()}
        RESULTS.write_text(
            json.dumps({**details, "limit_s": LIMIT, "counts": counts}, indent=1) + "\n", encoding="utf-8"
        )


if __name__ == "__main__":
    if sys.argv[1:2] == ["child"]:
        from .harness import play
        from .scenarios import SCENARIOS

        scenario = next(s for s in SCENARIOS if s.id == "text-result")
        call = play(scenario.script, tools=scenario.tools, use_async=True, loop_factory=None, **SETUPS[sys.argv[2]])
        sys.exit(0 if scenario.check(call) else 1)
    main(int(next((a for a in sys.argv[1:] if a.isdigit()), 100)))
