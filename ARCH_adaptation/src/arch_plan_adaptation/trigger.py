"""The changes that can happen at runtime (C1 to C4), and how each one changes the mission.

A change is a ``ChangeEvent``. ``changed_mission`` writes its new values into a copy of the
mission JSON; it does not decide how to adapt (see ``core.decisions``):

* C1, task failure: the mission does not change (the failure is counted from the manifest);
* C2: ``constraints.mission_probability_of_success`` gets the new value;
* C3: ``constraints.min_assignment_probability`` gets the new value;
* C4: the ``probability_of_success`` of one agent for one task gets the new value.
"""

from __future__ import annotations

import copy
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, model_validator

from arch_plan_adaptation.core.remaining_mission import with_probability

Mission = dict[str, Any]


class ChangeType(StrEnum):
    """The kinds of change that can be adapted to; ``code`` gives their short name (C1 to C4)."""

    TASK_FAILURE = "task_failure"
    """C1: a task failed."""
    MIN_SUCCESS_PROBABILITY = "min_success_probability"
    """C2: the minimum probability of mission success changed."""
    MIN_ASSIGNMENT_PROBABILITY = "min_assignment_probability"
    """C3: the minimum assignment probability changed."""
    AGENT_TASK_PROBABILITY = "agent_task_probability"
    """C4: an agent's probability to complete a task changed."""

    @property
    def code(self) -> str:
        """``C1`` to ``C4``."""
        return CHANGE_CODES[self]


CHANGE_CODES: dict[ChangeType, str] = {
    ChangeType.TASK_FAILURE: "C1",
    ChangeType.MIN_SUCCESS_PROBABILITY: "C2",
    ChangeType.MIN_ASSIGNMENT_PROBABILITY: "C3",
    ChangeType.AGENT_TASK_PROBABILITY: "C4",
}

REQUIRED_FIELDS: dict[ChangeType, tuple[str, ...]] = {
    ChangeType.TASK_FAILURE: ("failed_task",),
    ChangeType.MIN_SUCCESS_PROBABILITY: ("new_mission_probability_of_success",),
    ChangeType.MIN_ASSIGNMENT_PROBABILITY: ("new_min_assignment_probability",),
    ChangeType.AGENT_TASK_PROBABILITY: ("agent", "task", "new_probability_of_success"),
}
"""Fields each kind of change needs."""


class ChangeValues(BaseModel):
    """The new values a change brings; which ones are needed depends on its type (``REQUIRED_FIELDS``)."""

    failed_task: str | None = Field(default=None, min_length=1, description="C1: id of the task that failed.")
    new_mission_probability_of_success: float | None = Field(
        default=None, ge=0, le=1, description="C2: new minimum probability of mission success."
    )
    new_min_assignment_probability: float | None = Field(
        default=None, ge=0, le=1, description="C3: new minimum probability for an agent to be assigned a task."
    )
    agent: str | None = Field(default=None, min_length=1, description="C4: the agent whose probability changed.")
    task: str | None = Field(default=None, min_length=1, description="C4: the task whose probability changed.")
    new_probability_of_success: float | None = Field(
        default=None, ge=0, le=1, description="C4: new probability of the agent to complete the task."
    )

    def missing_for(self, change_type: ChangeType) -> list[str]:
        """Fields ``change_type`` needs that are not given."""
        return [name for name in REQUIRED_FIELDS[change_type] if getattr(self, name) is None]

    def given_for(self, change_type: ChangeType) -> dict[str, Any]:
        """The values of the fields ``change_type`` needs."""
        return {name: getattr(self, name) for name in REQUIRED_FIELDS[change_type]}


class ChangeEvent(ChangeValues):
    """A change that happened while a plan was being executed."""

    model_config = ConfigDict(frozen=True)

    change_type: ChangeType = Field(description="Kind of change (C1 to C4).")
    time_of_change: float = Field(ge=0, description="Minutes since the start of the mission.")
    description: str = Field(min_length=1, description="What changed, in words.")
    plan: str | None = Field(default=None, description="The plan being executed (plan.txt text).")

    @model_validator(mode="after")
    def _has_its_values(self) -> ChangeEvent:
        """A change comes with the values of its type; a task failure also with the plan being executed."""
        missing = self.missing_for(self.change_type)
        if missing:
            raise ValueError(f"change_type '{self.change_type.value}' needs {', '.join(missing)}")
        if self.change_type is ChangeType.TASK_FAILURE and self.plan is None:
            raise ValueError("A task failure needs the plan being executed")
        return self

    @property
    def code(self) -> str:
        """``C1`` to ``C4``."""
        return self.change_type.code

    @property
    def values(self) -> dict[str, Any]:
        """The new values of this change, by field name."""
        return self.given_for(self.change_type)


def changed_mission(mission: Mission, change: ChangeEvent) -> Mission:
    """A copy of ``mission`` with the new values of ``change``.

    Raises:
        ValueError: for C4, if the agent or the task does not exist, or the agent cannot do the task.
    """
    match change.change_type:
        case ChangeType.TASK_FAILURE:
            return copy.deepcopy(mission)
        case ChangeType.MIN_SUCCESS_PROBABILITY:
            return _with_constraint(mission, "mission_probability_of_success", change.new_mission_probability_of_success)
        case ChangeType.MIN_ASSIGNMENT_PROBABILITY:
            return _with_constraint(mission, "min_assignment_probability", change.new_min_assignment_probability)
        case ChangeType.AGENT_TASK_PROBABILITY:
            assert change.agent and change.task and change.new_probability_of_success is not None
            return with_probability(mission, change.agent, change.task, change.new_probability_of_success)
        case _:
            raise ValueError(f"Unsupported change type: {change.change_type!r}")


def _with_constraint(mission: Mission, name: str, value: float | None) -> Mission:
    """A copy of ``mission`` with ``constraints.<name> = value``."""
    result = copy.deepcopy(mission)
    result.setdefault("constraints", {})[name] = value
    return result
