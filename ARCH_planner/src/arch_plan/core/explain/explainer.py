"""Explain one Pareto solution (checked with its retries) to a user, with a local model.

``Explainer`` composes the context builder, the prompt builder and a model client::

    explainer = Explainer(OllamaClient(load_explain_params()))
    explanation = explainer.explain(mission, alternatives, solution_id=3, preferences=UserPreferences())

``explain_mission_file`` does the same from the files of a mission and saves the Markdown
as ``output_<json name>/explanation_<n>.md``.
"""

from __future__ import annotations

import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path as FilePath

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from arch_plan.core.explain.builder import best_case_check, build_context, find_solution
from arch_plan.core.explain.config import load_explain_params
from arch_plan.core.explain.context import ExplanationContext
from arch_plan.core.explain.numbers import unverified_numbers
from arch_plan.core.explain.ollama_client import ChatClient, ExplanationModelError, OllamaClient
from arch_plan.core.explain.output import write_explanation
from arch_plan.core.explain.preferences import UserPreferences
from arch_plan.core.explain.prompt import (
    ChatMessage,
    ExplanationSections,
    PromptBuilder,
    sections_markdown,
)
from arch_plan.core.mission_loader import Mission, load_mission
from arch_plan.core.postprocessing_retries.output import output_dir, retries_ok_path
from arch_plan.core.postprocessing_retries.schemas import (
    PlanAlternativesRetries,
    RetryCheck,
    load_alternatives_retries,
)
from arch_plan.core.uncertainty.config import DEFAULT_CONFIG_FILE


class Explanation(BaseModel):
    """An explanation of one Pareto solution, in Markdown."""

    model_config = ConfigDict(frozen=True)

    solution_id: int
    mission: str = Field(description="metadata.name of the mission.")
    preferences: UserPreferences
    model: str = Field(description="Model that wrote the sections.")
    created: str = Field(description="Local date and time, ISO format.")
    elapsed_seconds: float = Field(ge=0, description="Time spent by the model.")
    sections: ExplanationSections
    markdown: str = Field(description="Title, summary line and the four sections.")
    unverified_numbers: list[str] = Field(
        default_factory=list, description="Numbers of the sections that are not in the input data (check them)."
    )
    file: str | None = Field(default=None, description="Where the Markdown was saved, if it was.")


def section_texts(sections: ExplanationSections) -> str:
    """The text written by the model (all sections, without the headings added in code)."""
    return "\n\n".join(str(text) for text in sections.model_dump().values())


def explanation_title(context: ExplanationContext) -> str:
    """``# Explanation of Pareto solution #3 (section3)``."""
    return f"# Explanation of Pareto solution #{context.solution} ({context.mission.name})"


def summary_line(context: ExplanationContext, preferences: UserPreferences, model: str, created: str) -> str:
    """Italic line with the key metrics, the preferences, the model and the date."""
    qos = context.quality_of_service
    return (
        f"*P(success) {qos.probability_of_success} · expected cost {qos.expected_cost_min} min · "
        f"{preferences.label()} · model {model} · {created}*"
    )


def explanation_markdown(
    context: ExplanationContext, preferences: UserPreferences, model: str, created: str, sections: ExplanationSections
) -> str:
    """The full Markdown document of an explanation."""
    header = f"{explanation_title(context)}\n\n{summary_line(context, preferences, model, created)}\n\n"
    return header + sections_markdown(sections)


class Explainer:
    """Builds the facts of a solution, asks the model, and assembles the Markdown explanation."""

    def __init__(self, client: ChatClient, prompts: PromptBuilder | None = None, attempts: int = 2) -> None:
        """Ask ``client``, with the prompts of ``prompts``.

        Args:
            client: The model client (e.g. ``OllamaClient``).
            prompts: The prompt builder (default: templates of ``prompts/``).
            attempts: How many times the model is asked when its answer is not valid JSON.
        """
        self.client: ChatClient = client
        self.prompts: PromptBuilder = prompts or PromptBuilder()
        self.attempts: int = max(1, attempts)

    def context(
        self,
        mission: Mission,
        alternatives: PlanAlternativesRetries,
        solution_id: int,
        preferences: UserPreferences,
        best: RetryCheck,
    ) -> ExplanationContext:
        """Facts given to the model; the comparison with the front is only given to AI experts."""
        return build_context(
            mission,
            alternatives,
            solution_id,
            best,
            include_front=preferences.role == "AI-expert",
            all_retries=preferences.level_of_detail == "high",
        )

    def ask(self, messages: Sequence[ChatMessage]) -> ExplanationSections:
        """The model's sections, asking again if the answer does not follow the schema.

        Raises:
            ExplanationModelError: if the model cannot answer, or never answers with valid sections.
        """
        problem = ""
        for _ in range(self.attempts):
            answer = self.client.chat(messages, schema=self.prompts.answer_schema())
            try:
                return ExplanationSections.model_validate_json(answer)
            except ValidationError as error:
                problem = str(error).splitlines()[0]
        raise ExplanationModelError(
            f"The model '{self.client.model}' did not answer with the expected sections "
            f"after {self.attempts} attempt(s): {problem}"
        )

    def explain(
        self,
        mission: Mission,
        alternatives: PlanAlternativesRetries,
        solution_id: int,
        preferences: UserPreferences | None = None,
        best: RetryCheck | None = None,
    ) -> Explanation:
        """Explanation of Pareto solution ``solution_id``.

        Args:
            mission: The mission the plan was made for.
            alternatives: The plan and its Pareto solutions checked with their retries.
            solution_id: ``paretoSolutionId`` of the solution to explain.
            preferences: Who the explanation is for (default: the mission's ``user``, or the defaults).
            best: Values of the plan without retries (default: computed with ``best_case_check``).

        Raises:
            KeyError: if there is no solution ``solution_id``.
            ExplanationModelError: if the model cannot answer.
        """
        find_solution(alternatives, solution_id)
        preferences = preferences or mission.spec.user or UserPreferences()
        best = best or best_case_check(mission, alternatives)
        context = self.context(mission, alternatives, solution_id, preferences, best)
        started = time.perf_counter()
        sections = self.ask(self.prompts.messages(context, preferences))
        elapsed = time.perf_counter() - started
        created = datetime.now().isoformat(timespec="seconds")
        return Explanation(
            solution_id=solution_id,
            mission=context.mission.name,
            preferences=preferences,
            model=self.client.model,
            created=created,
            elapsed_seconds=round(elapsed, 2),
            sections=sections,
            markdown=explanation_markdown(context, preferences, self.client.model, created, sections),
            unverified_numbers=unverified_numbers(section_texts(sections), context.to_prompt_json()),
        )


def passed_solution_ids(alternatives: PlanAlternativesRetries) -> list[int]:
    """Ids of the solutions that meet every mission constraint with their retries."""
    return [s.paretoSolutionId for s in alternatives.passed()]


def load_checked_alternatives(mission_file: str | FilePath) -> PlanAlternativesRetries:
    """The saved CP check of a mission's Pareto front (``plan_alternatives_retriesOK.json``).

    Raises:
        FileNotFoundError: if the Pareto front of the mission was not checked yet.
    """
    source = retries_ok_path(mission_file)
    if not source.is_file():
        raise FileNotFoundError(
            f"No checked Pareto front at {source}: check it first with "
            "arch_plan.core.postprocessing_retries.check_alternatives_file"
        )
    return load_alternatives_retries(source)


def explain_mission_file(
    mission_file: str | FilePath,
    solution_id: int,
    preferences: UserPreferences | None = None,
    config_file: str | FilePath = DEFAULT_CONFIG_FILE,
    client: ChatClient | None = None,
    save: bool = True,
) -> Explanation:
    """Explain a Pareto solution of a mission from its saved files, and save the Markdown.

    Reads the mission JSON and ``output_<json name>/plan_alternatives_retriesOK.json``, and
    writes ``output_<json name>/explanation_<n>.md`` (if ``save``).

    Args:
        mission_file: Path of the planning problem JSON.
        solution_id: ``paretoSolutionId`` of the solution to explain.
        preferences: Who the explanation is for (default: the ``user`` field of the mission JSON).
        config_file: ``config.json`` with the optional ``EXPLANATION`` section.
        client: Model client (default: ``OllamaClient`` with the settings of ``config_file``).
        save: Save the Markdown next to the mission outputs.

    Raises:
        FileNotFoundError: if the mission or its checked Pareto front does not exist.
        KeyError: if there is no solution ``solution_id``.
        ExplanationModelError: if the model cannot answer (e.g. Ollama not running, model not pulled).
    """
    mission = load_mission(mission_file)
    alternatives = load_checked_alternatives(mission_file)
    client = client or OllamaClient(load_explain_params(config_file))
    explanation = Explainer(client).explain(mission, alternatives, solution_id, preferences)
    if not save:
        return explanation
    target = write_explanation(explanation.markdown, output_dir(mission_file))
    return explanation.model_copy(update={"file": str(target)})

