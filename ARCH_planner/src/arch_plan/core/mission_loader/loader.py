"""Build a ``Mission`` from a JSON file: location graph, routes, task dependencies.

``load_mission`` validates the file with the pydantic classes of
``mission_classes`` and builds networkx graphs of the locations and paths and of
the task dependencies.
"""

from __future__ import annotations

import json
import math
from collections.abc import Mapping
from pathlib import Path as FilePath
from typing import Any

import networkx as nx

from arch_plan.core.mission_loader.mission_classes import (
    Agent,
    Constraints,
    Coordinates,
    Functions,
    MissionSpec,
    MissionValidationError,
    Path,
    Route,
    Task,
    TaskCapability,
    TaskGraphNode,
)

# ---------------------------------------------------------------------------
# Task dependencies
# ---------------------------------------------------------------------------


def build_task_graph(spec: MissionSpec) -> dict[str, TaskGraphNode]:
    """Every task and virtual task with its dependencies (tasks without entry depend on none)."""
    tasks = spec.task_by_id
    nodes = {
        node_id: TaskGraphNode(
            id=node_id,
            depends_on=entry.depends_on,
            dependency_type=entry.dependency_type,
            virtual=node_id not in tasks,
        )
        for node_id, entry in spec.task_graph.items()
    }
    for task_id in tasks:
        nodes.setdefault(task_id, TaskGraphNode(id=task_id))
    return nodes


# ---------------------------------------------------------------------------
# Geometry and the graph of locations and paths
# ---------------------------------------------------------------------------


def distance_m(a: Coordinates, b: Coordinates) -> float:
    """Euclidean 3D distance in meters between two points."""
    return math.dist((a.x, a.y, a.z), (b.x, b.y, b.z))


class LocationGraph:
    """Directed networkx graph of locations (nodes) and paths (both directions if bidirectional).

    Each direction stores ``path_id``, ``agent_types``, ``length_m`` (Euclidean 3D) and
    ``rise_m`` (z of the end minus z of the start).
    """

    def __init__(self, spec: MissionSpec) -> None:
        """Build the graph from the locations and paths of ``spec``."""
        self.steps_per_km: float = spec.metadata.steps_per_km
        self.graph: nx.DiGraph = nx.DiGraph()
        for location in spec.locations:
            self.graph.add_node(location.id, type=location.type, coordinates=location.coordinates)
        for path in spec.paths:
            self._add_direction(path, path.start_location, path.end_location)
            if path.bidirectional:
                self._add_direction(path, path.end_location, path.start_location)

    def _add_direction(self, path: Path, start: str, end: str) -> None:
        """Add one direction of ``path`` with its geometric attributes."""
        a = self.graph.nodes[start]["coordinates"]
        b = self.graph.nodes[end]["coordinates"]
        self.graph.add_edge(
            start,
            end,
            path_id=path.id,
            agent_types=frozenset(path.agent_types),
            length_m=distance_m(a, b),
            rise_m=b.z - a.z,
        )

    def for_agent_type(self, agent_type: str) -> nx.DiGraph:
        """Read-only view with only the paths usable by ``agent_type``."""
        return nx.subgraph_view(
            self.graph,
            filter_edge=lambda u, v: agent_type in self.graph[u][v]["agent_types"],
        )

    def travel_time(self, agent: Agent, start: str, end: str) -> float:
        """Minutes for ``agent`` to move along the direct path ``start -> end`` between tasks."""
        data = self.graph[start][end]
        seconds = data["length_m"] / agent.travel_speed_m_per_s
        seconds += max(data["rise_m"], 0.0) * agent.climb_penalty_s_per_m
        return seconds / 60.0

    def route(self, agent: Agent, start: str, end: str) -> Route:
        """Fastest route of ``agent`` between two locations.

        Raises:
            networkx.NetworkXNoPath: if ``agent`` cannot reach ``end`` from ``start``.
        """
        view = self.for_agent_type(agent.type)
        nodes: list[str] = nx.shortest_path(
            view, start, end, weight=lambda u, v, _: self.travel_time(agent, u, v)
        )
        return self._route_metrics(agent, nodes)

    def routes_from(self, agent: Agent, start: str) -> dict[str, Route]:
        """Fastest route of ``agent`` from ``start`` to every location it can reach."""
        view = self.for_agent_type(agent.type)
        _, paths = nx.single_source_dijkstra(
            view, start, weight=lambda u, v, _: self.travel_time(agent, u, v)
        )
        return {end: self._route_metrics(agent, nodes) for end, nodes in paths.items()}

    def _route_metrics(self, agent: Agent, nodes: list[str]) -> Route:
        """Sum the metrics of the paths between consecutive ``nodes``."""
        legs = [self.graph[u][v] for u, v in zip(nodes, nodes[1:], strict=False)]
        length = sum(leg["length_m"] for leg in legs)
        return Route(
            locations=tuple(nodes),
            path_ids=tuple(leg["path_id"] for leg in legs),
            length_m=length,
            ascent_m=sum(max(leg["rise_m"], 0.0) for leg in legs),
            descent_m=sum(max(-leg["rise_m"], 0.0) for leg in legs),
            travel_time=sum(
                self.travel_time(agent, u, v) for u, v in zip(nodes, nodes[1:], strict=False)
            ),
            steps=round(length / 1000 * self.steps_per_km) if agent.counts_steps else 0,
        )


# ---------------------------------------------------------------------------
# Mission: everything the planner needs
# ---------------------------------------------------------------------------


class Mission:
    """A validated planning problem: raw spec, location graph, concrete tasks and dependencies."""

    def __init__(self, spec: MissionSpec) -> None:
        """Expand ``spec`` and check the mission level references.

        Raises:
            MissionValidationError: if the expanded problem is inconsistent.
        """
        self.spec: MissionSpec = spec
        self.locations: LocationGraph = LocationGraph(spec)
        self.tasks: dict[str, Task] = {t.id: t for t in spec.tasks}
        self.task_graph: dict[str, TaskGraphNode] = build_task_graph(spec)
        self._check_reachability()

    @property
    def agents(self) -> dict[str, Agent]:
        """Agents indexed by id."""
        return {a.id: a for a in self.spec.agents}

    @property
    def functions(self) -> Functions:
        """Fatigue function and objective."""
        return self.spec.functions

    @property
    def constraints(self) -> Constraints:
        """Mission constraints."""
        return self.spec.constraints

    @property
    def required_tasks(self) -> list[str]:
        """Ids of the tasks that must be done (required = "hard")."""
        return [task_id for task_id, task in self.tasks.items() if task.is_required]

    def agents_for_task(self, task_id: str) -> list[str]:
        """Ids of the agents able to perform ``task_id``."""
        task_type = self.tasks[task_id].task_type
        return [a.id for a in self.spec.agents_able_to(task_type)]

    def capability(self, agent_id: str, task_id: str) -> TaskCapability:
        """Capability of ``agent_id`` for ``task_id``.

        Raises:
            KeyError: if the agent cannot perform the task.
        """
        capability = self.agents[agent_id].capability(self.tasks[task_id].task_type)
        if capability is None:
            raise KeyError(f"Agent '{agent_id}' cannot perform task '{task_id}'")
        return capability

    def route(self, agent_id: str, start: str, end: str) -> Route:
        """Fastest route of ``agent_id`` between two locations."""
        return self.locations.route(self.agents[agent_id], start, end)

    def routes_from(self, agent_id: str, start: str) -> dict[str, Route]:
        """Fastest route of ``agent_id`` from ``start`` to every reachable location."""
        return self.locations.routes_from(self.agents[agent_id], start)

    def task_route(self, agent_id: str, task_id: str) -> Route:
        """Route of ``agent_id`` between the nominal start and end of ``task_id``."""
        task = self.tasks[task_id]
        return self.route(agent_id, task.start_location, task.end_location)

    def task_duration(self, agent_id: str, task_id: str) -> float:
        """Nominal execution time (minutes) of ``task_id`` by ``agent_id``.

        duration_per_meter * length of the route between the task's start and end.
        """
        capability = self.capability(agent_id, task_id)
        route = self.task_route(agent_id, task_id)
        return capability.duration_per_meter * route.length_m

    def task_fatigue(self, agent_id: str, task_id: str) -> float:
        """Nominal fatigue of ``task_id`` for ``agent_id``: fatigue_per_meter * route length."""
        capability = self.capability(agent_id, task_id)
        return capability.fatigue_per_meter * self.task_route(agent_id, task_id).length_m

    def dependency_graph(self) -> nx.DiGraph:
        """networkx graph with an arc ``dependency -> task`` for every ``depends_on`` entry."""
        graph = nx.DiGraph()
        for node in self.task_graph.values():
            graph.add_node(node.id, dependency_type=node.dependency_type, virtual=node.virtual)
            for dependency in node.depends_on:
                graph.add_edge(dependency, node.id)
        return graph

    def _check_reachability(self) -> None:
        """Each task must be doable by at least one agent from its initial location."""
        for task_id, task in self.tasks.items():
            if not any(self._can_do(agent_id, task) for agent_id in self.agents_for_task(task_id)):
                raise MissionValidationError(
                    f"No agent can reach and travel the locations of task '{task_id}'"
                )

    def _can_do(self, agent_id: str, task: Task) -> bool:
        """True if ``agent_id`` can reach the task start and travel to its end."""
        agent = self.agents[agent_id]
        view = self.locations.for_agent_type(agent.type)
        return nx.has_path(view, agent.initial_location, task.start_location) and nx.has_path(
            view, task.start_location, task.end_location
        )


# ---------------------------------------------------------------------------
# Loading
# ---------------------------------------------------------------------------


def strip_comments(data: Any) -> Any:
    """Recursively drop dictionary keys starting with ``_`` (e.g. ``_comment``)."""
    if isinstance(data, dict):
        return {k: strip_comments(v) for k, v in data.items() if not str(k).startswith("_")}
    if isinstance(data, list):
        return [strip_comments(v) for v in data]
    return data


def parse_mission(data: Mapping[str, Any]) -> Mission:
    """Validate a mission given as a dictionary (already parsed JSON).

    Raises:
        pydantic.ValidationError: if the data does not match the schema.
        MissionValidationError: if the expanded problem is inconsistent.
    """
    return Mission(MissionSpec.model_validate(strip_comments(dict(data))))


def load_mission(file_path: str | FilePath) -> Mission:
    """Read, validate and expand the mission JSON at ``file_path``.

    Raises:
        FileNotFoundError: if the file does not exist.
        json.JSONDecodeError: if the file is not valid JSON.
        pydantic.ValidationError: if the data does not match the schema.
        MissionValidationError: if the expanded problem is inconsistent.
    """
    with FilePath(file_path).open(encoding="utf-8") as handle:
        return parse_mission(json.load(handle))
