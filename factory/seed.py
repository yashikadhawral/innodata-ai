"""Build a hand-written seed task through the same validation path as generated ones.

The seed doubles as (a) an end-to-end smoke test of the Docker/Harbor plumbing
and (b) a quality reference shown to the LLM as an example task.
"""

from __future__ import annotations

from pathlib import Path

from .config import Settings
from .docker_env import TaskImage
from .edits import apply_edits, parse_edits
from .finalize import TaskRecord, certify, stage_and_validate
from .package import TaskBundle
from .repo import RepoMirror
from .util import log, read_json


def build_seed(settings: Settings, seed_dir: Path) -> TaskRecord:
    spec = settings.repo
    mirror = RepoMirror(spec, settings.work_dir)
    mirror.ensure()
    image = TaskImage(spec, settings.work_dir)
    image.ensure_built()

    proposal = read_json(seed_dir / "proposal.json")
    slug = proposal["slug"]
    tree = mirror.worktree(f"seed-{slug}")
    try:
        touched = apply_edits(tree, parse_edits((seed_dir / "solution.edits").read_text()))
        patch = mirror.diff(tree)
        sources = {p: (tree / p).read_text() for p in touched if p.endswith(".py")}
    finally:
        mirror.remove_worktree(tree)

    test_file = next(seed_dir.glob("test_feature_*.py"))
    bundle = TaskBundle(
        slug=slug,
        title=proposal["title"],
        category=proposal["category"],
        difficulty=proposal["difficulty"],
        instruction=(seed_dir / "instruction.md").read_text(),
        solution_patch=patch,
        test_file_name=test_file.name,
        test_code=test_file.read_text(),
        keywords=proposal.get("keywords", []),
        expert_time_estimate_min=proposal.get("expert_time_estimate_min", 30),
        junior_time_estimate_min=proposal.get("junior_time_estimate_min", 120),
        provenance={"model": "human-seed", "source": str(seed_dir.name)},
    )
    record = TaskRecord(slug=slug, status="pending", task_dir=None)
    result = stage_and_validate(bundle, settings, image, settings.work_dir / "staging" / slug)
    record.validation = result.summary()
    log.info("[%s] F2P=%d P2P=%d problems=%d", slug, len(result.fail_to_pass),
             len(result.pass_to_pass), len(result.problems))
    if not result.ok:
        record.status, record.reason = "rejected", "; ".join(p[:300] for p in result.problems)
        return record
    return certify(bundle, settings, image, sources, record,
                   dest_root=settings.out_dir / "seed_tasks")
