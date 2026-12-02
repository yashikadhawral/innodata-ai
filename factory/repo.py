"""Local mirror of the starter repository plus disposable git worktrees."""

from __future__ import annotations

import shutil
from pathlib import Path

from .config import RepoSpec
from .util import log, run


class RepoMirror:
    def __init__(self, spec: RepoSpec, work_dir: Path):
        self.spec = spec
        self.path = work_dir / "repos" / spec.name
        self.trees = work_dir / "worktrees"

    # ------------------------------------------------------------------ setup
    def ensure(self) -> None:
        """Clone (once), fetch tags + upstream, and verify the pinned base commit."""
        if not (self.path / ".git").exists():
            self.path.parent.mkdir(parents=True, exist_ok=True)
            log.info("cloning %s", self.spec.url)
            run(["git", "clone", "-q", self.spec.url, self.path], timeout=900)
        else:
            run(["git", "-C", self.path, "fetch", "-q", "--tags", "origin"], check=False, timeout=300)
        tag_commit = run(
            ["git", "-C", self.path, "rev-parse", f"{self.spec.base_tag}^{{commit}}"]
        ).stdout.strip()
        if tag_commit != self.spec.base_commit:
            raise RuntimeError(
                f"tag {self.spec.base_tag} resolves to {tag_commit}, expected {self.spec.base_commit}"
            )
        run(["git", "-C", self.path, "rev-parse", "--verify", self.spec.upstream_ref])

    # ------------------------------------------------------------- reading
    def show(self, rel: str, ref: str | None = None) -> str | None:
        proc = run(
            ["git", "-C", self.path, "show", f"{ref or self.spec.base_commit}:{rel}"], check=False
        )
        return proc.stdout if proc.returncode == 0 else None

    def list_files(self, prefix: str, ref: str | None = None) -> list[str]:
        out = run(
            ["git", "-C", self.path, "ls-tree", "-r", "--name-only", ref or self.spec.base_commit, prefix]
        ).stdout
        return [line for line in out.splitlines() if line]

    def grep(self, identifier: str, ref: str, path: str) -> bool:
        """True if `identifier` appears as a whole word under `path` at `ref`."""
        proc = run(
            ["git", "-C", self.path, "grep", "-q", "-w", "-F", identifier, ref, "--", path],
            check=False,
        )
        return proc.returncode == 0

    def novelty_conflicts(self, identifiers: list[str]) -> list[str]:
        """Identifiers that already exist at the base commit or upstream (main)."""
        conflicts = []
        for ident in identifiers:
            ident = ident.strip()
            if not ident:
                continue
            if self.grep(ident, self.spec.base_commit, self.spec.package_dir):
                conflicts.append(f"{ident} (exists at base)")
            elif self.grep(ident, self.spec.upstream_ref, self.spec.package_dir):
                conflicts.append(f"{ident} (exists upstream on {self.spec.upstream_ref})")
        return conflicts

    # ------------------------------------------------------------ worktrees
    def worktree(self, name: str) -> Path:
        path = self.trees / name
        self.remove_worktree(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        run(["git", "-C", self.path, "worktree", "add", "-q", "--detach", path, self.spec.base_commit])
        return path

    def remove_worktree(self, path: Path) -> None:
        if path.exists():
            run(["git", "-C", self.path, "worktree", "remove", "--force", path], check=False)
            shutil.rmtree(path, ignore_errors=True)
        run(["git", "-C", self.path, "worktree", "prune"], check=False)

    def reset(self, tree: Path) -> None:
        run(["git", "-C", tree, "reset", "-q", "--hard", self.spec.base_commit])
        run(["git", "-C", tree, "clean", "-fdq"])

    def diff(self, tree: Path) -> str:
        """Patch of all non-test changes in `tree` relative to the base commit."""
        run(["git", "-C", tree, "add", "-A"])
        return run(
            [
                "git", "-C", tree, "diff", "--cached", "--binary", self.spec.base_commit,
                "--", ".", f":(exclude){self.spec.tests_dir}",
            ]
        ).stdout
