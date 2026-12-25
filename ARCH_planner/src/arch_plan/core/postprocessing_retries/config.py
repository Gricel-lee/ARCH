"""Settings of the CP check read from the optional ``RETRY_CHECK`` section of ``config.json``::

    "RETRY_CHECK": {"TIME_LIMIT_SECONDS": 60.0}

Without the section (or the file), the defaults below are used.
"""

from __future__ import annotations

import json
from pathlib import Path as FilePath

from pydantic import Field

from arch_plan.core.uncertainty.config import DEFAULT_CONFIG_FILE, ConfigModel

CONFIG_SECTION = "RETRY_CHECK"


class RetryCheckParams(ConfigModel):
    """Settings of the CP check of the Pareto solutions."""

    TIME_LIMIT_SECONDS: float = Field(
        default=60.0, gt=0, description="Solver time limit per Pareto solution."
    )


def load_retry_check_params(config_file: str | FilePath = DEFAULT_CONFIG_FILE) -> RetryCheckParams:
    """``RETRY_CHECK`` of ``config_file``, or the defaults if the file or the section is missing."""
    path = FilePath(config_file)
    if not path.is_file():
        return RetryCheckParams()
    data = json.loads(path.read_text(encoding="utf-8"))
    return RetryCheckParams.model_validate(data.get(CONFIG_SECTION, {}))
