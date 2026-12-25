"""Tests of the explanation of a Pareto solution with a local model (``core.explain``, ``/api/explanation``)."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator, Sequence
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from arch_plan.api.app import create_app
from arch_plan.api.deps import ApiSettings, get_chat_client
from arch_plan.core.explain import explainer as explainer_module
from arch_plan.core.explain.builder import (
    agent_schedules,
    best_case_check,
    build_context,
    front_position,
    mission_facts,
    retry_facts,
    tasks_not_done,
)
from arch_plan.core.explain.config import ExplainParams, load_explain_params
from arch_plan.core.explain.explainer import (
    Explainer,
    explain_mission_file,
    load_checked_alternatives,
    section_texts,
)
from arch_plan.core.explain.numbers import numbers_in, unverified_numbers
from arch_plan.core.explain.ollama_client import (
    ExplanationModelError,
    ModelStatus,
    OllamaClient,
    OllamaModelMissingError,
    OllamaUnavailableError,
    same_model,
)
from arch_plan.core.explain.output import next_explanation_path, saved_explanations, write_explanation
from arch_plan.core.explain.preferences import UserPreferences
from arch_plan.core.explain.prompt import (
    SECTION_HEADINGS,
    SUBSECTION_HEADINGS,
    ChatMessage,
    ExplanationSections,
    PromptBuilder,
    sections_markdown,
)
from arch_plan.core.mission_loader import Mission, load_mission, parse_mission
from arch_plan.core.postprocessing_retries import (
    RETRIES_OK_FILE,
    AgentRetryMetrics,
    CheckedParetoSolution,
    ConstraintViolation,
    PlanAlternativesRetries,
    RetryCheck,
)
from arch_plan.core.uncertainty.solution import PlanStepOut, QoS, TaskRetry
from arch_plan.services.missions import check_mission_data

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SECTION3 = PROJECT_ROOT / "data" / "vineyard_sections" / "section3_rows10_drones2_humans2" / "planning_problem.json"
MISSION_PATH = "farm/planning_problem.json"
RES = 60
"""Plan time units per minute."""

SECTIONS = ExplanationSections(
    plan_overview_best_case="human1 harvests r1 and r2; the timespan is 66.7 min.",
    plan_overview_worst_case="With every retry the timespan grows to 90.0 min.",
    what_matters="Watch human1, the most fatigued agent.",
    quality_of_service="- P(success) 0.95 (95.0%)\n- expected cost 70.0 min",
    constraint_violations="No constraint is violated.",
)


# ----------------------------------------------------------------------
# Helpers and fixtures
# ----------------------------------------------------------------------


def task_step(agent: str, task: str, start: str, end: str, t0: float, t1: float) -> PlanStepOut:
    """A ``dotask`` step from ``t0`` to ``t1`` minutes."""
    return PlanStepOut(
        name="dotask", agent=agent, initialLocation=start, endLocation=end, taskId=task,
        start=int(t0 * RES), end=int(t1 * RES),
    )


def small_plan() -> list[PlanStepOut]:
    """A plan of the small mission of ``conftest``: row 1 to the collection point, row 2 to the handover point."""
    return [
        task_step("human1", "harvest_r1", "r1_start", "r1_end", 0, 25),
        task_step("human1", "deliver_cp_r1", "r1_end", "cp", 25, 27),
        PlanStepOut(name="move", agent="human1", initialLocation="cp", endLocation="r1_start", start=27 * RES, end=28 * RES),
        task_step("human1", "harvest_r2", "r2_start", "r2_end", 30, 55),
        task_step("human1", "deliver_hp_r2", "r2_end", "hp", 55, 57),
        task_step("drone1", "drone_run#1", "hp", "cp", 57, 58),
        task_step("drone1", "drone_run#2", "hp", "cp", 59, 60),
        task_step("drone1", "drone_run#3", "hp", "cp", 61, 62),
        task_step("tractor1", "final_delivery", "cp", "winery", 62, 66.7),
    ]


def agents_check(human_end: float, fatigue: float, attempts: int) -> dict[str, AgentRetryMetrics]:
    """Per-agent values of a checked plan."""
    return {
        "human1": AgentRetryMetrics(end=human_end, attempts=attempts, fatigue=fatigue, steps=300.0),
        "drone1": AgentRetryMetrics(end=human_end + 4, attempts=3),
        "tractor1": AgentRetryMetrics(end=human_end + 9.7, attempts=1),
    }


def retry_check(timespan: float, fatigue: float, attempts: int, retries: int, **extra: Any) -> RetryCheck:
    """An OPTIMAL CP check with the given values."""
    return RetryCheck(
        status="OPTIMAL", solveTime=0.1, timespan=timespan, maxDuration=480.0, totalRetries=retries,
        agents=agents_check(timespan - 9.7, fatigue, attempts), **extra,
    )


def solution(
    solution_id: int, probability: float, cost: float, retries: dict[str, int], timespan: float,
    passed: bool = True, violations: Sequence[ConstraintViolation] = (),
) -> CheckedParetoSolution:
    """A checked Pareto solution of the small plan."""
    entries = [
        TaskRetry(maxRetry=retries.get(s.taskId or "", 0), agent=s.agent, task=s.taskId or "", variable=f"v_{i}")
        for i, s in enumerate(small_plan()) if s.name == "dotask"
    ]
    total = sum(retries.values())
    return CheckedParetoSolution(
        paretoSolutionId=solution_id,
        QoS=QoS(probabilitySucc=probability, cost=cost, meetsMinProbability=probability >= 0.9),
        tasksRetries=entries,
        meetsAllConstraints=passed,
        retryCheck=retry_check(timespan, 2.0 + total, 9 + total, total, violations=list(violations)),
    )


@pytest.fixture
def mission(small_mission_data: dict[str, Any]) -> Mission:
    """The small mission of ``conftest``, with a user."""
    small_mission_data["user"] = {"role": "non-expert", "tone": "informal", "format": "bullets", "level_of_detail": "low"}
    return parse_mission(small_mission_data)


@pytest.fixture
def alternatives() -> PlanAlternativesRetries:
    """Three checked solutions of the small plan; #3 did not pass the check."""
    return PlanAlternativesRetries(
        plan=small_plan(),
        pareto=[
            solution(1, 0.99, 80.0, {"harvest_r1": 3, "harvest_r2": 2, "final_delivery": 1}, 120.0),
            solution(2, 0.95, 70.0, {"harvest_r1": 1}, 90.0),
            solution(
                3, 0.97, 75.0, {"harvest_r2": 5}, 500.0, passed=False,
                violations=[ConstraintViolation(kind="deadline", tasks=["final_delivery"], message="late", hard=True)],
            ),
        ],
        minProbability=0.9,
        timeResolution=RES,
    )


@pytest.fixture
def best() -> RetryCheck:
    """Values of the small plan without retries."""
    return retry_check(66.7, 2.0, 9, 0)


class FakeClient:
    """A model client that answers with the given texts, in order, and keeps the messages it got."""

    def __init__(self, answers: Sequence[str] | None = None, error: Exception | None = None) -> None:
        """Answer ``answers`` (the last one repeats), or raise ``error``."""
        self.model = "fake:1b"
        self.answers = list(answers or [SECTIONS.model_dump_json()])
        self.error = error
        self.calls: list[list[ChatMessage]] = []

    def chat(self, messages: Sequence[ChatMessage], schema: dict[str, Any] | None = None) -> str:
        """Next answer."""
        self.calls.append(list(messages))
        if self.error is not None:
            raise self.error
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def status(self) -> ModelStatus:
        """Always ready."""
        return ModelStatus(host="fake", model=self.model, ready=True, message="ready")


@pytest.fixture
def mission_dir(tmp_path: Path, small_mission_data: dict[str, Any], alternatives: PlanAlternativesRetries) -> Path:
    """A data folder with the small mission (with a user) and its checked Pareto front."""
    small_mission_data["user"] = {"role": "AI-expert", "tone": "formal", "format": "paragraphs", "level_of_detail": "high"}
    mission_file = tmp_path / MISSION_PATH
    mission_file.parent.mkdir(parents=True)
    mission_file.write_text(json.dumps(small_mission_data), encoding="utf-8")
    alternatives.write(mission_file.parent / "output_planning_problem" / RETRIES_OK_FILE)
    return tmp_path


@pytest.fixture
def fixed_best_case(monkeypatch: pytest.MonkeyPatch, best: RetryCheck) -> None:
    """``best_case_check`` returns ``best`` (the hand-written plan is not solved with CP)."""
    monkeypatch.setattr(explainer_module, "best_case_check", lambda mission, alternatives: best)


# ----------------------------------------------------------------------
# Preferences and config
# ----------------------------------------------------------------------


class TestPreferences:
    """The ``user`` field of the mission JSON."""

    def test_defaults(self) -> None:
        prefs = UserPreferences()
        assert (prefs.role, prefs.tone, prefs.format, prefs.level_of_detail) == (
            "domain-expert", "formal", "paragraphs", "medium",
        )

    @pytest.mark.parametrize("field, value", [("role", "researcher"), ("tone", "rude"), ("format", "html"),
                                              ("level_of_detail", "max"), ("colour", "blue")])
    def test_refuses_unknown_values(self, field: str, value: str) -> None:
        with pytest.raises(ValidationError):
            UserPreferences.model_validate({field: value})

    def test_mission_reads_user(self, mission: Mission) -> None:
        assert mission.spec.user == UserPreferences(role="non-expert", tone="informal", format="bullets", level_of_detail="low")

    def test_mission_without_user(self, small_mission_data: dict[str, Any]) -> None:
        assert parse_mission(small_mission_data).spec.user is None

    def test_mission_check_reports_bad_user(self, small_mission_data: dict[str, Any]) -> None:
        small_mission_data["user"] = {"role": "boss"}
        check = check_mission_data(small_mission_data)
        assert not check.valid
        assert any(issue.location[:2] == ["user", "role"] for issue in check.errors)

    def test_section3_has_a_user(self) -> None:
        assert load_mission(SECTION3).spec.user is not None


class TestConfig:
    """``EXPLANATION`` section of ``config.json``."""

    def test_defaults_without_file(self, tmp_path: Path) -> None:
        assert load_explain_params(tmp_path / "missing.json") == ExplainParams()

    def test_reads_section(self, tmp_path: Path) -> None:
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"EXPLANATION": {"MODEL": "llama3.1:8b", "THINK": None}}), encoding="utf-8")
        params = load_explain_params(config)
        assert params.MODEL == "llama3.1:8b" and params.THINK is None and params.TEMPERATURE == 0.2

    def test_project_config_uses_qwen(self) -> None:
        params = load_explain_params(PROJECT_ROOT / "config.json")
        assert params.MODEL.startswith("qwen") and params.HOST.startswith("http")

    def test_host_from_environment(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        config = tmp_path / "config.json"
        config.write_text(json.dumps({"EXPLANATION": {"HOST": "http://localhost:11434"}}), encoding="utf-8")
        monkeypatch.setenv("ARCH_OLLAMA_HOST", "http://host.docker.internal:11434")
        assert load_explain_params(config).HOST == "http://host.docker.internal:11434"
        assert load_explain_params(tmp_path / "missing.json").HOST == "http://host.docker.internal:11434"


# ----------------------------------------------------------------------
# Context
# ----------------------------------------------------------------------


class TestContext:
    """Facts given to the model, computed in Python."""

    def test_mission_facts(self, mission: Mission) -> None:
        facts = mission_facts(mission)
        assert facts.agents == {"human1": "human", "drone1": "drone", "tractor1": "tractor"}
        assert facts.tasks_in_mission == 8 and facts.deadline_min == 480 and facts.min_probability_of_success == 0.9

    def test_schedule_lists_tasks_in_order(self, mission: Mission) -> None:
        schedules = {s.agent: s for s in agent_schedules(mission, small_plan(), RES)}
        assert schedules["human1"].tasks[0] == "harvest_r1: r1_start -> r1_end, 0.0-25.0 min"
        assert [t.split(":")[0] for t in schedules["human1"].tasks] == [
            "harvest_r1", "deliver_cp_r1", "harvest_r2", "deliver_hp_r2",
        ]
        assert len(schedules["drone1"].tasks) == 3

    def test_unchosen_alternatives_are_not_missing_tasks(self, mission: Mission) -> None:
        required, optional, unchosen = tasks_not_done(mission, small_plan())
        assert (required, optional, unchosen) == ([], [], 2)

    def test_required_task_not_done(self, mission: Mission) -> None:
        plan = [s for s in small_plan() if s.taskId not in {"final_delivery", "harvest_r2", "deliver_hp_r2"}]
        required, optional, _ = tasks_not_done(mission, plan)
        assert required == ["final_delivery"]
        assert set(optional) == {"harvest_r2", "deliver_cp_r2", "deliver_hp_r2"}

    def test_retry_facts(self, alternatives: PlanAlternativesRetries) -> None:
        facts = retry_facts(alternatives.pareto[0])
        assert facts.total_retries == 6 and facts.task_runs_with_retries == 3
        assert facts.retries_per_agent == {"human1": 5, "drone1": 0, "tractor1": 1}
        assert [(t.task, t.max_retries) for t in facts.most_retried_tasks] == [
            ("harvest_r1", 3), ("harvest_r2", 2), ("final_delivery", 1),
        ]
        assert facts.all_task_retries == []
        assert len(retry_facts(alternatives.pareto[0], all_retries=True).all_task_retries) == 3

    def test_front_position_uses_passed_solutions(self, alternatives: PlanAlternativesRetries) -> None:
        position = front_position(alternatives, alternatives.pareto[0])
        assert position.solutions_in_front == 2
        assert (position.rank_by_probability, position.rank_by_cost) == (1, 2)
        assert position.cheapest_solution == 2 and position.most_reliable_solution == 1
        assert position.cost_above_cheapest_percent == pytest.approx(14.3)
        assert position.cost_above_cheapest_min == 10.0
        assert position.probability_below_most_reliable_points == 0.0
        assert position.lowest_cost_meeting_min_probability == 2

    def test_front_position_includes_selected_failed_solution(self, alternatives: PlanAlternativesRetries) -> None:
        position = front_position(alternatives, alternatives.pareto[2])
        assert position.solutions_in_front == 3 and position.rank_by_probability == 2

    def test_build_context(self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck) -> None:
        context = build_context(mission, alternatives, 1, best)
        assert context.front_position is None
        assert context.plan_overview.best_case.timespan_min == 66.7
        assert context.plan_overview.worst_case.timespan_min == 120.0
        assert context.plan_overview.extra_time_worst_case_min == 53.3
        assert context.quality_of_service.probability_of_success_percent == 99.0
        assert context.highlights.most_fatigued_agent is not None
        assert context.highlights.most_fatigued_agent.agent == "human1"
        assert context.highlights.most_fatigued_agent.value_worst_case == 8.0
        assert context.highlights.deadline_margin_worst_case_min == 360.0
        assert not context.constraints.any_violation
        assert build_context(mission, alternatives, 1, best, include_front=True).front_position is not None

    def test_violations_of_a_failed_solution(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        constraints = build_context(mission, alternatives, 3, best).constraints
        assert constraints.any_violation and not constraints.meets_all_constraints
        assert [v.kind for v in constraints.violations] == ["deadline"]

    def test_unknown_solution(self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck) -> None:
        with pytest.raises(KeyError, match="#9"):
            build_context(mission, alternatives, 9, best)

    @pytest.mark.skipif(not (SECTION3.parent / "output_planning_problem" / RETRIES_OK_FILE).is_file(),
                        reason="no saved CP check of section3")
    def test_best_case_of_section3(self) -> None:
        mission = load_mission(SECTION3)
        alternatives = load_checked_alternatives(SECTION3)
        best = best_case_check(mission, alternatives)
        assert best.totalRetries == 0 and best.timespan is not None
        worst = alternatives.pareto[0].retryCheck
        assert worst.timespan is not None and best.timespan <= worst.timespan
        context = build_context(mission, alternatives, alternatives.pareto[0].paretoSolutionId, best)
        assert all(a.task_attempts <= w.task_attempts for a, w in zip(
            context.plan_overview.best_case.agents, context.plan_overview.worst_case.agents, strict=True))


# ----------------------------------------------------------------------
# Prompt, numbers and files
# ----------------------------------------------------------------------


class TestPrompt:
    """Chat messages and the Markdown sections."""

    def test_messages(self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck) -> None:
        context = build_context(mission, alternatives, 2, best)
        prefs = UserPreferences(role="non-expert", format="bullets", level_of_detail="low")
        system, user = PromptBuilder().messages(context, prefs)
        assert system.role == "system" and user.role == "user"
        assert "Only use numbers" in system.content
        assert "solution #2" in user.content and "plain, everyday words" in user.content
        assert "bullet lists" in user.content and "1 to 3 sentences" in user.content
        assert "do not compare" in user.content
        assert context.to_prompt_json() in user.content
        assert "$" not in user.content

    def test_ai_expert_compares_with_the_front(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        context = build_context(mission, alternatives, 2, best, include_front=True)
        user = PromptBuilder().user_message(context, UserPreferences(role="AI-expert"))
        assert "front_position" in user.content and "cheapest solution" in user.content
        assert '"rank_by_cost"' in user.content

    def test_sections_always_have_the_four_headings(self) -> None:
        markdown = sections_markdown(SECTIONS)
        positions = [markdown.index(f"## {h}\n") for h in SECTION_HEADINGS]
        assert positions == sorted(positions)
        assert all(f"### {h}" in markdown for h in SUBSECTION_HEADINGS)

    def test_answer_schema_lists_the_sections(self) -> None:
        assert set(PromptBuilder.answer_schema()["required"]) == set(ExplanationSections.model_fields)


class TestNumbers:
    """Numbers of the explanation that are not in the input data."""

    CONTEXT = json.dumps({"timespan_min": 141.38, "p": 0.975, "tasks": ["harvest_row05: 0.0-25.5 min"], "n": 33})

    def test_numbers_in_text_skip_names(self) -> None:
        assert numbers_in("human1 harvests row05 in 25.5 min (97.5%), #3.") == ["25.5", "97.5"]

    def test_accepts_given_rounded_and_percent_values(self) -> None:
        assert unverified_numbers("Timespan 141.4 min (141 min), P 0.975 = 97.5%, 33 retries, 25.5 min.", self.CONTEXT) == []

    def test_flags_invented_numbers(self) -> None:
        assert unverified_numbers("It takes 150.2 min, or 2.4 hours, and 150.2 again.", self.CONTEXT) == ["150.2", "2.4"]

    def test_small_counts_are_accepted(self) -> None:
        assert unverified_numbers("Two humans and 3 drones.", self.CONTEXT) == []


class TestOutput:
    """``explanation_<n>.md`` files."""

    def test_numbers_increase(self, tmp_path: Path) -> None:
        assert next_explanation_path(tmp_path / "missing").name == "explanation_1.md"
        (tmp_path / "explanation_notes.md").write_text("x", encoding="utf-8")
        assert write_explanation("a", tmp_path).name == "explanation_1.md"
        (tmp_path / "explanation_7.md").write_text("b", encoding="utf-8")
        assert write_explanation("c", tmp_path).name == "explanation_8.md"
        assert [f.name for f in saved_explanations(tmp_path)] == ["explanation_1.md", "explanation_7.md", "explanation_8.md"]


# ----------------------------------------------------------------------
# Explainer
# ----------------------------------------------------------------------


class TestExplainer:
    """Explainer with a fake model client."""

    def test_explains_with_the_mission_user(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        client = FakeClient()
        explanation = Explainer(client).explain(mission, alternatives, 2, best=best)
        assert explanation.preferences == mission.spec.user
        assert explanation.model == "fake:1b" and explanation.solution_id == 2
        assert explanation.markdown.startswith("# Explanation of Pareto solution #2 (small)")
        assert all(f"## {h}" in explanation.markdown for h in SECTION_HEADINGS)
        assert '"front_position"' not in client.calls[0][1].content

    def test_ai_expert_gets_the_front(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        client = FakeClient()
        Explainer(client).explain(mission, alternatives, 2, UserPreferences(role="AI-expert"), best=best)
        assert '"front_position"' in client.calls[0][1].content

    def test_flags_numbers_not_in_the_facts(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        invented = SECTIONS.model_copy(update={"what_matters": "It costs 123.4 min more."})
        explanation = Explainer(FakeClient([invented.model_dump_json()])).explain(mission, alternatives, 2, best=best)
        assert explanation.unverified_numbers == ["123.4"]
        assert section_texts(invented).count("123.4") == 1

    def test_asks_again_after_an_invalid_answer(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        client = FakeClient(["not json", SECTIONS.model_dump_json()])
        explanation = Explainer(client).explain(mission, alternatives, 1, best=best)
        assert len(client.calls) == 2 and explanation.sections == SECTIONS

    def test_gives_up_after_invalid_answers(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        with pytest.raises(ExplanationModelError, match="expected sections"):
            Explainer(FakeClient(['{"what_matters": "x"}']), attempts=2).explain(mission, alternatives, 1, best=best)

    def test_model_errors_are_raised(
        self, mission: Mission, alternatives: PlanAlternativesRetries, best: RetryCheck
    ) -> None:
        client = FakeClient(error=OllamaUnavailableError("start it with `ollama serve`"))
        with pytest.raises(OllamaUnavailableError, match="ollama serve"):
            Explainer(client).explain(mission, alternatives, 1, best=best)

    @pytest.mark.usefixtures("fixed_best_case")
    def test_explain_mission_file_saves_numbered_files(self, mission_dir: Path) -> None:
        mission_file = mission_dir / MISSION_PATH
        first = explain_mission_file(mission_file, 1, client=FakeClient())
        second = explain_mission_file(mission_file, 2, UserPreferences(role="non-expert"), client=FakeClient())
        folder = mission_file.parent / "output_planning_problem"
        assert first.file == str(folder / "explanation_1.md") and second.file == str(folder / "explanation_2.md")
        assert first.preferences.role == "AI-expert" and second.preferences.role == "non-expert"
        assert (folder / "explanation_2.md").read_text(encoding="utf-8") == second.markdown

    def test_explain_mission_file_needs_the_cp_check(self, tmp_path: Path, small_mission_data: dict[str, Any]) -> None:
        mission_file = tmp_path / "planning_problem.json"
        mission_file.write_text(json.dumps(small_mission_data), encoding="utf-8")
        with pytest.raises(FileNotFoundError, match="check_alternatives_file"):
            explain_mission_file(mission_file, 1, client=FakeClient())


# ----------------------------------------------------------------------
# Ollama client (against a fake Ollama server)
# ----------------------------------------------------------------------


class FakeOllama(BaseHTTPRequestHandler):
    """Answers ``/api/tags`` and ``/api/chat`` like Ollama, with one pulled model."""

    pulled = "qwen3:8b"
    received: list[dict[str, Any]] = []

    def log_message(self, *args: Any) -> None:
        """Silence the request log."""

    def reply(self, code: int, body: dict[str, Any]) -> None:
        """Send a JSON answer."""
        data = json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802 - name required by BaseHTTPRequestHandler
        """List the pulled model."""
        self.reply(200, {"models": [{"name": self.pulled}]})

    def do_POST(self) -> None:  # noqa: N802 - name required by BaseHTTPRequestHandler
        """Answer a chat, or 404 if the model is not pulled."""
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        FakeOllama.received.append(body)
        if not same_model(body["model"], self.pulled):
            self.reply(404, {"error": f"model '{body['model']}' not found"})
            return
        self.reply(200, {"message": {"role": "assistant", "content": SECTIONS.model_dump_json()}})


@pytest.fixture
def ollama_host() -> Iterator[str]:
    """URL of a fake Ollama server running in a thread."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    FakeOllama.received = []
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()


@pytest.fixture
def closed_port() -> str:
    """URL of a port nothing listens on."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    port = server.server_address[1]
    server.server_close()
    return f"http://127.0.0.1:{port}"


class TestOllamaClient:
    """HTTP client of Ollama."""

    def test_chat_sends_options(self, ollama_host: str) -> None:
        client = OllamaClient(ExplainParams(HOST=ollama_host, TEMPERATURE=0.1, CONTEXT_TOKENS=4096))
        answer = client.chat([ChatMessage(role="user", content="hi")], schema={"type": "object"})
        assert ExplanationSections.model_validate_json(answer) == SECTIONS
        sent = FakeOllama.received[0]
        assert sent["model"] == "qwen3:8b" and sent["stream"] is False and sent["think"] is False
        assert sent["format"] == {"type": "object"}
        assert sent["options"] == {"temperature": 0.1, "num_ctx": 4096}

    def test_think_can_be_left_out(self) -> None:
        body = OllamaClient(ExplainParams(THINK=None)).chat_body([ChatMessage(role="user", content="x")], None)
        assert "think" not in body and "format" not in body

    def test_status_ready(self, ollama_host: str) -> None:
        assert OllamaClient(ExplainParams(HOST=ollama_host)).status().ready

    def test_model_not_pulled(self, ollama_host: str) -> None:
        client = OllamaClient(ExplainParams(HOST=ollama_host, MODEL="qwen3:14b"))
        status = client.status()
        assert not status.ready and "ollama pull qwen3:14b" in status.message
        with pytest.raises(OllamaModelMissingError, match="ollama pull qwen3:14b"):
            client.chat([ChatMessage(role="user", content="hi")])

    def test_ollama_not_running(self, closed_port: str) -> None:
        client = OllamaClient(ExplainParams(HOST=closed_port))
        status = client.status()
        assert not status.ready and "ollama serve" in status.message
        with pytest.raises(OllamaUnavailableError, match="ollama serve"):
            client.chat([ChatMessage(role="user", content="hi")])

    @pytest.mark.parametrize("name, wanted, same", [("qwen3:8b", "qwen3:8b", True), ("qwen3:latest", "qwen3", True),
                                                    ("qwen3:8b", "qwen3", False)])
    def test_same_model(self, name: str, wanted: str, same: bool) -> None:
        assert same_model(name, wanted) is same


# ----------------------------------------------------------------------
# HTTP routes
# ----------------------------------------------------------------------


@pytest.fixture
def fake_client() -> FakeClient:
    """The model client used by the app in the route tests."""
    return FakeClient()


@pytest.fixture
def client(mission_dir: Path, fake_client: FakeClient, fixed_best_case: None) -> TestClient:
    """HTTP client of an app on ``mission_dir`` with ``fake_client`` as the model."""
    app = create_app(ApiSettings(data_dir=mission_dir, config_file=mission_dir / "config.json"))
    app.dependency_overrides[get_chat_client] = lambda: fake_client
    return TestClient(app)


class TestRoutes:
    """``/api/explanation`` routes."""

    def test_options(self, client: TestClient) -> None:
        options = client.get("/api/explanation/options").json()
        assert options["roles"] == ["AI-expert", "domain-expert", "non-expert"]
        assert options["defaults"]["role"] == "domain-expert"

    def test_status(self, client: TestClient) -> None:
        assert client.get("/api/explanation/status").json()["ready"] is True

    def test_preferences_of_the_mission(self, client: TestClient) -> None:
        prefs = client.get("/api/explanation/preferences", params={"mission_path": MISSION_PATH}).json()
        assert prefs == {"role": "AI-expert", "tone": "formal", "format": "paragraphs", "level_of_detail": "high"}

    def test_explain_and_list_saved(self, client: TestClient) -> None:
        body = {"mission_path": MISSION_PATH, "solution_id": 2, "preferences": {"role": "non-expert"}}
        out = client.post("/api/explanation", json=body)
        assert out.status_code == 200, out.text
        explanation = out.json()["explanation"]
        assert explanation["file"] == "farm/output_planning_problem/explanation_1.md"
        assert explanation["preferences"]["role"] == "non-expert"
        client.post("/api/explanation", json={"mission_path": MISSION_PATH, "solution_id": 1})
        saved = client.get("/api/explanation/saved", params={"mission_path": MISSION_PATH}).json()
        assert [s["number"] for s in saved] == [2, 1]
        assert "## 4. Constraint violations" in saved[0]["markdown"]

    def test_unknown_solution(self, client: TestClient) -> None:
        out = client.post("/api/explanation", json={"mission_path": MISSION_PATH, "solution_id": 9})
        assert out.status_code == 404 and "#9" in out.json()["detail"]

    def test_model_unavailable(self, client: TestClient, fake_client: FakeClient) -> None:
        fake_client.error = OllamaModelMissingError("run `ollama pull qwen3:8b`")
        out = client.post("/api/explanation", json={"mission_path": MISSION_PATH, "solution_id": 1})
        assert out.status_code == 503 and "ollama pull" in out.json()["detail"]

    def test_no_cp_check(self, client: TestClient, mission_dir: Path) -> None:
        (mission_dir / "farm" / "output_planning_problem" / RETRIES_OK_FILE).unlink()
        out = client.post("/api/explanation", json={"mission_path": MISSION_PATH, "solution_id": 1})
        assert out.status_code == 404

    def test_refused_path(self, client: TestClient) -> None:
        out = client.get("/api/explanation/saved", params={"mission_path": "../outside.json"})
        assert out.status_code == 400
