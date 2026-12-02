"""Fast unit tests for the factory (no Docker, no LLM)."""

from __future__ import annotations

import tomllib
from pathlib import Path

import pytest

from factory.config import CLICK, ROOT
from factory.edits import EditError, apply_edits, parse_edits
from factory.mutate import changed_lines, generate_mutants
from factory.package import TaskBundle, task_toml, write_task
from factory.util import extract_block, extract_json
from factory.validate import Discovery, evaluate

SEED = ROOT / "seeds" / "click-duration-type"


def test_parse_seed_edits():
    ops = parse_edits((SEED / "solution.edits").read_text())
    assert {op.path for op in ops} == {"src/click/types.py", "src/click/__init__.py"}


def test_apply_edits_exact_and_whitespace_fallback(tmp_path: Path):
    (tmp_path / "src").mkdir()
    target = tmp_path / "src" / "m.py"
    target.write_text("a = 1   \nb = 2\n")
    text = '<edit path="src/m.py">\n<<<<<<< SEARCH\na = 1\nb = 2\n=======\na = 10\nb = 2\n>>>>>>> REPLACE\n</edit>'
    apply_edits(tmp_path, parse_edits(text))
    assert target.read_text() == "a = 10\nb = 2\n"


def test_apply_edits_rejects_ambiguous_and_tests(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "m.py").write_text("x = 1\nx = 1\n")
    ambiguous = '<edit path="src/m.py">\n<<<<<<< SEARCH\nx = 1\n=======\nx = 2\n>>>>>>> REPLACE\n</edit>'
    with pytest.raises(EditError):
        apply_edits(tmp_path, parse_edits(ambiguous))
    touch_tests = '<newfile path="tests/test_x.py">\nassert True\n</newfile>'
    with pytest.raises(EditError):
        apply_edits(tmp_path, parse_edits(touch_tests))


PATCH = """\
diff --git a/src/m.py b/src/m.py
--- a/src/m.py
+++ b/src/m.py
@@ -1,2 +1,5 @@
 def f(x):
+    if x < 3 and x != 0:
+        raise ValueError("bad")
+    return x + 1
"""
SOURCE = "def f(x):\n    if x < 3 and x != 0:\n        raise ValueError('bad')\n    return x + 1\n"


def test_changed_lines():
    assert changed_lines(PATCH) == {"src/m.py": {2, 3, 4}}


def test_generate_mutants_only_on_changed_lines():
    mutants = generate_mutants({"src/m.py": SOURCE}, PATCH, limit=50, seed=1)
    operators = {m.operator for m in mutants}
    assert {"compare-flip", "boolop-swap", "raise-drop", "return-none", "arith-swap",
            "const-bump", "if-negate"} <= operators
    for m in mutants:
        compile(m.source, m.path, "exec")
        assert m.source != SOURCE


def _bundle() -> TaskBundle:
    return TaskBundle(
        slug="demo", title='Demo "quoted" title', category="param-types", difficulty="easy",
        instruction="# Demo", solution_patch="", test_file_name="test_feature_demo.py",
        test_code="def test_x():\n    assert True\n", keywords=["a", "b"],
        fail_to_pass=["tests/test_feature_demo.py::test_x"], pass_to_pass=["tests/test_a.py::t"],
    )


def test_task_toml_is_valid_and_records_base_commit():
    data = tomllib.loads(task_toml(_bundle(), CLICK))
    assert data["metadata"]["base_commit"] == CLICK.base_commit
    assert len(data["metadata"]["base_commit"]) == 40
    assert data["metadata"]["license"] == "BSD-3-Clause"
    assert data["verifier"]["environment_mode"] == "separate"
    assert "agent.patch" in data["verifier"]["collect"][0]["command"]
    harbor_config = pytest.importorskip("harbor.models.task.config")
    harbor_config.TaskConfig.model_validate(data)


def test_write_task_layout(tmp_path: Path):
    dest = write_task(_bundle(), CLICK, tmp_path / "demo")
    for rel in ("instruction.md", "task.toml", "environment/Dockerfile", "solution/solve.sh",
                "solution/solution.patch", "tests/test.sh", "tests/run_tests.py",
                "tests/fail_to_pass.json", "tests/pass_to_pass.json",
                "tests/feature/test_feature_demo.py"):
        assert (dest / rel).exists(), rel
    assert CLICK.base_commit in (dest / "environment" / "Dockerfile").read_text()
    assert "{{" not in (dest / "tests" / "test.sh").read_text()


def _disc(regression, feature, solve_failed=False):
    return Discovery(regression, feature, solve_failed, "", "", "")


def test_evaluate_computes_f2p_and_p2p():
    feature = {f"t::f{i}": "passed" for i in range(6)}
    base = _disc({"a": "passed", "b": "passed", "c": "skipped"},
                 {"t::f0": "passed", **{f"t::f{i}": "failed" for i in range(1, 6)}})
    sol = _disc({"a": "passed", "b": "passed", "c": "skipped"}, feature)
    res = evaluate(base, sol)
    assert res.ok
    assert res.fail_to_pass == [f"t::f{i}" for i in range(1, 6)]
    assert res.non_discriminating == ["t::f0"]
    assert res.pass_to_pass == ["a", "b"]


def test_evaluate_flags_regressions_and_failing_tests():
    base = _disc({"a": "passed"}, {"t::f": "failed"})
    sol = _disc({"a": "failed"}, {"t::f": "failed"})
    res = evaluate(base, sol)
    assert not res.ok
    assert any("breaks 1 existing" in p for p in res.problems)
    assert any("do not pass with the reference" in p for p in res.problems)


def test_evaluate_collection_error():
    base = _disc({"a": "passed"}, {})
    sol = _disc({"a": "passed"}, {"<collection-error>::tests/test_feature_x.py": "failed"})
    assert not evaluate(base, sol).ok


def test_extractors():
    assert extract_block("x <test_file>\n```python\nprint(1)\n```\n</test_file>", "test_file") == "print(1)"
    assert extract_json('text ```json\n[{"a": 1}]\n``` more') == [{"a": 1}]
