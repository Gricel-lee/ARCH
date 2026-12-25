"""Plans in ``SequentialPlan`` format, as the planner writes them in ``plan.txt``::

    SequentialPlan:
        move(human1, collection_point, row01_start) [00, 22]
        dotask(human1, harvest_row01, row01_start, row01_end) [22, 1530]

Times are integer plan units: ``1 / TIME_UNITS_PER_MINUTE`` minutes (seconds, as the planner's
default ``time_resolution``).

Task names in a plan are task runs: the task id (``harvest_row01``), with ``#k`` for run k of a
repeatable task (``drone_pick_n_deliver#3``) and ``#retry<k>`` for a retry
(``harvest_row01#retry1``).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, replace
from typing import Literal

TIME_UNITS_PER_MINUTE: int = 60
"""Plan time units per minute (the planner's default ``time_resolution``)."""

RUN_SEPARATOR: str = "#"
"""Separator between a task id and its run number: ``<task>#<k>``."""

RETRY_SEPARATOR: str = "#retry"
"""Separator between a task run and its retry number: ``<run>#retry<k>``."""

PLAN_HEADER: str = "SequentialPlan:"

_PLAN_LINE = re.compile(r"^(move|dotask)\((.*)\)\s*\[\s*(\d+)\s*,\s*(\d+)\s*\]$")


@dataclass(frozen=True)
class PlanAction:
    """One line of a plan: a move along a path, or a task run, with its time interval."""

    kind: Literal["move", "dotask"]
    agent_id: str
    start_location: str
    end_location: str
    start: int
    end: int
    task: str | None = None
    """Task run name (only for ``dotask``)."""

    @property
    def is_task(self) -> bool:
        """True for a ``dotask`` line."""
        return self.kind == "dotask"

    @property
    def task_id(self) -> str | None:
        """Id of the task of a ``dotask`` line (its name without run and retry numbers)."""
        return task_of(self.task) if self.task else None

    def runs_at(self, time: int) -> bool:
        """True if the action has started at ``time`` and is not over yet."""
        return self.start <= time < self.end

    def renamed(self, task: str) -> PlanAction:
        """The same action with another task run name."""
        return replace(self, task=task)

    def cut_at(self, time: int) -> PlanAction:
        """The same action, stopped at ``time``."""
        return replace(self, end=time)

    def delayed(self, time: int) -> PlanAction:
        """The same action, ``time`` later."""
        return replace(self, start=self.start + time, end=self.end + time)

    def to_line(self) -> str:
        """The action as a ``SequentialPlan`` line."""
        interval = f"[{self.start:02d}, {self.end:02d}]"
        if self.kind == "move":
            return f"move({self.agent_id}, {self.start_location}, {self.end_location}) {interval}"
        return f"dotask({self.agent_id}, {self.task}, {self.start_location}, {self.end_location}) {interval}"


# ----------------------------------------------------------------------
# Task run names
# ----------------------------------------------------------------------


def task_of(name: str) -> str:
    """Task id of a task run name: ``drone#3#retry1`` -> ``drone``."""
    return name.split(RETRY_SEPARATOR)[0].split(RUN_SEPARATOR)[0]


def retry_name(run: str, retry: int) -> str:
    """Name of retry ``retry`` of a task run: ``harvest_row01#retry2``."""
    return f"{run}{RETRY_SEPARATOR}{retry}"


def run_name(task_id: str, run: int, repeatable: bool) -> str:
    """Name of run ``run`` of a task: ``<task>#<run>`` for a repeatable task, else the task id."""
    return f"{task_id}{RUN_SEPARATOR}{run}" if repeatable else task_id


# ----------------------------------------------------------------------
# Times
# ----------------------------------------------------------------------


def minutes_to_units(minutes: float) -> int:
    """Plan time units of a time in minutes (rounded to the nearest unit)."""
    return round(minutes * TIME_UNITS_PER_MINUTE)


def units_to_minutes(units: int) -> float:
    """Minutes of a time in plan units."""
    return units / TIME_UNITS_PER_MINUTE


# ----------------------------------------------------------------------
# Reading and writing
# ----------------------------------------------------------------------


def parse_plan_line(line: str) -> PlanAction:
    """Read one plan line.

    Raises:
        ValueError: if the line is not a ``move`` or ``dotask`` action.
    """
    match = _PLAN_LINE.match(line.strip())
    if match is None:
        raise ValueError(f"Not a plan action: '{line.strip()}'")
    kind, arguments, start, end = match.groups()
    values = [value.strip() for value in arguments.split(",")]
    if kind == "move" and len(values) == 3:
        return PlanAction("move", values[0], values[1], values[2], int(start), int(end))
    if kind == "dotask" and len(values) == 4:
        return PlanAction("dotask", values[0], values[2], values[3], int(start), int(end), values[1])
    raise ValueError(f"Wrong number of arguments in plan action: '{line.strip()}'")


def parse_plan(text: str) -> list[PlanAction]:
    """Read the actions of a plan (header and blank lines are skipped).

    Raises:
        ValueError: if a line is neither the header, blank, nor a plan action.
    """
    lines = [line for line in text.splitlines() if line.strip() and line.strip() != PLAN_HEADER]
    return [parse_plan_line(line) for line in lines]


def plan_text(actions: Iterable[PlanAction]) -> str:
    """Actions as a plan, sorted by start time (the inverse of ``parse_plan``)."""
    ordered = sorted(actions, key=lambda a: (a.start, a.agent_id, a.end))
    return "\n".join([PLAN_HEADER, *(f"    {action.to_line()}" for action in ordered)]) + "\n"
