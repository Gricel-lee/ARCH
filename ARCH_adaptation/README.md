# ARCH_adaptation

Runtime adaptation of planning problems (package `arch_plan_adaptation`, port 8001).

A plan made by the planner is executed by robots and humans. While it runs, things change: a task fails, the required probability of success is raised, or an agent becomes less reliable. This app receives each change, chooses the cheapest adaptation that still meets the mission requirements, and carries it out. When it needs a new plan or a new Pareto front, it writes an ordinary mission JSON and asks the planner to solve it.

Every problem gets a problem ID, and every change makes a new run of that problem, so the whole history of a mission is kept in one folder.

- [Architecture](#architecture)
- [Running](#running)
- [Changes C1 to C4](#changes-c1-to-c4)
- [Adaptations A1 to A3](#adaptations-a1-to-a3)
- [Adaptation stages](#adaptation-stages)
- [Decision algorithm](#decision-algorithm)
- [Building blocks](#building-blocks)
- [IDs and files](#ids-and-files)
- [API](#api)
- [Tests](#tests)

## Architecture

```mermaid
flowchart LR
    client["Client<br/>e.g. a signal from a robot,<br/>operator, digital twin<br/>or simulator"]

    subgraph adaptation["ARCH_adaptation :8001"]
        routes["REST routes<br/>/api/problems, /api/adapt"]
        adapter["Adapter<br/>decide + carry out"]
        solver["RunSolver<br/>one job at a time"]
        client_api["PlannerClient"]
        routes --> adapter --> solver --> client_api
    end

    subgraph planner["ARCH_planner :8000"]
        plan["CP planner<br/>/api/plans"]
        evo["EvoChecker + PRISM<br/>/api/pareto/runs"]
        retries["retries check<br/>/api/pareto/retries/check"]
    end

    data[("ARCH/data<br/>manifest.json, mission JSONs,<br/>plans, Pareto fronts")]
    log[("ARCH/logs/adaptation.log")]

    client -- "change C1 to C4" --> routes
    client_api -- "REST (httpx)" --> plan
    client_api --> evo
    client_api --> retries
    adapter <--> data
    planner <--> data
    adapter --> log
```

- **The planner never learns about a change.** It only receives mission JSONs and plans, as it would for a new problem. All the knowledge about failures, runs and adaptations stays in this app.
- **REST only.** The app does not import `arch_plan`. It talks to the planner through `services/planner_client.py` and can run on its own machine or in its own container.
- **Same data folder.** Both apps read and write `ARCH/data`. Before each solve the app asks the planner for its data folder (`GET /api/health`), and the solve fails if the two folders differ.
- **One job at a time.** The planner runs one Pareto front at a time, so every solve (and every A2 or A3) waits in a single queue (`services/solver.py`).

| Folder | Contents |
|---|---|
| `routes/` | FastAPI routes: problems and runs (`problems.py`), changes (`adapt.py`) |
| `services/` | `adaptation.py` (the `Adapter`), `solver.py` (queue of runs), `planner_client.py` (planner REST client), `change_log.py`, `ids.py` |
| `core/` | The adaptation logic, with no I/O: `decisions.py`, `pareto_front.py`, `failures.py`, `plan_split.py`, `plan_shift.py`, `plan_check.py`, `remaining_mission.py`, `task_paths.py`, `plan_text.py` |
| `storage/` | `problems.py`: problem folders and `manifest.json` |
| `trigger.py` | The changes C1 to C4 (`ChangeEvent`) and how each one changes the mission JSON |
| `schemas.py` | Pydantic models of the requests, runs and manifest |

## Running

Start the planner first, then this app, both on the same data folder:

```bash
# from ARCH_planner
PYTHONPATH=src python -m arch_plan.api --data-dir ../data --port 8000
# from ARCH_adaptation
PYTHONPATH=src python -m arch_plan_adaptation --data-dir ../data --planner-url http://127.0.0.1:8000 --port 8001
```

Every change, and the adaptation chosen for it, is appended to the change log, by default `logs/adaptation.log` next to the data folder (`--log-file` to change it). See `../run_arch.ipynb` for a full example: create a problem, solve it, send changes and read the result.

## Changes C1 to C4

| Change | `change_type` | New values | Sent by | What changes in the mission JSON |
|---|---|---|---|---|
| C1 | `task_failure` | `failed_task` | robot or operator | Nothing: the failure is counted from the manifest |
| C2 | `min_success_probability` | `new_mission_probability_of_success` | AI4Work context-aware component | `constraints.mission_probability_of_success` |
| C3 | `min_assignment_probability` | `new_min_assignment_probability` | AI4Work context-aware component | `constraints.min_assignment_probability` |
| C4 | `agent_task_probability` | `agent`, `task`, `new_probability_of_success` | AI4Work digital twin | `probability_of_success` of that agent for that task |

Every change also gives `time_of_change` (minutes from the mission start) and a `change_description`. It may give the `plan` being executed and the `parent_run_id`; by default the latest run and its saved plan are used.

```bash
curl -X POST http://127.0.0.1:8001/api/adapt -H "Content-Type: application/json" \
  -d '{"problem_id": "152326286575", "change_type": "agent_task_probability", "time_of_change": 30,
       "agent": "human1", "task": "harvest_row07", "new_probability_of_success": 0.8,
       "change_description": "DT: human1 is tired"}'
```

A change is refused when it cannot apply: C1 when the failed task is not in progress at `time_of_change`, C4 when the agent or the task does not exist or the agent cannot do the task, and any change when the parent run has no plan yet. A C4 change of a task type shared with other tasks gives the task a type of its own, so the other tasks keep their probability.

## Adaptations A1 to A3

The four adaptations go from the cheapest to the most expensive:

| Adaptation | What it does | Planner steps | Agents with a new plan | Run is |
|---|---|---|---|---|
| none | The plan and the Pareto front are kept; the change is only logged | none | none | `done` at once |
| A1 | Pareto solutions that no longer comply are removed; for C1, the plan is right-shifted | none | the agents the right-shift delays | `done` at once |
| A2 | The plan of the remaining tasks is kept; EvoChecker makes a new Pareto front for it | Pareto front, retries check | every agent with something left to do | solved in the background |
| A3 | The remaining tasks are planned again | plan, Pareto front, retries check | every agent with something left to do | solved in the background |

The Pareto front is kept as the set of retry budgets that are still verified: no single solution is chosen. Every solution shares the same plan (agents, order, times) and gives each task a `maxRetry`. A solution **complies** when:

1. it **allows the failures so far**: every task failed at most `maxRetry` times (a task the solution does not list allows no retry; for a repeatable task, the smallest `maxRetry` of its runs counts), and
2. it **reaches the target**: its `probabilitySucc` is at least `mission_probability_of_success`.

A1 keeps only the solutions that comply, and lowers their `maxRetry` by the failures already seen.

## Adaptation stages

Each change goes through the same stages (`services/adaptation.py`, `Adapter.adapt`):

```mermaid
flowchart TD
    A["1. Context<br/>read the parent run, its plan and Pareto front;<br/>split the plan at the time of the change;<br/>count the failures since the front was made"] --> B
    B["2. Decide<br/>core/decisions.py chooses none, A1, A2 or A3"] --> C
    C["3. New run<br/>new mission JSON with the new values;<br/>for A2 and A3 only the tasks left to do"] --> D{adaptation}
    D -- "none / A1" --> E["4a. Keep or right-shift the plan,<br/>keep the Pareto solutions that comply"]
    D -- "A2" --> F["4b. EvoChecker on the remaining plan"]
    D -- "A3" --> G["4c. Planner: plan, Pareto front,<br/>retries check"]
    F -- "no solution reaches the target" --> G
    F --> H
    G --> H["5. Join<br/>executed part + new plan in plan.txt;<br/>new plan in plan_remaining.txt"]
    E --> I["6. Log the change and the outcome"]
    H --> I
```

1. **Context.** The parent run's plan is split at `time_of_change` into the executed part and the tasks left to do (`core/plan_split.py`). The failures per task since the Pareto front in use was made are counted from the manifest (`core/failures.py`); for C1 the new failure is added.
2. **Decide.** `core/decisions.py` returns the adaptation and the reason, in words (see [Decision algorithm](#decision-algorithm)).
3. **New run.** A run `<ID>_<k>` is added to the manifest. Its mission JSON is the parent's with the new values of the change (`trigger.changed_mission`). For A2 and A3 it only holds the tasks left to do, with fewer retries for the tasks that already failed (`core/remaining_mission.py`).
4. **Carry out.**
   * none, A1: the plans and the compliant Pareto solutions are written at once; the run is `done`.
   * A2: the plan of the remaining tasks is saved and the planner runs only its Pareto step (EvoChecker), then the retries check. If no solution reaches `mission_probability_of_success`, the run goes on as A3 and the reason is added.
   * A3: the planner solves the remaining mission from scratch: plan, Pareto front, retries check.
5. **Join.** For A2 and A3, the executed part and the new plan are joined in `plan.txt`, so it shows the whole mission (executed part, failed attempts, retries `<task>#retry<k>`, new plan). `plan_remaining.txt` holds the plan of the run's own mission.
6. **Log.** The change, the old and new values, the reason, and later the outcome are appended to the change log.

A run goes through the statuses `created`, `queued`, `running`, then `done`, `no_plan` or `failed`. While running, its `step` is `plan`, `pareto`, `retries`, `shift` or `join`. Poll `GET /api/problems/{ID}/runs/{run_id}` until the status is final.

## Decision algorithm

`core/decisions.py` has one function per change. It uses the Pareto front in use, the failures since that front was made, the plan split at the time of the change, and the mission JSON before the change.

```mermaid
flowchart TD
    C1["C1 task failed"] --> c1a{"Pareto front exists and a<br/>solution allows the failures<br/>and reaches the target?"}
    c1a -- no --> A3a["A3"]
    c1a -- yes --> c1b{"right-shift meets<br/>dependencies, items,<br/>shared paths, deadline?"}
    c1b -- yes --> A1a["A1 (right-shift)"]
    c1b -- no --> A3a

    C2["C2 new target probability"] --> c2a{"solutions that<br/>reach the new target"}
    c2a -- "all of them" --> N2["none"]
    c2a -- "some" --> A1b["A1 (prune the front)"]
    c2a -- "none" --> A3b["A3"]

    C3["C3 new minimum<br/>assignment probability"] --> c3a{"a task left is assigned<br/>to an agent below it?"}
    c3a -- no --> N3["none"]
    c3a -- yes --> A3c["A3"]

    C4["C4 new agent-task<br/>probability"] --> c4a{"task left to that agent<br/>and probability fell?"}
    c4a -- no --> N4["none"]
    c4a -- yes --> c4b{"below the minimum<br/>assignment probability?"}
    c4b -- yes --> A3d["A3"]
    c4b -- no --> A2d["A2"]
```

* **C1, a task failed.** Without a Pareto front, or when no solution both allows the failures and reaches the target, the remaining tasks are planned again (A3). Otherwise the plan is right-shifted and checked; A1 if the shifted plan is valid, else A3.
* **C2, new minimum probability of mission success.** The solutions that comply with the old and the new target are compared. None removed: none. Some removed: A1, and the kept front holds only the solutions that reach the new target. None left: A3. Without a Pareto front, a lower target needs nothing (none) and a higher one needs A3.
* **C3, new minimum assignment probability.** A3 if a task left to do is assigned to an agent whose probability for it is below the new minimum (equal is allowed). Otherwise none.
* **C4, new probability of an agent for a task.** None if that agent has no run of that task left to do, or if the probability did not fall: the Pareto front probabilities are then lower bounds and still hold. If it fell below `min_assignment_probability`, the assignment is no longer allowed: A3. If it fell but stays above, the plan is still allowed but its probabilities are not: A2. An A2 that finds no solution reaching the target goes on as A3.

**Which failures count.** Runs form a chain through `parent_run_id`, so two branches of the same problem keep their own counts. A run adapted with none or A1 keeps its parent's Pareto front; a run adapted with A2 or A3 has a front of its own, made for its own mission where the retries were already lowered. So the failures compared with a front are only those after the run that made it (`failures_since_front`).

## Building blocks

### Plan split (`core/plan_split.py`)

At the time of the change:

* the **executed part** is every action that started at or before it. Actions that end after it are assumed to finish, except the failed attempt, which is cut at the failure time;
* the **remaining tasks** are the task runs that start after it, plus the failed task run, which has to be done again;
* each agent is **free** at the end of its last executed action, where that action ends. The agent of the failed task is free at the failure time, at the start location of the failed attempt.

### Remaining mission (`core/remaining_mission.py`)

For A2 and A3 the new mission JSON describes the state of the world when each agent becomes free, on the original clock:

* executed tasks are removed; a repeatable task keeps the runs that are left; the failed task stays;
* dependencies on executed tasks are dropped; when one task of an XOR was executed, the other tasks of that XOR are removed;
* each agent gets `initial_location` and `available_at`: where and when it is free;
* items produced and consumed by executed tasks change the `initial_stock` of their locations;
* a task that failed X times, with N retries allowed, may retry at most `N - X` more times.

`init_fatigue`, `init_steps` and `battery_level` keep their values. A2 runs EvoChecker on the plan of these tasks, without planning again; EvoChecker itself does not change.

### Right-shift of C1 (`core/plan_shift.py`, `core/plan_check.py`)

The failed task starts again at the failure time. Every later action keeps its agent and its order, and starts at the latest of: its planned start, the end of its agent's previous action, the end of the tasks it depends on, and the time enough of its items are at its location. Actions are placed in the order of their planned start, so one pass is enough.

The shifted plan is then checked: dependencies, items (no stock below 0), shared paths (if the mission has `no_shared_paths`) and `max_duration`. With a soft deadline, a plan that was already late may end even later, but a right-shift that makes an on-time plan late is not valid. A right-shift does not wait for a path to be free: a clash on a shared path leads to A3.

The rules in `core/plan_check.py` and `core/task_paths.py` are the planner's. If they change there, change them here too: the tests that compare both apps fail when they drift apart.

## IDs and files

The problem ID is a random 12-digit number. Run `k` of a problem has the run ID `<ID>_<k>`, and the initial run is `<ID>`.

```
data/<ID>/
  manifest.json                          every run: parent, files, change, adaptation, status, results
  <ID>_planning_problem.json             initial mission JSON
  output_<ID>_planning_problem/          planner outputs (plan.txt, plan_alternatives.json, ...)
  <ID>_1_planning_problem_t120.json      mission JSON after the 1st change (at minute 120)
  output_<ID>_1_planning_problem_t120/   after a change:
    plan.txt                             the whole mission, with failed attempts and retries
    plan_remaining.txt                   the plan of this run's mission, without failed attempts
    plan_alternatives.json               the Pareto front this run uses
  changes/<ID>_1_plan.txt                plan given with the 1st change
```

Each mission JSON holds a `_meta` block with its problem ID, run ID, parent run ID and the change that made it. The planner ignores keys that start with `_`.

Each line of the change log starts with the time and the problem ID:

```
2026-12-21 10:42:07 problem=172313311057 run=172313311057_3 change=C4 adaptation=A2 {"agent": ...}
2026-12-21 10:44:51 problem=172313311057 run=172313311057_3 outcome=done {"timespan": ...}
```

## API

| Route | Does |
|---|---|
| `POST /api/problems` `{source_json_path, solve}` | New problem ID; copy the JSON; solve it (plan, then Pareto front) |
| `POST /api/adapt` `{problem_id, change_type, time_of_change, change_description, <new values>, plan?, parent_run_id?, solve?}` | A change (C1 to C4): new run, adaptation chosen and carried out; returns `{run_id, change, adaptation, adaptation_reason, agents_with_new_plan, ...}` |
| `POST /api/problems/{ID}/runs/{run_id}/solve` | Solve the JSON of a run with the planner |
| `GET /api/problems`, `GET /api/problems/{ID}`, `GET /api/problems/{ID}/runs/{run_id}` | Problems, manifest, one run |
| `GET /api/problems/{ID}/log` | The change log of a problem |

The full schema of every route is at http://127.0.0.1:8001/docs.

## Tests

From the `ARCH` folder, with the environment made by `install.sh`:

```bash
.venv/bin/pytest ARCH_adaptation/tests
```

The tests replace the planner with a fake, so no planner needs to be running. Without the planner package installed, the tests that compare both apps are skipped.
