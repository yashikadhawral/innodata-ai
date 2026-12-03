#!/bin/bash
# Harbor verifier entrypoint for a click-task-factory task.
#  0. Separate-verifier mode: this container is a *fresh* copy of the task image.
#     The agent's work arrives only as a source patch (collected from the agent
#     container by [[verifier.collect]] in task.toml), so nothing else the agent
#     did (site-packages, pytest, /tests ...) can influence grading.
#  1. Restore the repository's original test-suite at the base commit.
#  2. Drop in the hidden feature tests.
#  3. Grade with run_tests.py (writes /logs/verifier/reward.txt).
set -uo pipefail
mkdir -p /logs/verifier
cd /app
AGENT_PATCH=/logs/artifacts/agent.patch
if [ -s "$AGENT_PATCH" ]; then
  if ! git apply --whitespace=nowarn "$AGENT_PATCH" 2> /logs/verifier/agent_patch_error.txt; then
    echo "agent patch does not apply cleanly" >&2
    echo 0.0 > /logs/verifier/reward.txt
    exit 0
  fi
fi
git checkout -q cf19179e8e2fd54c601378cec9e0d21bb12b6fb1 -- tests
git clean -fdq -- tests
cp /tests/feature/test_*.py tests/
python /tests/run_tests.py "$@"
