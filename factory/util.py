"""Small shared helpers: subprocess, logging, json, text."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import subprocess
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("factory")


class CommandError(RuntimeError):
    def __init__(self, cmd: list[str], code: int, output: str):
        super().__init__(f"command failed ({code}): {' '.join(cmd)}\n{output[-4000:]}")
        self.cmd, self.code, self.output = cmd, code, output


def run(
    cmd: list[str],
    cwd: Path | None = None,
    check: bool = True,
    timeout: float | None = None,
    input_text: str | None = None,
) -> subprocess.CompletedProcess:
    """Run a command, capture combined output, raise CommandError on failure."""
    log.debug("$ %s", " ".join(str(c) for c in cmd))
    proc = subprocess.run(
        [str(c) for c in cmd],
        cwd=cwd,
        text=True,
        input=input_text,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        timeout=timeout,
    )
    if check and proc.returncode != 0:
        raise CommandError([str(c) for c in cmd], proc.returncode, proc.stdout)
    return proc


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text())
    except (OSError, ValueError):
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True, default=str) + "\n")


def slugify(text: str, max_len: int = 48) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return slug[:max_len].rstrip("-") or "task"


def render(template: str, **values: str) -> str:
    for key, value in values.items():
        template = template.replace("{{" + key + "}}", value)
    leftover = re.findall(r"\{\{[A-Z_]+\}\}", template)
    if leftover:
        raise ValueError(f"unrendered template keys: {leftover}")
    return template


def extract_block(text: str, tag: str) -> str | None:
    """Return the content of <tag>...</tag> (first occurrence), stripped of one fence."""
    match = re.search(rf"<{tag}>\s*(.*?)\s*</{tag}>", text, re.S)
    if not match:
        return None
    return strip_fence(match.group(1))


def strip_fence(text: str) -> str:
    text = text.strip("\n")
    fenced = re.fullmatch(r"\s*```[a-zA-Z0-9_+-]*\n(.*?)\n?```\s*", text, re.S)
    return fenced.group(1) if fenced else text


_FENCE = re.compile(r"```(?:python|py)?[ \t]*\n(.*?)\n?```", re.S)
_PATH_LINE = re.compile(r"[\w./-]+\.py:?")


def extract_code(text: str, tag: str) -> str | None:
    """Extract a Python module that the model was asked to wrap in <tag>.

    Models do not always follow the format exactly. Seen in practice:
      * a file-path line and a ```python fence inside the tag;
      * a tag holding only the file path, with the fenced code after it;
      * no tag at all, just a fenced block.
    """
    match = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.S)
    if match:
        body = match.group(1).strip("\n")
        fence = _FENCE.search(body)
        if fence:
            return fence.group(1)
        lines = body.strip().splitlines()
        if lines and _PATH_LINE.fullmatch(lines[0].strip()):
            rest = "\n".join(lines[1:]).strip("\n")
            if rest:
                return rest
            after = _FENCE.search(text, match.end())
            return after.group(1) if after else None
        return body
    fence = _FENCE.search(text)
    return fence.group(1) if fence else None


def extract_json(text: str) -> Any:
    """Parse the first ```json fenced block (or the whole text) as JSON."""
    match = re.search(r"```json\s*(.*?)```", text, re.S)
    payload = match.group(1) if match else text
    start = min((i for i in (payload.find("{"), payload.find("[")) if i >= 0), default=0)
    return json.loads(payload[start:].strip())


class Timer:
    def __enter__(self) -> "Timer":
        self.start = time.perf_counter()
        self.seconds = 0.0
        return self

    def __exit__(self, *exc: object) -> None:
        self.seconds = round(time.perf_counter() - self.start, 2)
