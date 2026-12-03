# click-task-factory

An automated **coding task factory** for the Innodata AI Hackathon (Track 1).
It reads [`pallets/click`](https://github.com/pallets/click) at a pinned release
commit and produces realistic **feature-development tasks** as
[Harbor 0.25](https://pypi.org/project/harbor/) packages. Every task ships a
specification, a hidden test-suite and a reference solution, and is proven valid
by execution: **`nop` → 0.0 and `oracle` → 1.0**.

```
click 8.5.1 ──► analyse ──► propose (9 feature categories, novelty-checked vs upstream)
                                │
              ┌─────────────────┴──────────────────┐
              ▼                                    ▼
        specification ──► tests (spec only)   solution (spec + source)
              └──────────────► Docker validation ◄─┘
                                │  F2P / P2P discovery, LLM review
                                ▼
                     diagnose + repair loop (≤3 rounds)
                                │
                                ▼
     package ─► harbor lint ─► mutation testing ─► harbor nop/oracle ─► report
```

## Results (this repository's `outputs/`)

| Task (new click feature) | Category | F2P | P2P | nop / oracle | Mutants caught | Repairs |
|---|---|---|---|---|---|---|
| `min_values` / `max_values` on parameters | option behaviour | 18 | 2434 | 0.0 / 1.0 | 24/24 | 1 |
| `Result.json()` for `CliRunner` results | testing utilities | 20 | 2434 | 0.0 / 1.0 | 10/10 | 0 |
| `confirm(default_is_abort=...)` | terminal UI | 21 | 2434 | 0.0 / 1.0 | 2/2 | 2 |
| Mutually exclusive options | constraints | 7 | 2434 | 0.0 / 1.0 | 20/24 | 3 |
| `click.Regex` parameter type | parameter types | 10 | 2434 | 0.0 / 1.0 | 12/13 | 4 |

5 tasks from 5 categories (highest pairwise spec similarity 0.14), 76 hidden
tests, 68/73 mutants caught, 0 `harbor lint` findings, 3 rejected candidates kept
with their reasons. Full evidence: [`outputs/reports/run_summary.md`](outputs/reports/run_summary.md).

## Starting point

| | |
|---|---|
| Repository | `pallets/click` (Python, pytest) |
| Base | tag `8.5.1`, commit `cf19179e8e2fd54c601378cec9e0d21bb12b6fb1` |
| Baseline | 2434 tests pass, 0 fail in the task image (`outputs/reports/baseline.json`) |
| Image | `python:3.12-slim@sha256:5b5fe805…` (pinned by digest), `pytest==9.0.2` |

## Quick start

Requirements: Linux, macOS or Windows + WSL2; Docker running; Python 3.12; git.

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt

python -m factory setup                    # clone click, build pinned image, verify baseline
python -m factory seed                     # hand-written reference task, full validation path
export OPENAI_API_KEY=...                  # free Google AI Studio key (Gemini, OpenAI-compatible API)
python -m factory run --n 5 --seed 7       # generate 5 validated tasks -> outputs/
python -m factory validate outputs/tasks/* # re-run the official Harbor matrix
```

**Reproduce without an API key.** Every LLM response is stored in `cache/llm/`,
keyed by the SHA-256 of the exact request. With `--replay` the pipeline only
reads that cache, and regenerates the same tasks and re-validates them in Docker:

```bash
python -m factory run --n 5 --seed 7 --replay
```

**Free-tier friendly.** The default model is `gemini-3.6-flash` on Google AI
Studio's free tier, which allows only ~20 requests per model per day. When a
model's daily quota runs out (or it is overloaded) the client moves along a
fallback chain of other free Gemini models, records which model actually answered
each call, and, if every model is exhausted, stops cleanly with its reports
written. Re-running the same command later continues from the cache.

Run everything in a container instead (docker-outside-of-docker):

```bash
docker build -t click-task-factory .
docker run --rm -v /var/run/docker.sock:/var/run/docker.sock \
  -v "$PWD":"$PWD" -w "$PWD" -e OPENAI_API_KEY \
  click-task-factory run --n 5 --seed 7 --replay
```

## Output

```
outputs/
  tasks/<slug>/                 Harbor task packages (the deliverable)
    instruction.md              the only file the agent sees
    task.toml                   metadata, base_commit, license, separate verifier
    environment/Dockerfile      click at base_commit, pinned image + deps
    solution/solve.sh, solution.patch
    tests/test.sh, run_tests.py, harbor_collect.py
    tests/feature/test_feature_<slug>.py
    tests/fail_to_pass.json, tests/pass_to_pass.json
  seed_tasks/                   hand-written reference task (same validation path)
  reports/run_summary.md|json   validation matrix, failure cases, diversity, LLM usage
  reports/candidates/*.json     full per-candidate history (every round, every problem)
  harbor_jobs/<slug>/{nop,oracle}/   raw Harbor job directories and logs
  metadata/<slug>.json          provenance (model, seed, proposal)
cache/llm/                      recorded LLM responses (replay)
```

## Validation (what "valid" means here)

| Check | How |
|---|---|
| Baseline is green | full click suite passes in the task image before any task is made |
| FAIL_TO_PASS | feature tests that **fail** at base and **pass** with the solution (Docker probe) |
| PASS_TO_PASS | every existing test that passes at base **still passes** with the solution |
| ≥ 5 discriminating tests | tests that already pass without the feature are excluded and reported |
| Definite spec | deterministic check for hedged requirements ("alternatively", "(or a subclass)") → repair |
| Backward compatibility | AST check that existing positional parameters keep their order → repair |
| Spec/test alignment | independent LLM review; a hidden requirement triggers a repair |
| Test strength | AST mutation testing on the lines the solution changed; < 60 % caught → rejected |
| Package validity | `harbor lint` (0 findings) + Harbor `TaskConfig` schema |
| Official matrix | `harbor run -a nop` → **0.0**, `harbor run -a oracle` → **1.0** |
| Grading integrity | separate verifier container; only the agent's source diff crosses over; tests restored from git |

## Repository layout

```
factory/            pipeline (Python 3.12)
  pipeline.py       orchestration + repair loop
  generate.py       LLM stages (propose/spec/tests/solution/repair/judge)
  prompts.py        all prompts
  categories.py     variation taxonomy (9 categories)
  validate.py       F2P/P2P discovery in Docker
  mutate.py         AST mutation testing
  harbor_check.py   harbor lint + nop/oracle runs
  package.py        Harbor task writer (task.toml, Dockerfile, tests, solution)
  llm.py            OpenAI-compatible (Gemini) / Anthropic client, model fallback, record/replay cache
  templates/        files copied into every task
seeds/              hand-written reference task (style example + smoke test)
tests/              unit tests + offline end-to-end test (scripted LLM)
TECHNICAL.md        design decisions, assumptions, models, variation strategy
```

## Tests of the factory itself

```bash
python -m pytest -q tests/test_factory_units.py                 # 12 fast unit tests
CTF_INTEGRATION=1 python -m pytest -q tests/test_pipeline_offline.py
```

The offline test drives the **entire** pipeline with a scripted LLM that
deliberately writes a wrong test first. It checks that Docker validation catches
the error, the repair loop fixes it, the task is accepted, and a second
`--replay` run reproduces it without any API call.

## Configuration

| env / flag | default | meaning |
|---|---|---|
| `--n` | 5 | tasks to accept |
| `--seed` | 7 | category order and mutant sampling |
| `--provider` / `CTF_PROVIDER` | `openai` | any OpenAI-compatible endpoint (`OPENAI_BASE_URL`, Gemini by default), or `anthropic` |
| `--model` / `CTF_MODEL` | `gemini-3.6-flash` | primary generation model |
| `--fallback-models` / `CTF_FALLBACK_MODELS` | `gemini-3-flash-preview,gemini-3.8-flash,gemini-3.7-flash,gemini-3.5-flash-lite` | used in order when the primary is out of quota or overloaded |
| `--effort` / `CTF_EFFORT` | `high` | reasoning effort (anthropic provider) |
| `CTF_WORK_DIR` | `./.work` | repo mirror, worktrees, staging |
| `HARBOR_BIN` | `harbor` | Harbor CLI |
| `--skip-harbor/--skip-mutation/--skip-judge` | off | faster iterations |

License: MIT for the factory. Generated tasks contain code derived from click (BSD-3-Clause).
