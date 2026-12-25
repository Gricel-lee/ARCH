"""Routes to generate and read the Pareto front (EvoChecker) of a mission's plan.

``GET /api/pareto/config``          ``EVOLUTION_PARAMS`` of ``config.json``
``PUT /api/pareto/config``          validate and save them (other sections are kept)
``POST /api/pareto/runs``           start a run on a stored mission and its saved plan
``GET /api/pareto/runs/current``    progress of the current (or last) run
``GET /api/pareto/saved``           the Pareto front saved next to a stored mission
``POST /api/pareto/retries/check``  check the saved Pareto front with CP, with every retry in the plan
``GET /api/pareto/retries/saved``   the solutions of the saved check that meet every mission constraint
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import ValidationError

from arch_plan.api.deps import get_pareto_runner, get_store
from arch_plan.api.schemas import (
    ParetoConfigOut,
    ParetoRunOut,
    ParetoRunRequest,
    RetryCheckRequest,
    SavedPareto,
    SavedRetries,
)
from arch_plan.core.uncertainty.config import EvolutionParams, load_config, save_evolution_params
from arch_plan.services.pareto import ParetoBusyError, ParetoRunner, plan_is_newer, read_saved_alternatives
from arch_plan.services.retries import front_is_newer, read_saved_retries, run_retry_check
from arch_plan.storage.store import MissionStore, StoreError

router = APIRouter(prefix="/api/pareto", tags=["pareto"])

Store = Annotated[MissionStore, Depends(get_store)]
Runner = Annotated[ParetoRunner, Depends(get_pareto_runner)]


def _config_out(request: Request, params: EvolutionParams) -> ParetoConfigOut:
    """Response with the evolution parameters and the path of ``config.json``."""
    return ParetoConfigOut(config_file=str(request.app.state.config_file), evolution_params=params)


@router.get("/config", response_model=ParetoConfigOut)
def read_config(request: Request) -> ParetoConfigOut:
    """``EVOLUTION_PARAMS`` of ``config.json``."""
    config_file = request.app.state.config_file
    if not config_file.is_file():
        raise HTTPException(status_code=404, detail=f"No config.json at {config_file}")
    try:
        config, _ = load_config(config_file)
    except (ValueError, ValidationError) as exc:
        raise HTTPException(status_code=422, detail=f"config.json cannot be read: {exc}") from exc
    return _config_out(request, config.EVOLUTION_PARAMS)


@router.put("/config", response_model=ParetoConfigOut)
def write_config(request: Request, params: EvolutionParams) -> ParetoConfigOut:
    """Save ``EVOLUTION_PARAMS`` into ``config.json`` (other sections of the file are kept)."""
    try:
        save_evolution_params(params, request.app.state.config_file)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"No config.json at {request.app.state.config_file}") from exc
    return _config_out(request, params)


@router.post("/runs", response_model=ParetoRunOut, status_code=status.HTTP_202_ACCEPTED)
def start_run(runner: Runner, body: ParetoRunRequest) -> ParetoRunOut:
    """Start generating the Pareto front; poll ``/api/pareto/runs/current`` for its progress."""
    try:
        run = runner.start(body.mission_path, body.evolution_params)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ParetoBusyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return ParetoRunOut.from_run(run)


@router.get("/runs/current", response_model=ParetoRunOut)
def current_run(runner: Runner) -> ParetoRunOut:
    """Progress of the current run, or the outcome of the last one."""
    return ParetoRunOut.from_run(runner.current())


@router.get("/saved", response_model=SavedPareto)
def saved_pareto(store: Store, mission_path: Annotated[str, Query(min_length=1)]) -> SavedPareto:
    """The Pareto front saved next to a stored mission."""
    try:
        alternatives, target = read_saved_alternatives(store, mission_path)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Saved Pareto front cannot be read: {exc}") from exc
    return SavedPareto(
        mission_path=mission_path,
        alternatives_file=store.relative(target),
        alternatives=alternatives,
        plan_is_newer=plan_is_newer(store, mission_path),
    )


@router.post("/retries/check", response_model=SavedRetries)
def check_retries(request: Request, store: Store, body: RetryCheckRequest) -> SavedRetries:
    """Check every saved Pareto solution with CP, with all its retries in the plan, and save the results."""
    try:
        alternatives, target = run_retry_check(store, body.mission_path, request.app.state.config_file)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"The Pareto front cannot be checked: {exc}") from exc
    return SavedRetries.from_check(body.mission_path, store.relative(target), alternatives, False)


@router.get("/retries/saved", response_model=SavedRetries)
def saved_retries(store: Store, mission_path: Annotated[str, Query(min_length=1)]) -> SavedRetries:
    """The solutions of the saved CP check that meet every mission constraint with their retries."""
    try:
        alternatives, target = read_saved_retries(store, mission_path)
    except StoreError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"Saved CP check cannot be read: {exc}") from exc
    return SavedRetries.from_check(
        mission_path, store.relative(target), alternatives, front_is_newer(store, mission_path)
    )
