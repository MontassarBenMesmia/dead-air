"""The published table, checked. If an SDK release fixes a failure, this file says so."""

import pytest

from dead_air.run import run
from dead_air.scenarios import SCENARIOS

FIXED_BY_GUARD = {"decimal-date", "zero", "empty-list", "private-error", "stuck-tool", "callback-error"}


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_sdk_alone(scenario, use_async):
    assert run(scenario, guarded=False, use_async=use_async)["ok"] == scenario.control


@pytest.mark.parametrize("use_async", [False, True], ids=["sync", "async"])
@pytest.mark.parametrize("scenario", SCENARIOS, ids=lambda s: s.id)
def test_with_guard(scenario, use_async):
    expected = scenario.control or scenario.id in FIXED_BY_GUARD
    assert run(scenario, guarded=True, use_async=use_async)["ok"] == expected
