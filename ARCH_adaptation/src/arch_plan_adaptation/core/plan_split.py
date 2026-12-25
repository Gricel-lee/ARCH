"""Split a plan at the time of a change, and join the executed part with a new plan.

A task failure (C1) splits the plan with ``split_plan``; any other change with ``split_at``,
which has no failed attempt. At the time of the change:

* the **executed part** is every action that started at or before it. Actions that end
  after it are kept as planned (they are assumed to finish), except the failed attempt,
  which is cut at the failure time;
* the **remaining tasks** are the task runs that start after it, plus the failed task run,
  which has to be done again;
* each agent becomes **free** at the end of its last executed action (and never before the
  failure time), where that action ends. The agent of the failed task is free at the
  failure time, at the start location of the failed attempt, to retry it.

All times are plan units (see ``plan_text``).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from arch_plan_adaptation.core.plan_text import PlanAction, retry_name


class TaskNotRunningError(ValueError):
    """Raised when the failed task is not being done at the failure time."""


@dataclass(frozen=True)
class AgentState:
    """Where and when an agent is free to take its next task."""

    location: str | None
    """None: the agent did nothing yet, it is still at its initial location."""
    free_at: int


@dataclass(frozen=True)
class PlanSplit:
    """A plan split at the failure time."""

    time: int
    failed: PlanAction | None
    """The attempt of the failed task in progress at the failure time, as planned (None: no task failed)."""
    executed: list[PlanAction]
    """Actions started at or before the failure time; the failed attempt is cut there."""
    remaining: list[PlanAction]
    """Task runs to do: the failed one first (if any), then every task run that starts after the time."""
    agents: dict[str, AgentState]
    """State of every agent of the plan at the failure time."""

    @property
    def failed_task(self) -> str:
        """Id of the failed task ("" if no task failed)."""
        return (self.failed.task_id or "") if self.failed else ""

    def executed_tasks(self) -> list[PlanAction]:
        """Task runs done (or still being done) at the failure time; the failed attempt is not one."""
        return [a for a in self.executed if a.is_task and not self._is_failed_attempt(a)]

    def _is_failed_attempt(self, action: PlanAction) -> bool:
        """True for the failed attempt, cut or not."""
        if self.failed is None:
            return False
        return (action.agent_id, action.start, action.task) == (self.failed.agent_id, self.failed.start, self.failed.task)


def split_plan(actions: Sequence[PlanAction], time: int, failed_task: str) -> PlanSplit:
    """Split a plan at the time ``failed_task`` fails.

    Args:
        actions: The plan being executed.
        time: Failure time, in plan units.
        failed_task: Id of the task that failed.

    Raises:
        TaskNotRunningError: if no run of ``failed_task`` is in progress at ``time``.
    """
    failed = _attempt_in_progress(actions, time, failed_task)
    executed = executed_part(actions, time, failed)
    later_tasks = [a for a in actions if a.is_task and a.start > time]
    remaining = [failed, *sorted(later_tasks, key=lambda a: a.start)]
    return PlanSplit(time, failed, executed, remaining, _agent_states(actions, executed, time, failed))


def split_at(actions: Sequence[PlanAction], time: int) -> PlanSplit:
    """Split a plan at the time of a change that is not a task failure (C2 to C4).

    Actions started at or before ``time`` are executed: those still in progress are assumed to
    finish. Each agent is free at the end of its last executed action.
    """
    executed = executed_part(actions, time, None)
    remaining = sorted((a for a in actions if a.is_task and a.start > time), key=lambda a: a.start)
    return PlanSplit(time, None, executed, remaining, _agent_states(actions, executed, time, None))


def executed_part(actions: Iterable[PlanAction], time: int, failed: PlanAction | None) -> list[PlanAction]:
    """Actions started at or before ``time``, with the failed attempt cut at ``time``.

    ``actions`` may be a longer plan than the one ``failed`` was found in (e.g. a plan that
    already joins earlier executed parts): the failed attempt is matched by agent and times.
    """
    executed = []
    for action in actions:
        if action.start > time:
            continue
        is_failed = failed is not None and (action.agent_id, action.start, action.end) == (failed.agent_id, failed.start, failed.end)
        executed.append(action.cut_at(time) if is_failed else action)
    return [a for a in executed if a.end > a.start or not a.is_task]


def join_plans(history: Iterable[PlanAction], split: PlanSplit, new_plan: Iterable[PlanAction], retry: int) -> list[PlanAction]:
    """The whole mission: what was executed until the failure, then the new plan.

    After a task failure, the first run of the failed task in the new plan is named as a retry
    (``<task>#retry<retry>``), so the plan shows the failed attempt and its retry.

    Args:
        history: The plan being executed when the task failed (it may hold earlier executed parts).
        split: The split of the plan of the current mission at the failure time.
        new_plan: The plan of the remaining tasks; same clock, so no time shift.
        retry: Number of the retry (failures of the task so far).
    """
    new_actions = sorted(new_plan, key=lambda a: a.start)
    retry_index = next((i for i, a in enumerate(new_actions) if a.is_task and a.task_id == split.failed_task), None)
    if split.failed is not None and retry_index is not None:
        retried = new_actions[retry_index]
        new_actions[retry_index] = retried.renamed(retry_name(retried.task or split.failed_task, retry))
    return [*executed_part(history, split.time, split.failed), *new_actions]


def _attempt_in_progress(actions: Iterable[PlanAction], time: int, failed_task: str) -> PlanAction:
    """The run of ``failed_task`` in progress at ``time``."""
    for action in actions:
        if action.is_task and action.task_id == failed_task and action.runs_at(time):
            return action
    raise TaskNotRunningError(f"No run of task '{failed_task}' is in progress at plan time {time}")


def _agent_states(
    actions: Iterable[PlanAction], executed: Iterable[PlanAction], time: int, failed: PlanAction | None
) -> dict[str, AgentState]:
    """Where and when each agent of the plan is free after the failure."""
    last: dict[str, PlanAction] = {}
    for action in executed:
        if action.agent_id not in last or action.end > last[action.agent_id].end:
            last[action.agent_id] = action
    states = {a.agent_id: AgentState(None, time) for a in actions}
    for agent_id, action in last.items():
        states[agent_id] = AgentState(action.end_location, max(time, action.end))
    if failed is not None:
        states[failed.agent_id] = AgentState(failed.start_location, time)
    return states
