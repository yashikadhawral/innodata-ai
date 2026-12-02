"""Execution-based validation of a candidate task.

Two probe containers are run from the exact task image:

    base     : repository untouched      -> which tests pass before the feature
    solution : reference patch applied   -> which tests pass after the feature

FAIL_TO_PASS = feature tests that fail at base and pass with the solution.
PASS_TO_PASS = existing tests that pass at base and still pass with the solution.

Any defect (patch does not apply, a feature test fails with the solution, an
existing test regresses, too few discriminating tests) is reported as a list of
human/LLM readable problems that drive the repair loop.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from .docker_env import DISCOVER_SCRIPT, TaskImage
from .util import read_json

MIN_FAIL_TO_PASS = 5
COLLECTION = "<collection-error>::"


@dataclass
class Discovery:
    regression: dict[str, str]
    feature: dict[str, str]
    solve_failed: bool
    solve_log: str
    feature_log: str
    regression_log: str


@dataclass
class ValidationResult:
    ok: bool
    problems: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)
    non_discriminating: list[str] = field(default_factory=list)
    regressions: list[str] = field(default_factory=list)
    feature_log: str = ""

    def summary(self) -> dict:
        return {
            "ok": self.ok,
            "fail_to_pass": len(self.fail_to_pass),
            "pass_to_pass": len(self.pass_to_pass),
            "non_discriminating": self.non_discriminating,
            "regressions": self.regressions[:20],
            "problems": self.problems,
            "warnings": self.warnings,
        }


_VOLATILE = [
    (re.compile(r"\bin \d+(?:\.\d+)?s\b"), "in <t>s"),          # pytest durations
    (re.compile(r"\(\d+:\d\d:\d\d\)"), ""),                      # (0:01:50)
    (re.compile(r"0x[0-9a-fA-F]{6,}"), "0x<addr>"),              # object addresses
    (re.compile(r"/tmp/[\w./-]+"), "/tmp/<path>"),               # temp paths
]


def normalize_log(text: str) -> str:
    """Strip run-dependent noise so identical failures produce identical prompts
    (required for bit-for-bit LLM replay)."""
    for pattern, repl in _VOLATILE:
        text = pattern.sub(repl, text)
    return text


def _tail(text: str, limit: int = 6000) -> str:
    return text if len(text) <= limit else "...\n" + text[-limit:]


def discover(image: TaskImage, task_dir: Path, with_solution: bool) -> Discovery:
    _, logs = image.probe(
        DISCOVER_SCRIPT,
        tests_dir=task_dir / "tests",
        solution_dir=(task_dir / "solution") if with_solution else None,
    )
    data = read_json(logs / "discovery.json", {}) or {}

    def text(name: str) -> str:
        path = logs / name
        return normalize_log(path.read_text(errors="replace")) if path.exists() else ""

    return Discovery(
        regression=data.get("regression", {}),
        feature=data.get("feature", {}),
        solve_failed=(logs / "solve_failed").exists(),
        solve_log=text("solve.log"),
        feature_log=text("pytest_feature.log"),
        regression_log=text("pytest_regression.log"),
    )


def evaluate(base: Discovery, sol: Discovery) -> ValidationResult:
    res = ValidationResult(ok=False, feature_log=_tail(sol.feature_log))

    if sol.solve_failed:
        res.problems.append(f"The reference patch failed to apply:\n{_tail(sol.solve_log, 2000)}")
        return res
    if not base.regression:
        res.problems.append("Baseline regression run produced no results (environment problem).")
        return res

    collection = [k for k, v in sol.feature.items() if k.startswith(COLLECTION) and v == "failed"]
    if collection:
        res.problems.append(
            "The feature test module fails to import/collect with the reference solution "
            f"applied:\n{_tail(sol.feature_log, 3000)}"
        )
        return res

    feature_tests = sorted(k for k in sol.feature if not k.startswith(COLLECTION))
    if not feature_tests:
        res.problems.append("No feature tests were collected.")
        return res

    failing = [t for t in feature_tests if sol.feature[t] != "passed"]
    if failing:
        res.problems.append(
            f"{len(failing)} feature test(s) do not pass with the reference solution: "
            f"{failing[:10]}\npytest output:\n{_tail(sol.feature_log, 5000)}"
        )

    res.non_discriminating = [t for t in feature_tests if base.feature.get(t) == "passed"]
    res.fail_to_pass = [
        t for t in feature_tests
        if sol.feature[t] == "passed" and base.feature.get(t) != "passed"
    ]

    base_passed = [t for t, v in base.regression.items() if v == "passed" and not t.startswith(COLLECTION)]
    res.regressions = [t for t in base_passed if sol.regression.get(t) != "passed"]
    res.pass_to_pass = [t for t in base_passed if sol.regression.get(t) == "passed"]
    if res.regressions:
        res.problems.append(
            f"The reference solution breaks {len(res.regressions)} existing test(s): "
            f"{res.regressions[:10]}\npytest output:\n{_tail(sol.regression_log, 4000)}"
        )

    if res.non_discriminating:
        res.warnings.append(
            f"{len(res.non_discriminating)} feature test(s) already pass without the feature "
            f"and are excluded from FAIL_TO_PASS: {res.non_discriminating[:10]}"
        )
    if len(res.fail_to_pass) < MIN_FAIL_TO_PASS and not failing:
        res.problems.append(
            f"Only {len(res.fail_to_pass)} discriminating feature tests (need >= {MIN_FAIL_TO_PASS}). "
            f"Tests that already pass before the feature exists: {res.non_discriminating[:10]}"
        )

    res.ok = not res.problems
    return res


def validate_task_dir(image: TaskImage, task_dir: Path) -> ValidationResult:
    base = discover(image, task_dir, with_solution=False)
    sol = discover(image, task_dir, with_solution=True)
    return evaluate(base, sol)
