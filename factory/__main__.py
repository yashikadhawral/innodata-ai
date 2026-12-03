"""Command-line entry point: `python -m factory <command>`."""

from __future__ import annotations

import argparse
import logging
import sys
from dataclasses import asdict
from pathlib import Path

from .config import REPOS, ROOT, Settings
from .util import write_json


def _settings(args: argparse.Namespace) -> Settings:
    settings = Settings(repo=REPOS[args.repo])
    for name in ("seed", "n_tasks", "model", "provider", "effort"):
        value = getattr(args, name, None)
        if value is not None:
            setattr(settings, name, value)
    if getattr(args, "fallback_models", None):
        settings.fallback_models = tuple(m.strip() for m in args.fallback_models.split(",") if m.strip())
    if getattr(args, "out", None):
        settings.out_dir = Path(args.out).resolve()
    settings.replay = getattr(args, "replay", False)
    settings.run_harbor = not getattr(args, "skip_harbor", False)
    settings.run_mutation = not getattr(args, "skip_mutation", False)
    settings.run_judge = not getattr(args, "skip_judge", False)
    return settings


def cmd_setup(args: argparse.Namespace) -> int:
    from .docker_env import DISCOVER_SCRIPT, TaskImage
    from .package import TaskBundle, write_task
    from .repo import RepoMirror
    from .util import read_json

    settings = _settings(args)
    RepoMirror(settings.repo, settings.work_dir).ensure()
    image = TaskImage(settings.repo, settings.work_dir)
    image.ensure_built(force=args.rebuild)
    # Baseline evidence: the untouched repository passes its own test-suite.
    probe_dir = settings.work_dir / "baseline_probe"
    empty = TaskBundle(slug="baseline", title="baseline", category="none", difficulty="none",
                       instruction="baseline", solution_patch="", test_file_name="test_none.py",
                       test_code="")
    write_task(empty, settings.repo, probe_dir)
    (probe_dir / "tests" / "feature" / "test_none.py").unlink()
    _, logs = image.probe(DISCOVER_SCRIPT, tests_dir=probe_dir / "tests")
    outcomes = (read_json(logs / "discovery.json", {}) or {}).get("regression", {})
    counts: dict[str, int] = {}
    for value in outcomes.values():
        counts[value] = counts.get(value, 0) + 1
    report = {"repo": settings.repo.name, "base_tag": settings.repo.base_tag,
              "base_commit": settings.repo.base_commit, "image": image.tag, "outcomes": counts}
    write_json(settings.reports_dir / "baseline.json", report)
    print(report)
    return 0 if counts.get("failed", 0) == 0 and counts.get("passed", 0) > 0 else 1


def cmd_seed(args: argparse.Namespace) -> int:
    from .seed import build_seed

    settings = _settings(args)
    record = build_seed(settings, Path(args.seed_dir).resolve())
    write_json(settings.reports_dir / "seed" / f"{record.slug}.json", asdict(record))
    print(f"{record.slug}: {record.status} {record.reason}")
    return 0 if record.status == "accepted" else 1


def cmd_run(args: argparse.Namespace) -> int:
    from .pipeline import run_factory

    settings = _settings(args)
    summary = run_factory(settings)
    return 0 if summary["accepted"] >= settings.n_tasks else 1


def cmd_validate(args: argparse.Namespace) -> int:
    from .harbor_check import harbor_validate

    settings = _settings(args)
    ok = True
    for task in args.tasks:
        result = harbor_validate(settings, Path(task).resolve())
        print(Path(task).name, {a: result[a]["reward"] for a in ("nop", "oracle")},
              "PASS" if result["passed"] else "FAIL")
        ok &= result["passed"]
    return 0 if ok else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="factory", description=__doc__)
    parser.add_argument("--repo", default="click", choices=sorted(REPOS))
    parser.add_argument("-v", "--verbose", action="store_true")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("setup", help="clone repo, build task image, verify baseline tests")
    p.add_argument("--rebuild", action="store_true")
    p.set_defaults(func=cmd_setup)

    p = sub.add_parser("seed", help="build + validate a hand-written seed task")
    p.add_argument("seed_dir", nargs="?", default=str(ROOT / "seeds" / "click-duration-type"))
    p.add_argument("--skip-harbor", action="store_true")
    p.add_argument("--skip-mutation", action="store_true")
    p.set_defaults(func=cmd_seed)

    p = sub.add_parser("run", help="generate, validate and package N tasks")
    p.add_argument("--n", dest="n_tasks", type=int, default=5)
    p.add_argument("--seed", type=int, default=7)
    p.add_argument("--provider", choices=["anthropic", "openai"])
    p.add_argument("--model")
    p.add_argument("--effort")
    p.add_argument("--fallback-models", help="comma-separated models to use when the primary is out of quota")
    p.add_argument("--out", help="output directory (default: ./outputs)")
    p.add_argument("--replay", action="store_true",
                   help="use only cached LLM responses (no API key needed, fully reproducible)")
    p.add_argument("--skip-harbor", action="store_true")
    p.add_argument("--skip-mutation", action="store_true")
    p.add_argument("--skip-judge", action="store_true")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("validate", help="run the Harbor nop/oracle matrix on task dirs")
    p.add_argument("tasks", nargs="+")
    p.set_defaults(func=cmd_validate)

    args = parser.parse_args(argv)
    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
