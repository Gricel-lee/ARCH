"""Generate the Pareto front of a stored mission's plan with EvoChecker, in the background.

This is the use case behind the ``/api/pareto`` routes. EvoChecker can run for minutes,
so a run is started in a worker thread (``ParetoRunner.start``) and its progress is read
with ``ParetoRunner.current``. Only one run at a time is allowed: EvoChecker uses fixed
ports for its model checker servers.

The run uses the mission file and the plan saved next to it
(``output_<name>/plan.txt``), and writes ``output_<name>/plan_alternatives.json``.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from pathlib import Path as FilePath
from typing import Literal

from arch_plan.core.uncertainty.alternatives import generate_alternative_plans
from arch_plan.core.uncertainty.config import EvolutionParams, UncertaintyConfig, load_config
from arch_plan.core.uncertainty.evochecker import EVOCHECKER_LOG_FILE
from arch_plan.core.uncertainty.solution import ALTERNATIVES_FILE, PlanAlternatives, load_alternatives
from arch_plan.storage.store import MissionStore

RunState = Literal["running", "done", "error"]


class ParetoBusyError(RuntimeError):
    """Raised when a Pareto front run is started while another one is running."""


@dataclass
class ParetoRun:
    """State of one Pareto front run."""

    mission_path: str
    started: float = field(default_factory=time.time)
    """Unix time at which the run started."""
    state: RunState = "running"
    finished: float | None = None
    """Unix time at which the run ended (None while running)."""
    message: str = ""
    """Error message, or a short summary when done."""
    log_file: FilePath | None = None

    @property
    def elapsed(self) -> float:
        """Seconds since the start (until the end once finished)."""
        return (self.finished or time.time()) - self.started

    def log_tail(self, lines: int = 12) -> list[str]:
        """Last ``lines`` lines of the EvoChecker log of this run (empty if it has not written one yet).

        A log older than the start of the run belongs to a previous run and is not shown.
        """
        if self.log_file is None or not self.log_file.is_file():
            return []
        if self.log_file.stat().st_mtime < self.started:
            return []
        text = self.log_file.read_text(encoding="utf-8", errors="replace")
        return text.splitlines()[-lines:]


def alternatives_file(store: MissionStore, mission_path: str) -> FilePath:
    """Where the Pareto front of a mission is saved: ``output_<name>/plan_alternatives.json``."""
    return store.plan_file(mission_path).with_name(ALTERNATIVES_FILE)


def read_saved_alternatives(store: MissionStore, mission_path: str) -> tuple[PlanAlternatives, FilePath]:
    """The saved Pareto front of a mission and its file.

    Raises:
        FileNotFoundError: if no Pareto front was saved for the mission.
        StoreError: if the mission path is refused.
    """
    target = alternatives_file(store, mission_path)
    if not target.is_file():
        raise FileNotFoundError(f"No Pareto front saved for '{mission_path}'")
    return load_alternatives(target), target


def plan_is_newer(store: MissionStore, mission_path: str) -> bool:
    """True if the saved plan was written after the saved Pareto front (the front is out of date)."""
    plan, front = store.plan_file(mission_path), alternatives_file(store, mission_path)
    return plan.is_file() and front.is_file() and plan.stat().st_mtime > front.stat().st_mtime


class ParetoRunner:
    """Runs at most one EvoChecker job at a time, in a worker thread."""

    def __init__(self, store: MissionStore, config_file: FilePath) -> None:
        """Run jobs on missions of ``store``; relative paths of the config are resolved from ``config_file``."""
        self.store: MissionStore = store
        self.config_file: FilePath = config_file
        self._lock = threading.Lock()
        self._run: ParetoRun | None = None

    def current(self) -> ParetoRun | None:
        """The running run, or the last one (None if no run was started)."""
        return self._run

    def start(self, mission_path: str, evolution_params: EvolutionParams | None = None) -> ParetoRun:
        """Start a run on a stored mission and its saved plan.

        Args:
            mission_path: Mission path relative to the data folder.
            evolution_params: Values used instead of ``EVOLUTION_PARAMS`` of ``config.json``
                (None = the file's values).

        Raises:
            StoreError: if the mission path is refused.
            FileNotFoundError: if the mission or its saved plan does not exist.
            ParetoBusyError: if a run is already in progress.
        """
        mission_file = self.store.resolve(mission_path)
        if not mission_file.is_file():
            raise FileNotFoundError(f"No mission file '{mission_path}'")
        if not self.store.plan_file(mission_path).is_file():
            raise FileNotFoundError(f"No plan saved for '{mission_path}': generate a deterministic plan first")
        with self._lock:
            if self._run is not None and self._run.state == "running":
                raise ParetoBusyError(f"A Pareto front is already being generated for '{self._run.mission_path}'")
            log_file = self.store.plan_file(mission_path).with_name(EVOCHECKER_LOG_FILE)
            run = ParetoRun(mission_path=mission_path, log_file=log_file)
            self._run = run
        threading.Thread(target=self._execute, args=(run, mission_file, evolution_params), daemon=True).start()
        return run

    def run_config(self, evolution_params: EvolutionParams | None = None) -> UncertaintyConfig:
        """Settings of ``config.json``, with ``evolution_params`` instead of its ``EVOLUTION_PARAMS`` if given."""
        config = load_config(self.config_file)[0]
        if evolution_params is None:
            return config
        return config.model_copy(update={"EVOLUTION_PARAMS": evolution_params})

    def _execute(self, run: ParetoRun, mission_file: FilePath, evolution_params: EvolutionParams | None) -> None:
        """Body of the worker thread: run EvoChecker and record the outcome in ``run``."""
        try:
            config = self.run_config(evolution_params)
            result = generate_alternative_plans(mission_file, config_file=self.config_file, config=config)
            count = len(result.alternatives.pareto)
            how = (
                f"in {result.evochecker.elapsed:.1f} s"
                if result.evochecker is not None
                else "(no task can be retried: EvoChecker not needed)"
            )
            run.message = (
                f"{count} solution{'' if count == 1 else 's'} {how}, "
                f"saved to {self.store.relative(result.alternatives_file)}"
            )
            run.state = "done"
        except Exception as error:  # noqa: BLE001 - every failure is reported to the UI
            run.message = str(error) or type(error).__name__
            run.state = "error"
        finally:
            run.finished = time.time()
