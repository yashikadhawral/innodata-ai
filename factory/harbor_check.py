"""Official validation matrix using the Harbor CLI (exact commands from the spec).

    harbor run -p <task_dir> -a nop    -k 1 -o <out_dir> --no-delete -y   -> expect 0.0
    harbor run -p <task_dir> -a oracle -k 1 -o <out_dir> --no-delete -y   -> expect 1.0
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

from .config import Settings
from .util import log, run

EXPECTED = {"nop": 0.0, "oracle": 1.0}


def _find_rewards(job_dir: Path) -> list[float | None]:
    """Collect verifier rewards from every trial result.json under a job dir."""
    rewards: list[float | None] = []
    for path in sorted(job_dir.rglob("result.json")):
        try:
            data = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or "trial_name" not in data:
            continue
        verifier = data.get("verifier_result") or {}
        value = (verifier.get("rewards") or {}).get("reward")
        rewards.append(float(value) if value is not None else None)
    return rewards


def _cleanup_containers(job_dir: Path) -> None:
    """--no-delete keeps environments for inspection; remove them after we read results."""
    proc = run(
        ["docker", "ps", "-aq", "--filter", f"label=com.docker.compose.project.working_dir={job_dir}"],
        check=False,
    )
    ids = proc.stdout.split()
    if ids:
        run(["docker", "rm", "-f", *ids], check=False)


def harbor_run(settings: Settings, task_dir: Path, agent: str) -> dict:
    out_dir = settings.out_dir / "harbor_jobs" / task_dir.name / agent
    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    cmd = [settings.harbor_bin, "run", "-p", str(task_dir), "-a", agent, "-k", "1",
           "-o", str(out_dir), "--no-delete", "-y"]
    proc = run(cmd, check=False, timeout=3600)
    (out_dir / "harbor_cli.log").write_text(proc.stdout)
    rewards = _find_rewards(out_dir)
    _cleanup_containers(out_dir)
    reward = rewards[0] if len(rewards) == 1 else None
    return {
        "command": " ".join(cmd),
        "exit_code": proc.returncode,
        "reward": reward,
        "expected": EXPECTED[agent],
        "passed": reward is not None and abs(reward - EXPECTED[agent]) < 1e-9,
        "job_dir": str(out_dir),
    }


def harbor_validate(settings: Settings, task_dir: Path) -> dict:
    results = {agent: harbor_run(settings, task_dir, agent) for agent in ("nop", "oracle")}
    results["passed"] = all(r["passed"] for r in results.values() if isinstance(r, dict))
    if not results["passed"]:
        log.warning("harbor validation failed for %s: %s", task_dir.name,
                    {a: results[a]["reward"] for a in ("nop", "oracle")})
    return results


def lint_task(settings: Settings, task_dir: Path) -> dict:
    proc = run([settings.harbor_bin, "lint", "--json", str(task_dir)], check=False)
    try:
        findings = json.loads(proc.stdout[proc.stdout.index("["):])
    except ValueError:
        findings = [{"raw": proc.stdout[-2000:]}]
    return {"exit_code": proc.returncode, "findings": findings}
