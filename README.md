# ARCH (Adaptive Robot–Human Collaboration using Hybrid Planning)

Note: The repository accompanying the journal paper "Incremental Adaptation of Human-Robot Collaborative Missions using Hybrid Task Planning", ACM Transactions on Autonomous and Adaptive Systems (TAAS), 2026 was moved to the branch [ARCH-TAAS-2026](https://github.com/Gricel-lee/ARCH/tree/ARCH-TAAS-2026).

# Introduction

ARCH synthesises verified task plans for teams of robots and humans, adapts them while the mission runs, and explains them.

It solves the task planning problem with a hybrid approach in two intertwined steps:

1. **Deterministic planning.** A constraint programming model finds a feasible plan: who does each task, in what order and when, along which paths, within battery, fatigue, item and deadline constraints.
2. **Uncertainty augmentation and verification.** [EvoChecker](https://github.com/gerasimou/EvoChecker) (probabilistic model checking with PRISM and a genetic algorithm) turns the plan into a Pareto front of verified plans. Each plan gives every task a budget of retries, trading the probability of mission success against time and effort.

When something changes at runtime, ARCH adapts the plan instead of starting again. A task can fail, the required probability of success can change, or an agent can become less reliable. The change is matched to the cheapest tactic that still meets the requirements: keep the plan, prune the Pareto front or right-shift the plan (A1), verify the remaining tasks again (A2), or plan the remaining tasks again (A3). ARCH can also explain a plan in natural language, tailored to the user's role and to their preferences for tone, format and level of detail.

ARCH is made of two independent Python packages that talk only through REST:

| Package | Folder | Port | Does |
|---|---|---|---|
| `arch_plan` (planner) | [ARCH_planner](ARCH_planner) | 8000 | Solves a mission JSON: plan, Pareto front, retries check, explanations; web UI |
| `arch_plan_adaptation` (adaptation) | [ARCH_adaptation](ARCH_adaptation) | 8001 | Gives each problem an ID, turns a runtime change into a new mission JSON, chooses the adaptation and asks the planner to solve it |

Neither package depends on a simulator or a robot middleware. Any client (a robot fleet, a digital twin or a simulator) uses ARCH through the adaptation API.

# Architecture

A high-level description of the ARCH approach:

![ARCH overview](docs/images/overview.jpg)

The following diagram shows the implementation details: the two apps, their main components and the data they share.

```mermaid
flowchart LR
    client["Client<br/>e.g. a signal from a robot, operator,<br/>digital twin, context-aware<br/>component or simulator"]
    subgraph adaptation["arch_plan_adaptation :8001"]
        problems["Problems and runs<br/>(problem ID, manifest)"]
        trigger["Changes C1 to C4<br/>new mission JSON"]
        decide["Adaptation decision<br/>none / A1 / A2 / A3"]
    end
    subgraph planner["arch_plan :8000"]
        cp["Deterministic plan<br/>(CP model)"]
        evo["Pareto front<br/>(EvoChecker + PRISM)"]
        retries["Retries check<br/>(CP model)"]
        explain["Explanations<br/>(LLM via Ollama)"]
        ui["Web UI"]
    end
    data[("data/&lt;problem ID&gt;/<br/>mission JSONs, plans,<br/>Pareto fronts, manifest")]
    client -- "REST: problems, changes" --> adaptation
    problems --> trigger --> decide
    decide -- "REST: solve" --> planner
    cp --> evo --> retries
    planner <--> data
    adaptation <--> data
```

Both apps share one data folder (`data/`). Every problem has its own folder `data/<problem ID>/`, which holds the mission JSON of every run, the planner's outputs for each run and a `manifest.json` that tracks the runs. Every change and the adaptation chosen for it are also written to the change log `logs/adaptation.log`.

Repository layout:

```
ARCH/
├── ARCH_planner/              planner (arch_plan): src/, tests/, Dockerfile, config.json
│   ├── apps/EvoChecker/       EvoChecker (git submodule)
│   ├── data/                  example missions (AGR1 to AGR3) and their generators
│   └── notebook/              planner notebooks: the three scenarios, the web UI, step by step
├── ARCH_adaptation/           runtime adaptation (arch_plan_adaptation): src/, tests/, Dockerfile
├── data/                      problems solved by the apps (five examples versioned, see data/README.md)
├── logs/                      server logs and change log (not versioned)
├── run_arch.ipynb             full example: plan, adapt, track a problem
├── run.py                     the same example as a script (both servers in one process)
├── install.sh                 installs everything in one go (Linux, macOS, Windows)
├── docker-compose.yml         both apps in Docker
├── docs/images/               figures of this README
├── LICENSE                    Apache License 2.0
└── pyproject.toml             workspace of both packages
```

Details on adaptation are in: [ARCH_adaptation/README.md](ARCH_adaptation/README.md). It covers the changes C1 to C4, the adaptations A1 to A3, the adaptation stages and decision algorithm, how the adaptation app connects to the planner, and its API.

# Getting Started

## Prerequisites

- **Linux, macOS, or Windows with [WSL](https://learn.microsoft.com/windows/wsl/install)** (tested on Ubuntu 24.04).
- **Python 3.11 or later.**
- **Java 11 or later** for EvoChecker (`java -version`).
- **Git**, to clone the repository with its EvoChecker submodule.
- Optional: **[Ollama](https://ollama.com)** with the model of `ARCH_planner/config.json` (`qwen3:8b` by default) for plan explanations.
- Or, instead of Python and Java: **Docker** with Docker Compose, to run both apps in containers (see [With Docker](#with-docker)).

## Installation

There are four ways to install ARCH. All of them start from [Get the code](#get-the-code).

| Way | Command | Needs | Use it to |
|---|---|---|---|
| [Everything in one go](#everything-in-one-go) | `./install.sh` | Git, Python 3.11+, Java 11+ (or `--system` to install them) | Install everything with one command |
| [Local installation](#local-installation) | `pip install -e ...` (or `uv sync`) | Git, Python 3.11+, Java 11+ | Choose the steps yourself, e.g. another environment |
| [With Docker](#with-docker) | `docker compose build` | Git, Docker | Run both apps without installing Python or Java |
| One package alone | `pip install -e ".[dev]"` in `ARCH_planner` or `ARCH_adaptation` | Python 3.11+ (Java for the planner) | Use or test only the planner or only the adaptation app |

### Get the code

Clone the repository with the EvoChecker submodule:

```bash
git clone --recurse-submodules https://github.com/Gricel-lee/ARCH.git
cd ARCH
```

If it was cloned without `--recurse-submodules`, fetch EvoChecker with:

```bash
git submodule update --init
```

`ARCH_planner/apps/EvoChecker` is the `evoCheckerJar` branch of [EvoChecker](https://github.com/gerasimou/EvoChecker/tree/evoCheckerJar). It holds `EvoChecker-1.1.0.jar` and the PRISM libraries in `libs/`.

### Everything in one go

[install.sh](install.sh) does the steps of [Local installation](#local-installation): it fetches EvoChecker (also when the code was downloaded as a zip), checks Python and Java, creates `.venv` and installs both packages. From the `ARCH` folder:

```bash
./install.sh                # EvoChecker, .venv, both packages
./install.sh --system       # first install missing Git, Python and Java (apt, dnf, brew or winget)
./install.sh --test         # then run the tests
./install.sh --docker       # build the Docker images instead (see With Docker)
```

It runs on Linux, macOS and Windows. On Windows, run it in [WSL](https://learn.microsoft.com/windows/wsl/install): EvoChecker's PRISM libraries exist for Linux and macOS only, so in Git Bash everything works but the Pareto front.

### Local installation

Create one Python environment for both packages:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e "ARCH_planner[dev,ui,notebook]" -e "ARCH_adaptation[dev]"
```

With [uv](https://docs.astral.sh/uv/), the same environment is made with `uv sync --all-packages --all-extras`.

Check the installation by running the tests of both packages:

```bash
pytest
```

Each package can also be installed and tested on its own, from its folder (`pip install -e ".[dev]"`, then `pytest`). The adaptation package does not need the planner installed: it calls the planner through REST only.

### With Docker

Each app has its own image: `ARCH_planner/Dockerfile` (Python, Java 17 and EvoChecker) and `ARCH_adaptation/Dockerfile` (Python only). [docker-compose.yml](docker-compose.yml) builds and runs both.

Install Docker and Docker Compose (Ubuntu), and allow your user to run them without `sudo`:

```bash
sudo apt update
sudo apt install docker.io docker-compose-v2
sudo usermod -aG docker $USER      # then log out and in again
docker run --rm hello-world        # check
```

Fetch the EvoChecker submodule (see [Get the code](#get-the-code)), then build both images from the `ARCH` folder:

```bash
docker compose build
```

## Running the Application

### Locally

Start the planner, then the adaptation app, from the `ARCH` folder:

```bash
python -m arch_plan.api --data-dir data --port 8000
python -m arch_plan_adaptation --data-dir data --planner-url http://127.0.0.1:8000 --port 8001
```

| Address | What |
|---|---|
| http://127.0.0.1:8000/ | Planner web UI: edit a mission, plan it, view the Pareto front, explain a plan |
| http://127.0.0.1:8000/docs | Planner API |
| http://127.0.0.1:8001/docs | Adaptation API |

Solve a mission with a new problem ID:

```bash
curl -X POST http://127.0.0.1:8001/api/problems -H "Content-Type: application/json" \
  -d '{"source_json_path": "ARCH_planner/data/vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json",
       "solve": {"run_pareto": true}}'
```

A relative `source_json_path` is read from the folder where the adaptation app was started (here `ARCH`). The answer holds the `problem_id` and the `run_id`. Solving runs in the background: poll `GET /api/problems/<problem_id>/runs/<run_id>` until its status is `done`, `no_plan` or `failed`.

Report a change at runtime, for example a task failure (C1) at minute 40:

```bash
curl -X POST http://127.0.0.1:8001/api/adapt -H "Content-Type: application/json" \
  -d '{"problem_id": "<problem_id>", "change_type": "task_failure", "time_of_change": 40,
       "failed_task": "harvest_row07", "change_description": "human1 could not finish row 7"}'
```

The answer says which adaptation was chosen (`none`, `A1`, `A2` or `A3`), why, and which agents get a new plan.

The notebook [run_arch.ipynb](run_arch.ipynb) shows how to use ARCH from any program, with `curl` requests only. It starts both servers, solves a mission, reports changes C1 to C4 and reads the history. [run.py](run.py) runs similar steps as a Python script, with both servers in one process so that breakpoints work in a debugger.

The planner settings (EvoChecker population size and evaluations, Java heap, retries check time limit, explanation model) are in [ARCH_planner/config.json](ARCH_planner/config.json).

### With Docker

From the `ARCH` folder:

```bash
docker compose up                  # both apps; add --build after a change in the code
docker compose up planner          # the planner only
docker compose down                # stop and remove the containers
```

The apps answer at the same addresses as above (http://localhost:8000/ and http://localhost:8001/docs). In the containers:

- `./data` is mounted at `/app/data` in both containers, so the problems and their results stay on the host. The adaptation app requires the planner to use the same data folder.
- The example missions of `ARCH_planner/data` are mounted read-only at `/app/examples`. Start a problem from them with that path:

  ```bash
  curl -X POST http://127.0.0.1:8001/api/problems -H "Content-Type: application/json" \
    -d '{"source_json_path": "/app/examples/vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json"}'
  ```

- The change log is written to `./logs/adaptation.log`.
- `ARCH_planner/config.json` is mounted in the planner container: its settings can change without rebuilding.
- Explanations use the Ollama server of the host (`ARCH_OLLAMA_HOST`, default `http://host.docker.internal:11434`). On Linux, Ollama must listen on all interfaces (`OLLAMA_HOST=0.0.0.0 ollama serve`) to be reachable from the container.

# Example Application to Vineyard Operations (AI4Work Pilot)

The AI4Work pilot is a terraced vineyard in the Douro valley (Portugal), where human workers, drones and a tractor share the work. [ARCH_planner/data/vineyard_sections](ARCH_planner/data/vineyard_sections) has three missions placed on the real layout of the vineyard. Each folder holds the mission (`planning_problem.json`, x, y, z in meters) and the same locations in latitude, longitude and altitude (`locations_geo.json`):

| Scenario | Mission folder | Rows | Agents | Tasks |
|---|---|---|---|---|
| AGR1: collect vine leaf samples | `section1_rows8_drones2_humans3` | 8 terraced rows | 3 humans, 2 drones | Leaf imagery of every row, for grape variety identification |
| AGR2: collect vineyard data | `section2_rows10_drones2_humans3` | 6 low-land and 4 high-land rows | 3 humans, 2 drones | Vine monitoring: low rows by humans or drones, high rows by drones only |
| AGR3: grape collection | `section3_rows10_drones2_humans2` | 10 terraced rows | 2 humans, 2 drones, 1 tractor | Harvest: humans harvest and carry boxes, drones relay boxes from the handover point to the collection point, the tractor takes them to the winery |

The missions are generated by the scripts in [ARCH_planner/data](ARCH_planner/data) (`generate_*_sections.py`, run from `ARCH_planner`).

The notebooks in [ARCH_planner/notebook](ARCH_planner/notebook) use the planner only (no adaptation app):

- [run_agricultural_scenarios.ipynb](ARCH_planner/notebook/run_agricultural_scenarios.ipynb) plans AGR1, AGR2 and AGR3 one after another: plan, Pareto front and retries check of each.
- [run_planner_ui.ipynb](ARCH_planner/notebook/run_planner_ui.ipynb) only starts the planner's web UI, with links that open each scenario.
- [run_arch_planner_detailed.ipynb](ARCH_planner/notebook/run_arch_planner_detailed.ipynb) goes through every step of the planner on one mission: tasks, routes and locations, plan, Pareto front, retries check, mission state and explanations.

A small version of the grape collection (AGR3, 3 rows) is adapted at runtime in [run_arch.ipynb](run_arch.ipynb), in one or two minutes. [run.py](run.py) uses the full 10 rows:

1. **Plan.** The planner finds a plan for the rows and EvoChecker gives the Pareto front of retry budgets.
2. **C4: the digital twin reports that a worker is tired.** A lower probability of success for one of their harvests is verified again (A2), or planned again (A3) if it falls below the minimum assignment probability.
3. **C2 and C3: the context-aware component changes the requirements.** A higher required probability of mission success prunes the Pareto front (A1), or plans again if no plan reaches it. A higher minimum assignment probability plans again only if an assigned agent no longer reaches it.
4. **C1: a harvest fails.** The plan is right-shifted while a plan of the Pareto front still allows that many retries (A1). Otherwise the remaining tasks are planned again (A3).

Every run of the problem, and its plan, is kept in `data/<problem ID>/`, and every decision in `logs/adaptation.log`.

# Q&A

### Docker: "permission denied while trying to connect to the docker API"

Your user is not in the `docker` group. Run `sudo usermod -aG docker $USER`, then log out and in again (or run `newgrp docker` in the terminal).

### Docker: the files in `data/` belong to root

The containers run as root, so the files they write in `./data` and `./logs` belong to root. Take them back with `sudo chown -R $USER: data logs`.

### `git submodule` error, or "EvoChecker not found"

`ARCH_planner/apps/EvoChecker` is empty: the repository was cloned without its submodule. Run `git submodule update --init` from the `ARCH` folder. The folder must then contain `EvoChecker-1.1.0.jar` and `libs/`.

### The Pareto front fails with a Java error

Check that Java 11 or later is on the `PATH` (`java -version`). If EvoChecker runs out of memory, raise `EVOCHECKER.JAVA_MAX_HEAP` in `ARCH_planner/config.json`.

### EvoChecker fails on macOS

On macOS the planner looks for the PRISM libraries in `ARCH_planner/apps/EvoChecker/libs/runtime-amd64`, which EvoChecker does not ship. The macOS (Apple silicon, arm64) libraries are in [ARCH_planner/apps/runtime-amd64](ARCH_planner/apps/runtime-amd64), and `./install.sh` copies them there. Without the script:

```bash
cp -R ARCH_planner/apps/runtime-amd64 ARCH_planner/apps/EvoChecker/libs/runtime-amd64
```

### "A server already runs on port 8000" (or 8001)

Another planner or adaptation app is running, for example one started by the notebook. Stop it, or start the apps on other ports with `--port` (and give the adaptation app the planner's address with `--planner-url`).

### A run ends with `no_plan`

The deterministic planner found no plan within its time limit. Give it more time with `"solve": {"plan_options": {"time_limit": 300}}` (seconds), or with `constraints.solver_time_limit_minutes` in the mission JSON.

### Explanations do not work

Explanations need an Ollama server with the model of `EXPLANATION.MODEL` in `ARCH_planner/config.json`. Start it with `ollama serve`, then download the model with `ollama pull qwen3:8b`. The planner reaches Ollama at `EXPLANATION.HOST`, or at `ARCH_OLLAMA_HOST` when running in Docker.

### Where are the API routes documented?

Each app documents its routes at `/docs` (http://127.0.0.1:8000/docs and http://127.0.0.1:8001/docs). The changes C1 to C4, the adaptations A1 to A3 and how the adaptation is chosen are described in [ARCH_adaptation/README.md](ARCH_adaptation/README.md).

### Which files does a run write?

```
data/<ID>/
  manifest.json                          every run: parent, files, change, status, results
  <ID>_planning_problem.json             initial mission JSON
  output_<ID>_planning_problem/          planner outputs: plan.txt, plan_alternatives.json (Pareto front), ...
  <ID>_1_planning_problem_t120.json      mission JSON after the 1st change (at minute 120)
  output_<ID>_1_planning_problem_t120/   plan.txt (whole mission) and plan_remaining.txt (tasks left to do)
```

# Licence

Copyright 2026. ARCH is released under the [Apache License 2.0](LICENSE).

Dependencies keep their own licences. Google OR-Tools and CPMpy also use Apache-2.0, and the other Python packages use permissive licences (such as MIT and BSD) that are compatible with it. EvoChecker and PRISM use the GPL: ARCH only runs them as a separate program, so its own code can be under Apache-2.0. If you redistribute them (e.g. in a Docker image), follow the GPL for those parts.
