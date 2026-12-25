"""Solve the mission JSON of a run with the planner, in the background, one run at a time.

A solve has up to three steps, each a call to the planner REST API:

1. ``plan``: deterministic plan, saved by the planner in the run's output folder;
2. ``pareto``: Pareto front of that plan (EvoChecker), if requested;
3. ``retries``: CP check of the Pareto solutions with all their retries, if requested.

Progress and results are written to the run in the problem's ``manifest.json``. Runs are
solved one at a time, in the order they were queued: the planner allows only one Pareto
front run at a time. Other jobs on a run (e.g. adaptations A2 and A3) use the same queue
(``submit_job``).
"""

from __future__ import annotations

from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from pathlib import Path as FilePath

from arch_plan_adaptation.schemas import PlanSummary, RunEntry, SolveRequest
from arch_plan_adaptation.services.planner_client import PlannerApi, PlannerError
from arch_plan_adaptation.storage.problems import ProblemStore

Job = Callable[[], RunEntry]
"""Work on a run that returns the run's final state."""


class RunSolver:
    """Queue of runs to solve (or other jobs on runs), worked by one thread."""

    def __init__(self, store: ProblemStore, planner: PlannerApi) -> None:
        """Solve runs of ``store`` with ``planner``."""
        self.store: ProblemStore = store
        self.planner: PlannerApi = planner
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="run-solver")

    def submit(self, run_id: str, request: SolveRequest) -> tuple[RunEntry, Future[RunEntry]]:
        """Queue a run; return it (status ``queued``) and the future of its final state."""
        entry = self.store.update_run(
            run_id, status="queued", step=None, message="", solve_options=request.model_dump(mode="json")
        )
        return entry, self._executor.submit(self.solve, run_id, request)

    def submit_job(self, run_id: str, job: Job) -> tuple[RunEntry, Future[RunEntry]]:
        """Queue a job on a run; return the run (status ``queued``) and the future of its final state."""
        entry = self.store.update_run(run_id, status="queued", step=None, message="")
        return entry, self._executor.submit(self._run_job, run_id, job)

    def shutdown(self) -> None:
        """Stop taking runs; queued runs that have not started are dropped."""
        self._executor.shutdown(wait=False, cancel_futures=True)

    def solve(self, run_id: str, request: SolveRequest) -> RunEntry:
        """Run every requested step of a run; the outcome is saved in the manifest and returned."""
        return self._run_job(run_id, lambda: self.solve_steps(run_id, request))

    def _run_job(self, run_id: str, job: Job) -> RunEntry:
        """Run a job; a failure is saved in the run (status ``failed``) instead of being raised."""
        try:
            return job()
        except Exception as error:  # noqa: BLE001 - every failure is recorded in the manifest
            return self.store.update_run(run_id, status="failed", message=str(error) or type(error).__name__)

    def solve_steps(
        self, run_id: str, request: SolveRequest, keep_running: bool = False, keep_plan: bool = False
    ) -> RunEntry:
        """The steps of a solve (plan, Pareto front, retries check), without error handling.

        Args:
            run_id: The run to solve.
            request: The steps to run.
            keep_running: True: a run whose steps all end well stays ``running`` (for a job
                with more work after the solve), instead of becoming ``done``.
            keep_plan: True: skip the plan step and use the ``plan.txt`` already in the run's
                output folder (A2).
        """
        finished = "running" if keep_running else "done"
        self._check_data_dir()
        entry = self.store.update_run(run_id, status="running", message="")
        if not keep_plan:
            entry = self.plan_step(run_id, request)
            if entry.status == "no_plan":
                return entry
        if not request.run_pareto:
            return self.store.update_run(run_id, status=finished)
        entry = self.pareto_step(run_id, request)
        if entry.status == "failed" or not request.check_retries:
            return entry if entry.status == "failed" else self.store.update_run(run_id, status=finished)
        return self.store.update_run(self.retries_step(run_id).run_id, status=finished)

    def plan_step(self, run_id: str, request: SolveRequest) -> RunEntry:
        """Deterministic plan of the run's mission (status ``no_plan`` if none is found)."""
        entry = self.store.update_run(run_id, step="plan")
        result = self.planner.plan(self.store.read_mission(entry.json_path), entry.json_path, request.plan_options)
        plan = PlanSummary.model_validate(result)
        if not plan.found:
            return self.store.update_run(run_id, status="no_plan", plan=plan, message=plan.message)
        return self.store.update_run(run_id, plan=plan, message=_plan_message(plan))

    def pareto_step(self, run_id: str, request: SolveRequest) -> RunEntry:
        """Pareto front of the plan saved for the run (status ``failed`` if EvoChecker fails)."""
        entry = self.store.update_run(run_id, step="pareto")
        state = self.planner.pareto(entry.json_path, request.evolution_params)
        if state.get("state") != "done":
            return self.store.update_run(
                run_id, status="failed", pareto_message=state.get("message", ""), message="Pareto front failed"
            )
        return self.store.update_run(run_id, pareto_message=state.get("message", ""))

    def retries_step(self, run_id: str) -> RunEntry:
        """CP check of the Pareto solutions with all their retries."""
        entry = self.store.update_run(run_id, step="retries")
        checked = self.planner.check_retries(entry.json_path)
        retries = f"{checked.get('passed')} of {checked.get('checked')} Pareto solutions pass with their retries"
        return self.store.update_run(run_id, retries_message=retries)

    def _check_data_dir(self) -> None:
        """Make sure the planner and this app use the same data folder.

        Raises:
            PlannerError: if the planner serves another folder.
        """
        planner_dir = FilePath(self.planner.data_dir()).resolve()
        if planner_dir != self.store.data_dir:
            raise PlannerError(
                f"The planner uses the data folder '{planner_dir}' but this app uses '{self.store.data_dir}': "
                f"start the planner with --data-dir {self.store.data_dir}"
            )


def _plan_message(plan: PlanSummary) -> str:
    """One line on a found plan."""
    parts = [f"plan {plan.status or 'found'}"]
    if plan.objective is not None:
        parts.append(f"objective {plan.objective:g}")
    if plan.timespan is not None:
        parts.append(f"timespan {plan.timespan:g} min")
    return ", ".join(parts)
