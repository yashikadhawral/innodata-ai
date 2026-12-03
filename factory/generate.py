"""LLM-driven authoring stages: propose -> specify -> test -> implement -> repair -> judge."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from . import prompts
from .categories import Category
from .config import ROOT, Settings
from .context import RepoContext
from .edits import EditError, apply_edits, parse_edits
from .llm import LLM
from .package import TaskBundle
from .repo import RepoMirror
from .util import extract_block, extract_code, extract_json, log, slugify, strip_fence

SEED_EXAMPLE = ROOT / "seeds" / "click-duration-type" / "instruction.md"


@dataclass
class Candidate:
    proposal: dict
    category: Category
    slug: str
    tree: Path
    instruction: str = ""
    test_code: str = ""
    touched: list[str] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)

    @property
    def test_name(self) -> str:
        return f"test_feature_{self.slug.replace('-', '_')}.py"


class Generator:
    def __init__(self, settings: Settings, llm: LLM, mirror: RepoMirror, ctx: RepoContext):
        self.settings = settings
        self.llm = llm
        self.mirror = mirror
        self.ctx = ctx
        spec = settings.repo
        self.system = prompts.SYSTEM_MAINTAINER.format(
            base_tag=spec.base_tag, base_commit=spec.base_commit
        )

    # ---------------------------------------------------------------- propose
    def propose(self, category: Category, existing: list[str]) -> list[dict]:
        k = self.settings.candidates_per_category
        prompt = prompts.PROPOSE.format(
            k=k,
            cat_title=category.title,
            cat_description=category.description,
            cat_observed=category.observed_via,
            cat_files=", ".join(category.files),
            existing="\n".join(f"- {e}" for e in existing) or "- (none yet)",
            public_api=", ".join(self.ctx.public_api),
            changelog=self.ctx.changelog_head,
            outline=self.ctx.outlines(list(category.files)),
        )
        raw = self.llm.complete(self.system, prompt, purpose=f"propose-{category.key}")
        try:
            proposals = extract_json(raw)
        except ValueError as exc:
            log.warning("could not parse proposals for %s: %s", category.key, exc)
            return []
        accepted = []
        for p in proposals if isinstance(proposals, list) else []:
            conflicts = self.mirror.novelty_conflicts(p.get("new_identifiers", []))
            if conflicts:
                log.info("drop proposal %r: not novel (%s)", p.get("slug"), "; ".join(conflicts))
                continue
            p["category"] = category.key
            p["slug"] = slugify(p.get("slug") or p.get("title", "task"))
            accepted.append(p)
        return accepted

    # ------------------------------------------------------------------ write
    def _sources(self, files: list[str], tree: Path | None = None) -> str:
        if tree is None:
            return self.ctx.full_files(files)
        parts = []
        for rel in files:
            path = tree / rel
            if path.exists():
                parts.append(f'<file path="{rel}">\n{path.read_text()}</file>')
        return "\n\n".join(parts)

    def write_spec(self, c: Candidate) -> None:
        files = self.ctx.resolve_files(c.proposal.get("files", []))
        prompt = prompts.SPEC.format(
            base_tag=self.settings.repo.base_tag,
            proposal=json.dumps(c.proposal, indent=2),
            example=SEED_EXAMPLE.read_text(),
            sources=self._sources(files),
        )
        raw = self.llm.complete(self.system, prompt, purpose="spec")
        c.instruction = extract_block(raw, "instruction") or strip_fence(raw)

    def write_tests(self, c: Candidate) -> None:
        prompt = prompts.TESTS.format(
            instruction=c.instruction, conventions=self.ctx.test_conventions
        )
        raw = self.llm.complete(self.system, prompt, purpose="tests")
        code = extract_code(raw, "test_file")
        if not code:
            raise ValueError("test author returned no <test_file> block")
        c.test_code = code

    def write_solution(self, c: Candidate) -> None:
        files = self.ctx.resolve_files(c.proposal.get("files", []))
        others = [f for f in self.ctx.source_files if f not in files]
        prompt = prompts.SOLUTION.format(
            instruction=c.instruction,
            sources=self._sources(files),
            other_files=", ".join(others),
        )
        raw = self.llm.complete(self.system, prompt, purpose="solution")
        try:
            self._apply(c, raw)
        except EditError as exc:
            # One self-correction round for edits that do not apply.
            retry = prompt + (
                "\n\nYour previous answer could not be applied:\n"
                f"{exc}\n\nPrevious answer:\n{raw}\n\nReturn the corrected, complete set of edits."
            )
            self.mirror.reset(c.tree)
            raw = self.llm.complete(self.system, retry, purpose="solution-retry")
            self._apply(c, raw)

    def _apply(self, c: Candidate, raw: str) -> None:
        ops = parse_edits(raw)
        if not ops:
            raise EditError("no <edit> or <newfile> blocks found")
        for path in apply_edits(c.tree, ops):
            if path not in c.touched:
                c.touched.append(path)

    # ----------------------------------------------------------------- bundle
    def bundle(self, c: Candidate) -> tuple[TaskBundle, dict[str, str]]:
        patch = self.mirror.diff(c.tree)
        sources = {
            p: (c.tree / p).read_text()
            for p in c.touched if p.endswith(".py") and (c.tree / p).exists()
        }
        p = c.proposal
        bundle = TaskBundle(
            slug=c.slug,
            title=p.get("title", c.slug),
            category=c.category.key,
            difficulty=str(p.get("difficulty", "medium")),
            instruction=c.instruction,
            solution_patch=patch,
            test_file_name=c.test_name,
            test_code=c.test_code,
            keywords=[str(k) for k in p.get("keywords", [])][:8],
            expert_time_estimate_min=float(p.get("expert_time_estimate_min", 30) or 30),
            junior_time_estimate_min=float(p.get("junior_time_estimate_min", 120) or 120),
            provenance={
                "model": self.settings.model,
                "provider": self.settings.provider,
                "effort": self.settings.effort,
                "seed": self.settings.seed,
                "proposal": p,
            },
        )
        return bundle, sources

    # ----------------------------------------------------------------- repair
    def repair(self, c: Candidate, patch: str, problems: list[str], round_no: int) -> str:
        prompt = prompts.REPAIR.format(
            instruction=c.instruction,
            test_name=c.test_name,
            test_code=c.test_code,
            patch=patch,
            sources=self._sources(c.touched, tree=c.tree),
            problems="\n\n".join(f"{i + 1}. {p}" for i, p in enumerate(problems)),
        )
        raw = self.llm.complete(self.system, prompt, purpose=f"repair-{round_no}")
        diagnosis = extract_block(raw, "diagnosis") or ""
        changed = []
        edits = extract_block(raw, "edits")
        if edits and parse_edits(edits):
            self._apply(c, edits)
            changed.append("solution")
        tests = extract_code(raw, "test_file") if "<test_file>" in raw else None
        if tests:
            c.test_code = tests
            changed.append("tests")
        instruction = extract_block(raw, "instruction")
        if instruction:
            c.instruction = instruction
            changed.append("instruction")
        log.info("[%s] repair %d changed %s: %s", c.slug, round_no, changed or "nothing",
                 diagnosis[:160])
        return diagnosis

    # ------------------------------------------------------------------ judge
    def judge(self, c: Candidate, patch: str) -> dict:
        prompt = prompts.JUDGE.format(instruction=c.instruction, test_code=c.test_code, patch=patch)
        raw = self.llm.complete(self.system, prompt, purpose="judge", max_tokens=16000)
        try:
            verdict = extract_json(raw)
        except ValueError:
            return {"error": "unparseable judge output"}
        return verdict if isinstance(verdict, dict) else {"error": "unexpected judge output"}
