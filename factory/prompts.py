"""Prompt templates for every LLM stage.

Design principle: *independent authorship*. The specification is written first;
the tests are written from the specification alone (the test author never sees
the reference solution), and the solution is written from the specification and
the source code. Execution in Docker then reconciles them, so tests check the
documented behaviour rather than one implementation's accidents.
"""

SYSTEM_MAINTAINER = """\
You are a senior maintainer of the Python library `click` (pallets/click). You \
know its architecture, coding style and public API intimately. You are helping \
build a benchmark of realistic feature-development tasks for evaluating AI \
coding agents. Each task starts from click {base_tag} (commit {base_commit}), \
where the full existing test-suite passes."""

PROPOSE = """\
Propose {k} candidate feature requests for click in this category:

  Category: {cat_title}
  Scope: {cat_description}
  Tests will observe: {cat_observed}
  Files most likely involved: {cat_files}

Requirements for every candidate:
- It is new functionality or a deliberate, opt-in change of existing behaviour. \
It is not a bug fix, refactor, documentation, typing-only or performance change.
- It does not exist in click yet, neither at this commit nor in later upstream \
releases. List every new public identifier it introduces (class, function, \
keyword-argument, attribute names) in `new_identifiers`; these are checked \
mechanically against upstream, so only list names that are genuinely new.
- It is realistic: something a click user could plausibly open an issue for, \
with a clear motivation.
- The reference implementation is roughly 40-250 lines in 1-3 files under \
src/click/.
- Its behaviour is fully observable through click's public API, so it can be \
tested black-box with pytest and click.testing.CliRunner. No network, real \
terminals/TTYs, sleeping, randomness, wall-clock time or OS-specific behaviour.
- It is backwards compatible: existing behaviour is unchanged unless the new \
feature is used.
- It has crisp rules, including edge cases and exact error messages, so a \
precise specification and deterministic tests are possible.

It must be substantively different from these tasks that were already chosen \
(different behaviour and rules, not a rewording):
{existing}

Public API of click at this commit:
{public_api}

Recent changelog (features that already exist):
{changelog}

Outline of the most relevant modules:
{outline}

Answer with a single ```json block containing a list of {k} objects, best first, \
each with exactly these keys:
  "slug": short-kebab-case-id,
  "title": imperative one-line title,
  "summary": 2-3 sentences,
  "motivation": why a click user wants this,
  "behaviour_rules": list of precise rules (inputs -> outputs, errors),
  "new_identifiers": list of new public names,
  "files": list of repository paths to modify,
  "difficulty": "easy" | "medium" | "hard",
  "expert_time_estimate_min": number,
  "junior_time_estimate_min": number,
  "keywords": list of 3-6 keywords
"""

SPEC = """\
Write the task specification (instruction.md) for this feature request. It is \
the only document an AI coding agent will see; the agent works in a checkout of \
click {base_tag} at /app and cannot see any tests.

Feature request:
```json
{proposal}
```

Write it like an excellent, implementation-ready GitHub issue:
- A short title (`# ...`) and one paragraph of motivation.
- `## Requirements`: numbered, precise and complete. State the exact public API \
(names, signatures, defaults, where it is exported from), the behaviour for \
normal input and for every edge case, and the exact text of every new error or \
output message in backticks or code blocks. Anything a test could check must be \
stated here; do not leave room for two reasonable but different implementations.
- `## Example`: a short program and the terminal session it produces.
- A final line saying existing behaviour must not change.

Describe *what* must happen, not how to implement it, and do not mention tests. \
Keep it under about 900 words.

Here is an example of the expected style and precision (a different feature):
<example>
{example}
</example>

Current source of the relevant files, for accuracy:
{sources}

Return only the markdown, inside <instruction> ... </instruction>.
"""

TESTS = """\
Write the hidden acceptance tests for the following task specification. You \
only see the specification, exactly like the agent that will implement it.

<instruction>
{instruction}
</instruction>

Rules:
- One pytest module. Use only the public API described in the specification \
plus click's existing public API; drive commands with `click.testing.CliRunner` \
(the `runner` fixture from click's conftest is available) where it fits.
- Every assertion must follow directly from the specification. Do not assert \
anything the specification does not state (incidental wording, whitespace, \
ordering, help layout) unless the specification states it exactly.
- Cover the main behaviour, each rule, the edge cases and the exact error \
messages. Aim for 8-16 test functions; parametrize where natural.
- Each test must fail on unmodified click (the feature does not exist yet). \
Reference new names inside test functions, not at module import time, so tests \
fail one by one instead of failing collection.
- Deterministic and isolated: no network, no sleeping, no real terminal; use \
`tmp_path` / `monkeypatch` for files and environment variables.
- The module must import cleanly on Python 3.12 with pytest 9 and must not \
change global state for other tests.

Conventions of click's test-suite:
{conventions}

Return the complete module inside <test_file> ... </test_file>.
"""

SOLUTION = """\
Implement the following feature in click. You are the reference implementer: \
write production-quality code in click's style (type hints, docstrings, \
gettext `_()` for user-facing messages where click does so).

<instruction>
{instruction}
</instruction>

Current source of the relevant files:
{sources}

Other modules in the package: {other_files}

Express your change as edits. For an existing file use one <edit> per file \
with one or more SEARCH/REPLACE blocks; each SEARCH must copy existing lines \
exactly (including indentation) and match exactly once:

<edit path="src/click/example.py">
<<<<<<< SEARCH
exact existing lines
=======
replacement lines
>>>>>>> REPLACE
</edit>

For a new file use <newfile path="src/click/new_module.py"> full content </newfile>.
Only modify files under src/click/ (and optionally CHANGES.md); never touch tests/. \
Keep the change focused on the specified behaviour and do not change existing \
behaviour. Return the edits, followed by one short sentence summarising them.
"""

REPAIR = """\
A candidate task failed execution-based validation in Docker. Fix it.

The specification is the source of truth for the agent:
<instruction>
{instruction}
</instruction>

Hidden test module ({test_name}):
<test_file>
{test_code}
</test_file>

Reference solution (diff against the base commit):
```diff
{patch}
```

Current content of the files the solution touches:
{sources}

Validation problems:
{problems}

Decide what is wrong: the solution (does not implement the spec correctly), \
the tests (assert something the spec does not say, are wrong, flaky or fail to \
detect the missing feature), or the specification (ambiguous or incomplete). \
Then return only what needs to change:

<diagnosis>one paragraph</diagnosis>
<edits>
SEARCH/REPLACE edits against the *current* file content above, same format as \
before (<edit path="...">...</edit> / <newfile path="...">...</newfile>)
</edits>
<test_file>full replacement test module</test_file>
<instruction>full replacement specification</instruction>

Omit any of <edits>, <test_file>, <instruction> that should stay unchanged. If \
you change the specification, keep it consistent with the tests and solution.
"""

JUDGE = """\
Review this benchmark task as a strict reviewer. The agent sees only the \
specification; the tests are hidden.

<instruction>
{instruction}
</instruction>

<test_file>
{test_code}
</test_file>

<solution_diff>
{patch}
</solution_diff>

Score each criterion from 1 (poor) to 5 (excellent):
- clarity: is the specification precise and unambiguous?
- spec_test_alignment: does every test assertion follow from the specification \
(no hidden requirements, no over-fitting to the reference implementation)?
- realism: is this a feature a real click maintainer would accept?
- scope: is the size appropriate for a single focused task?
- test_strength: would the tests catch plausible wrong or partial implementations?

List every hidden requirement you find: a concrete assertion in the tests that \
an implementer could not know from the specification.

Answer with a single ```json block:
{{"clarity": n, "spec_test_alignment": n, "realism": n, "scope": n, \
"test_strength": n, "hidden_requirements": ["..."], "summary": "one sentence"}}
"""
