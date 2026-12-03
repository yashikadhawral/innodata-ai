#!/usr/bin/env python3
"""Harbor verifier for click-task-factory tasks (SWE-bench style grading).

Runs inside the task container after the agent (or oracle / nop) has finished.

* regression run : the repository's original test-suite (restored by test.sh)
* feature run    : the hidden feature tests shipped in /tests/feature/

Reward rule (from the hackathon spec):
    any PASS_TO_PASS test not passing  -> 0.0
    otherwise                          -> share of FAIL_TO_PASS tests passing

``--discover`` mode is used by the factory itself: it runs both suites and dumps
every outcome to /logs/verifier/discovery.json without grading.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

TESTS = Path("/tests")
REPO = Path("/app")
LOGS = Path("/logs/verifier")
PYTEST_TIMEOUT_SEC = 1200


def feature_files() -> list[str]:
    return sorted(p.name for p in (TESTS / "feature").glob("test_*.py"))


def run_pytest(args: list[str], label: str) -> dict[str, str]:
    """Run pytest with the outcome-collector plugin; return {nodeid: outcome}."""
    fd, out_path = tempfile.mkstemp(suffix=".json")
    os.close(fd)
    env = dict(os.environ)
    env["HARBOR_RESULTS"] = out_path
    env["PYTHONPATH"] = f"{TESTS}{os.pathsep}{env.get('PYTHONPATH', '')}"
    cmd = [
        sys.executable, "-m", "pytest", "-p", "harbor_collect", "-p", "no:cacheprovider",
        "-q", "-rfE", "--tb=short", *args,
    ]
    try:
        proc = subprocess.run(
            cmd, cwd=REPO, env=env, capture_output=True, text=True, timeout=PYTEST_TIMEOUT_SEC
        )
        log = proc.stdout + proc.stderr
    except subprocess.TimeoutExpired as exc:
        log = f"TIMEOUT after {PYTEST_TIMEOUT_SEC}s\n{exc.stdout or ''}{exc.stderr or ''}"
    (LOGS / f"pytest_{label}.log").write_text(log)
    try:
        return json.loads(Path(out_path).read_text() or "{}")
    except (OSError, ValueError):
        return {}


def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    discover = "--discover" in sys.argv[1:]
    files = feature_files()

    regression = run_pytest(
        ["tests", *[f"--ignore=tests/{name}" for name in files]], "regression"
    )
    feature = run_pytest([f"tests/{name}" for name in files], "feature") if files else {}

    if discover:
        (LOGS / "discovery.json").write_text(
            json.dumps({"regression": regression, "feature": feature}, indent=1, sort_keys=True)
        )
        return 0

    f2p = json.loads((TESTS / "fail_to_pass.json").read_text())
    p2p = json.loads((TESTS / "pass_to_pass.json").read_text())
    p2p_failed = [t for t in p2p if regression.get(t) != "passed"]
    f2p_passed = [t for t in f2p if feature.get(t) == "passed"]
    f2p_failed = [t for t in f2p if feature.get(t) != "passed"]

    if p2p_failed:
        reward = 0.0
    elif f2p:
        reward = round(len(f2p_passed) / len(f2p), 4)
    else:
        reward = 0.0

    report = {
        "reward": reward,
        "fail_to_pass": {"total": len(f2p), "passed": len(f2p_passed), "failed": f2p_failed},
        "pass_to_pass": {"total": len(p2p), "failed": p2p_failed[:200], "n_failed": len(p2p_failed)},
    }
    (LOGS / "report.json").write_text(json.dumps(report, indent=2))
    (LOGS / "reward.txt").write_text(f"{reward}\n")
    print(json.dumps({k: v for k, v in report.items() if k != "pass_to_pass"} | {
        "pass_to_pass_failed": len(p2p_failed)}, indent=2))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # never leave the verifier without a reward
        LOGS.mkdir(parents=True, exist_ok=True)
        (LOGS / "verifier_error.txt").write_text(repr(exc))
        if "--discover" not in sys.argv[1:]:
            (LOGS / "reward.txt").write_text("0.0\n")
        raise
