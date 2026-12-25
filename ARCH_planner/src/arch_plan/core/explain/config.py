"""Settings of the explanation model, read from the optional ``EXPLANATION`` section of ``config.json``::

    "EXPLANATION": {
        "MODEL": "qwen3:8b",
        "HOST": "http://localhost:11434",
        "TEMPERATURE": 0.2,
        "TIMEOUT_SECONDS": 600.0,
        "CONTEXT_TOKENS": 16384,
        "THINK": false
    }

Without the section (or the file), the defaults below are used. Any model pulled in Ollama
can be used by changing ``MODEL`` (e.g. ``qwen3:14b``, ``llama3.1:8b``).

The environment variable ``ARCH_OLLAMA_HOST`` overrides ``HOST`` (e.g. to reach the Ollama
server of the host machine from a Docker container).
"""

from __future__ import annotations

import json
import os
from pathlib import Path as FilePath

from pydantic import Field

from arch_plan.core.uncertainty.config import DEFAULT_CONFIG_FILE, ConfigModel

CONFIG_SECTION = "EXPLANATION"
OLLAMA_HOST_ENV_VAR: str = "ARCH_OLLAMA_HOST"
"""Environment variable that overrides ``EXPLANATION.HOST``."""


class ExplainParams(ConfigModel):
    """Which Ollama model generates the explanations, and how."""

    MODEL: str = Field(default="qwen3:8b", min_length=1, description="Ollama model name (with its tag).")
    HOST: str = Field(default="http://localhost:11434", min_length=1, description="URL of the Ollama server.")
    TEMPERATURE: float = Field(default=0.2, ge=0, le=2, description="Low values keep the text close to the facts.")
    TIMEOUT_SECONDS: float = Field(default=600.0, gt=0, description="Longest wait for one answer of the model.")
    CONTEXT_TOKENS: int = Field(
        default=16384, ge=2048, description="Context window (num_ctx) asked to Ollama; the prompt must fit in it."
    )
    THINK: bool | None = Field(
        default=False,
        description="False turns off the thinking of models that think (e.g. Qwen3), for faster answers; "
        "None does not send the option (for models that do not support it).",
    )


def load_explain_params(config_file: str | FilePath = DEFAULT_CONFIG_FILE) -> ExplainParams:
    """``EXPLANATION`` of ``config_file``, or the defaults if the file or the section is missing.

    ``HOST`` is replaced by ``ARCH_OLLAMA_HOST`` when that environment variable is set.
    """
    path = FilePath(config_file)
    section: dict = {}
    if path.is_file():
        section = dict(json.loads(path.read_text(encoding="utf-8")).get(CONFIG_SECTION, {}))
    host = os.environ.get(OLLAMA_HOST_ENV_VAR)
    if host:
        section["HOST"] = host
    return ExplainParams.model_validate(section)
