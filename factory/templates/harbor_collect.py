"""Tiny pytest plugin: records one outcome per test node id.

Outcome is "failed" if any phase (setup/call/teardown) failed, "skipped" if the
test was skipped or xfailed, otherwise "passed". Results are written as JSON to
the path in $HARBOR_RESULTS when the session ends.
"""

from __future__ import annotations

import json
import os
from pathlib import Path

_results: dict[str, str] = {}


def pytest_runtest_logreport(report):  # noqa: ANN001 - pytest hook
    node = report.nodeid
    previous = _results.get(node)
    if report.failed:
        _results[node] = "failed"
    elif report.when == "call" and previous != "failed":
        _results[node] = "passed" if report.passed else "skipped"
    elif report.when == "setup" and report.skipped:
        _results[node] = "skipped"


def pytest_collectreport(report):  # noqa: ANN001 - pytest hook
    # A module that fails to import yields no test items; remember it so the
    # verifier log explains why every FAIL_TO_PASS test is missing.
    if report.failed:
        _results[f"<collection-error>::{report.nodeid}"] = "failed"


def pytest_sessionfinish(session, exitstatus):  # noqa: ANN001 - pytest hook
    path = os.environ.get("HARBOR_RESULTS")
    if path:
        Path(path).write_text(json.dumps(_results, sort_keys=True))
