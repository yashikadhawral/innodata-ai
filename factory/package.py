"""Write a Harbor 0.25 task package to disk."""

from __future__ import annotations

import json
import shutil
from dataclasses import asdict, dataclass, field
from pathlib import Path

from . import __version__
from .config import TEMPLATES, RepoSpec
from .docker_env import dockerfile_for
from .util import render, write_json


COLLECT_PATCH = (
    "mkdir -p /logs/artifacts && cd /app && git add -A && "
    "git diff --cached --binary {base} -- . ':(exclude){tests}' > /logs/artifacts/agent.patch"
)


@dataclass
class TaskBundle:
    slug: str
    title: str
    category: str
    difficulty: str
    instruction: str
    solution_patch: str
    test_file_name: str
    test_code: str
    keywords: list[str] = field(default_factory=list)
    expert_time_estimate_min: float = 30.0
    junior_time_estimate_min: float = 120.0
    fail_to_pass: list[str] = field(default_factory=list)
    pass_to_pass: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)

    def to_json(self) -> dict:
        data = asdict(self)
        data.pop("pass_to_pass")  # large; lives in tests/pass_to_pass.json
        return data


def _toml_value(value: object) -> str:
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, float)):
        return repr(float(value)) if isinstance(value, float) else str(value)
    if isinstance(value, (list, tuple)):
        return "[" + ", ".join(_toml_value(v) for v in value) + "]"
    return json.dumps(str(value))  # JSON string escapes are valid TOML basic strings


def _section(name: str, values: dict) -> str:
    lines = [f"[{name}]"] + [f"{k} = {_toml_value(v)}" for k, v in values.items()]
    return "\n".join(lines)


def task_toml(bundle: TaskBundle, spec: RepoSpec) -> str:
    repo_slug = spec.url.removeprefix("https://github.com/").removesuffix(".git")
    parts = [
        'schema_version = "1.4"\nartifacts = []',
        _section(
            "task",
            {
                "name": f"click-task-factory/{bundle.slug}",
                "version": "1.0.0",
                "description": bundle.title,
                "authors": [],
                "keywords": bundle.keywords,
            },
        ),
        _section(
            "metadata",
            {
                "author_name": "click-task-factory",
                "author_email": "unknown",
                "difficulty": bundle.difficulty,
                "category": "feature_development",
                "tags": [spec.name, bundle.category, "feature", "python"],
                "expert_time_estimate_min": float(bundle.expert_time_estimate_min),
                "junior_time_estimate_min": float(bundle.junior_time_estimate_min),
                "repository": f"https://github.com/{repo_slug}",
                "repository_name": repo_slug,
                "base_commit": spec.base_commit,
                "base_tag": spec.base_tag,
                "license": spec.license,
                "task_type": "feature",
                "feature_category": bundle.category,
                "fail_to_pass_count": len(bundle.fail_to_pass),
                "pass_to_pass_count": len(bundle.pass_to_pass),
                "generator": f"click-task-factory {__version__}",
                "generator_model": bundle.provenance.get("model", "human-seed"),
            },
        ),
        _section("verifier", {"timeout_sec": 900.0, "environment_mode": "separate"}),
        # Snapshot the agent's source changes for the fresh verifier container.
        "[[verifier.collect]]\n" + "\n".join([
            f"command = {_toml_value(COLLECT_PATCH.format(base=spec.base_commit, tests=spec.tests_dir))}",
            "timeout_sec = 120.0",
        ]),
        _section("agent", {"timeout_sec": 1800.0}),
        _section("environment", {"build_timeout_sec": 900.0, "os": "linux"}),
    ]
    return "\n\n".join(parts) + "\n"


def write_task(bundle: TaskBundle, spec: RepoSpec, dest: Path) -> Path:
    """Materialise the task directory (overwrites `dest`)."""
    if dest.exists():
        shutil.rmtree(dest)
    (dest / "environment").mkdir(parents=True)
    (dest / "solution").mkdir()
    (dest / "tests" / "feature").mkdir(parents=True)

    (dest / "instruction.md").write_text(bundle.instruction.rstrip() + "\n")
    (dest / "task.toml").write_text(task_toml(bundle, spec))
    (dest / "environment" / "Dockerfile").write_text(dockerfile_for(spec))

    (dest / "solution" / "solution.patch").write_text(bundle.solution_patch)
    (dest / "solution" / "solve.sh").write_text((TEMPLATES / "solve.sh").read_text())

    tests = dest / "tests"
    (tests / "test.sh").write_text(
        render((TEMPLATES / "test.sh").read_text(), BASE_COMMIT=spec.base_commit)
    )
    for helper in ("run_tests.py", "harbor_collect.py", "mutate_runner.py"):
        shutil.copy(TEMPLATES / helper, tests / helper)
    (tests / "feature" / bundle.test_file_name).write_text(bundle.test_code.rstrip() + "\n")
    write_json(tests / "fail_to_pass.json", sorted(bundle.fail_to_pass))
    write_json(tests / "pass_to_pass.json", sorted(bundle.pass_to_pass))

    for script in (dest / "solution" / "solve.sh", tests / "test.sh"):
        script.chmod(0o755)
    return dest
