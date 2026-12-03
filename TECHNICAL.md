# Technical explanation

## 1. Problem framing

A useful coding benchmark task needs four things to agree: a **specification**
the agent can act on, **hidden tests** that check exactly that specification, a
**reference solution** proving it can be done, and an **environment** where all
of this runs the same way every time. Most of what goes wrong with LLM-written
tasks is that these four drift apart: tests that check unstated details,
solutions that pass their own tests but break other features, or specs that
admit two readings. The factory is built to *detect and repair* that drift with
execution, not to trust the generator.

## 2. Pipeline

| Stage | Input | Output | Notes |
|---|---|---|---|
| Analyse | repo at base commit | public API, AST outlines, changelog, test conventions | `context.py` |
| Propose | category + context + already-accepted tasks | K candidate feature requests (JSON) | novelty check below |
| Specify | proposal + full source of touched modules + seed example | `instruction.md` | precise API, rules, exact messages |
| Test | **specification only** + click test conventions | hidden pytest module | independent of the solution |
| Implement | specification + full source | search/replace edits → `git diff` | one self-correction if an edit does not apply |
| Validate | task package | F2P / P2P lists or problems | two Docker probes (base, solution) |
| Quality gates | spec + changed source | hedged-spec and API-compat problems | deterministic, `lint.py` |
| Review | spec + tests + diff | 5 scores + hidden requirements | gate: clarity ≥ 4, alignment ≥ 4 |
| Repair | spec, tests, diff, current files, problems | targeted changes to solution/tests/spec | ≤ 3 rounds |
| Certify | package | lint, mutation score, Harbor nop/oracle | reject unless nop 0.0 and oracle 1.0 |

### Independent authorship
The test writer never sees the reference solution, and the implementer never
sees the tests. When the two disagree in Docker, the repair step must decide which
side is wrong (solution, tests or spec), using the spec as the source of truth.
This keeps tests checking *documented behaviour* instead of the accidents of one
implementation, which is the main validity risk for hidden-test benchmarks.

### Solutions as edits, patches by git
LLM-written unified diffs are brittle. The implementer returns exact
SEARCH/REPLACE blocks (`edits.py`) that are applied to a disposable `git worktree`
at the base commit. The task's `solution.patch` is then produced by
`git diff --binary`, so it always applies cleanly to the base commit. Edits to
`tests/` are rejected.

## 3. Validation matrix

* **Baseline:** `python -m factory setup` runs the entire click suite in the task
  image: 2434 passed, 0 failed (25 skipped/xfail). Only tests that pass at base can
  become PASS_TO_PASS.
* **Discovery probes** (`validate.py`): the same image is run twice with
  `--network none`: untouched, and with `solve.sh` applied. FAIL_TO_PASS = feature
  tests failing at base and passing with the solution. PASS_TO_PASS = existing tests
  passing in both runs. Problems reported: patch does not apply, collection error,
  failing feature tests, regressions, fewer than 5 discriminating tests.
* **Reward** (`templates/run_tests.py`), exactly as specified: any P2P failure → 0.0;
  else the passing share of F2P. A crash still writes a reward of 0.0.
* **Official Harbor runs** (`harbor_check.py`): the exact commands from the guide,
  `harbor run -p <task> -a nop|oracle -k 1 -o <out> --no-delete -y`. A task is
  accepted only with nop = 0.0 and oracle = 1.0.
* **Mutation testing** (`mutate.py`): AST mutants (comparison flip, and/or swap,
  `not` drop, `if` negation, constant bump, `return None`, `raise` removal,
  arithmetic swap) are generated **only on lines the solution changed**, run
  against the feature tests inside the task container, and reported as
  killed/total with the surviving mutants listed. A task whose tests catch fewer
  than **60 %** of these mutants is rejected as under-tested (`min_mutation_score`).
* **`harbor lint`**: 0 findings on every task.
* **Deterministic quality gates** (`lint.py`), added after reviewing the first real
  run by hand. Two accepted tasks there were executable but not good enough: one spec
  offered alternatives ("alternatively, or in addition…", "`BadParameter` or
  `UsageError` (or a subclass)"), so an agent would have had to guess what the hidden
  tests expect; one solution inserted a new keyword in the middle of
  `Parameter.__init__`, which silently breaks positional callers. Now every
  candidate that passes execution is also checked for
  1. **hedged requirements**: a phrase list plus `(or …)` asides, outside code blocks;
  2. **backward compatibility**: for every function the solution touches, the old
     positional parameters must be a prefix of the new ones (checked with `ast`).

  Either problem goes into the repair loop like a failing test. The LLM judge only
  runs once these pass. Because these problems only become visible after execution
  passes, a candidate whose *only* remaining problems are of this kind at the last
  round gets one extra repair round.

## 4. Grading integrity

* **Separate verifier.** `task.toml` sets `environment_mode = "separate"`. A
  `[[verifier.collect]]` hook snapshots the agent's work as
  `git diff <base> -- . ':(exclude)tests'` into `/logs/artifacts/agent.patch`. The
  verifier is a fresh container built from the same image, which applies only that
  patch. Changes an agent makes to site-packages, pytest or anything outside the
  source diff cannot affect grading. In the seed's oracle run the collected
  artifact is 4,023 bytes; in the nop run it is empty.
* **Test restore.** `test.sh` runs `git checkout <base> -- tests && git clean`
  before adding the hidden tests, so edited or added test files are discarded.
* **Hidden tests.** Tests and the solution are uploaded only at verification or
  oracle time; the agent image contains neither.
* **Outcome collector.** A small pytest plugin records the outcome of every node
  ID (including setup/teardown failures and collection errors), so grading never
  parses console text.

## 5. Variation strategy

The guide requires 5 tasks that differ in behaviour, rules or interactions.
Variation is enforced by construction and then measured:

1. **Category taxonomy** (`categories.py`): 9 areas of click, each with its own
   files and a *different way tests observe the behaviour*: param types (converted
   values and errors), option handling (callback values), help rendering
   (`--help` text), env/default sources, cross-parameter constraints (usage
   errors), command dispatch, CliRunner utilities, terminal UI transcripts and
   shell completion. Each accepted task comes from a different category, in an
   order chosen by a seeded shuffle.
2. **Anti-duplication prompt:** each new proposal sees the accepted tasks and must
   differ in behaviour, not wording.
3. **Novelty check** (`repo.py`): every new public identifier a proposal declares
   is grepped at the base commit **and** on upstream `origin/main`; proposals that
   already exist upstream are dropped, as the guide requires.
4. **Measured diversity** (`report.py`): number of distinct categories, pairwise
   Jaccard of touched files, shared identifiers, and instruction text similarity
   for every pair of accepted tasks.

Different `--seed` values explore different categories first, so the factory
keeps producing new tasks rather than the same five.

## 6. Repeatability

| Source of variance | Control |
|---|---|
| Repository | tag + full 40-char commit, verified on every run |
| OS / Python | base image pinned by sha256 digest |
| Test deps | `pytest==9.0.2`, click installed from the checkout |
| Factory deps | `requirements.txt` pinned |
| LLM | content-addressed record/replay cache; `--replay` needs no key and is bit-for-bit |
| Free-tier quotas | model fallback chain; the cache key uses the configured primary model, and the model that actually answered is stored per call |
| Logs inside prompts | durations, addresses and temp paths normalised, so replay keys are stable |
| Sampling | seeded category order and mutant sampling |
| Docker-in-Docker | probes use `docker create/cp`, not bind mounts |

The offline end-to-end test (`tests/test_pipeline_offline.py`) checks this: a
second run under `--replay` must accept the same task with zero API calls.

## 7. Failure handling

Every candidate keeps a full history: each round's F2P/P2P counts, the problems
found, the judge verdict and the repair diagnosis. Rejected candidates and their
reasons are listed in `reports/run_summary.md`. Typical failure classes the loop
repairs: SEARCH blocks that do not match, tests asserting unstated wording, tests
that already pass without the feature, solutions that break existing behaviour,
and collection errors. A candidate that is still failing after 3 repair rounds is
rejected, and the next proposal in that category is tried.

**Manual fixes:** none. The pipeline output is shipped as generated. Any manual
intervention would be recorded in `reports/`.

## 8. Models and tools (declared as required)

* Generation, repair and review: **Google Gemini** on the Google AI Studio free tier,
  through its OpenAI-compatible endpoint with the `openai` Python SDK 3.62.2.
  Primary model `gemini-3.6-flash`; fallback chain `gemini-3-flash-preview`,
  `gemini-3.8-flash`, `gemini-3.7-flash`, `gemini-3.5-flash-lite`,
  `gemini-3.1-flash-lite`. The models that actually answered the calls behind the
  shipped tasks are listed in `outputs/reports/run_summary.md` ("Models that
  answered"): `gemini-3.6-flash`, `gemini-3-flash-preview`, `gemini-3.8-flash` and
  `gemini-3.5-flash-lite`.
* Optional provider, not used for the shipped tasks: the Anthropic Python SDK
  (`--provider anthropic`).
* Harbor 0.25.0 (task format, lint, nop/oracle runs), Docker, git, pytest 9.0.2.

## 9. Assumptions and limitations

* Tasks are single-step feature additions or opt-in behaviour changes. Bug fixes
  are excluded as the guide requires.
* Equivalent mutants exist; surviving mutants are listed for human review rather
  than treated as failures.
* The LLM reviewer is a second opinion, not ground truth. Execution-based checks
  (F2P/P2P, Harbor matrix) are the hard gates.
* Only click is implemented. `RepoSpec` and the category taxonomy are the
  extension points for zod/jsoncpp (different image, test runner and collector).
