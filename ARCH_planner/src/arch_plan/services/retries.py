"""Check the saved Pareto front of a stored mission with CP, with every retry in the plan.

This is the use case behind the ``/api/pareto/retries`` routes. The check reads
``output_<name>/plan_alternatives.json`` and writes ``output_<name>/plan_alternatives_retriesOK.json``
(and ``output_<name>/retries/plan_retries_<id>.txt``). Each Pareto solution takes about a second
to check, so the check runs within the request.
"""

from __future__ import annotations

from pathlib import Path as FilePath

from arch_plan.core.postprocessing_retries import (
    RETRIES_OK_FILE,
    PlanAlternativesRetries,
    check_alternatives_file,
    load_alternatives_retries,
)
from arch_plan.services.pareto import alternatives_file
from arch_plan.storage.store import MissionStore


def retries_ok_file(store: MissionStore, mission_path: str) -> FilePath:
    """Where the checked Pareto front of a mission is saved: ``output_<name>/plan_alternatives_retriesOK.json``."""
    return store.plan_file(mission_path).with_name(RETRIES_OK_FILE)


def read_saved_retries(store: MissionStore, mission_path: str) -> tuple[PlanAlternativesRetries, FilePath]:
    """The saved CP check of a mission's Pareto front and its file.

    Raises:
        FileNotFoundError: if the Pareto front of the mission was not checked yet.
        StoreError: if the mission path is refused.
    """
    target = retries_ok_file(store, mission_path)
    if not target.is_file():
        raise FileNotFoundError(f"No CP check of the Pareto front saved for '{mission_path}'")
    return load_alternatives_retries(target), target


def front_is_newer(store: MissionStore, mission_path: str) -> bool:
    """True if the Pareto front was saved after its CP check (the check is out of date)."""
    front, checked = alternatives_file(store, mission_path), retries_ok_file(store, mission_path)
    return front.is_file() and checked.is_file() and front.stat().st_mtime > checked.stat().st_mtime


def run_retry_check(
    store: MissionStore, mission_path: str, config_file: FilePath
) -> tuple[PlanAlternativesRetries, FilePath]:
    """Check every saved Pareto solution of a mission with CP and save the results.

    Args:
        store: The data folder.
        mission_path: Mission path relative to the data folder.
        config_file: ``config.json`` with the optional ``RETRY_CHECK`` section.

    Raises:
        StoreError: if the mission path is refused.
        FileNotFoundError: if the mission or its Pareto front does not exist.
        ValueError: if the mission is not valid, or its plan does not match the mission.
    """
    mission_file = store.resolve(mission_path)
    if not mission_file.is_file():
        raise FileNotFoundError(f"No mission file '{mission_path}'")
    if not alternatives_file(store, mission_path).is_file():
        raise FileNotFoundError(f"No Pareto front saved for '{mission_path}': generate it first")
    run = check_alternatives_file(mission_file, config_file=config_file)
    return run.alternatives, run.alternatives_file
