# `core/explain`: explanations of a Pareto solution

Explains one Pareto solution (checked with its retries) to a user, in Markdown. The text is written by a local model served by [Ollama](https://ollama.com) (default `qwen3:8b`). There are no API costs and no data leaves the machine.

The explanation is tailored to the reader set in the `user` field of the mission JSON. It always has four sections:

1. **Plan overview**
   - 1.1 Best case: no task fails.
   - 1.2 Worst case: every retry is used.
2. **What matters for you**: depends on the role.
3. **Quality of service**: compared with the rest of the Pareto front only for AI experts.
4. **Constraint violations**

## How it works

```
 planning_problem.json ──┐
 (mission + "user")      │
                         ▼
 plan_alternatives_  ──► builder.py ──► ExplanationContext ──► prompt.py ──► system + user messages
 retriesOK.json          (all numbers     (facts as JSON)      (prompts/*.md      │
 (plan + checked         computed in                            templates)        ▼
  Pareto solutions)      Python)                                          ollama_client.py
                            ▲                                             GET  /api/tags (status)
                            │ best case: CP check with no retries          POST /api/chat → 5 section texts as JSON
                                                                                  │
                                                                                  ▼
 explanation_<n>.md ◄── output.py ◄── explainer.py: fixed ## headings + sections, numbers.py check
```

The steps:

1. **Facts** (`builder.py` → `context.py`): reads the mission and the checked Pareto front, and builds a compact `ExplanationContext`.
   - It covers the schedule per agent, the best and worst case, the retries, the agents to watch, the constraints and, for AI experts, the position on the Pareto front.
   - Every number (ranks, differences, percentages) is computed and rounded here, so the model never does arithmetic.
   - The best case is the plan run through the same CP check as the retries (`postprocessing_retries`), with no retries. That way, its fatigue and steps can be compared with the worst case.
2. **Prompt** (`prompt.py`): fills the templates `prompts/system.md` and `prompts/user.md` with the facts.
   - It also adds guidance for the role, tone, format and level of detail.
   - The preferences change how each section is written, not which sections appear.
3. **Model** (`ollama_client.py`): sends the chat to Ollama and asks for a JSON answer with one field per section (`ExplanationSections`).
   - Thinking is turned off and the temperature is low.
   - Two Ollama endpoints are used. `GET /api/tags` lists the pulled models, so `status()` can tell whether Ollama runs and the model is there. `POST /api/chat` generates the answer.
   - If Ollama is not running, or the model is not pulled, the error says what to run (`ollama serve`, `ollama pull qwen3:8b`).
4. **Assembly** (`explainer.py`): adds the title, a summary line and the fixed `##` headings, so the four sections are always there.
   - If the answer does not follow the schema, the model is asked once more.
5. **Number check** (`numbers.py`): lists the numbers of the text that are not in the facts, as `unverified_numbers`.
   - This is a warning only. It skips numbers inside names (`row05`) and small counts (0–10).
6. **Save** (`output.py`): writes `output_<json name>/explanation_<n>.md` next to the other outputs of the mission. `n` increases with each new explanation.

### Two APIs: ours and Ollama's

Two HTTP servers are involved. Do not mix up their endpoints:

| Server | Endpoints | Defined by |
| --- | --- | --- |
| Planner app (`localhost:8000`) | `POST /api/explanation`, `GET /api/explanation/{options,status,preferences,saved}` | This project (`api/routes/explanation.py`) |
| Ollama (`localhost:11434`) | `GET /api/tags`, `POST /api/chat` | Ollama (fixed: they cannot be renamed) |

The UI calls the planner app's `POST /api/explanation`. That route runs `explain_mission_file`, which calls Ollama's `POST /api/chat` through `ollama_client.py`.

## Modules

| Module | Purpose |
| --- | --- |
| `preferences.py` | `UserPreferences`: the `user` field of the mission JSON (also validated by the mission loader). |
| `config.py` | `ExplainParams`: the `EXPLANATION` section of `config.json`. |
| `context.py` | Pydantic models of the facts given to the model. |
| `builder.py` | Single-purpose functions that build the `ExplanationContext`. |
| `prompt.py`, `prompts/` | Chat messages, answer schema and the four section headings. |
| `ollama_client.py` | HTTP client of Ollama (standard library only), status check and errors. |
| `numbers.py` | Numbers of the explanation not found in the facts. |
| `output.py` | Numbered `explanation_<n>.md` files. |
| `explainer.py` | `Explainer` (composes the above) and `explain_mission_file`. |

`__init__.py` imports nothing on purpose: the mission loader imports `preferences.py`, and importing the rest of the package there would be circular. Import from the submodules.

## Settings

The `user` field goes at the end of the mission JSON. Every field is optional:

```json
"user": {"role": "domain-expert", "tone": "formal", "format": "bullets", "level_of_detail": "medium"}
```

| Field | Values (default first) |
| --- | --- |
| `role` | `domain-expert`, `AI-expert`, `non-expert` |
| `tone` | `formal`, `informal` |
| `format` | `paragraphs`, `bullets` |
| `level_of_detail` | `medium`, `high`, `low` |

`config.json` sets the model. Any model pulled in Ollama works:

```json
"EXPLANATION": {"MODEL": "qwen3:8b", "HOST": "http://localhost:11434", "TEMPERATURE": 0.2,
                "TIMEOUT_SECONDS": 600.0, "CONTEXT_TOKENS": 16384, "THINK": false}
```

Use `"THINK": null` for models that do not support the thinking option.

## Usage

Before the first run:

```bash
ollama serve            # start Ollama
ollama pull qwen3:8b    # download the model, once
```

The mission needs a saved CP check (`check_alternatives_file`, or **✓ Check retries with CP** in the UI). Then:

```python
from arch_plan.core.explain.explainer import explain_mission_file
from arch_plan.core.explain.preferences import UserPreferences

explanation = explain_mission_file(
    "data/vineyard_sections/section3_rows10_drones2_humans2/planning_problem.json",
    solution_id=3,
    preferences=UserPreferences(role="AI-expert"),  # omit to use the mission's "user" field
)
print(explanation.file, explanation.unverified_numbers)
print(explanation.markdown)
```

The same is available from:

- the notebook `run_long_term_planning.ipynb`;
- the API (`/api/explanation`: `options`, `status`, `preferences`, `POST`, `saved`);
- the **Explanation** view of the planner UI (speech-bubble icon).

## Tests

```bash
pytest tests/test_explain.py
```

The tests need no Ollama. They use a fake model client, and a fake Ollama HTTP server for the client errors.
