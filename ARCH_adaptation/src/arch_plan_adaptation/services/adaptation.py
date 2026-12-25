"""Adapt a problem to a change (C1 to C4): make the new run and carry out the adaptation.

When a change arrives (``Adapter.adapt``):

1. The plan of the parent run's mission is split at the time of the change
   (``core.plan_split``), and the failures since the Pareto front in use was made are counted
   from the manifest (``core.failures``).
2. ``core.decisions`` chooses the adaptation: none, A1, A2 or A3.
3. A new run is added. Its mission JSON has the new values of the change
   (``trigger.changed_mission``); for A2 and A3 it only holds the tasks left to do, with fewer
   retries for the tasks that already failed (``core.remaining_mission``).
4. The adaptation is carried out:

   * none: the plan and the Pareto front are kept; the run is done at once;
   * A1: the Pareto solutions that still comply are kept and, after a task failure, the plan
     is right-shifted (``core.plan_shift``); the run is done at once;
   * A2: the plan of the remaining tasks is kept and EvoChecker is run again on it. If no
     solution reaches the minimum probability of success, the run goes on as A3;
   * A3: the planner solves the mission of the remaining tasks (plan, Pareto front, retries check).

   A2 and A3 run in the background, then the executed part and the new plan are joined.

``plan.txt`` shows the whole mission, with failed attempts and their retries.
``plan_remaining.txt`` is the plan of the run's own mission. Every change and every outcome is
written to the change log (``services.change_log``). The planner never learns about the
change: it only gets ordinary missions and plans.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from dataclasses import dataclass
from pathlib import Path as FilePath
from typing import Any

from arch_plan_adaptation.core.decisions import Decision, Situation, decide
from arch_plan_adaptation.core.failures import failures_of_task, failures_since_front, front_run
from arch_plan_adaptation.core.pareto_front import ALTERNATIVES_FILE, Front, front_after_failures, reaches
from arch_plan_adaptation.core.plan_check import lateness, mission_end
from arch_plan_adaptation.core.plan_shift import ShiftedPlan
from arch_plan_adaptation.core.plan_split import join_plans, split_at, split_plan
from arch_plan_adaptation.core.plan_text import (
    PlanAction,
    minutes_to_units,
    parse_plan,
    plan_text,
    units_to_minutes,
)
from arch_plan_adaptation.core.remaining_mission import (
    capability,
    remaining_mission,
    remaining_plan,
    with_retries_left,
)
from arch_plan_adaptation.schemas import AdaptRequest, Manifest, PlanSummary, RunEntry, SolveRequest
from arch_plan_adaptation.services.change_log import ChangeLog
from arch_plan_adaptation.services.ids import problem_of
from arch_plan_adaptation.services.solver import RunSolver
from arch_plan_adaptation.storage.problems import PLAN_FILE, REMAINING_PLAN_FILE, ProblemStore
from arch_plan_adaptation.trigger import ChangeEvent, ChangeType, changed_mission

Mission = dict[str, Any]


class CannotAdaptError(ValueError):
    """Raised when a change cannot be adapted to (e.g. the parent run has no plan)."""


@dataclass(frozen=True)
class Context:
    """A change, what the decision needs (``situation``), and what the new run needs on top."""

    situation: Situation
    parent: RunEntry
    whole_plan: list[PlanAction]
    """The plan of the whole mission being executed (with failed attempts and earlier missions)."""
    retry: int
    """C1: failures of the failed task since the mission started, this one included (else 0)."""

    @property
    def change(self) -> ChangeEvent:
        """The change."""
        return self.situation.change


class Adapter:
    """Makes the run that adapts a problem to a change, and carries out the adaptation."""

    def __init__(self, store: ProblemStore, solver: RunSolver, log: ChangeLog) -> None:
        """Use ``store`` for the files, ``solver`` to solve new missions and ``log`` for the change log."""
        self.store: ProblemStore = store
        self.solver: RunSolver = solver
        self.log: ChangeLog = log

    def adapt(self, request: AdaptRequest) -> RunEntry:
        """Make the new run of a change; return it ``done`` (none, A1) or ``queued`` (A2, A3).

        Raises:
            ProblemNotFoundError: if the problem does not exist.
            KeyError: if the parent run does not exist.
            CannotAdaptError: if the parent run has no plan.
            TaskNotRunningError: C1, if the failed task is not in progress at the time of the change.
            ValueError: C4, if the agent or the task does not exist, or the agent cannot do the task.
        """
        context = self._context(request)
        decision = decide(context.situation)
        entry = self.store.add_run(
            request.problem_id,
            context.parent.run_id,
            context.change,
            lambda mission: self._new_mission(mission, context, decision),
            decision.adaptation,
            decision.reason,
        )
        self.log.change(entry, self._log_details(context, decision))
        match decision.adaptation:
            case "none" | "A1" if decision.shifted is None:
                return self._logged(self._keep_plan(entry, context, decision))
            case "A1":
                assert decision.shifted is not None
                return self._logged(self._save_shift(entry, context, decision.shifted))
        work = self._new_front if decision.adaptation == "A2" else self._replan

        def job() -> RunEntry:
            """A2 or A3 in the background, then the outcome in the change log."""
            return self._logged(work(entry, context, request.solve))

        entry, _ = self.solver.submit_job(entry.run_id, job)
        return entry

    # ------------------------------------------------------------------
    # What is known when the change happens
    # ------------------------------------------------------------------

    def _context(self, request: AdaptRequest) -> Context:
        """Read the parent run, its plans and Pareto front, and count the failures."""
        manifest = self.store.read_manifest(request.problem_id)
        parent = manifest.run(request.parent_run_id) if request.parent_run_id else manifest.latest()
        mission_plan = request.plan or self.store.mission_plan(parent)
        whole_plan = request.plan or self.store.saved_plan(parent)
        if mission_plan is None or whole_plan is None:
            raise CannotAdaptError(f"Run '{parent.run_id}' has no plan: solve it first, or give the plan being executed")
        change = ChangeEvent(
            change_type=request.change_type,
            time_of_change=request.time_of_change,
            description=request.change_description,
            plan=mission_plan,
            **request.given_for(request.change_type),
        )
        actions = parse_plan(mission_plan)
        time = minutes_to_units(request.time_of_change)
        failures = failures_since_front(manifest, parent.run_id)
        retry = 0
        if change.failed_task is not None:
            split = split_plan(actions, time, change.failed_task)
            failures += Counter({change.failed_task: 1})
            retry = failures_of_task(manifest, parent.run_id, change.failed_task) + 1
        else:
            split = split_at(actions, time)
        situation = Situation(
            change=change,
            mission=self.store.read_mission(parent.json_path),
            mission_plan=actions,
            split=split,
            failures=failures,
            front=self._front_of(manifest, parent),
        )
        return Context(situation, parent, parse_plan(whole_plan), retry)

    def _front_of(self, manifest: Manifest, run: RunEntry) -> Front | None:
        """The Pareto front a run uses: the one saved by the run that made it (None if there is none)."""
        target = self.store.absolute(front_run(manifest, run.run_id).output_dir) / ALTERNATIVES_FILE
        return json.loads(target.read_text(encoding="utf-8")) if target.is_file() else None

    @staticmethod
    def _new_mission(parent_mission: Mission, context: Context, decision: Decision) -> Mission:
        """Mission of the new run: the parent's with the new values of the change; for A2 and A3,
        only the tasks left to do, with fewer retries for the tasks that already failed."""
        mission = changed_mission(parent_mission, context.change)
        if decision.adaptation in ("none", "A1"):
            return mission
        return with_retries_left(remaining_mission(mission, context.situation.split), context.situation.failures)

    # ------------------------------------------------------------------
    # None and A1: keep the plan (or right-shift it) and the Pareto solutions that comply
    # ------------------------------------------------------------------

    def _keep_plan(self, entry: RunEntry, context: Context, decision: Decision) -> RunEntry:
        """Keep the parent's plans, and the Pareto solutions that still comply."""
        output = self._output_dir(entry)
        situation = context.situation
        (output / REMAINING_PLAN_FILE).write_text(plan_text(situation.mission_plan), encoding="utf-8")
        (output / PLAN_FILE).write_text(plan_text(context.whole_plan), encoding="utf-8")
        pareto = self._save_front(entry, context, situation.mission_plan)
        plan = (context.parent.plan or PlanSummary(found=True)).model_copy(
            update={"plan_file": self.store.relative(output / PLAN_FILE)}
        )
        return self.store.update_run(entry.run_id, status="done", plan=plan, pareto_message=pareto)

    def _save_shift(self, entry: RunEntry, context: Context, shifted: ShiftedPlan) -> RunEntry:
        """C1: save the right-shifted plan and the Pareto solutions that still comply."""
        output = self._output_dir(entry)
        self._write_plans(output, context, shifted.actions, shifted.upcoming)
        pareto = self._save_front(entry, context, shifted.actions)
        mission = context.situation.mission
        return self.store.update_run(
            entry.run_id,
            status="done",
            step="shift",
            plan=PlanSummary(
                found=True,
                timespan=units_to_minutes(mission_end(shifted.actions)),
                lateness=units_to_minutes(lateness(mission, shifted.actions)),
                plan_file=self.store.relative(output / PLAN_FILE),
            ),
            agents_with_new_plan=shifted.agents_with_new_plan,
            pareto_message=pareto,
        )

    def _save_front(self, entry: RunEntry, context: Context, plan: list[PlanAction]) -> str | None:
        """Save the Pareto solutions that comply with the new run's mission; return a summary."""
        front = context.situation.front
        if front is None:
            return None
        min_probability = self.store.read_mission(entry.json_path).get("constraints", {}).get(
            "mission_probability_of_success", 0.0
        )
        kept = front_after_failures(front, context.situation.failures, plan, min_probability)
        (self._output_dir(entry) / ALTERNATIVES_FILE).write_text(json.dumps(kept, indent=2) + "\n", encoding="utf-8")
        return f"{len(kept['pareto'])} of {len(front['pareto'])} Pareto solutions comply"

    # ------------------------------------------------------------------
    # A2: same plan, new Pareto front (A3 if it has no solution)
    # ------------------------------------------------------------------

    def _new_front(self, entry: RunEntry, context: Context, request: SolveRequest) -> RunEntry:
        """Run EvoChecker on the plan of the remaining tasks; go on as A3 if no solution reaches the target."""
        run_id = entry.run_id
        output = self._output_dir(entry)
        mission = self.store.read_mission(entry.json_path)
        kept_plan = remaining_plan(context.situation.split, mission)
        (output / PLAN_FILE).write_text(plan_text(kept_plan), encoding="utf-8")
        self.store.update_run(
            run_id,
            solve_options=request.model_dump(mode="json"),
            plan=PlanSummary(
                found=True, message="plan of the remaining tasks kept (A2)", plan_file=self.store.relative(output / PLAN_FILE)
            ),
        )
        pareto_only = request.model_copy(update={"run_pareto": True, "check_retries": False})
        solved = self.solver.solve_steps(run_id, pareto_only, keep_running=True, keep_plan=True)
        target = mission.get("constraints", {}).get("mission_probability_of_success", 0.0)
        if solved.status == "running" and self._front_reaches(output, target):
            if request.check_retries:
                self.solver.retries_step(run_id)
            return self._join(entry, context, done=True)
        reason = f"A2 found no Pareto solution reaching {target:g}: the remaining tasks are planned again"
        self.store.update_run(run_id, adaptation="A3", adaptation_reason=f"{entry.adaptation_reason}; {reason}")
        self.log.change(self.store.read_manifest(problem_of(run_id)).run(run_id), {"reason": reason})
        return self._replan(entry, context, request)

    @staticmethod
    def _front_reaches(output: FilePath, target: float) -> bool:
        """True if the Pareto front saved in ``output`` has a solution that reaches ``target``."""
        front_file = output / ALTERNATIVES_FILE
        if not front_file.is_file():
            return False
        front = json.loads(front_file.read_text(encoding="utf-8"))
        return any(reaches(solution, target) for solution in front.get("pareto", []))

    # ------------------------------------------------------------------
    # A3: solve the mission of the tasks left to do
    # ------------------------------------------------------------------

    def _replan(self, entry: RunEntry, context: Context, request: SolveRequest) -> RunEntry:
        """Solve the new mission (plan, Pareto front, retries check), then join the executed part.

        The plans are joined as soon as a plan was found, even if a later step failed, so the
        whole mission can still be shown.
        """
        run_id = entry.run_id
        self.store.update_run(run_id, solve_options=request.model_dump(mode="json"))
        solved = self.solver.solve_steps(run_id, request, keep_running=True)
        if solved.plan is None or not solved.plan.found or solved.status == "no_plan":
            return solved
        return self._join(entry, context, done=solved.status == "running")

    def _join(self, entry: RunEntry, context: Context, done: bool) -> RunEntry:
        """Join the executed part with the new plan in ``plan.txt``; the new plan goes to ``plan_remaining.txt``.

        ``plan.txt`` keeps its time stamp, so the planner does not see it as newer than the
        Pareto front made from it.
        """
        if done:
            self.store.update_run(entry.run_id, step="join")
        new_plan_file = self._output_dir(entry) / PLAN_FILE
        new_plan = parse_plan(new_plan_file.read_text(encoding="utf-8"))
        planned_at = new_plan_file.stat().st_mtime
        self._write_plans(new_plan_file.parent, context, new_plan, new_plan)
        os.utime(new_plan_file, (planned_at, planned_at))
        agents = sorted({action.agent_id for action in new_plan})
        return self.store.update_run(entry.run_id, agents_with_new_plan=agents, **({"status": "done"} if done else {}))

    # ------------------------------------------------------------------
    # Files and log
    # ------------------------------------------------------------------

    def _output_dir(self, entry: RunEntry) -> FilePath:
        """Output folder of a run (created if missing)."""
        output = self.store.absolute(entry.output_dir)
        output.mkdir(parents=True, exist_ok=True)
        return output

    @staticmethod
    def _write_plans(output: FilePath, context: Context, mission_plan: list[PlanAction], upcoming: list[PlanAction]) -> None:
        """Save both plans of a run.

        Args:
            output: Output folder of the run.
            context: The change.
            mission_plan: Plan of the run's own mission, for ``plan_remaining.txt``.
            upcoming: Actions after the change; ``plan.txt`` is what was executed, then these.
        """
        (output / REMAINING_PLAN_FILE).write_text(plan_text(mission_plan), encoding="utf-8")
        whole = join_plans(context.whole_plan, context.situation.split, upcoming, context.retry)
        (output / PLAN_FILE).write_text(plan_text(whole), encoding="utf-8")

    def _logged(self, entry: RunEntry) -> RunEntry:
        """Log how a run ended (read again from the manifest), and return it."""
        run = self.store.read_manifest(problem_of(entry.run_id)).run(entry.run_id)
        self.log.outcome(run)
        return run

    @staticmethod
    def _log_details(context: Context, decision: Decision) -> dict[str, Any]:
        """What the change log keeps about a change: when, the new and old values, why that adaptation."""
        return {
            "time_of_change": context.change.time_of_change,
            "description": context.change.description,
            **context.change.values,
            **_old_values(context.situation.mission, context.change),
            "reason": decision.reason,
            "failures_since_front": dict(context.situation.failures),
        }


def _old_values(mission: Mission, change: ChangeEvent) -> dict[str, Any]:
    """The values a change replaces, for the log."""
    constraints = mission.get("constraints", {})
    match change.change_type:
        case ChangeType.MIN_SUCCESS_PROBABILITY:
            return {"old_mission_probability_of_success": constraints.get("mission_probability_of_success")}
        case ChangeType.MIN_ASSIGNMENT_PROBABILITY:
            return {"old_min_assignment_probability": constraints.get("min_assignment_probability")}
        case ChangeType.AGENT_TASK_PROBABILITY:
            assert change.agent and change.task
            old = capability(mission, change.agent, change.task).get("probability_of_success")
            return {"old_probability_of_success": old}
        case _:
            return {}
