"""Retries of a Pareto solution, matched to the task runs of the plan.

EvoChecker gives, for each Pareto solution, the maximum retries of every task run of the
plan (``tasksRetries``). The CP check adds all of them: a task run with ``maxRetry`` = n is
attempted n + 1 times, by the same agent, one attempt right after the other, in place
(no travel between attempts). This is how the EvoChecker model times a retry.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Literal, cast

from arch_plan.core.deterministic.solution import PlanAction
from arch_plan.core.uncertainty.solution import ParetoSolution, PlanAlternatives, PlanStepOut

RETRY_SEPARATOR = "#retry"
"""A retry is shown in a plan as ``<task run>#retry<k>``, e.g. ``harvest_row05#retry2``."""


def retry_label(run_id: str, attempt: int = 0) -> str:
    """Task name of an attempt in the plan: the run id for the first attempt (0), else ``<run>#retry<k>``."""
    return run_id if attempt == 0 else f"{run_id}{RETRY_SEPARATOR}{attempt}"


def is_retry(task_name: str | None) -> bool:
    """True if ``task_name`` is a retry (``<run>#retry<k>``)."""
    return task_name is not None and RETRY_SEPARATOR in task_name


def action_of_step(step: PlanStepOut) -> PlanAction:
    """The plan action of a step of the alternatives JSON (inverse of ``PlanStepOut.from_action``)."""
    return PlanAction(
        kind=cast(Literal["move", "dotask"], step.name),
        agent_id=step.agent,
        start_location=step.initialLocation,
        end_location=step.endLocation,
        start=step.start,
        end=step.end,
        task=step.taskId,
    )


def plan_of(alternatives: PlanAlternatives) -> list[PlanAction]:
    """Actions of the plan the Pareto solutions were made for."""
    return [action_of_step(step) for step in alternatives.plan]


def task_actions(actions: Iterable[PlanAction]) -> dict[str, list[PlanAction]]:
    """``dotask`` actions of each agent, in time order."""
    per_agent: dict[str, list[PlanAction]] = {}
    for action in sorted(actions, key=lambda a: (a.start, a.end)):
        if action.kind == "dotask":
            per_agent.setdefault(action.agent_id, []).append(action)
    return per_agent


def retries_of(solution: ParetoSolution) -> dict[tuple[str, str], int]:
    """Retries of the solution per (agent, task run).

    Raises:
        ValueError: if a (agent, task run) appears twice.
    """
    retries: dict[tuple[str, str], int] = {}
    for entry in solution.tasksRetries:
        key = (entry.agent, entry.task)
        if key in retries:
            raise ValueError(f"Solution #{solution.paretoSolutionId} lists the retries of {key} twice")
        retries[key] = entry.maxRetry
    return retries


def run_retries(actions: Iterable[PlanAction], retries: Mapping[tuple[str, str], int]) -> dict[str, int]:
    """Retries per task run of the plan (0 for runs the solution does not list).

    Raises:
        ValueError: if the solution has retries for a task run that the agent does not do in the plan.
    """
    planned = {(a.agent_id, a.task): a.task for actions in task_actions(actions).values() for a in actions}
    unknown = sorted(f"{agent}: {task}" for agent, task in retries if (agent, task) not in planned)
    if unknown:
        raise ValueError(f"Retries for task runs that are not in the plan: {unknown}")
    return {str(task): retries.get(key, 0) for key, task in planned.items()}


def total_retries(retries: Mapping[str, int]) -> int:
    """Number of retries added to the plan."""
    return sum(retries.values())
