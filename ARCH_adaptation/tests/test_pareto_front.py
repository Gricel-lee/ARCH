"""Tests of the Pareto front check (does it allow the failures?) and of the failure counts."""

from __future__ import annotations

from collections import Counter
from typing import Any

from arch_plan_adaptation.core.failures import failures_of_task, failures_since_front, front_run
from arch_plan_adaptation.core.pareto_front import (
    allows,
    front_after_failures,
    retries_allowed,
    solutions_allowing,
)
from arch_plan_adaptation.core.plan_text import PlanAction
from arch_plan_adaptation.schemas import Manifest, RunEntry
from arch_plan_adaptation.trigger import ChangeType

PROBLEM: str = "123456789012"


def retry(task: str, max_retry: int, agent: str = "human1") -> dict[str, Any]:
    """One ``tasksRetries`` entry."""
    return {"maxRetry": max_retry, "agent": agent, "task": task, "variable": f"{agent}_maxRetry_{task}"}


def solution(solution_id: int, *retries: dict[str, Any]) -> dict[str, Any]:
    """A Pareto solution with the given retries."""
    return {"paretoSolutionId": solution_id, "QoS": {"probabilitySucc": 0.9, "cost": 1.0}, "tasksRetries": list(retries)}


SOLUTION = solution(1, retry("harvest_row07", 3), retry("harvest_row06", 2))
"""The example of the issue: up to 3 retries of row 7 and 2 of row 6."""


class TestAllows:
    def test_example_of_the_issue(self) -> None:
        assert allows(SOLUTION, {"harvest_row07": 1})
        assert allows(SOLUTION, {"harvest_row07": 3})
        assert allows(SOLUTION, {"harvest_row07": 2, "harvest_row06": 1})
        assert not allows(SOLUTION, {"harvest_row07": 4})
        assert not allows(SOLUTION, {"harvest_row06": 3})

    def test_task_missing_from_the_solution_allows_no_retry(self) -> None:
        assert retries_allowed(SOLUTION, "harvest_row01") == 0
        assert not allows(SOLUTION, {"harvest_row01": 1})

    def test_repeatable_task_uses_its_smallest_retries(self) -> None:
        drone = solution(2, retry("drone#1", 2, "drone1"), retry("drone#2", 1, "drone1"))
        assert retries_allowed(drone, "drone") == 1

    def test_solutions_allowing(self) -> None:
        other = solution(2, retry("harvest_row07", 1))
        front = {"plan": [], "pareto": [SOLUTION, other], "minProbability": 0.9}
        assert [s["paretoSolutionId"] for s in solutions_allowing(front, {"harvest_row07": 2})] == [1]
        assert solutions_allowing(None, {"harvest_row07": 1}) == []


class TestFrontAfterFailures:
    def test_kept_solutions_have_the_retries_left(self) -> None:
        front = {"plan": [], "pareto": [SOLUTION, solution(2)], "minProbability": 0.9}
        plan = [PlanAction("dotask", "human1", "row07_start", "row07_end", 100, 200, "harvest_row07")]
        kept = front_after_failures(front, {"harvest_row07": 1}, plan)
        assert [s["paretoSolutionId"] for s in kept["pareto"]] == [1]
        assert kept["pareto"][0]["tasksRetries"] == [retry("harvest_row07", 2), retry("harvest_row06", 2)]
        assert kept["plan"][0]["taskId"] == "harvest_row07"
        assert kept["minProbability"] == 0.9
        assert front["pareto"][0]["tasksRetries"][0]["maxRetry"] == 3


def run(index: int, parent: int | None, failed_task: str | None = None, adaptation: str | None = None) -> RunEntry:
    """Run ``index`` of the test problem; with ``failed_task``, made by a task failure."""
    run_id = PROBLEM if index == 0 else f"{PROBLEM}_{index}"
    parent_id = None if parent is None else (PROBLEM if parent == 0 else f"{PROBLEM}_{parent}")
    return RunEntry(
        run_id=run_id,
        parent_run_id=parent_id,
        json_path=f"{run_id}.json",
        output_dir=f"output_{run_id}",
        change_type=ChangeType.TASK_FAILURE if failed_task else None,
        failed_task=failed_task,
        adaptation=adaptation,
    )


class TestFailures:
    def manifest(self, *runs: RunEntry) -> Manifest:
        """Manifest with the given runs."""
        return Manifest(problem_id=PROBLEM, source_json="x.json", json_stem="x", runs=list(runs))

    def test_failures_add_up_after_the_front_was_made(self) -> None:
        manifest = self.manifest(run(0, None), run(1, 0, "row7", "A1"), run(2, 1, "row7", "A1"), run(3, 2, "row6", "A1"))
        assert front_run(manifest, f"{PROBLEM}_3").run_id == PROBLEM
        assert failures_since_front(manifest, f"{PROBLEM}_3") == Counter({"row7": 2, "row6": 1})

    def test_a3_run_has_a_front_of_its_own(self) -> None:
        manifest = self.manifest(run(0, None), run(1, 0, "row7", "A1"), run(2, 1, "row7", "A3"), run(3, 2, "row7", "A1"))
        assert front_run(manifest, f"{PROBLEM}_3").run_id == f"{PROBLEM}_2"
        assert failures_since_front(manifest, f"{PROBLEM}_3") == Counter({"row7": 1})
        assert failures_of_task(manifest, f"{PROBLEM}_3", "row7") == 3

    def test_branches_keep_their_own_counts(self) -> None:
        manifest = self.manifest(run(0, None), run(1, 0, "row7", "A1"), run(2, 0, "row6", "A1"))
        assert failures_since_front(manifest, f"{PROBLEM}_2") == Counter({"row6": 1})
