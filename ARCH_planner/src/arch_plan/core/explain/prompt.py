"""Chat messages that ask the model for the explanation of one Pareto solution.

The text of the prompt lives in ``prompts/system.md`` and ``prompts/user.md`` (``$name``
placeholders, see ``string.Template``), so it can be edited without changing code. The
user preferences only change the guidance put into the placeholders.

The model answers with a JSON object (``ExplanationSections``), one field per section;
the headings of the four sections are added in code, so they always appear.
"""

from __future__ import annotations

from pathlib import Path as FilePath
from string import Template
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from arch_plan.core.explain.context import ExplanationContext
from arch_plan.core.explain.preferences import UserPreferences

PROMPTS_DIR: FilePath = FilePath(__file__).resolve().parent / "prompts"
SYSTEM_TEMPLATE = "system.md"
USER_TEMPLATE = "user.md"

ROLE_GUIDANCE: dict[str, str] = {
    "AI-expert": "An AI planning and optimisation researcher. Technical terms (Pareto front, retries, "
    "probability of success, expected cost, constraint programming) can be used without explanation.",
    "domain-expert": "A domain expert (practitioner, farm manager or policy-maker) who knows the work in "
    "the field, but not the planning methods. Use the words of the field; avoid AI and optimisation jargon.",
    "non-expert": "Someone with no planning or domain background. Use plain, everyday words and explain "
    "what every metric means in one short phrase.",
}
WHAT_MATTERS_GUIDANCE: dict[str, str] = {
    "AI-expert": "why this solution sits where it does on the Pareto front: how its retries trade the "
    "probability of success against the expected cost, using the given front_position values.",
    "domain-expert": "the risks and what to watch during execution: the tasks with the most retries, the "
    "most fatigued worker, the agent that finishes last, worker fatigue and safety, and the trade-off "
    "between cost and reliability.",
    "non-expert": "a short plain-language summary of what will happen and a clear recommendation: whether "
    "this plan can be used, based only on the given facts.",
}
QUALITY_GUIDANCE: dict[str, str] = {
    "AI-expert": "also compare the solution with the rest of the Pareto front using front_position, e.g. "
    "its rank by probability and by cost, and how much more costly it is than the cheapest solution.",
    "domain-expert": "do not compare with other solutions.",
    "non-expert": "do not compare with other solutions.",
}
TONE_GUIDANCE: dict[str, str] = {
    "formal": "formal and impersonal, as in a technical report.",
    "informal": "informal and conversational (address the reader as 'you'), but still professional.",
}
FORMAT_GUIDANCE: dict[str, str] = {
    "paragraphs": "prose paragraphs; no bullet lists.",
    "bullets": "bullet lists (lines starting with '- '), short items; no long paragraphs.",
}
DETAIL_GUIDANCE: dict[str, str] = {
    "high": "high detail: 2 to 3 paragraphs (or 6 to 10 bullets) per section; mention every agent.",
    "medium": "medium detail: 1 to 2 paragraphs (or 3 to 6 bullets) per section; only the key facts.",
    "low": "low detail: 1 to 3 sentences (or 2 to 3 bullets) per section; only the most important fact.",
}


class ChatMessage(BaseModel):
    """One message of the chat sent to the model."""

    model_config = ConfigDict(frozen=True)

    role: Literal["system", "user", "assistant"]
    content: str


class ExplanationSections(BaseModel):
    """The model's answer: the Markdown body of each section (without headings)."""

    model_config = ConfigDict(extra="ignore")

    plan_overview_best_case: str = Field(min_length=1, description="1.1 What the plan does when no task fails.")
    plan_overview_worst_case: str = Field(min_length=1, description="1.2 The worst case, every retry used.")
    what_matters: str = Field(min_length=1, description="2. What matters for the reader.")
    quality_of_service: str = Field(min_length=1, description="3. Metrics of the solution.")
    constraint_violations: str = Field(min_length=1, description="4. Constraints not met (or none).")


SECTION_HEADINGS: tuple[str, ...] = (
    "1. Plan overview",
    "2. What matters for you",
    "3. Quality of service",
    "4. Constraint violations",
)
SUBSECTION_HEADINGS: tuple[str, ...] = (
    "1.1 Best case: no task fails",
    "1.2 Worst case: every retry is used",
)


def sections_markdown(sections: ExplanationSections) -> str:
    """The four sections with their fixed ``##`` headings (and the two ``###`` parts of section 1)."""
    parts = [
        f"## {SECTION_HEADINGS[0]}",
        f"### {SUBSECTION_HEADINGS[0]}",
        sections.plan_overview_best_case.strip(),
        f"### {SUBSECTION_HEADINGS[1]}",
        sections.plan_overview_worst_case.strip(),
        f"## {SECTION_HEADINGS[1]}",
        sections.what_matters.strip(),
        f"## {SECTION_HEADINGS[2]}",
        sections.quality_of_service.strip(),
        f"## {SECTION_HEADINGS[3]}",
        sections.constraint_violations.strip(),
    ]
    return "\n\n".join(parts) + "\n"


class PromptBuilder:
    """Turns the context of a solution and the user preferences into chat messages."""

    def __init__(self, prompts_dir: str | FilePath = PROMPTS_DIR) -> None:
        """Read the templates ``system.md`` and ``user.md`` from ``prompts_dir``."""
        folder = FilePath(prompts_dir)
        self.system_template: str = (folder / SYSTEM_TEMPLATE).read_text(encoding="utf-8")
        self.user_template: Template = Template((folder / USER_TEMPLATE).read_text(encoding="utf-8"))

    def system_message(self) -> ChatMessage:
        """What the model is, the rules, and the fields of the answer."""
        return ChatMessage(role="system", content=self.system_template)

    def user_message(self, context: ExplanationContext, preferences: UserPreferences) -> ChatMessage:
        """The reader's preferences and the facts about the solution."""
        content = self.user_template.substitute(
            solution=context.solution,
            mission=context.mission.name,
            role_guidance=ROLE_GUIDANCE[preferences.role],
            tone_guidance=TONE_GUIDANCE[preferences.tone],
            format_guidance=FORMAT_GUIDANCE[preferences.format],
            detail_guidance=DETAIL_GUIDANCE[preferences.level_of_detail],
            what_matters_guidance=WHAT_MATTERS_GUIDANCE[preferences.role],
            quality_guidance=QUALITY_GUIDANCE[preferences.role],
            context=context.to_prompt_json(),
        )
        return ChatMessage(role="user", content=content)

    def messages(self, context: ExplanationContext, preferences: UserPreferences) -> list[ChatMessage]:
        """System and user messages of one explanation request."""
        return [self.system_message(), self.user_message(context, preferences)]

    @staticmethod
    def answer_schema() -> dict[str, object]:
        """JSON schema the answer must follow (Ollama structured output)."""
        return ExplanationSections.model_json_schema()
