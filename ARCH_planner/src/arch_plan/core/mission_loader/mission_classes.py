"""Pydantic classes describing a mission exactly as written in the JSON file.

The JSON file describes:

* ``locations``: 3D points (x, y, z) in meters, with the items already there when the
  mission starts (``initial_stock``, optional).
* ``paths``: connections between locations, each usable by a set of agent types.
* ``agent_types``: the agent types of the mission (any names, e.g. human, drone, tractor).
* ``item_types``: the kinds of item moved by tasks (e.g. box).
* ``task_types``: the kinds of task (e.g. harvest, deliveries, drone relay).
* ``tasks``: every task with its locations and item flow (items consumed at the start
  location, items produced at the end location).
* ``task_graph``: dependencies between tasks, ``depends_on`` with AND / XOR semantics;
  ids that are not tasks are virtual tasks (e.g. "row01_delivered").
* ``agents``: agents of the declared types with their capabilities, and when each one can
  start (``available_at``, optional).
* ``functions``: fatigue function and planning objective, as arithmetic expressions.
* ``constraints``: mission level constraints.
* ``background`` (optional): an image of the area shown by the editor; the planner
  does not use it.
* ``user`` (optional): who explanations of the plan are written for (role, tone, format,
  level of detail); the planner does not use it.

Nothing in the format is specific to agriculture: agent types and item types are
declared in the file.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Annotated, Literal

import networkx as nx
from pydantic import BaseModel, ConfigDict, Field, model_validator

from arch_plan.core.explain.preferences import UserPreferences
from arch_plan.core.mission_loader.constants import DeadlineFormulation, DependencyType, RequiredType
from arch_plan.core.mission_loader.expressions import FatigueExpression, ObjectiveExpression


class MissionValidationError(ValueError):
    """Raised when a mission is valid JSON but inconsistent as a planning problem."""


class StrictModel(BaseModel):
    """Shared pydantic configuration: immutable and no unknown fields."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class Metadata(StrictModel):
    """General information about the mission and the units used."""

    name: str = Field(min_length=1)
    description: str = ""
    time_unit: Literal["minute"] = "minute"
    steps_per_km: float = Field(default=1600.0, gt=0)


class Coordinates(StrictModel):
    """3D position of a location in meters; z is the height (used for climbing)."""

    x: float
    y: float
    z: float = 0.0


ItemCount = Annotated[int, Field(ge=1)]
"""A positive number of items."""


class Location(StrictModel):
    """A point of the mission area; ``type`` is a free label (e.g. row_end).

    ``initial_stock``: items already at the location when the mission starts, by item type
    (e.g. boxes left at a collection point). Tasks can consume them like produced items.
    """

    id: str = Field(min_length=1)
    type: str = ""
    description: str = ""
    coordinates: Coordinates
    initial_stock: dict[str, ItemCount] = Field(default_factory=dict)


class Path(StrictModel):
    """A connection between two locations, usable by the listed agent types."""

    id: str = Field(min_length=1)
    start_location: str
    end_location: str
    agent_types: tuple[str, ...] = Field(min_length=1)
    bidirectional: bool = True

    @model_validator(mode="after")
    def _distinct_ends(self) -> Path:
        """A path must join two different locations."""
        if self.start_location == self.end_location:
            raise ValueError(f"Path '{self.id}' starts and ends at the same location")
        return self


class TaskType(StrictModel):
    """A kind of task (harvest, delivery, ...). Agents declare capabilities per task type."""

    id: str = Field(min_length=1)
    description: str = ""


class Task(StrictModel):
    """A task to be assigned to an agent, with its locations and item flow.

    Item flow, keyed by item type (items of a type are interchangeable):

    * ``consumes``: items taken from the start location. The task can only start when
      the start location holds at least that many items.
    * ``produces``: items added at the end location when the task finishes.
    * ``max_repetitions``: how many times the task may be performed (default 1). Above
      1, the planner chooses how many runs to use, up to this bound (e.g. drone runs
      while boxes are waiting at the handover point).

    ``required``: ``hard`` if the task must be done, ``soft`` if the planner may leave
    it out (default ``hard``).

    ``starts_at_predecessor_end``: the agent starts where the task it depends on ended
    (e.g. at whichever row end the harvest finished); ``start_location`` is then the
    nominal value.
    """

    id: str = Field(min_length=1)
    task_type: str
    description: str = ""
    start_location: str
    end_location: str
    start_end_location_interchangeable: bool = False
    starts_at_predecessor_end: bool = False
    consumes: dict[str, ItemCount] = Field(default_factory=dict)
    produces: dict[str, ItemCount] = Field(default_factory=dict)
    max_repetitions: int = Field(default=1, ge=1)
    required: RequiredType = "hard"

    @property
    def is_required(self) -> bool:
        """True if the task must be done (required = "hard")."""
        return self.required == "hard"

    @property
    def item_types_used(self) -> set[str]:
        """Item types consumed or produced by the task."""
        return set(self.consumes) | set(self.produces)


class TaskGraphEntry(StrictModel):
    """Dependencies of a task, or a virtual task when the id is not a task (uc_agr3 style).

    * ``AND``: every task in ``depends_on`` must be completed first.
    * ``XOR``: exactly one of them is completed (the planner chooses); the others are
      not performed. Needs at least two entries in ``depends_on``.
    """

    depends_on: tuple[str, ...] = ()
    dependency_type: DependencyType = "AND"
    description: str = ""


class TaskCapability(StrictModel):
    """What an agent needs to perform one task type.

    Execution time of a task = ``duration_per_meter`` * length of the route between the
    task's start and end locations. It covers everything done along the route (e.g.
    walking a row while harvesting it, or carrying boxes to the collection point).
    Fatigue of a task = ``fatigue_per_meter`` * the same route length.
    """

    id: str = Field(min_length=1, description="Task type id.")
    duration_per_meter: float = Field(ge=0, description="Minutes per meter of the task route.")
    fatigue_per_meter: float = Field(
        default=0.0, ge=0, description="Fatigue added per meter of the task route."
    )
    probability_of_success: float = Field(ge=0, le=1)
    number_of_retries: int = Field(default=0, ge=0)
    steepness: float = Field(
        default=1.0,
        gt=0,
        description=(
            "Slope of the learning curve of retries: the probability of success of retry k is "
            "2*(1-p)/(1+1/e^(k*steepness)) + 2*p-1, so it equals p at k=0 and grows to 1."
        ),
    )


class Agent(StrictModel):
    """An agent of any type declared in ``MissionSpec.agent_types``.

    State attributes are optional so that each domain uses only the ones it needs;
    when given, they are range checked:

    * ``init_fatigue`` / ``init_steps``: agents whose fatigue and steps are tracked
      (e.g. human workers). Steps are only counted for agents with ``init_steps``.
    * ``battery_level``: agents running on battery (e.g. drones), in percent.
    * ``capacity``: maximum items per task, by item type, for agents with a limited
      load (no entry: unlimited).

    ``available_at`` is the first time, in minutes, at which the agent can move or start a
    task (0: from the start of the mission).
    """

    id: str = Field(min_length=1)
    type: str = Field(min_length=1)
    description: str = ""
    initial_location: str
    travel_speed_m_per_s: float = Field(
        gt=0, description="Speed when moving between tasks (not while performing one)."
    )
    climb_penalty_s_per_m: float = Field(
        default=0.0, ge=0, description="Extra seconds per meter of ascent when moving between tasks."
    )
    init_fatigue: float | None = Field(default=None, ge=0)
    init_steps: int | None = Field(default=None, ge=0)
    battery_level: float | None = Field(default=None, ge=0, le=100)
    capacity: dict[str, ItemCount] = Field(default_factory=dict)
    available_at: float = Field(default=0.0, ge=0, description="First time the agent can act, in minutes.")
    tasks: tuple[TaskCapability, ...] = Field(min_length=1)

    def capability(self, task_type: str) -> TaskCapability | None:
        """Return the capability for ``task_type`` or ``None`` if the agent cannot do it."""
        return next((c for c in self.tasks if c.id == task_type), None)

    @property
    def counts_steps(self) -> bool:
        """True if the steps walked by the agent are tracked."""
        return self.init_steps is not None


class Functions(StrictModel):
    """Expressions whose semantics are given by the planner."""

    fatigue_function_per_agent: FatigueExpression
    objective_deterministic_planning: ObjectiveExpression


class Constraints(StrictModel):
    """Mission level constraints."""

    mission_probability_of_success: float = Field(ge=0, le=1)
    min_assignment_probability: float = Field(ge=0, le=1)
    max_duration: float = Field(gt=0, description="Mission deadline, in minutes.")
    deadline_formulation: DeadlineFormulation = Field(
        default="hard",
        description="hard: the mission must end by max_duration; soft: it may end later, "
        "and the objective penalises the lateness.",
    )
    no_shared_paths: bool = Field(
        default=True, description="Two agents must not use the same path at the same time."
    )
    solver_time_limit_minutes: float = Field(
        default=1.0,
        gt=0,
        le=600,
        description="Time limit of the CP solver, in minutes (used when no limit is given at solve time).",
    )


IMAGE_SUFFIXES: frozenset[str] = frozenset({".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"})
"""File types accepted for ``Background.path``."""


class Background(StrictModel):
    """An image of the mission area (e.g. a photo of the vineyard), shown by the editor only.

    ``path`` is relative to the folder of the mission JSON file, with ``/`` separators.
    """

    path: str = Field(min_length=1, description="Image file, relative to the mission JSON file.")
    description: str = ""

    @model_validator(mode="after")
    def _image_path(self) -> Background:
        """The path must be relative and name an image file."""
        if self.path.startswith("/") or "\\" in self.path:
            raise ValueError(f"Background path must be relative with '/' separators: '{self.path}'")
        suffix = "." + self.path.rsplit(".", 1)[-1].lower() if "." in self.path else ""
        if suffix not in IMAGE_SUFFIXES:
            raise ValueError(
                f"Background must be an image ({', '.join(sorted(IMAGE_SUFFIXES))}): '{self.path}'"
            )
        return self


NonEmptyName = Annotated[str, Field(min_length=1)]


class MissionSpec(StrictModel):
    """The planning problem exactly as written in the JSON file."""

    metadata: Metadata
    locations: tuple[Location, ...] = Field(min_length=1)
    paths: tuple[Path, ...]
    agent_types: tuple[NonEmptyName, ...] = Field(
        min_length=1, description="Agent types of the mission; paths and agents may only use these."
    )
    item_types: tuple[NonEmptyName, ...] = Field(
        default=(), description="Item types moved by tasks (e.g. box); tasks and agents may only use these."
    )
    task_types: tuple[TaskType, ...] = Field(min_length=1)
    tasks: tuple[Task, ...] = Field(min_length=1)
    task_graph: dict[str, TaskGraphEntry] = Field(default_factory=dict)
    agents: tuple[Agent, ...] = Field(min_length=1)
    functions: Functions
    constraints: Constraints
    background: Background | None = Field(
        default=None, description="Image of the area shown by the editor (not used by the planner)."
    )
    user: UserPreferences | None = Field(
        default=None, description="Who explanations are written for (not used by the planner)."
    )

    @model_validator(mode="after")
    def _check_references(self) -> MissionSpec:
        """Check unique ids and that every reference points to an existing item."""
        _require_unique("agent type", self.agent_types)
        _require_unique("item type", self.item_types)
        _require_unique("location", (loc.id for loc in self.locations))
        _require_unique("path", (p.id for p in self.paths))
        _require_unique("task type", (t.id for t in self.task_types))
        _require_unique("task", (t.id for t in self.tasks))
        _require_unique("agent", (a.id for a in self.agents))
        self._check_locations()
        self._check_paths()
        self._check_agents()
        self._check_tasks()
        self._check_task_graph()
        self._check_deadline()
        return self

    def _check_deadline(self) -> None:
        """A soft deadline only has an effect if the objective penalises ``lateness``."""
        objective = self.functions.objective_deterministic_planning
        if self.constraints.deadline_formulation == "soft" and "lateness" not in objective.variables:
            raise ValueError(
                "deadline_formulation 'soft' needs 'lateness' in objective_deterministic_planning"
            )

    @property
    def location_by_id(self) -> dict[str, Location]:
        """Locations indexed by id."""
        return {loc.id: loc for loc in self.locations}

    @property
    def task_type_by_id(self) -> dict[str, TaskType]:
        """Task types indexed by id."""
        return {t.id: t for t in self.task_types}

    @property
    def task_by_id(self) -> dict[str, Task]:
        """Tasks indexed by id."""
        return {t.id: t for t in self.tasks}

    def total_produced(self, item_type: str) -> int:
        """Items of ``item_type`` produced by all tasks (each task counted once)."""
        return sum(t.produces.get(item_type, 0) for t in self.tasks)

    def total_initial_stock(self, item_type: str) -> int:
        """Items of ``item_type`` at all locations when the mission starts."""
        return sum(loc.initial_stock.get(item_type, 0) for loc in self.locations)

    def total_available(self, item_type: str) -> int:
        """Items of ``item_type`` the tasks can consume: the initial stock plus every task's production."""
        return self.total_initial_stock(item_type) + self.total_produced(item_type)

    def agents_able_to(self, task_type: str) -> list[Agent]:
        """Agents that have a capability for ``task_type``."""
        return [a for a in self.agents if a.capability(task_type) is not None]

    def _check_locations(self) -> None:
        """The initial stock of a location uses declared item types."""
        for location in self.locations:
            undeclared = sorted(set(location.initial_stock) - set(self.item_types))
            if undeclared:
                raise ValueError(f"Location '{location.id}' stocks undeclared item types {undeclared}")

    def _check_paths(self) -> None:
        """Paths must join known locations, use declared agent types, one path per location pair."""
        known = self.location_by_id
        pairs: list[frozenset[str]] = []
        for path in self.paths:
            for end in (path.start_location, path.end_location):
                if end not in known:
                    raise ValueError(f"Path '{path.id}' references unknown location '{end}'")
            undeclared = sorted(set(path.agent_types) - set(self.agent_types))
            if undeclared:
                raise ValueError(f"Path '{path.id}' uses undeclared agent types {undeclared}")
            pairs.append(frozenset((path.start_location, path.end_location)))
        duplicated = [sorted(p) for p, n in Counter(pairs).items() if n > 1]
        if duplicated:
            raise ValueError(f"More than one path between locations {duplicated}")

    def _check_agents(self) -> None:
        """Agents use declared types and items, start at a known location, list known task types."""
        known = self.location_by_id
        types = self.task_type_by_id
        for agent in self.agents:
            if agent.type not in self.agent_types:
                raise ValueError(f"Agent '{agent.id}' has undeclared agent type '{agent.type}'")
            undeclared = sorted(set(agent.capacity) - set(self.item_types))
            if undeclared:
                raise ValueError(f"Agent '{agent.id}' uses undeclared item types {undeclared}")
            if agent.initial_location not in known:
                raise ValueError(f"Agent '{agent.id}' starts at unknown location '{agent.initial_location}'")
            _require_unique(f"capability of agent '{agent.id}'", (c.id for c in agent.tasks))
            for capability in agent.tasks:
                if capability.id not in types:
                    raise ValueError(f"Agent '{agent.id}' lists unknown task type '{capability.id}'")

    def _check_tasks(self) -> None:
        """Tasks use known types, locations and items, and can be done by some agent."""
        known = self.location_by_id
        types = self.task_type_by_id
        for task in self.tasks:
            if task.task_type not in types:
                raise ValueError(f"Task '{task.id}' has unknown task type '{task.task_type}'")
            for end in (task.start_location, task.end_location):
                if end not in known:
                    raise ValueError(f"Task '{task.id}' references unknown location '{end}'")
            capable = self.agents_able_to(task.task_type)
            if not capable:
                raise ValueError(f"No agent can perform task '{task.id}' ({task.task_type})")
            self._check_task_items(task, capable)

    def _check_task_items(self, task: Task, capable: list[Agent]) -> None:
        """Item types must be declared; consumed items must exist and fit in some agent."""
        undeclared = sorted(task.item_types_used - set(self.item_types))
        if undeclared:
            raise ValueError(f"Task '{task.id}' uses undeclared item types {undeclared}")
        for item, amount in task.consumes.items():
            total = self.total_available(item)
            if amount > total:
                raise ValueError(
                    f"Task '{task.id}' consumes {amount} '{item}' but the mission only has {total} "
                    "(initial stock plus production)"
                )
            if not any(a.capacity.get(item, amount) >= amount for a in capable):
                raise ValueError(
                    f"Task '{task.id}' consumes {amount} '{item}', more than the capacity of every "
                    f"agent able to do '{task.task_type}'"
                )

    def _check_task_graph(self) -> None:
        """Dependencies must name tasks or virtual tasks, and must not form a cycle."""
        tasks = self.task_by_id
        nodes = set(tasks) | set(self.task_graph)
        for node_id, entry in self.task_graph.items():
            unknown = [d for d in entry.depends_on if d not in nodes]
            if unknown:
                raise ValueError(f"task_graph '{node_id}' depends on unknown tasks {unknown}")
            if node_id not in tasks and not entry.depends_on:
                raise ValueError(f"Virtual task '{node_id}' must depend on at least one task")
            if entry.dependency_type == "XOR" and len(entry.depends_on) < 2:
                raise ValueError(f"XOR task_graph '{node_id}' needs at least two options")
        for task in self.tasks:
            if task.starts_at_predecessor_end and not self._dependencies_of(task.id):
                raise ValueError(f"Task '{task.id}' starts at its predecessor's end but depends on no task")
        graph = nx.DiGraph(
            (dependency, node_id)
            for node_id, entry in self.task_graph.items()
            for dependency in entry.depends_on
        )
        if not nx.is_directed_acyclic_graph(graph):
            raise ValueError(f"task_graph has a cycle: {nx.find_cycle(graph)}")

    def _dependencies_of(self, node_id: str) -> tuple[str, ...]:
        """``depends_on`` of ``node_id`` (empty if it has no task_graph entry)."""
        entry = self.task_graph.get(node_id)
        return entry.depends_on if entry else ()


def _require_unique(kind: str, ids: Iterable[str]) -> None:
    """Raise ``ValueError`` if ``ids`` contains duplicates."""
    duplicated = sorted(i for i, n in Counter(ids).items() if n > 1)
    if duplicated:
        raise ValueError(f"Duplicated {kind} ids: {duplicated}")


class TaskGraphNode(StrictModel):
    """Dependencies of a task or virtual task, with its id and kind."""

    id: str
    depends_on: tuple[str, ...] = ()
    dependency_type: DependencyType = "AND"
    virtual: bool = False


class Route(StrictModel):
    """Metrics of a sequence of paths travelled by one agent."""

    locations: tuple[str, ...]
    path_ids: tuple[str, ...] = ()
    length_m: float = 0.0
    ascent_m: float = 0.0
    descent_m: float = 0.0
    travel_time: float = Field(
        default=0.0,
        description="Minutes to move along the route between tasks (travel speed and climb penalty).",
    )
    steps: int = 0

    @property
    def altitude_travelled(self) -> float:
        """Total height change (ascent + descent) in meters."""
        return self.ascent_m + self.descent_m
