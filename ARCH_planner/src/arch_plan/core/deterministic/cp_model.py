"""Deterministic CPMpy model of a multi-agent mission.

Each agent follows a route that starts at its initial location. A stop on the route
("visit") is a task run done in one direction (entry -> exit). The model decides which
agent does each task run, in which order and direction, and when it starts. The route
ends with a dummy arc back to the start visit.

Every constraint family is built by its own method, so it can be read and checked on
its own. Times are integers in ``1 / time_resolution`` minutes (see ``PlanningProblem``).

Choices made for the open questions of the planning problem definition:

* dropping a soft task has no cost in the objective;
* ``no_shared_paths`` applies to the paths used while doing tasks (not while moving
  between tasks);
* there is no fatigue limit.
"""

from __future__ import annotations

from typing import Any

import cpmpy as cp

from arch_plan.core.deterministic.problem import START, TASK, PlanningProblem, Visit

Expr = Any
"""A cpmpy expression or an integer constant."""


def is_one(value: Expr) -> Expr:
    """``value == 1`` as a cpmpy boolean expression, also when ``value`` is a constant.

    Sums over no variables (e.g. a task run no agent can do) are plain integers in cpmpy.
    """
    if isinstance(value, int):
        return cp.BoolVal(value == 1)
    return value == 1


class DeterministicCPModel:
    """Builds the CPMpy model of a ``PlanningProblem``, one constraint family per method."""

    def __init__(self, problem: PlanningProblem, no_shared_paths: bool | None = None) -> None:
        """Create the decision variables.

        Args:
            problem: Mission plus integer data.
            no_shared_paths: Forbid two agents on the same path at the same time while doing
                tasks. Defaults to the mission constraint ``no_shared_paths``.
        """
        self.problem: PlanningProblem = problem
        self.mission = problem.mission
        self.horizon: int = problem.horizon
        self.scale: int = problem.time_resolution
        self.no_shared_paths: bool = (
            self.mission.constraints.no_shared_paths if no_shared_paths is None else no_shared_paths
        )
        self.agent_ids: list[str] = list(self.mission.agents)
        self.run_ids: list[str] = list(problem.runs)
        self._create_run_variables()
        self._create_route_variables()
        self._create_node_variables()

    # ------------------------------------------------------------------
    # Variables
    # ------------------------------------------------------------------

    def _create_run_variables(self) -> None:
        """Start and finish of every task run, end of every agent, and the mission timespan."""
        h = self.horizon
        self.run_start = {r: cp.intvar(0, h, name=f"start[{r}]") for r in self.run_ids}
        self.run_finish = {r: cp.intvar(0, h, name=f"finish[{r}]") for r in self.run_ids}
        self.agent_end = {a: cp.intvar(0, h, name=f"end[{a}]") for a in self.agent_ids}
        self.timespan = cp.intvar(0, h, name="timespan")
        self.lateness = cp.intvar(0, h, name="lateness")

    def _create_route_variables(self) -> None:
        """Per agent: which visits are used, the arcs between them, their order and arrival times."""
        self.visited: dict[tuple[str, Visit], Expr] = {}
        self.position: dict[tuple[str, Visit], Expr] = {}
        self.arrival: dict[tuple[str, Visit], Expr] = {}
        self.arc: dict[tuple[str, Visit, Visit], Expr] = {}
        for a in self.agent_ids:
            visits = self.problem.visits[a]
            for v in visits:
                self.visited[a, v] = cp.boolvar(name=f"visited[{a},{v.name}]")
                self.position[a, v] = cp.intvar(0, len(visits), name=f"position[{a},{v.name}]")
                self.arrival[a, v] = cp.intvar(0, self.horizon, name=f"arrival[{a},{v.name}]")
            for u in visits:
                for w in visits:
                    if self._arc_allowed(a, u, w):
                        self.arc[a, u, w] = cp.boolvar(name=f"arc[{a},{u.name}->{w.name}]")

    def _arc_allowed(self, agent_id: str, u: Visit, w: Visit) -> bool:
        """Arcs back to the start close the route; other arcs need a route from u.exit to w.entry."""
        if w.kind == START:
            return True
        if u == w or (u.run_id is not None and u.run_id == w.run_id):
            return False
        return self.problem.reachable(agent_id, u.exit, w.entry)

    def _create_node_variables(self) -> None:
        """Done flag and end time of virtual tasks and of repeatable tasks (over all their runs)."""
        self.node_done: dict[str, Expr] = {}
        self.node_end: dict[str, Expr] = {}
        for node_id, node in self.mission.task_graph.items():
            if node.virtual:
                self.node_done[node_id] = cp.boolvar(name=f"done[{node_id}]")
            if node.virtual or self._is_repeated(node_id):
                self.node_end[node_id] = cp.intvar(0, self.horizon, name=f"end[{node_id}]")

    # ------------------------------------------------------------------
    # Helpers used by the constraints
    # ------------------------------------------------------------------

    def _is_repeated(self, node_id: str) -> bool:
        """True if ``node_id`` is a task with several runs."""
        return node_id in self.mission.tasks and self.mission.tasks[node_id].max_repetitions > 1

    def start_visit(self, agent_id: str) -> Visit:
        """The visit where the agent's route begins."""
        return self.problem.visits[agent_id][0]

    def task_visits(self, agent_id: str) -> list[Visit]:
        """Task visits of an agent (all visits but the start)."""
        return [v for v in self.problem.visits[agent_id] if v.kind == TASK]

    def arcs(self, agent_id: str) -> list[tuple[Visit, Visit]]:
        """All (u, w) arcs of an agent."""
        return [(u, w) for (a, u, w) in self.arc if a == agent_id]

    def arcs_into(self, agent_id: str, v: Visit) -> list[Expr]:
        """Arc variables entering ``v``."""
        return [var for (a, _, w), var in self.arc.items() if a == agent_id and w == v]

    def arcs_out_of(self, agent_id: str, v: Visit) -> list[Expr]:
        """Arc variables leaving ``v``."""
        return [var for (a, u, _), var in self.arc.items() if a == agent_id and u == v]

    def run_visits(self, run_id: str) -> list[tuple[str, Visit]]:
        """Every (agent, visit) that does ``run_id``."""
        return [(a, v) for a in self.agent_ids for v in self.task_visits(a) if v.run_id == run_id]

    def is_done(self, run_id: str) -> Expr:
        """1 if some agent does the task run, else 0."""
        return cp.sum(self.visited[a, v] for a, v in self.run_visits(run_id))

    def done_at_exit(self, task_id: str, location: str) -> Expr:
        """1 if a run of ``task_id`` is done and ends at ``location``."""
        return cp.sum(
            self.visited[a, v]
            for run in self.problem.runs_of(task_id)
            for a, v in self.run_visits(run.id)
            if v.exit == location
        )

    def start_of(self, v: Visit) -> Expr:
        """Time at which the visit starts (for a start visit: when its agent becomes available)."""
        return self.problem.available_at(v.agent_id) if v.kind == START else self.run_start[v.run_id]

    def finish_of(self, v: Visit) -> Expr:
        """Time at which the visit finishes (for a start visit: when its agent becomes available).

        An agent leaves its start visit at ``available_at``, so its first move, and every
        task after it, cannot start earlier.
        """
        return self.problem.available_at(v.agent_id) if v.kind == START else self.run_finish[v.run_id]

    def done(self, node_id: str) -> Expr:
        """1 if a task (its first run) or virtual task of the task graph is done."""
        if node_id in self.node_done:
            return self.node_done[node_id]
        return self.is_done(self.problem.runs_of(node_id)[0].id)

    def end(self, node_id: str) -> Expr:
        """End time of a task (last run) or virtual task of the task graph."""
        if node_id in self.node_end:
            return self.node_end[node_id]
        return self.run_finish[self.problem.runs_of(node_id)[0].id]

    # ------------------------------------------------------------------
    # Constraints: assignment
    # ------------------------------------------------------------------

    def assignment(self) -> list[Expr]:
        """Hard tasks are done exactly once (first run of repeatable ones); the rest at most once."""
        constraints = []
        for run in self.problem.runs.values():
            task = self.mission.tasks[run.task_id]
            if task.is_required and run.is_first:
                constraints.append(is_one(self.is_done(run.id)))
            else:
                constraints.append(self.is_done(run.id) <= 1)
        return constraints

    def repetitions(self) -> list[Expr]:
        """Run k+1 of a repeatable task is only used if run k is, and starts no earlier."""
        constraints = []
        for task_id in self.mission.tasks:
            runs = self.problem.runs_of(task_id)
            for previous, run in zip(runs, runs[1:], strict=False):
                constraints.append(self.is_done(run.id) <= self.is_done(previous.id))
                constraints.append(
                    is_one(self.is_done(run.id)).implies(
                        self.run_start[run.id] >= self.run_start[previous.id]
                    )
                )
        return constraints

    # ------------------------------------------------------------------
    # Constraints: routes and time
    # ------------------------------------------------------------------

    def route_flow(self) -> list[Expr]:
        """Each route starts at its start visit; every used visit has one arc in and one out."""
        constraints = []
        for a in self.agent_ids:
            constraints.append(self.visited[a, self.start_visit(a)] == 1)
            for v in self.problem.visits[a]:
                constraints.append(cp.sum(self.arcs_into(a, v)) == self.visited[a, v])
                constraints.append(cp.sum(self.arcs_out_of(a, v)) == self.visited[a, v])
        return constraints

    def visit_order(self) -> list[Expr]:
        """No detached loops: along every arc (but the closing one) the position grows."""
        constraints = []
        for a in self.agent_ids:
            constraints.append(self.position[a, self.start_visit(a)] == 0)
            for u, w in self.arcs(a):
                if w.kind != START:
                    constraints.append(
                        self.arc[a, u, w].implies(self.position[a, w] >= self.position[a, u] + 1)
                    )
        return constraints

    def task_durations(self) -> list[Expr]:
        """A run takes duration_per_meter * route length of the agent and direction that do it."""
        constraints = []
        for r in self.run_ids:
            duration = cp.sum(self.visited[a, v] * self.problem.task_time(v) for a, v in self.run_visits(r))
            constraints.append(self.run_finish[r] == self.run_start[r] + duration)
        return constraints

    def travel_times(self) -> list[Expr]:
        """Moving from u to w takes the travel time; a visit starts at or after the arrival."""
        constraints = []
        for a in self.agent_ids:
            for u, w in self.arcs(a):
                if w.kind != START:
                    travel = self.problem.travel_time(a, u.exit, w.entry)
                    constraints.append(
                        self.arc[a, u, w].implies(self.arrival[a, w] == self.finish_of(u) + travel)
                    )
            for v in self.task_visits(a):
                constraints.append(self.visited[a, v].implies(self.start_of(v) >= self.arrival[a, v]))
        return constraints

    def predecessor_start(self) -> list[Expr]:
        """A task that starts at its predecessor's end starts where a predecessor run ended."""
        constraints = []
        for a in self.agent_ids:
            for v in self.task_visits(a):
                task = self.problem.task(v.run_id)
                if not task.starts_at_predecessor_end:
                    continue
                ended_here = cp.sum(
                    self.done_at_exit(p, v.entry) for p in self.problem.predecessors(task.id)
                )
                constraints.append(self.visited[a, v].implies(ended_here >= 1))
        return constraints

    def mission_end(self) -> list[Expr]:
        """The timespan and each agent's end are at least the finish of their done runs."""
        constraints = []
        for r in self.run_ids:
            constraints.append(is_one(self.is_done(r)).implies(self.timespan >= self.run_finish[r]))
        for a in self.agent_ids:
            for v in self.task_visits(a):
                constraints.append(self.visited[a, v].implies(self.agent_end[a] >= self.finish_of(v)))
        return constraints

    def deadline(self) -> list[Expr]:
        """Lateness is at least the time the timespan goes past max_duration.

        With a hard deadline the horizon is max_duration, so lateness is 0; with a soft
        deadline the objective penalises it (and minimising makes it exactly the excess).
        """
        return [self.lateness >= self.timespan - self.problem.deadline]

    # ------------------------------------------------------------------
    # Constraints: dependencies (task_graph)
    # ------------------------------------------------------------------

    def dependencies(self) -> list[Expr]:
        """AND: every dependency is done first. XOR: exactly one is done, the others are not.

        A task starts after its done dependencies end; a virtual task ends after them.
        """
        constraints = []
        for node_id, node in self.mission.task_graph.items():
            if not node.depends_on:
                continue
            deps = node.depends_on
            done_deps = cp.sum(self.done(d) for d in deps)
            if node.dependency_type == "XOR":
                constraints.append(done_deps <= 1)
                constraints.append(is_one(self.done(node_id)).implies(done_deps == 1))
            else:
                constraints.append(is_one(self.done(node_id)).implies(done_deps == len(deps)))
            for start, is_done in self._starts(node_id):
                for d in deps:
                    constraints.append((is_one(is_done) & is_one(self.done(d))).implies(start >= self.end(d)))
        constraints.extend(self._node_ends())
        return constraints

    def _starts(self, node_id: str) -> list[tuple[Expr, Expr]]:
        """(start time, done flag) of every run of a task, or (end, done) of a virtual task."""
        if node_id in self.node_done:
            return [(self.node_end[node_id], self.node_done[node_id])]
        return [(self.run_start[r.id], self.is_done(r.id)) for r in self.problem.runs_of(node_id)]

    def _node_ends(self) -> list[Expr]:
        """A repeatable task ends after its last done run."""
        constraints = []
        for node_id, end in self.node_end.items():
            if node_id in self.node_done:
                continue
            for run in self.problem.runs_of(node_id):
                constraints.append(is_one(self.is_done(run.id)).implies(end >= self.run_finish[run.id]))
        return constraints

    # ------------------------------------------------------------------
    # Constraints: items (produce / consume)
    # ------------------------------------------------------------------

    def item_events(self) -> dict[tuple[str, str], list[tuple[str, Visit, int]]]:
        """Per (location, item): (agent, visit, +produced / -consumed amount) events."""
        events: dict[tuple[str, str], list[tuple[str, Visit, int]]] = {}
        for a in self.agent_ids:
            for v in self.task_visits(a):
                task = self.problem.task(v.run_id)
                for item, amount in task.consumes.items():
                    events.setdefault((v.entry, item), []).append((a, v, -amount))
                for item, amount in task.produces.items():
                    events.setdefault((v.exit, item), []).append((a, v, amount))
        return events

    def item_stock(self) -> list[Expr]:
        """The stock of every item at every location starts at its initial stock and never goes below 0.

        Consuming happens when a run starts (at its entry), producing when it finishes (at
        its exit). The stock is checked right after every consumption.
        """
        constraints = []
        for (location, item), events in self.item_events().items():
            initial = self.problem.initial_stock(location, item)
            for a, v, amount in events:
                if amount >= 0:
                    continue
                at = self.run_start[v.run_id]
                stock = [initial, amount]
                for b, w, other in events:
                    if w.run_id == v.run_id:
                        continue
                    time = self.run_finish[w.run_id] if other > 0 else self.run_start[w.run_id]
                    stock.append(other * (self.visited[b, w] & (time <= at)))
                constraints.append(self.visited[a, v].implies(cp.sum(stock) >= 0))
        return constraints

    # ------------------------------------------------------------------
    # Constraints: collisions
    # ------------------------------------------------------------------

    def shared_paths(self) -> list[tuple[str, Visit, str, Visit]]:
        """Pairs of task visits of two different agents whose task routes share a path."""
        pairs = []
        for i, a in enumerate(self.agent_ids):
            for b in self.agent_ids[i + 1 :]:
                for u in self.task_visits(a):
                    for w in self.task_visits(b):
                        if u.run_id != w.run_id and self.problem.path_ids(u) & self.problem.path_ids(w):
                            pairs.append((a, u, b, w))
        return pairs

    def no_shared_path_use(self) -> list[Expr]:
        """Two agents never do tasks on a common path at the same time."""
        constraints = []
        for a, u, b, w in self.shared_paths():
            u_first = self.finish_of(u) <= self.start_of(w)
            w_first = self.finish_of(w) <= self.start_of(u)
            constraints.append((self.visited[a, u] & self.visited[b, w]).implies(u_first | w_first))
        return constraints

    # ------------------------------------------------------------------
    # Metrics: fatigue, steps, height (scaled by time_resolution)
    # ------------------------------------------------------------------

    def _moves(self, agent_id: str) -> list[tuple[Expr, Visit, Visit]]:
        """(arc variable, from, to) of the moves between visits (not the closing arcs)."""
        return [(self.arc[agent_id, u, w], u, w) for u, w in self.arcs(agent_id) if w.kind != START]

    def agent_steps(self, agent_id: str) -> Expr:
        """Steps (scaled) walked during tasks and between tasks; 0 if not tracked."""
        if not self.mission.agents[agent_id].counts_steps:
            return 0
        tasks = cp.sum(self.visited[agent_id, v] * self.problem.task_steps(v) for v in self.task_visits(agent_id))
        moves = cp.sum(
            arc * self.problem.travel_steps(agent_id, u.exit, w.entry) for arc, u, w in self._moves(agent_id)
        )
        return tasks + moves

    def agent_height(self, agent_id: str) -> Expr:
        """Height change (ascent + descent, scaled) during and between tasks."""
        tasks = cp.sum(self.visited[agent_id, v] * self.problem.task_height(v) for v in self.task_visits(agent_id))
        moves = cp.sum(
            arc * self.problem.travel_height(agent_id, u.exit, w.entry) for arc, u, w in self._moves(agent_id)
        )
        return tasks + moves

    def agent_task_fatigue(self, agent_id: str) -> Expr:
        """Sum of fatigue_per_meter * route length (scaled) of the agent's tasks."""
        return cp.sum(self.visited[agent_id, v] * self.problem.task_fatigue(v) for v in self.task_visits(agent_id))

    def agent_task_time(self, agent_id: str) -> Expr:
        """Total time units the agent spends doing tasks."""
        return cp.sum(self.visited[agent_id, v] * self.problem.task_time(v) for v in self.task_visits(agent_id))

    def fatigue_agents(self) -> list[str]:
        """Agents whose fatigue is tracked (they define init_fatigue)."""
        return [a for a, agent in self.mission.agents.items() if agent.init_fatigue is not None]

    def steps_agents(self) -> list[str]:
        """Agents whose steps are tracked (they define init_steps)."""
        return [a for a, agent in self.mission.agents.items() if agent.counts_steps]

    def agent_fatigue(self, agent_id: str) -> Expr:
        """init_fatigue + fatigue_function_per_agent (scaled by time_resolution)."""
        agent = self.mission.agents[agent_id]
        values = {
            "fatigue": self.agent_task_fatigue(agent_id),
            "steps": self.agent_steps(agent_id),
            "altitude_travelled": self.agent_height(agent_id),
            "duration": self.agent_task_time(agent_id),
        }
        function = self.mission.functions.fatigue_function_per_agent
        return round((agent.init_fatigue or 0) * self.scale) + function.evaluate(values)

    def agent_total_steps(self, agent_id: str) -> Expr:
        """init_steps + steps of the plan (scaled by time_resolution)."""
        return (self.mission.agents[agent_id].init_steps or 0) * self.scale + self.agent_steps(agent_id)

    # ------------------------------------------------------------------
    # Objective
    # ------------------------------------------------------------------

    def objective_multiplier(self) -> int:
        """Factor that keeps averages integer: (#fatigue agents) * (#steps agents), at least 1."""
        return max(len(self.fatigue_agents()), 1) * max(len(self.steps_agents()), 1)

    def objective_values(self) -> dict[str, Expr]:
        """Objective variables as integer expressions, all multiplied by objective_multiplier.

        Time is in time units and fatigue / steps are scaled by time_resolution, so the
        objective is the JSON expression times ``time_resolution * objective_multiplier``
        (exactly so for expressions that are linear in their variables).
        """
        n = self.objective_multiplier()
        fatigue = [self.agent_fatigue(a) for a in self.fatigue_agents()]
        steps = [self.agent_total_steps(a) for a in self.steps_agents()]
        values: dict[str, Expr] = {
            "timespan": n * self.timespan,
            "total_timespan": n * cp.sum(self.agent_end.values()),
            "lateness": n * self.lateness,
            "total_fatigue": n * cp.sum(fatigue) if fatigue else 0,
            "total_steps": n * cp.sum(steps) if steps else 0,
            "avr_fatigue": (n // len(fatigue)) * cp.sum(fatigue) if fatigue else 0,
            "avr_steps": (n // len(steps)) * cp.sum(steps) if steps else 0,
            "max_fatigue": n * cp.max(fatigue) if fatigue else 0,
            "max_steps": n * cp.max(steps) if steps else 0,
        }
        used = self.mission.functions.objective_deterministic_planning.variables
        return {name: value for name, value in values.items() if name in used}

    def objective(self) -> Expr:
        """objective_deterministic_planning, as an integer expression (see objective_values)."""
        return self.mission.functions.objective_deterministic_planning.evaluate(self.objective_values())

    def objective_scale(self) -> int:
        """Divide the solver objective by this to get it back in the JSON units."""
        return self.scale * self.objective_multiplier()

    # ------------------------------------------------------------------
    # Model
    # ------------------------------------------------------------------

    def constraint_families(self) -> dict[str, list[Expr]]:
        """Every constraint family by name, e.g. to inspect or count them."""
        families = {
            "assignment": self.assignment(),
            "repetitions": self.repetitions(),
            "route_flow": self.route_flow(),
            "visit_order": self.visit_order(),
            "task_durations": self.task_durations(),
            "travel_times": self.travel_times(),
            "predecessor_start": self.predecessor_start(),
            "dependencies": self.dependencies(),
            "item_stock": self.item_stock(),
            "mission_end": self.mission_end(),
            "deadline": self.deadline(),
        }
        if self.no_shared_paths:
            families["no_shared_paths"] = self.no_shared_path_use()
        return families

    def build(self) -> cp.Model:
        """The full model: all constraint families and the objective to minimise."""
        model = cp.Model()
        for constraints in self.constraint_families().values():
            model += constraints
        model.minimize(self.objective())
        return model
