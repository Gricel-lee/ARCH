# data

The data folder shared by the planner and the adaptation app. Every problem started with `POST /api/problems` gets a folder named by its 12-digit problem ID. Each change adds a run to it: run `k` is `<ID>_<k>`, and the initial run is `<ID>`.

## How to read a problem folder

```
<ID>/
  manifest.json                              start here: every run, with its change, adaptation, status and files
  <ID>_planning_problem.json                 initial mission JSON
  output_<ID>_planning_problem/              results of the initial run
  <ID>_<k>_planning_problem_t<T>.json        mission JSON of run k, made by a change at minute T
  output_<ID>_<k>_planning_problem_t<T>/     results of run k
  changes/<ID>_<k>_plan.txt                  plan being executed when change k arrived (if it was sent)
```

1. **Open `manifest.json`.** `runs` lists the runs in order. For each one, `parent_run_id` is the run it was adapted from, `change_type` and `change_values` say what changed, `adaptation` and `adaptation_reason` say what was done and why, and `status` is how it ended (`done`, `no_plan` or `failed`). `json_path` and `output_dir` point to its files. All paths are relative to this folder.
2. **Open the `plan.txt` of that run** in its `output_dir`.
3. **Open `plan_alternatives.json`** to see how many retries each task may use, and the probability of success that gives.

| File in `output_...` | Contents |
|---|---|
| `plan.txt` | The plan of the whole mission. After a change: the executed part, the failed attempts, their retries and the new plan |
| `plan_remaining.txt` | After a change: the plan of this run's own mission JSON |
| `plan_alternatives.json` | The Pareto front, in `pareto`. Each solution has its `QoS` (`probabilitySucc`, `cost`) and the `maxRetry` of each task |
| `plan_alternatives_retriesOK.json` | The solutions that still meet every constraint when all their retries are used |
| `retries/plan_retries_<n>.txt` | The plan of Pareto solution `n` with all its retries |
| `retries_evochecker.*`, `retries.prism`, `retries.props` | The models and properties given to EvoChecker and PRISM |

Some files are only there if that step ran, and a run that ended as `no_plan` has no output folder. EvoChecker also writes `evochecker/`, `evochecker_log.txt` and `evochecker_config.properties`: they are only useful for debugging and are not included in the examples.

A line of a plan is one action, with its start and end in seconds from the start of the mission:

```
move(drone1, base_station, row01_start) [00, 02]                                      agent, from, to
dotask(drone1, collect_images_row01, row01_start, row01_end) [02, 64]                 agent, task, from, to
dotask(drone1, collect_images_row01#retry1, row01_start, row01_end) [21, 83]          first retry of a failed task
```

## Examples

The folders below are examples of solved and adapted problems. They can be removed: new problems are added here when the apps run.

| Problem | Mission | Agents | Runs |
|---|---|---|---|
| `136901669960` | leaf imagery | 2 humans, 2 drones | C1 task failure → A1, C4 agent probability → A2, C2 mission probability → none, C3 assignment probability → A3 |
| `170822915721` | terrace survey | 2 humans, 2 drones | 8 runs: C1 → A1 and A3, C2 → A1, C4 → A2, C3 → A3 (`no_plan`) and none |
| `228592961145` | leaf sampling | 1 human, 2 drones | C1 → A3 (remaining tasks planned again) |
| `116121332312` | leaf imagery | 2 humans, 2 drones | C1 → A1 (right-shift) |
| `105953283706` | box picking | 2 humans, 2 drones, 1 tractor | plan and Pareto front only |

`source_json` in their manifests is the mission file they were started from. It is not part of this repository; its copy is `<ID>_planning_problem.json`.

The changes C1 to C4 and the adaptations A1 to A3 are described in [ARCH_adaptation/README.md](../ARCH_adaptation/README.md).
