"""Search/replace edit format used for reference solutions.

LLM-written unified diffs are brittle, so solutions are expressed as exact
search/replace blocks that are applied to a git worktree; the real patch is then
produced by ``git diff``.

    <edit path="src/click/types.py">
    <<<<<<< SEARCH
    exact existing text
    =======
    replacement text
    >>>>>>> REPLACE
    </edit>

    <newfile path="src/click/_new_module.py">
    full file content
    </newfile>
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

EDIT_RE = re.compile(r'<edit path="([^"]+)">\s*\n(.*?)</edit>', re.S)
NEWFILE_RE = re.compile(r'<newfile path="([^"]+)">\s*\n(.*?)</newfile>', re.S)
BLOCK_RE = re.compile(
    r"<<<<<<< SEARCH\n(.*?)\n?=======\n(.*?)\n?>>>>>>> REPLACE", re.S
)


class EditError(ValueError):
    pass


@dataclass
class Replace:
    path: str
    search: str
    replace: str


@dataclass
class NewFile:
    path: str
    content: str


def parse_edits(text: str) -> list[Replace | NewFile]:
    ops: list[Replace | NewFile] = []
    for path, body in EDIT_RE.findall(text):
        blocks = BLOCK_RE.findall(body)
        if not blocks:
            raise EditError(f"<edit path={path!r}> contains no SEARCH/REPLACE block")
        ops.extend(Replace(path.strip(), s, r) for s, r in blocks)
    for path, body in NEWFILE_RE.findall(text):
        ops.append(NewFile(path.strip(), body.rstrip("\n") + "\n"))
    return ops


def _safe_path(root: Path, rel: str) -> Path:
    target = (root / rel).resolve()
    if not str(target).startswith(str(root.resolve())):
        raise EditError(f"path escapes repository: {rel}")
    if rel.startswith("tests/") or "/tests/" in rel:
        raise EditError(f"reference solutions must not touch the test-suite: {rel}")
    return target


def _locate(content: str, search: str) -> tuple[int, int]:
    """Find `search` exactly once; fall back to a trailing-whitespace-insensitive match."""
    count = content.count(search)
    if count == 1:
        start = content.index(search)
        return start, start + len(search)
    if count > 1:
        raise EditError(f"SEARCH text occurs {count} times; add more context:\n{search[:300]}")
    # Fallback: compare line-by-line ignoring trailing whitespace.
    lines = content.splitlines(keepends=True)
    wanted = [line.rstrip() for line in search.splitlines()]
    if not wanted:
        raise EditError("empty SEARCH block")
    hits = []
    for i in range(len(lines) - len(wanted) + 1):
        if [line.rstrip() for line in lines[i : i + len(wanted)]] == wanted:
            hits.append(i)
    if len(hits) != 1:
        raise EditError(
            f"SEARCH text not found exactly once (found {len(hits)}):\n{search[:400]}"
        )
    start = sum(len(line) for line in lines[: hits[0]])
    end = start + sum(len(line) for line in lines[hits[0] : hits[0] + len(wanted)])
    return start, end


def apply_edits(root: Path, ops: list[Replace | NewFile]) -> list[str]:
    """Apply edits under `root`; return the list of touched relative paths."""
    touched: list[str] = []
    for op in ops:
        target = _safe_path(root, op.path)
        if isinstance(op, NewFile):
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(op.content)
        else:
            if not target.exists():
                raise EditError(f"file does not exist: {op.path}")
            content = target.read_text()
            start, end = _locate(content, op.search)
            replacement = op.replace
            if content[start:end].endswith("\n") and not replacement.endswith("\n"):
                replacement += "\n"
            target.write_text(content[:start] + replacement + content[end:])
        if op.path not in touched:
            touched.append(op.path)
    return touched
