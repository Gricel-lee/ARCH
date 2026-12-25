"""Who an explanation is written for: the ``user`` field of the mission JSON.

Example, at the end of the mission JSON::

    "user": {"role": "domain-expert", "tone": "formal", "format": "bullets", "level_of_detail": "medium"}

Every field is optional and takes the default below. The preferences change how each
section of the explanation is written, not which sections appear.
"""

from __future__ import annotations

from typing import Literal, get_args

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["AI-expert", "domain-expert", "non-expert"]
"""AI-expert: planning / optimisation researcher; domain-expert: farm manager, practitioner or
policy-maker; non-expert: anyone else."""
Tone = Literal["formal", "informal"]
ExplanationFormat = Literal["paragraphs", "bullets"]
LevelOfDetail = Literal["high", "medium", "low"]

ROLES: tuple[str, ...] = get_args(Role)
TONES: tuple[str, ...] = get_args(Tone)
FORMATS: tuple[str, ...] = get_args(ExplanationFormat)
LEVELS_OF_DETAIL: tuple[str, ...] = get_args(LevelOfDetail)


class UserPreferences(BaseModel):
    """How an explanation is written: for whom, in which tone, format and length."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    role: Role = Field(default="domain-expert", description="Who reads the explanation.")
    tone: Tone = Field(default="formal")
    format: ExplanationFormat = Field(default="paragraphs", description="Prose paragraphs or bullet lists.")
    level_of_detail: LevelOfDetail = Field(default="medium", description="Sets the length of each section.")

    def label(self) -> str:
        """One line summary, e.g. ``role domain-expert · tone formal · format bullets · detail medium``."""
        return (
            f"role {self.role} · tone {self.tone} · format {self.format} · detail {self.level_of_detail}"
        )
