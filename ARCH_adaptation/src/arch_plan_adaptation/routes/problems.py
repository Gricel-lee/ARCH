"""Routes to start problems, follow their runs and solve them.

``POST /api/problems``                               new problem ID from a mission JSON; solve its first run
``GET  /api/problems``                               every problem, in short
``GET  /api/problems/{problem_id}``                  the manifest of a problem (all its runs)
``GET  /api/problems/{problem_id}/runs/{run_id}``    one run
``POST /api/problems/{problem_id}/runs/{run_id}/solve``  solve the mission JSON of a run with the planner
``GET  /api/problems/{problem_id}/log``              the change log of a problem (every change and outcome)

Solving runs in the background: poll the run until its status is ``done``, ``no_plan`` or ``failed``.
"""

from __future__ import annotations

from pathlib import Path as FilePath
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, status

from arch_plan_adaptation.deps import get_change_log, get_solver, get_store
from arch_plan_adaptation.schemas import (
    Manifest,
    ProblemSummary,
    RunEntry,
    SolveRequest,
    StartRequest,
    StartResponse,
)
from arch_plan_adaptation.services.change_log import ChangeLog
from arch_plan_adaptation.services.ids import PROBLEM_ID_PATTERN, RUN_ID_PATTERN, problem_of
from arch_plan_adaptation.services.solver import RunSolver
from arch_plan_adaptation.storage.problems import ProblemNotFoundError, ProblemStore

router = APIRouter(prefix="/api/problems", tags=["problems"])

Store = Annotated[ProblemStore, Depends(get_store)]
Solver = Annotated[RunSolver, Depends(get_solver)]
Log = Annotated[ChangeLog, Depends(get_change_log)]
ProblemId = Annotated[str, Path(pattern=PROBLEM_ID_PATTERN)]
RunId = Annotated[str, Path(pattern=RUN_ID_PATTERN)]


def read_manifest(store: ProblemStore, problem_id: str) -> Manifest:
    """The manifest of a problem, or a 404 answer."""
    try:
        return store.read_manifest(problem_id)
    except ProblemNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


def read_run(store: ProblemStore, problem_id: str, run_id: str) -> RunEntry:
    """A run of a problem, or a 404 answer."""
    if problem_of(run_id) != problem_id:
        raise HTTPException(status_code=404, detail=f"Run '{run_id}' is not a run of problem {problem_id}")
    try:
        return read_manifest(store, problem_id).run(run_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post("", response_model=StartResponse, status_code=status.HTTP_202_ACCEPTED)
def start_problem(store: Store, solver: Solver, request: StartRequest) -> StartResponse:
    """New problem ID; copy the mission JSON as its first run and (unless ``solve`` is None) solve it."""
    try:
        manifest, entry = store.create_problem(FilePath(request.source_json_path).expanduser())
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Not a mission JSON: {exc}") from exc
    if request.solve is not None:
        entry, _ = solver.submit(entry.run_id, request.solve)
    return StartResponse(
        problem_id=manifest.problem_id,
        run_id=entry.run_id,
        json_path=entry.json_path,
        json_file=str(store.absolute(entry.json_path)),
        output_dir=entry.output_dir,
        status=entry.status,
    )


@router.get("", response_model=list[ProblemSummary])
def list_problems(store: Store) -> list[ProblemSummary]:
    """Every problem in the data folder, oldest first."""
    return [ProblemSummary.of(manifest) for manifest in store.list_manifests()]


@router.get("/{problem_id}", response_model=Manifest)
def get_problem(store: Store, problem_id: ProblemId) -> Manifest:
    """The manifest of a problem: every run, with its files and status."""
    return read_manifest(store, problem_id)


@router.get("/{problem_id}/runs/{run_id}", response_model=RunEntry)
def get_run(store: Store, problem_id: ProblemId, run_id: RunId) -> RunEntry:
    """One run of a problem."""
    return read_run(store, problem_id, run_id)


@router.get("/{problem_id}/log", response_model=list[str])
def get_log(store: Store, log: Log, problem_id: ProblemId) -> list[str]:
    """The lines of the change log of a problem, oldest first: each change, its adaptation and its outcome."""
    read_manifest(store, problem_id)
    return log.lines_of(problem_id)


@router.post("/{problem_id}/runs/{run_id}/solve", response_model=RunEntry, status_code=status.HTTP_202_ACCEPTED)
def solve_run(
    store: Store, solver: Solver, problem_id: ProblemId, run_id: RunId, request: SolveRequest | None = None
) -> RunEntry:
    """Queue the mission JSON of a run to be solved by the planner; returns the run (status ``queued``)."""
    entry = read_run(store, problem_id, run_id)
    if entry.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail=f"Run '{run_id}' is already {entry.status}")
    entry, _ = solver.submit(run_id, request or SolveRequest())
    return entry
