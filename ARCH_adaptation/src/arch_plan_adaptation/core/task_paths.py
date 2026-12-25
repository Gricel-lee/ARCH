"""Paths an agent uses while it does a task.

Same rule as the planner: the fastest route between the task's start and end, on the paths the
agent's type may use. A path takes its 3D length divided by the agent's speed, plus a penalty
per meter climbed.

If several routes are equally fast, the planner takes any of them. Here the paths of all of them
count as used, so a clash on a shared path is never missed.
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Mapping
from typing import Any

from arch_plan_adaptation.core.plan_text import PlanAction

Arc = tuple[str, str, str, float]
"""One direction of a path: start location, end location, path id, seconds it takes."""

SAME_TIME: float = 1e-6
"""Routes whose times differ by less than this (seconds) are equally fast."""


class TaskPaths:
    """Finds the paths used by the task runs of a mission's plan."""

    def __init__(self, mission: Mapping[str, Any]) -> None:
        """Read the locations, paths and agents of a mission JSON."""
        self._agents: dict[str, Mapping[str, Any]] = {agent["id"]: agent for agent in mission["agents"]}
        self._paths: list[Mapping[str, Any]] = mission["paths"]
        self._points: dict[str, Mapping[str, float]] = {loc["id"]: loc["coordinates"] for loc in mission["locations"]}
        self._arcs: dict[str, list[Arc]] = {}
        self._found: dict[tuple[str, str, str], frozenset[str]] = {}

    def used_by(self, action: PlanAction) -> frozenset[str]:
        """Ids of the paths the agent uses during a task run.

        Raises:
            ValueError: if the agent cannot go from the start to the end of the task.
        """
        key = (action.agent_id, action.start_location, action.end_location)
        if key not in self._found:
            self._found[key] = self._fastest_routes(*key)
        return self._found[key]

    def _fastest_routes(self, agent_id: str, start: str, end: str) -> frozenset[str]:
        """Ids of the paths on a fastest route between two locations."""
        arcs = self._arcs_of(agent_id)
        from_start = _seconds_from(start, arcs)
        to_end = _seconds_from(end, [(v, u, path_id, seconds) for u, v, path_id, seconds in arcs])
        if end not in from_start:
            raise ValueError(f"Agent '{agent_id}' cannot go from '{start}' to '{end}'")
        fastest = from_start[end] + SAME_TIME
        return frozenset(
            path_id
            for u, v, path_id, seconds in arcs
            if u in from_start and v in to_end and from_start[u] + seconds + to_end[v] <= fastest
        )

    def _arcs_of(self, agent_id: str) -> list[Arc]:
        """The arcs the agent can take."""
        if agent_id not in self._arcs:
            agent = self._agents[agent_id]
            arcs = []
            for path in self._paths:
                if agent["type"] not in path["agent_types"]:
                    continue
                ends = (path["start_location"], path["end_location"])
                directions = [ends, ends[::-1]] if path.get("bidirectional", True) else [ends]
                arcs += [(u, v, path["id"], self._seconds(agent, u, v)) for u, v in directions]
            self._arcs[agent_id] = arcs
        return self._arcs[agent_id]

    def _seconds(self, agent: Mapping[str, Any], start: str, end: str) -> float:
        """Seconds the agent takes to go straight from one location to another."""
        a, b = (self._coordinates(location) for location in (start, end))
        climb = max(b[2] - a[2], 0.0)
        return math.dist(a, b) / agent["travel_speed_m_per_s"] + climb * agent.get("climb_penalty_s_per_m", 0.0)

    def _coordinates(self, location: str) -> tuple[float, float, float]:
        """x, y, z of a location."""
        point = self._points[location]
        return point["x"], point["y"], point.get("z", 0.0)


def _seconds_from(start: str, arcs: list[Arc]) -> dict[str, float]:
    """Shortest time from ``start`` to every location that can be reached (Dijkstra)."""
    leaving: dict[str, list[Arc]] = {}
    for arc in arcs:
        leaving.setdefault(arc[0], []).append(arc)
    times: dict[str, float] = {}
    queue: list[tuple[float, str]] = [(0.0, start)]
    while queue:
        time, location = heapq.heappop(queue)
        if location in times:
            continue
        times[location] = time
        for _, target, _, seconds in leaving.get(location, []):
            if target not in times:
                heapq.heappush(queue, (time + seconds, target))
    return times
