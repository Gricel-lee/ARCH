"""Launch EvoChecker on a model and properties file and find its Pareto front and set.

EvoChecker looks for its model checker in ``libs/`` of the working directory and writes its
results in ``data/<PROBLEM>/<ALGORITHM>/`` of the working directory. It is run inside
``<output folder>/evochecker/`` with a temporary ``libs`` link to the EvoChecker ``libs``
folder, so the results stay next to the model files.

EvoChecker is aborted after ``EVOLUTION_PARAMS.TIME_LIMIT_SECONDS``: its whole process group
is killed, including the model checker servers it starts.
"""

from __future__ import annotations

import os
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path as FilePath

from arch_plan.core.uncertainty.config import EVOCHECKER_JAR, UncertaintyConfig

EVOCHECKER_CONFIG_FILE = "evochecker_config.properties"
EVOCHECKER_WORK_DIR = "evochecker"
EVOCHECKER_LOG_FILE = "evochecker_log.txt"


class EvoCheckerError(RuntimeError):
    """EvoChecker is missing, failed, or did not write its results."""


class NoParetoFrontError(EvoCheckerError):
    """EvoChecker ended normally but wrote no Pareto front."""


@dataclass(frozen=True)
class EvoCheckerResult:
    """Files written by one EvoChecker run."""

    front_file: FilePath
    set_file: FilePath
    log_file: FilePath
    elapsed: float
    """Seconds."""


def library_variable() -> str:
    """Environment variable of the native libraries: ``DYLD_LIBRARY_PATH`` on macOS."""
    return "DYLD_LIBRARY_PATH" if sys.platform == "darwin" else "LD_LIBRARY_PATH"


def runtime_dir(evochecker_dir: FilePath) -> FilePath:
    """Folder of the PRISM native libraries for this platform."""
    return evochecker_dir / "libs" / ("runtime-amd64" if sys.platform == "darwin" else "runtime")


def check_installed(evochecker_dir: FilePath) -> FilePath:
    """Path of the EvoChecker jar.

    Raises:
        EvoCheckerError: if the jar or its ``libs`` folder is missing.
    """
    jar = evochecker_dir / EVOCHECKER_JAR
    if not jar.is_file() or not (evochecker_dir / "libs").is_dir():
        raise EvoCheckerError(
            f"EvoChecker not found in {evochecker_dir} (needs {EVOCHECKER_JAR} and libs/). "
            "Set EVOCHECKER.DIRECTORY in config.json or the ARCH_EVOCHECKER_DIR environment variable."
        )
    return jar


def config_properties(
    problem: str,
    model_file: FilePath,
    properties_file: FilePath,
    config: UncertaintyConfig,
    evochecker_dir: FilePath,
) -> str:
    """Content of the EvoChecker ``config.properties`` file."""
    evolution, params = config.EVOLUTION_PARAMS, config.EVOCHECKER
    return "\n".join(
        [
            f"PROBLEM = {problem}",
            f"MODEL_TEMPLATE_FILE = {model_file.resolve()}",
            f"PROPERTIES_FILE = {properties_file.resolve()}",
            f"ALGORITHM = {params.ALGORITHM}",
            f"POPULATION_SIZE = {evolution.POPULATION_SIZE}",
            f"MAX_EVALUATIONS = {evolution.MAX_EVALUATIONS}",
            f"PROCESSORS = {params.PROCESSORS}",
            "INIT_PORT = 8860",
            f"MODEL_CHECKING_ENGINE_LIBS_DIRECTORY = {runtime_dir(evochecker_dir)}",
            "PLOT_PARETO_FRONT = FALSE",
            "VERBOSE = FALSE",
            "EVOCHECKER_TYPE = NORMAL",
            "EVOCHECKER_ENGINE = PRISM",
            "",
        ]
    )


def write_config_properties(
    output_dir: FilePath,
    problem: str,
    model_file: FilePath,
    properties_file: FilePath,
    config: UncertaintyConfig,
    evochecker_dir: FilePath,
) -> FilePath:
    """Write ``evochecker_config.properties`` in ``output_dir`` and return its path."""
    target = output_dir / EVOCHECKER_CONFIG_FILE
    target.write_text(
        config_properties(problem, model_file, properties_file, config, evochecker_dir), encoding="utf-8"
    )
    return target


def find_results(results_dir: FilePath) -> tuple[FilePath, FilePath]:
    """Newest ``*_Front`` file in ``results_dir`` (searched recursively) and its ``*_Set`` file.

    Raises:
        NoParetoFrontError: if there is no front file.
        EvoCheckerError: if the set file of the front is missing.
    """
    fronts = sorted(results_dir.rglob("*_Front"), key=lambda f: f.stat().st_mtime)
    if not fronts:
        raise NoParetoFrontError(f"No EvoChecker Pareto front in {results_dir}")
    front = fronts[-1]
    pareto_set = front.with_name(front.name.removesuffix("_Front") + "_Set")
    if not pareto_set.is_file():
        raise EvoCheckerError(f"Pareto set {pareto_set} is missing")
    return front, pareto_set


def log_tail(log_file: FilePath, lines: int = 20) -> str:
    """Last ``lines`` lines of the EvoChecker log, to show in an error message."""
    if not log_file.is_file():
        return ""
    return "\n".join(log_file.read_text(encoding="utf-8", errors="replace").splitlines()[-lines:])


def stop_process_group(process: subprocess.Popen) -> None:
    """Kill ``process`` and every process it started (its process group), then wait for it."""
    try:
        if hasattr(os, "killpg"):
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
    except ProcessLookupError:
        pass
    process.wait()


def run_with_time_limit(
    command: list[str], work_dir: FilePath, env: dict[str, str], log_file: FilePath, time_limit: float
) -> int:
    """Run ``command`` (output to ``log_file``) and return its exit code.

    The command runs in its own process group, so that it and any process it starts are
    killed if it runs longer than ``time_limit`` seconds (or if Python is interrupted).

    Raises:
        subprocess.TimeoutExpired: if the time limit was reached (the processes are killed).
    """
    with log_file.open("w", encoding="utf-8") as log:
        process = subprocess.Popen(
            command, cwd=work_dir, env=env, stdout=log, stderr=subprocess.STDOUT, start_new_session=True
        )
        try:
            return process.wait(timeout=time_limit)
        except BaseException:
            stop_process_group(process)
            raise


def run_evochecker(
    config_file: FilePath,
    config: UncertaintyConfig,
    evochecker_dir: FilePath,
    time_limit: float | None = None,
) -> EvoCheckerResult:
    """Run EvoChecker with ``config_file`` and return its Pareto front and set files.

    Previous results in ``<config folder>/evochecker/`` are removed first.

    Args:
        config_file: EvoChecker ``config.properties`` file.
        config: Settings from ``config.json``.
        evochecker_dir: Folder with the EvoChecker jar and ``libs/``.
        time_limit: Seconds before EvoChecker is aborted (None = ``TIME_LIMIT_SECONDS`` of config).

    Raises:
        NoParetoFrontError: if EvoChecker ends normally but writes no Pareto front.
        EvoCheckerError: if EvoChecker is missing, fails or is aborted at the time limit.
    """
    jar = check_installed(evochecker_dir)
    output_dir = config_file.parent
    work_dir = output_dir / EVOCHECKER_WORK_DIR
    shutil.rmtree(work_dir, ignore_errors=True)
    work_dir.mkdir(parents=True)
    libs_link = work_dir / "libs"
    libs_link.symlink_to(evochecker_dir / "libs", target_is_directory=True)
    log_file = output_dir / EVOCHECKER_LOG_FILE
    env = dict(os.environ)
    # Only the PRISM libraries: EvoChecker refuses a path list, e.g. when ROS or a Python
    # installation has already set the variable
    env[library_variable()] = str(runtime_dir(evochecker_dir))
    params = config.EVOCHECKER
    command = [
        params.JAVA,
        f"-Xmx{params.JAVA_MAX_HEAP}",
        "-Djava.awt.headless=true",
        "-jar",
        str(jar),
        str(config_file.resolve()),
    ]
    limit = config.EVOLUTION_PARAMS.TIME_LIMIT_SECONDS if time_limit is None else time_limit
    started = time.perf_counter()
    try:
        returncode = run_with_time_limit(command, work_dir, env, log_file, limit)
    except subprocess.TimeoutExpired as error:
        raise EvoCheckerError(
            f"EvoChecker aborted: it did not finish within the time limit of {limit:g} s "
            f"(EVOLUTION_PARAMS.TIME_LIMIT_SECONDS), see {log_file}"
        ) from error
    except FileNotFoundError as error:
        raise EvoCheckerError(f"Java executable '{params.JAVA}' not found") from error
    finally:
        libs_link.unlink(missing_ok=True)
    elapsed = time.perf_counter() - started
    if returncode != 0:
        raise EvoCheckerError(f"EvoChecker exited with code {returncode}, see {log_file}:\n{log_tail(log_file)}")
    try:
        front, pareto_set = find_results(work_dir)
    except EvoCheckerError as error:
        raise type(error)(f"{error}: see {log_file}:\n{log_tail(log_file)}") from error
    return EvoCheckerResult(front, pareto_set, log_file, elapsed)
