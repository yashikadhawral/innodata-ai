"""Static configuration: supported repositories and run settings."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = Path(__file__).resolve().parent / "templates"


@dataclass(frozen=True)
class RepoSpec:
    """Everything the factory needs to know about one starter repository."""

    name: str
    url: str
    base_tag: str
    base_commit: str
    license: str
    base_image: str
    apt_packages: tuple[str, ...]
    test_requirements: tuple[str, ...]
    package_dir: str
    tests_dir: str
    public_module: str
    upstream_ref: str = "origin/main"


CLICK = RepoSpec(
    name="click",
    url="https://github.com/pallets/click.git",
    base_tag="8.5.1",
    base_commit="cf19179e8e2fd54c601378cec9e0d21bb12b6fb1",
    license="BSD-3-Clause",
    # Pinned by digest so every rebuild is byte-identical.
    base_image=(
        "python:3.12-slim@sha256:"
        "5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016"
    ),
    # `less` is required by click's own pager tests.
    apt_packages=("git", "less", "ca-certificates"),
    test_requirements=("pytest==9.0.2",),
    package_dir="src/click",
    tests_dir="tests",
    public_module="click",
)

REPOS: dict[str, RepoSpec] = {"click": CLICK}

# Google Gemini through its OpenAI-compatible endpoint (free tier in Google AI Studio).
GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"
DEFAULT_MODEL = "gemini-3.6-flash"
DEFAULT_FALLBACKS = (
    "gemini-3-flash-preview,gemini-3.8-flash,gemini-3.7-flash,gemini-3.5-flash-lite,"
    "gemini-3.1-flash-lite"
)


@dataclass
class Settings:
    repo: RepoSpec
    out_dir: Path = ROOT / "outputs"
    cache_dir: Path = ROOT / "cache" / "llm"
    work_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("CTF_WORK_DIR", str(ROOT / ".work")))
    )
    # Defaults = the configuration that produced the committed tasks and cache/llm,
    # so `python -m factory run --replay` reproduces them with no flags and no key.
    provider: str = field(default_factory=lambda: os.environ.get("CTF_PROVIDER", "openai"))
    model: str = field(default_factory=lambda: os.environ.get("CTF_MODEL", DEFAULT_MODEL))
    effort: str = field(default_factory=lambda: os.environ.get("CTF_EFFORT", "high"))
    # Tried in order when the primary model is out of quota (openai provider only).
    fallback_models: tuple[str, ...] = field(default_factory=lambda: tuple(
        m.strip()
        for m in os.environ.get("CTF_FALLBACK_MODELS", DEFAULT_FALLBACKS).split(",")
        if m.strip()
    ))
    replay: bool = False
    seed: int = 7
    n_tasks: int = 5
    candidates_per_category: int = 3
    max_repair_rounds: int = 3
    max_mutants: int = 24
    # Hidden tests must catch at least this share of mutants of the changed lines.
    min_mutation_score: float = 0.6
    harbor_bin: str = field(default_factory=lambda: os.environ.get("HARBOR_BIN", "harbor"))
    run_harbor: bool = True
    run_mutation: bool = True
    run_judge: bool = True

    @property
    def tasks_dir(self) -> Path:
        return self.out_dir / "tasks"

    @property
    def reports_dir(self) -> Path:
        return self.out_dir / "reports"
