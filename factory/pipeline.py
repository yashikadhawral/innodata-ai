"""The task factory: from a repository at a pinned commit to N validated Harbor tasks.

    for each category (seeded order, one task per category => real variation):
        propose K candidates -> novelty filter (base + upstream)
        for each candidate until one is accepted:
            spec -> tests (from spec only) -> solution (from spec + source)
            loop: Docker validation (F2P / P2P) -> LLM judge (spec/test alignment)
                  -> on any problem: diagnose + repair, up to R rounds
            certify: package -> harbor lint -> mutation testing -> harbor nop/oracle
"""

from __future__ import annotations

import shutil
from dataclasses import asdict

from .categories import category_order
from .config import Settings
from .context import RepoContext
from .docker_env import TaskImage
from .edits import EditError
from .finalize import TaskRecord, certify, stage_and_validate
from .generate import Candidate, Generator
from .lint import quality_problems
from .llm import LLM, CacheMiss, LLMRefusal, QuotaExhausted
from .repo import RepoMirror
from .report import write_reports
from .util import Timer, log

MIN_ALIGNMENT = 4
MIN_CLARITY = 4


def _judge_problems(verdict: dict) -> list[str]:
    if "error" in verdict:
        return []
    problems = []
    alignment = verdict.get("spec_test_alignment", 5)
    clarity = verdict.get("clarity", 5)
    hidden = [h for h in verdict.get("hidden_requirements", []) if str(h).strip()]
    if alignment < MIN_ALIGNMENT or clarity < MIN_CLARITY:
        problems.append(
            f"Independent review scored clarity={clarity}, spec_test_alignment={alignment} "
            f"(need >= {MIN_CLARITY}/{MIN_ALIGNMENT}). Hidden requirements found: {hidden}. "
            "Make the specification state everything the tests check, or relax tests that "
            "assert unspecified details."
        )
    return problems


def _clean_previous_run(settings: Settings) -> None:
    """Outputs describe exactly one run: drop tasks, metadata, Harbor jobs and
    candidate reports left by an earlier run (the hand-written seed task is kept)."""
    out = settings.out_dir
    seeds = {p.name for p in (out / "seed_tasks").glob("*") if p.is_dir()}
    shutil.rmtree(settings.tasks_dir, ignore_errors=True)
    shutil.rmtree(settings.reports_dir / "candidates", ignore_errors=True)
    for p in (out / "metadata").glob("*.json"):
        if p.stem not in seeds:
            p.unlink()
    for p in (out / "harbor_jobs").glob("*"):
        if p.name not in seeds:
            shutil.rmtree(p, ignore_errors=True)


def process_candidate(
    settings: Settings, gen: Generator, image: TaskImage, mirror: RepoMirror,
    candidate: Candidate,
) -> TaskRecord:
    c = candidate
    record = TaskRecord(slug=c.slug, status="pending", task_dir=None)
    staging = settings.work_dir / "staging" / c.slug
    with Timer() as total:
        try:
            with Timer() as t:
                gen.write_spec(c)
                gen.write_tests(c)
                gen.write_solution(c)
            record.timings["authoring_sec"] = t.seconds

            # Quality problems (hedged spec, API break) only show up once execution
            # passes, so a candidate whose *only* remaining problems are of that kind
            # at the last round gets one extra round to fix them.
            last_round = settings.max_repair_rounds
            round_no = -1
            while round_no < last_round:
                round_no += 1
                bundle, sources = gen.bundle(c)
                with Timer() as t:
                    result = stage_and_validate(bundle, settings, image, staging)
                step = {"round": round_no, "validate_sec": t.seconds, **result.summary()}
                problems = list(result.problems)

                if result.ok:
                    originals = {p: mirror.show(p) for p in sources}
                    quality = quality_problems(c.instruction, originals, sources)
                    if quality:
                        step["quality"] = quality
                        problems += quality

                if result.ok and not problems and settings.run_judge:
                    verdict = gen.judge(c, bundle.solution_patch)
                    record.judge = verdict
                    step["judge"] = verdict
                    problems += _judge_problems(verdict)

                c.history.append(step)
                log.info("[%s] round %d: F2P=%d P2P=%d problems=%d", c.slug, round_no,
                         len(result.fail_to_pass), len(result.pass_to_pass), len(problems))
                if not problems:
                    record.validation = result.summary()
                    record.history = c.history
                    record.timings["repair_rounds"] = round_no
                    certify(bundle, settings, image, sources, record)
                    break
                quality_only = result.ok and problems == step.get("quality")
                if (round_no == last_round and quality_only
                        and last_round == settings.max_repair_rounds):
                    last_round += 1
                    log.info("[%s] only spec/API quality problems left: one extra round",
                             c.slug)
                if round_no == last_round:
                    record.status = "rejected"
                    record.reason = f"still failing after {round_no} repair rounds: " + \
                        " | ".join(p[:200] for p in problems)
                    break
                try:
                    gen.repair(c, bundle.solution_patch, problems + result.warnings, round_no + 1)
                except EditError as exc:
                    c.history.append({"round": round_no + 1, "repair_error": str(exc)[:500]})
        except (CacheMiss, LLMRefusal):
            raise
        except (ValueError, EditError) as exc:
            record.status, record.reason = "rejected", f"authoring failed: {exc}"[:600]
        finally:
            mirror.remove_worktree(c.tree)
            shutil.rmtree(staging, ignore_errors=True)
    record.history = c.history
    record.timings["total_sec"] = total.seconds
    log.info("[%s] %s %s", c.slug, record.status.upper(), record.reason[:200])
    return record


def run_factory(settings: Settings) -> dict:
    spec = settings.repo
    mirror = RepoMirror(spec, settings.work_dir)
    mirror.ensure()
    image = TaskImage(spec, settings.work_dir)
    image.ensure_built()
    ctx = RepoContext(mirror)
    llm = LLM(settings)
    gen = Generator(settings, llm, mirror, ctx)

    _clean_previous_run(settings)
    settings.tasks_dir.mkdir(parents=True)

    records: list[TaskRecord] = []
    accepted_summaries: list[str] = []
    used_slugs: set[str] = set()
    stopped: str | None = None

    with Timer() as wall:
        for category in category_order(settings.seed):
            if len(accepted_summaries) >= settings.n_tasks:
                break
            log.info("=== category %s", category.key)
            proposals = gen.propose(category, accepted_summaries)
            for proposal in proposals[: settings.candidates_per_category]:
                slug = proposal["slug"]
                while slug in used_slugs:
                    slug += "-2"
                used_slugs.add(slug)
                candidate = Candidate(
                    proposal=proposal, category=category, slug=slug,
                    tree=mirror.worktree(slug),
                )
                try:
                    record = process_candidate(settings, gen, image, mirror, candidate)
                except QuotaExhausted as exc:
                    log.error("stopping early: %s", exc)
                    stopped = str(exc)
                    break
                record.history = record.history or candidate.history
                records.append(record)
                if record.status == "accepted":
                    accepted_summaries.append(
                        f"[{category.key}] {proposal.get('title')}: {proposal.get('summary')}"
                    )
                    break
            if stopped:
                break

    if stopped:
        log.error("run incomplete (%s); re-run later: finished steps replay from the cache", stopped)
    summary = write_reports(settings, [asdict(r) for r in records], llm.usage, wall.seconds)
    log.info("accepted %d/%d candidates -> %s", summary["accepted"], len(records),
             settings.tasks_dir)
    return summary
