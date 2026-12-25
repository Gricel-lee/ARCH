"""Which Pareto solutions still comply after a change, and the front kept by A1.

The Pareto front is kept as the set of retry budgets that are still verified: no solution is
chosen. A solution complies if it allows the failures so far and reaches the mission's minimum
probability of success.

A Pareto solution of EvoChecker gives a ``maxRetry`` per task run (``tasksRetries``). It
allows the failures if every failed task failed at most ``maxRetry`` times. A task missing
from ``tasksRetries`` allows no retry. For a repeatable task, every run must allow the
failures: its smallest ``maxRetry`` counts.

The Pareto front is read from ``plan_alternatives.json`` as a plain JSON object, so the
planner's other fields are kept as they are.
"""

from __future__ import annotations

import copy
from collections.abc import Iterable, Mapping
from typing import Any

from arch_plan_adaptation.core.plan_text import PlanAction, task_of

ALTERNATIVES_FILE: str = "plan_alternatives.json"
"""File of the Pareto front, in the output folder of a run."""

Front = dict[str, Any]
"""``plan_alternatives.json``: ``plan``, ``pareto`` (the solutions), ``minProbability``."""

Solution = dict[str, Any]
"""One Pareto solution: ``paretoSolutionId``, ``QoS``, ``tasksRetries``."""


def retries_allowed(solution: Solution, task_id: str) -> int:
    """Retries the solution allows for a task (0 if it does not list the task)."""
    allowed = [entry["maxRetry"] for entry in solution["tasksRetries"] if task_of(entry["task"]) == task_id]
    return min(allowed, default=0)


def allows(solution: Solution, failures: Mapping[str, int]) -> bool:
    """True if every task failed at most as many times as the solution allows retries."""
    return all(count <= retries_allowed(solution, task_id) for task_id, count in failures.items())


def solutions_allowing(front: Front | None, failures: Mapping[str, int]) -> list[Solution]:
    """The Pareto solutions that allow the failures (none without a Pareto front)."""
    if front is None:
        return []
    return [solution for solution in front["pareto"] if allows(solution, failures)]


def reaches(solution: Solution, min_probability: float) -> bool:
    """True if the solution's probability of success is at least ``min_probability``."""
    return solution["QoS"]["probabilitySucc"] >= min_probability


def compliant(front: Front | None, failures: Mapping[str, int], min_probability: float) -> list[Solution]:
    """The Pareto solutions that allow the failures and reach ``min_probability`` (none without a front)."""
    return [s for s in solutions_allowing(front, failures) if reaches(s, min_probability)]


def front_after_failures(
    front: Front, failures: Mapping[str, int], plan: Iterable[PlanAction], min_probability: float = 0.0
) -> Front:
    """The Pareto front kept by A1 (and when there is no adaptation).

    * Only the solutions that comply are kept (see ``compliant``).
    * Their retries are those left: ``maxRetry`` minus the failures of the task.
    * ``plan`` replaces the front's plan.
    """
    kept = copy.deepcopy(front)
    kept["pareto"] = [
        {**solution, "tasksRetries": _retries_left(solution, failures)}
        for solution in compliant(front, failures, min_probability)
    ]
    kept["plan"] = [_plan_step(a) for a in sorted(plan, key=lambda a: (a.start, a.agent_id))]
    return kept


def _retries_left(solution: Solution, failures: Mapping[str, int]) -> list[dict[str, Any]]:
    """Retries of the solution, minus the failures of each task."""
    return [
        {**entry, "maxRetry": max(0, entry["maxRetry"] - failures.get(task_of(entry["task"]), 0))}
        for entry in solution["tasksRetries"]
    ]


def _plan_step(action: PlanAction) -> dict[str, Any]:
    """A plan action as a step of ``plan_alternatives.json``."""
    return {
        "name": action.kind,
        "agent": action.agent_id,
        "initialLocation": action.start_location,
        "endLocation": action.end_location,
        "taskId": action.task,
        "start": action.start,
        "end": action.end,
    }
