"""Evidence reports: per-task validation matrix, failure cases, diversity, LLM usage."""

from __future__ import annotations

import difflib
import itertools
import re
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path

from .config import Settings
from .util import read_json, write_json


def _patch_files(task_dir: Path) -> set[str]:
    patch = (task_dir / "solution" / "solution.patch").read_text()
    return set(re.findall(r"^\+\+\+ b/(\S+)", patch, re.M))


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z_]+", text.lower())


def diversity(settings: Settings, slugs: list[str]) -> dict:
    tasks = {}
    for slug in slugs:
        task_dir = settings.tasks_dir / slug
        meta = read_json(settings.out_dir / "metadata" / f"{slug}.json", {}) or {}
        proposal = (meta.get("provenance") or {}).get("proposal", {})
        tasks[slug] = {
            "category": meta.get("category"),
            "files": _patch_files(task_dir),
            "identifiers": set(proposal.get("new_identifiers", [])),
            "words": _words((task_dir / "instruction.md").read_text()),
        }
    pairs = []
    for a, b in itertools.combinations(slugs, 2):
        ta, tb = tasks[a], tasks[b]
        union = ta["files"] | tb["files"]
        pairs.append({
            "a": a, "b": b,
            "same_category": ta["category"] == tb["category"],
            "file_jaccard": round(len(ta["files"] & tb["files"]) / len(union), 2) if union else 0.0,
            "shared_identifiers": sorted(ta["identifiers"] & tb["identifiers"]),
            "instruction_similarity": round(
                difflib.SequenceMatcher(None, ta["words"], tb["words"], autojunk=False).ratio(), 2
            ),
        })
    return {
        "categories": {s: t["category"] for s, t in tasks.items()},
        "distinct_categories": len({t["category"] for t in tasks.values()}),
        "pairs": pairs,
        "max_instruction_similarity": max((p["instruction_similarity"] for p in pairs), default=0.0),
    }


def _fmt(value: object) -> str:
    return "-" if value is None else str(value)


def write_reports(settings: Settings, records: list[dict], usage, wall_seconds: float) -> dict:
    out = settings.reports_dir
    out.mkdir(parents=True, exist_ok=True)
    for record in records:
        write_json(out / "candidates" / f"{record['slug']}.json", record)

    accepted = [r for r in records if r["status"] == "accepted"]
    div = diversity(settings, [r["slug"] for r in accepted]) if accepted else {}
    usage_dict = asdict(usage)
    summary = {
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "repo": settings.repo.name,
        "base_tag": settings.repo.base_tag,
        "base_commit": settings.repo.base_commit,
        "provider": settings.provider,
        "model": settings.model,
        "effort": settings.effort,
        "seed": settings.seed,
        "replay": settings.replay,
        "requested": settings.n_tasks,
        "candidates": len(records),
        "accepted": len(accepted),
        "acceptance_rate": round(len(accepted) / len(records), 2) if records else 0.0,
        "wall_seconds": round(wall_seconds, 1),
        "llm_usage": usage_dict,
        "tasks": [
            {
                "slug": r["slug"],
                "status": r["status"],
                "fail_to_pass": r["validation"].get("fail_to_pass"),
                "pass_to_pass": r["validation"].get("pass_to_pass"),
                "nop": (r["harbor"].get("nop") or {}).get("reward"),
                "oracle": (r["harbor"].get("oracle") or {}).get("reward"),
                "mutation_score": r["mutation"].get("score"),
                "mutants": f"{r['mutation'].get('killed')}/{r['mutation'].get('total')}"
                if r["mutation"] else None,
                "repair_rounds": r["timings"].get("repair_rounds"),
                "judge": {k: r["judge"].get(k) for k in
                          ("clarity", "spec_test_alignment", "realism", "scope", "test_strength")}
                if r.get("judge") else None,
                "lint_findings": len(r["lint"].get("findings", [])) if r.get("lint") else None,
                "reason": r["reason"],
            }
            for r in records
        ],
        "diversity": div,
    }
    write_json(out / "run_summary.json", summary)
    (out / "run_summary.md").write_text(_markdown(summary))
    return summary


def _markdown(s: dict) -> str:
    lines = [
        f"# Task factory run - {s['repo']} {s['base_tag']} (`{s['base_commit'][:12]}`)",
        "",
        f"- Generated: {s['generated_at']}  ",
        f"- Model: `{s['provider']}/{s['model']}` effort `{s['effort']}`, seed `{s['seed']}`, "
        f"replay={s['replay']}  ",
        f"- Accepted **{s['accepted']}/{s['requested']}** requested "
        f"({s['candidates']} candidates, acceptance rate {s['acceptance_rate']})  ",
        f"- Wall time {s['wall_seconds']}s; LLM calls {s['llm_usage']['calls']} "
        f"({s['llm_usage']['cached_calls']} from cache), tokens in/out "
        f"{s['llm_usage']['input_tokens']}/{s['llm_usage']['output_tokens']}  ",
        "- Models that answered (calls): " + (", ".join(
            f"`{m}` ({n})" for m, n in sorted(s["llm_usage"].get("served_by", {}).items())) or "n/a"),
        "",
        "## Validation matrix",
        "",
        "| task | status | F2P | P2P | nop | oracle | mutants killed | repairs | judge (clarity/align/realism/scope/strength) |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for t in s["tasks"]:
        judge = t["judge"] or {}
        j = "/".join(_fmt(judge.get(k)) for k in
                     ("clarity", "spec_test_alignment", "realism", "scope", "test_strength"))
        lines.append(
            f"| `{t['slug']}` | {t['status']} | {_fmt(t['fail_to_pass'])} | {_fmt(t['pass_to_pass'])} "
            f"| {_fmt(t['nop'])} | {_fmt(t['oracle'])} | {_fmt(t['mutants'])} "
            f"| {_fmt(t['repair_rounds'])} | {j if judge else '-'} |"
        )
    rejected = [t for t in s["tasks"] if t["status"] != "accepted"]
    if rejected:
        lines += ["", "## Rejected candidates (failure cases)", ""]
        lines += [f"- `{t['slug']}`: {t['reason'][:400]}" for t in rejected]
    div = s.get("diversity") or {}
    if div:
        lines += [
            "", "## Variation evidence", "",
            f"- Distinct feature categories: **{div['distinct_categories']}** "
            f"of {len(div['categories'])} accepted tasks",
            f"- Highest pairwise instruction similarity: {div['max_instruction_similarity']}",
            "", "| task A | task B | same category | shared files (Jaccard) | shared identifiers | instruction similarity |",
            "|---|---|---|---|---|---|",
        ]
        for p in div["pairs"]:
            lines.append(
                f"| `{p['a']}` | `{p['b']}` | {p['same_category']} | {p['file_jaccard']} "
                f"| {', '.join(p['shared_identifiers']) or '-'} | {p['instruction_similarity']} |"
            )
    usage = s["llm_usage"]["by_purpose"]
    if usage:
        lines += ["", "## LLM usage by stage", "", "| stage | calls | input tokens | output tokens |",
                  "|---|---|---|---|"]
        for purpose, u in sorted(usage.items()):
            lines.append(f"| {purpose} | {u['calls']} | {u['input_tokens']} | {u['output_tokens']} |")
    return "\n".join(lines) + "\n"
