"""Tests of the changes C1 to C4 and of how each one changes the mission."""

from __future__ import annotations

from typing import Any

import pytest
from adapt_data import SMALL_PLAN
from pydantic import ValidationError

from arch_plan_adaptation.trigger import ChangeEvent, ChangeType, changed_mission


def by_id(items: list[dict[str, Any]], item_id: str) -> dict[str, Any]:
    """The entry with id ``item_id``."""
    return next(item for item in items if item["id"] == item_id)


def event(change_type: ChangeType, **values: Any) -> ChangeEvent:
    """A change at minute 3."""
    return ChangeEvent(change_type=change_type, time_of_change=3, description="x", plan=SMALL_PLAN, **values)


def test_codes() -> None:
    assert [c.code for c in ChangeType] == ["C1", "C2", "C3", "C4"]


def test_task_failure_keeps_the_mission(small_mission: dict[str, Any]) -> None:
    mission = changed_mission(small_mission, event(ChangeType.TASK_FAILURE, failed_task="harvest_r2"))
    assert mission == small_mission and mission is not small_mission


def test_new_minimum_probabilities(small_mission: dict[str, Any]) -> None:
    c2 = changed_mission(small_mission, event(ChangeType.MIN_SUCCESS_PROBABILITY, new_mission_probability_of_success=0.8))
    c3 = changed_mission(small_mission, event(ChangeType.MIN_ASSIGNMENT_PROBABILITY, new_min_assignment_probability=0.7))
    assert c2["constraints"]["mission_probability_of_success"] == 0.8
    assert c3["constraints"]["min_assignment_probability"] == 0.7
    assert small_mission["constraints"]["mission_probability_of_success"] == 0.9


def test_new_agent_probability_gets_its_own_task_type(small_mission: dict[str, Any]) -> None:
    """Both rows are harvests: only harvest_r2 of human1 changes."""
    change = event(ChangeType.AGENT_TASK_PROBABILITY, agent="human1", task="harvest_r2", new_probability_of_success=0.7)
    mission = changed_mission(small_mission, change)
    assert by_id(mission["tasks"], "harvest_r2")["task_type"] == "harvest_harvest_r2"
    human = by_id(mission["agents"], "human1")
    assert by_id(human["tasks"], "harvest_harvest_r2")["probability_of_success"] == 0.7
    assert by_id(human["tasks"], "harvest")["probability_of_success"] == 0.98


def test_new_agent_probability_of_an_unknown_agent(small_mission: dict[str, Any]) -> None:
    change = event(ChangeType.AGENT_TASK_PROBABILITY, agent="nobody", task="harvest_r2", new_probability_of_success=0.7)
    with pytest.raises(ValueError, match="no agent 'nobody'"):
        changed_mission(small_mission, change)


@pytest.mark.parametrize(
    ("change_type", "missing"),
    [
        (ChangeType.TASK_FAILURE, "failed_task"),
        (ChangeType.MIN_SUCCESS_PROBABILITY, "new_mission_probability_of_success"),
        (ChangeType.MIN_ASSIGNMENT_PROBABILITY, "new_min_assignment_probability"),
        (ChangeType.AGENT_TASK_PROBABILITY, "agent, task, new_probability_of_success"),
    ],
)
def test_each_change_needs_its_values(change_type: ChangeType, missing: str) -> None:
    with pytest.raises(ValidationError, match=missing):
        event(change_type)


def test_probabilities_are_between_0_and_1() -> None:
    with pytest.raises(ValidationError):
        event(ChangeType.MIN_SUCCESS_PROBABILITY, new_mission_probability_of_success=1.2)


def test_task_failure_needs_the_plan() -> None:
    with pytest.raises(ValidationError, match="plan"):
        ChangeEvent(change_type=ChangeType.TASK_FAILURE, time_of_change=3, description="x", failed_task="t1")


def test_unknown_type() -> None:
    with pytest.raises(ValidationError):
        ChangeEvent(change_type="weather", time_of_change=3, description="x")
