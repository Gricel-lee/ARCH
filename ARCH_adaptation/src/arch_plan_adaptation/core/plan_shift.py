"""Right-shift: after a task failed, push later only what has to wait.

The failed task starts again at the failure time. Every other action keeps its agent and its
place in the plan, and is pushed later only as far as needed (right-shift rescheduling). It
starts at the latest of:

* its planned start;
* the end of its agent's previous action;
* the end of the tasks it depends on (for a task run);
* the time enough of the items it consumes are at its start location (for a task run).

Actions are placed in the order of their planned start, so one pass is enough. Actions started
by the failure time do not move. If nothing has to wait for the failed agent, only that agent is
delayed.

The pushed plan is only useful if it still meets the mission constraints: see ``plan_check``.
Shared paths and the deadline are checked there, not avoided here.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from arch_plan_adaptation.core.plan_check import task_definition, tasks_before
from arch_plan_adaptation.core.plan_split import PlanSplit
from arch_plan_adaptation.core.plan_text import PlanAction

Mission = Mapping[str, Any]


@dataclass(frozen=True)
class ShiftedPlan:
    """A plan where actions after a failure are pushed later."""

    failed_agent: str
    """The agent whose task failed."""
    delays: dict[str, int]
    """Per agent with a new plan, the largest delay of its actions, in plan units. The failed
    agent always has a new plan, even with no delay."""
    started: list[PlanAction]
    """Actions started by the failure time, without the failed attempt. They do not move."""
    upcoming: list[PlanAction]
    """Actions to do after the failure: the failed task again, then every later action."""

    @property
    def actions(self) -> list[PlanAction]:
        """The whole plan, where the failed task is done once: in its new attempt."""
        return [*self.started, *self.upcoming]

    @property
    def agents_with_new_plan(self) -> list[str]:
        """The failed agent first, then the other delayed agents."""
        return [self.failed_agent, *sorted(a for a in self.delays if a != self.failed_agent)]


def shift_plan(mission: Mission, actions: Iterable[PlanAction], split: PlanSplit) -> ShiftedPlan:
    """Push later the actions that have to wait after the failure (right-shift).

    Args:
        mission: The mission JSON the plan was made for.
        actions: The plan being executed, the one ``split`` was made from.
        split: The plan split at the failure time.
    """
    started = [a for a in actions if a != split.failed and a.start <= split.time]
    to_place = sorted((a for a in actions if a == split.failed or a.start > split.time), key=_planned_order)
    schedule = _Schedule(mission, started)
    upcoming = []
    for action in to_place:
        earliest = split.time if action == split.failed else action.start
        upcoming.append(schedule.place(action, earliest))
    delays: dict[str, int] = {split.failed.agent_id: split.time - split.failed.start}
    for old, new in zip(to_place, upcoming, strict=True):
        if new.start > old.start:
            delays[new.agent_id] = max(delays.get(new.agent_id, 0), new.start - old.start)
    return ShiftedPlan(split.failed.agent_id, delays, started, upcoming)


class _Schedule:
    """The actions placed so far, and when each agent, task and item is ready."""

    def __init__(self, mission: Mission, started: Iterable[PlanAction]) -> None:
        """Start from the actions that do not move."""
        self.mission: Mission = mission
        self.agent_free: dict[str, int] = {}
        self.task_end: dict[str, int] = {}
        self.produced: dict[tuple[str, str], list[tuple[int, int]]] = {}
        """Per (location, item): (time, count) of every production placed so far."""
        self.consumed: dict[tuple[str, str], int] = {}
        """Per (location, item): items consumed by the task runs placed so far."""
        for action in sorted(started, key=_planned_order):
            self._add(action)

    def place(self, action: PlanAction, earliest: int) -> PlanAction:
        """Place an action as early as possible, but not before ``earliest``; return it with its new times."""
        start = max(earliest, self.agent_free.get(action.agent_id, 0))
        if action.is_task:
            start = max(start, self._dependencies_end(action), self._items_ready(action, start))
        placed = action.delayed(start - action.start)
        self._add(placed)
        return placed

    def _add(self, action: PlanAction) -> None:
        """Record what an action changes: its agent is busy, its task ends, its items move."""
        self.agent_free[action.agent_id] = max(self.agent_free.get(action.agent_id, 0), action.end)
        if not action.is_task:
            return
        task_id = action.task_id or ""
        self.task_end[task_id] = max(self.task_end.get(task_id, 0), action.end)
        task = task_definition(self.mission, action)
        for item, count in task.get("consumes", {}).items():
            key = (action.start_location, item)
            self.consumed[key] = self.consumed.get(key, 0) + count
        for item, count in task.get("produces", {}).items():
            self.produced.setdefault((action.end_location, item), []).append((action.end, count))

    def _dependencies_end(self, action: PlanAction) -> int:
        """End of the tasks the action's task depends on (0 if none of them is in the plan)."""
        ends = [self.task_end.get(task_id, 0) for task_id in tasks_before(self.mission, action.task_id or "")]
        return max(ends, default=0)

    def _items_ready(self, action: PlanAction, start: int) -> int:
        """First time from ``start`` on when every item the task consumes is at its start location.

        Items consumed by task runs placed before count as gone, whenever they are taken.
        """
        ready = start
        for item, count in task_definition(self.mission, action).get("consumes", {}).items():
            key = (action.start_location, item)
            needed = count + self.consumed.get(key, 0) - self._initial_stock(*key)
            ready = max(ready, self._time_produced(key, needed))
        return ready

    def _time_produced(self, key: tuple[str, str], needed: int) -> int:
        """First time when ``needed`` items have been produced (0 if none are needed).

        If they never are, the time of the last production: the check of the plan reports it.
        """
        if needed <= 0:
            return 0
        total, time = 0, 0
        for time, count in sorted(self.produced.get(key, [])):
            total += count
            if total >= needed:
                return time
        return time

    def _initial_stock(self, location: str, item: str) -> int:
        """Items at a location when the mission starts."""
        for entry in self.mission["locations"]:
            if entry["id"] == location:
                return entry.get("initial_stock", {}).get(item, 0)
        return 0


def _planned_order(action: PlanAction) -> tuple[int, int, str]:
    """Order of the plan: by planned start, then end, then agent."""
    return action.start, action.end, action.agent_id
