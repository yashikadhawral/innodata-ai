"""Turn a candidate (instruction + solution + tests) into a fully validated task.

Shared by the hand-written seed and by LLM-generated candidates:

    write package -> discover F2P/P2P in Docker -> rewrite package with the lists
    -> mutation testing -> official Harbor nop/oracle runs -> task record
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

from .config import Settings
from .docker_env import TaskImage
from .harbor_check import harbor_validate, lint_task
from .mutate import generate_mutants, run_mutation
from .package import TaskBundle, write_task
from .util import Timer, log, write_json
from .validate import ValidationResult, validate_task_dir


@dataclass
class TaskRecord:
    slug: str
    status: str  # "accepted" | "rejected"
    task_dir: str | None
    validation: dict = field(default_factory=dict)
    mutation: dict = field(default_factory=dict)
    harbor: dict = field(default_factory=dict)
    lint: dict = field(default_factory=dict)
    judge: dict = field(default_factory=dict)
    timings: dict = field(default_factory=dict)
    history: list = field(default_factory=list)
    reason: str = ""


def stage_and_validate(
    bundle: TaskBundle, settings: Settings, image: TaskImage, staging: Path
) -> ValidationResult:
    """Write the bundle to `staging` and compute FAIL_TO_PASS / PASS_TO_PASS."""
    write_task(bundle, settings.repo, staging)
    result = validate_task_dir(image, staging)
    bundle.fail_to_pass = result.fail_to_pass
    bundle.pass_to_pass = result.pass_to_pass
    write_task(bundle, settings.repo, staging)
    return result


def certify(
    bundle: TaskBundle,
    settings: Settings,
    image: TaskImage,
    sources: dict[str, str],
    record: TaskRecord,
    dest_root: Path | None = None,
) -> TaskRecord:
    """Run the expensive checks on an execution-validated bundle and publish it."""
    dest = (dest_root or settings.tasks_dir) / bundle.slug
    write_task(bundle, settings.repo, dest)
    write_json(settings.out_dir / "metadata" / f"{bundle.slug}.json", bundle.to_json())
    record.task_dir = str(dest)
    record.lint = lint_task(settings, dest)

    if settings.run_mutation:
        with Timer() as t:
            mutants = generate_mutants(
                sources, bundle.solution_patch, settings.max_mutants, settings.seed
            )
            record.mutation = run_mutation(image, dest, mutants)
        record.timings["mutation_sec"] = t.seconds
        log.info("[%s] mutation score %s (%s/%s)", bundle.slug, record.mutation.get("score"),
                 record.mutation.get("killed"), record.mutation.get("total"))
        score = record.mutation.get("score")
        if score is not None and score < settings.min_mutation_score:
            return _reject(record, dest, settings, bundle.slug,
                           f"tests too weak: mutation score {score} < {settings.min_mutation_score} "
                           f"({record.mutation.get('killed')}/{record.mutation.get('total')} "
                           "mutants of the changed lines caught)")

    if settings.run_harbor:
        with Timer() as t:
            record.harbor = harbor_validate(settings, dest)
        record.timings["harbor_sec"] = t.seconds
        log.info("[%s] harbor nop=%s oracle=%s", bundle.slug,
                 record.harbor.get("nop", {}).get("reward"),
                 record.harbor.get("oracle", {}).get("reward"))
        if not record.harbor.get("passed"):
            return _reject(record, dest, settings, bundle.slug,
                           "harbor nop/oracle validation failed")

    record.status = "accepted"
    return record


def _reject(record: TaskRecord, dest: Path, settings: Settings, slug: str,
            reason: str) -> TaskRecord:
    """A rejected task must not stay among the published tasks."""
    record.status, record.reason, record.task_dir = "rejected", reason, None
    shutil.rmtree(dest, ignore_errors=True)
    (settings.out_dir / "metadata" / f"{slug}.json").unlink(missing_ok=True)
    return record
