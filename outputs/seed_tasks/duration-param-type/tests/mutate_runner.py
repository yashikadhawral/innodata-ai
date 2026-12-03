#!/usr/bin/env python3
"""Mutation testing inside the task container (used by the factory, not by Harbor).

Precondition (done by the caller): reference solution applied, feature tests
copied into /app/tests. Each mutant replaces one source file; the feature tests
are re-run and the mutant counts as *killed* if any FAIL_TO_PASS test fails.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, "/tests")
from run_tests import LOGS, feature_files, run_pytest  # noqa: E402

MUTANTS = Path("/mutants")


def main() -> int:
    LOGS.mkdir(parents=True, exist_ok=True)
    manifest = json.loads((MUTANTS / "manifest.json").read_text())
    f2p = json.loads(Path("/tests/fail_to_pass.json").read_text())
    targets = [f"tests/{name}" for name in feature_files()]
    results = []
    for mutant in manifest:
        target = Path("/app") / mutant["path"]
        original = target.read_text()
        target.write_text((MUTANTS / mutant["file"]).read_text())
        try:
            outcome = run_pytest(targets, f"mutant_{mutant['id']}")
        finally:
            target.write_text(original)
        failing = [t for t in f2p if outcome.get(t) != "passed"]
        results.append({**mutant, "killed": bool(failing), "failing_tests": failing[:5]})
    (LOGS / "mutation.json").write_text(json.dumps(results, indent=1))
    killed = sum(r["killed"] for r in results)
    print(f"mutants killed: {killed}/{len(results)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
