"""End-to-end pipeline test with a scripted LLM (needs Docker, no API key).

The fake LLM answers every stage with the hand-written seed task, but the first
test module it writes contains a wrong expectation. The pipeline must detect
that in Docker, run a repair round, and then accept the task.

Run with:  CTF_INTEGRATION=1 python -m pytest tests/test_pipeline_offline.py
"""

from __future__ import annotations

import json
import os

import pytest

from factory.config import CLICK, ROOT, Settings
from factory.llm import LLM
from factory.pipeline import run_factory

pytestmark = pytest.mark.skipif(
    os.environ.get("CTF_INTEGRATION") != "1", reason="set CTF_INTEGRATION=1 (needs Docker)"
)

SEED = ROOT / "seeds" / "click-duration-type"


def _scripted(system: str, prompt: str, max_tokens: int) -> tuple[str, dict]:
    proposal = json.loads((SEED / "proposal.json").read_text())
    tests = (SEED / "test_feature_duration_param_type.py").read_text()
    usage = {"input_tokens": len(prompt) // 4, "output_tokens": 100}
    if prompt.startswith("Propose"):
        proposal["behaviour_rules"] = ["see summary"]
        return f"```json\n{json.dumps([proposal])}\n```", usage
    if prompt.startswith("Write the task specification"):
        return f"<instruction>\n{(SEED / 'instruction.md').read_text()}</instruction>", usage
    if prompt.startswith("Write the hidden acceptance tests"):
        broken = tests.replace('("2m", 120.0)', '("2m", 999.0)')  # deliberate bug
        return f"<test_file>\n{broken}</test_file>", usage
    if prompt.startswith("Implement the following feature"):
        return (SEED / "solution.edits").read_text(), usage
    if prompt.startswith("A candidate task failed"):
        assert "999.0" in prompt  # the failing assertion is shown to the repairer
        return f"<diagnosis>test expectation wrong</diagnosis>\n<test_file>\n{tests}</test_file>", usage
    if prompt.startswith("Review this benchmark task"):
        scores = dict.fromkeys(
            ["clarity", "spec_test_alignment", "realism", "scope", "test_strength"], 5)
        return f"```json\n{json.dumps({**scores, 'hidden_requirements': [], 'summary': 'ok'})}\n```", usage
    raise AssertionError(f"unexpected prompt: {prompt[:80]}")


def test_pipeline_end_to_end_with_repair(tmp_path, monkeypatch):
    monkeypatch.setattr(LLM, "_call", lambda self, s, p, m: _scripted(s, p, m))
    settings = Settings(repo=CLICK, out_dir=tmp_path / "out", cache_dir=tmp_path / "cache")
    settings.n_tasks = 1
    settings.run_harbor = os.environ.get("CTF_INTEGRATION_HARBOR") == "1"

    summary = run_factory(settings)

    assert summary["accepted"] == 1
    task = summary["tasks"][0]
    assert task["repair_rounds"] == 1
    assert task["fail_to_pass"] >= 20 and task["pass_to_pass"] > 2000
    assert task["mutation_score"] >= 0.8
    task_dir = settings.tasks_dir / "duration-param-type"
    assert (task_dir / "task.toml").exists()
    assert "999.0" not in next((task_dir / "tests" / "feature").glob("*.py")).read_text()

    # Second run replays the recorded LLM responses without any API access.
    settings.replay = True
    monkeypatch.setattr(LLM, "_call", lambda *a: pytest.fail("replay must not call the API"))
    again = run_factory(settings)
    assert again["accepted"] == 1
    assert again["llm_usage"]["cached_calls"] == again["llm_usage"]["calls"]
