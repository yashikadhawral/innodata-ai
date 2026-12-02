"""Build the task image and run probe containers.

Probes use `docker create` + `docker cp` instead of bind mounts, so the factory
also works when it runs inside a container that talks to the host's Docker
daemon (docker-outside-of-docker), which is how judges may execute it.
"""

from __future__ import annotations

import tempfile
import uuid
from pathlib import Path

from .config import TEMPLATES, RepoSpec
from .util import log, render, run

DISCOVER_SCRIPT = r"""
set -u
mkdir -p /logs/verifier
cd /app
if [ -f /solution/solve.sh ]; then
  bash /solution/solve.sh > /logs/verifier/solve.log 2>&1 || echo failed > /logs/verifier/solve_failed
fi
bash /tests/test.sh --discover
"""

MUTATE_SCRIPT = r"""
set -u
mkdir -p /logs/verifier
cd /app
bash /solution/solve.sh > /logs/verifier/solve.log 2>&1 || { echo failed > /logs/verifier/solve_failed; exit 0; }
cp /tests/feature/test_*.py tests/
python /tests/mutate_runner.py
"""


def dockerfile_for(spec: RepoSpec) -> str:
    return render(
        (TEMPLATES / "Dockerfile").read_text(),
        REPO_NAME=spec.name,
        BASE_TAG=spec.base_tag,
        BASE_COMMIT=spec.base_commit,
        BASE_IMAGE=spec.base_image,
        APT_PACKAGES=" ".join(spec.apt_packages),
        REPO_URL=spec.url,
        TEST_REQUIREMENTS=" ".join(f'"{r}"' for r in spec.test_requirements),
    )


class TaskImage:
    def __init__(self, spec: RepoSpec, work_dir: Path):
        self.spec = spec
        self.work_dir = work_dir
        self.tag = f"ctf-{spec.name}:{spec.base_commit[:12]}"

    def ensure_built(self, force: bool = False) -> None:
        exists = run(["docker", "image", "inspect", self.tag], check=False).returncode == 0
        if exists and not force:
            return
        ctx = self.work_dir / "image"
        ctx.mkdir(parents=True, exist_ok=True)
        (ctx / "Dockerfile").write_text(dockerfile_for(self.spec))
        log.info("building task image %s", self.tag)
        run(["docker", "build", "-q", "-t", self.tag, ctx], timeout=1800)

    def probe(
        self,
        script: str,
        tests_dir: Path,
        solution_dir: Path | None = None,
        extra: dict[str, Path] | None = None,
        timeout: float = 1800,
    ) -> tuple[str, Path]:
        """Run `script` in a fresh, network-less container; return (stdout, logs dir)."""
        name = f"ctf-probe-{uuid.uuid4().hex[:10]}"
        out_dir = Path(tempfile.mkdtemp(prefix="ctf-logs-"))
        run(["docker", "create", "--name", name, "--network", "none", self.tag, "bash", "-c", script])
        try:
            run(["docker", "cp", f"{tests_dir}/.", f"{name}:/tests"])
            if solution_dir is not None:
                run(["docker", "cp", f"{solution_dir}/.", f"{name}:/solution"])
            for target, source in (extra or {}).items():
                run(["docker", "cp", f"{source}/.", f"{name}:{target}"])
            proc = run(["docker", "start", "-a", name], check=False, timeout=timeout)
            run(["docker", "cp", f"{name}:/logs/verifier/.", str(out_dir)], check=False)
            return proc.stdout, out_dir
        finally:
            run(["docker", "rm", "-f", name], check=False)
