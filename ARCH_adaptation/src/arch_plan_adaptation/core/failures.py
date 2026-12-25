"""Failures per task, worked out from the runs in a problem's manifest.

Each run made by a task failure stores its ``change_type`` and ``failed_task``. Runs form a
chain through ``parent_run_id``, so the failures seen by a run are those of its ancestors:
two branches of the same problem keep their own counts.

Failures are compared with the Pareto front the run uses. A run adapted with A1, or not adapted,
keeps the Pareto front of its parent; any other run has a front of its own, made for its own mission
(where the retries of tasks that failed before it were already lowered). So the failures that
count are those **after the run whose Pareto front is used** (``front_run``).
"""

from __future__ import annotations

from collections import Counter

from arch_plan_adaptation.schemas import Manifest, RunEntry
from arch_plan_adaptation.trigger import ChangeType

KEEPS_PARENT_FRONT: frozenset[str] = frozenset({"A1", "none"})
"""Adaptations whose run keeps the Pareto front of its parent; A2 and A3 make their own."""


def ancestors(manifest: Manifest, run_id: str) -> list[RunEntry]:
    """The run and every run it was adapted from, the run first."""
    chain = [manifest.run(run_id)]
    while chain[-1].parent_run_id is not None:
        chain.append(manifest.run(chain[-1].parent_run_id))
    return chain


def front_run(manifest: Manifest, run_id: str) -> RunEntry:
    """The run whose Pareto front ``run_id`` uses: itself, or the first ancestor with a front of its own."""
    for run in ancestors(manifest, run_id):
        if run.adaptation not in KEEPS_PARENT_FRONT:
            return run
    raise AssertionError("The initial run always has its own Pareto front")


def failures_since_front(manifest: Manifest, run_id: str) -> Counter[str]:
    """Failures per task in the runs after ``front_run(run_id)``, up to ``run_id``."""
    front = front_run(manifest, run_id).run_id
    failures: Counter[str] = Counter()
    for run in ancestors(manifest, run_id):
        if run.run_id == front:
            break
        if run.change_type is ChangeType.TASK_FAILURE and run.failed_task:
            failures[run.failed_task] += 1
    return failures


def failures_of_task(manifest: Manifest, run_id: str, task_id: str) -> int:
    """Failures of a task in ``run_id`` and every run it was adapted from (from the mission start)."""
    return sum(
        1
        for run in ancestors(manifest, run_id)
        if run.change_type is ChangeType.TASK_FAILURE and run.failed_task == task_id
    )
