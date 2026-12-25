"""Settings of EvoChecker read from the project ``config.json``.

Both sections are required; every field of ``EVOCHECKER`` is required::

    {
        "EVOLUTION_PARAMS": {"POPULATION_SIZE": 100, "MAX_EVALUATIONS": 200, "TIME_LIMIT_SECONDS": 3600},
        "EVOCHECKER": {
            "DIRECTORY": "apps/EvoChecker",
            "ALGORITHM": "NSGAII",
            "PROCESSORS": 1,
            "JAVA": "java",
            "JAVA_MAX_HEAP": "3g"
        }
    }

A relative ``DIRECTORY`` is relative to the folder of ``config.json``. The environment
variable ``ARCH_EVOCHECKER_DIR`` overrides it.
"""

from __future__ import annotations

import json
import os
from pathlib import Path as FilePath
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EVOCHECKER_DIR_ENV_VAR = "ARCH_EVOCHECKER_DIR"
EVOCHECKER_JAR = "EvoChecker-1.1.0.jar"
PROJECT_ROOT = FilePath(__file__).resolve().parents[4]
"""Folder that holds ``src/``, ``apps/`` and ``config.json``."""
DEFAULT_CONFIG_FILE = PROJECT_ROOT / "config.json"


class ConfigModel(BaseModel):
    """Base of the config models: unknown keys are errors, values are immutable."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class EvolutionParams(ConfigModel):
    """Parameters of the genetic algorithm."""

    POPULATION_SIZE: int = Field(default=100, ge=2)
    MAX_EVALUATIONS: int = Field(default=200, ge=1)
    TIME_LIMIT_SECONDS: float = Field(
        default=3600.0, gt=0, description="EvoChecker is aborted if it runs longer than this."
    )


class EvoCheckerParams(ConfigModel):
    """Where EvoChecker is installed and how it is run."""

    DIRECTORY: str = Field(min_length=1, description="EvoChecker folder (jar and libs/), relative to config.json.")
    ALGORITHM: Literal["NSGAII", "SPEA2", "MOCELL", "RANDOM"] = Field(description="Genetic algorithm.")
    PROCESSORS: int = Field(ge=1, description="Processors used by EvoChecker.")
    JAVA: str = Field(min_length=1, description="Java executable.")
    JAVA_MAX_HEAP: str = Field(min_length=1, description="-Xmx value of the Java VM, e.g. 3g.")


class UncertaintyConfig(ConfigModel):
    """``config.json`` content used to generate alternative plans."""

    EVOLUTION_PARAMS: EvolutionParams
    EVOCHECKER: EvoCheckerParams

    def evochecker_dir(self, base_dir: str | FilePath = PROJECT_ROOT) -> FilePath:
        """EvoChecker folder: ``ARCH_EVOCHECKER_DIR`` if set, else ``DIRECTORY`` (from ``base_dir``)."""
        directory = FilePath(os.environ.get(EVOCHECKER_DIR_ENV_VAR) or self.EVOCHECKER.DIRECTORY)
        return (directory if directory.is_absolute() else FilePath(base_dir) / directory).resolve()


def save_evolution_params(
    params: EvolutionParams, config_file: str | FilePath = DEFAULT_CONFIG_FILE
) -> FilePath:
    """Write ``params`` as the ``EVOLUTION_PARAMS`` section of ``config_file`` and return its path.

    Other sections of the file are kept.

    Raises:
        FileNotFoundError: if ``config_file`` does not exist (it must also hold ``EVOCHECKER``).
    """
    path = FilePath(config_file).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    data["EVOLUTION_PARAMS"] = params.model_dump(mode="json")
    path.write_text(json.dumps(data, indent=4) + "\n", encoding="utf-8")
    return path


def load_config(config_file: str | FilePath = DEFAULT_CONFIG_FILE) -> tuple[UncertaintyConfig, FilePath]:
    """Read and validate ``config.json``.

    Keys not used here (other sections of the file) are ignored.

    Returns:
        The settings and the folder of the config file (base of relative paths).
    """
    path = FilePath(config_file).resolve()
    data = json.loads(path.read_text(encoding="utf-8"))
    used = {key: data[key] for key in UncertaintyConfig.model_fields if key in data}
    return UncertaintyConfig.model_validate(used), path.parent
