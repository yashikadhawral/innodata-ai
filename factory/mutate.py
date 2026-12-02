"""Mutation testing: do the feature tests detect deliberately broken solutions?

Mutants are generated with Python's `ast` module, *only on lines the reference
solution added or changed*, using classic operators:

    compare-flip   a < b  -> a >= b,  == -> !=,  in -> not in, ...
    boolop-swap    and <-> or
    not-drop       not x -> x
    if-negate      if c: -> if not c:
    const-bump     integer/float literal n -> n + 1
    return-none    return expr -> return None
    raise-drop     raise E(...) -> pass
    arith-swap     + <-> -,  * <-> /

Each mutant replaces one source file inside the task container; it is *killed*
when at least one FAIL_TO_PASS test fails.
"""

from __future__ import annotations

import ast
import random
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

from .docker_env import MUTATE_SCRIPT, TaskImage
from .util import read_json, write_json

CMP_FLIP = {
    ast.Lt: ast.GtE, ast.GtE: ast.Lt, ast.Gt: ast.LtE, ast.LtE: ast.Gt,
    ast.Eq: ast.NotEq, ast.NotEq: ast.Eq, ast.In: ast.NotIn, ast.NotIn: ast.In,
    ast.Is: ast.IsNot, ast.IsNot: ast.Is,
}
ARITH_SWAP = {ast.Add: ast.Sub, ast.Sub: ast.Add, ast.Mult: ast.Div, ast.Div: ast.Mult}


@dataclass
class Mutant:
    id: str
    path: str
    operator: str
    line: int
    source: str


def changed_lines(patch: str) -> dict[str, set[int]]:
    """Map file path -> set of line numbers added/changed by a unified diff."""
    result: dict[str, set[int]] = {}
    current: str | None = None
    line_no = 0
    for line in patch.splitlines():
        if line.startswith("+++ "):
            path = line[4:].strip()
            current = path[2:] if path.startswith("b/") else None
            if current:
                result.setdefault(current, set())
            continue
        hunk = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)(?:,(\d+))? @@", line)
        if hunk:
            line_no = int(hunk.group(1))
            continue
        if current is None or line.startswith("--- "):
            continue
        if line.startswith("+"):
            result[current].add(line_no)
            line_no += 1
        elif line.startswith(" "):
            line_no += 1
    return {k: v for k, v in result.items() if v and k.endswith(".py")}


class _Mutator(ast.NodeTransformer):
    """Counts candidate sites in a deterministic order and mutates the target one."""

    def __init__(self, lines: set[int], target: int = -1):
        self.lines = lines
        self.target = target
        self.count = 0
        self.applied: tuple[str, int] | None = None
        self._docstrings: set[int] = set()

    def _site(self, node: ast.AST, operator: str):
        if getattr(node, "lineno", None) not in self.lines:
            return False
        hit = self.count == self.target
        self.count += 1
        if hit:
            self.applied = (operator, node.lineno)
        return hit

    def visit_Compare(self, node: ast.Compare):
        self.generic_visit(node)
        if len(node.ops) == 1 and type(node.ops[0]) in CMP_FLIP and self._site(node, "compare-flip"):
            node.ops = [CMP_FLIP[type(node.ops[0])]()]
        return node

    def visit_BoolOp(self, node: ast.BoolOp):
        self.generic_visit(node)
        if self._site(node, "boolop-swap"):
            node.op = ast.Or() if isinstance(node.op, ast.And) else ast.And()
        return node

    def visit_UnaryOp(self, node: ast.UnaryOp):
        self.generic_visit(node)
        if isinstance(node.op, ast.Not) and self._site(node, "not-drop"):
            return node.operand
        return node

    def visit_If(self, node: ast.If):
        self.generic_visit(node)
        if self._site(node, "if-negate"):
            node.test = ast.UnaryOp(op=ast.Not(), operand=node.test)
        return node

    def visit_Constant(self, node: ast.Constant):
        value = node.value
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if self._site(node, "const-bump"):
                return ast.Constant(value=value + 1)
        return node

    def visit_Return(self, node: ast.Return):
        self.generic_visit(node)
        if node.value is not None and not (
            isinstance(node.value, ast.Constant) and node.value.value is None
        ) and self._site(node, "return-none"):
            node.value = ast.Constant(value=None)
        return node

    def visit_Raise(self, node: ast.Raise):
        self.generic_visit(node)
        if self._site(node, "raise-drop"):
            return ast.Pass()
        return node

    def visit_BinOp(self, node: ast.BinOp):
        self.generic_visit(node)
        if type(node.op) in ARITH_SWAP and self._site(node, "arith-swap"):
            node.op = ARITH_SWAP[type(node.op)]()
        return node


def generate_mutants(
    sources: dict[str, str], patch: str, limit: int, seed: int
) -> list[Mutant]:
    lines_by_file = changed_lines(patch)
    sites: list[tuple[str, int]] = []
    for path, lines in sorted(lines_by_file.items()):
        if path not in sources:
            continue
        counter = _Mutator(lines)
        counter.visit(ast.parse(sources[path]))
        sites.extend((path, i) for i in range(counter.count))

    rng = random.Random(seed)
    if len(sites) > limit:
        sites = sorted(rng.sample(sites, limit))

    mutants: list[Mutant] = []
    for path, index in sites:
        tree = ast.parse(sources[path])
        mutator = _Mutator(lines_by_file[path], target=index)
        tree = ast.fix_missing_locations(mutator.visit(tree))
        if mutator.applied is None:
            continue
        operator, line = mutator.applied
        try:
            code = ast.unparse(tree)
            compile(code, path, "exec")
        except (SyntaxError, ValueError):
            continue
        mutants.append(Mutant(f"m{len(mutants):02d}", path, operator, line, code + "\n"))
    return mutants


def run_mutation(image: TaskImage, task_dir: Path, mutants: list[Mutant]) -> dict:
    if not mutants:
        return {"total": 0, "killed": 0, "score": None, "survivors": []}
    with tempfile.TemporaryDirectory(prefix="ctf-mutants-") as tmp:
        root = Path(tmp)
        manifest = []
        for m in mutants:
            name = f"{m.id}.py"
            (root / name).write_text(m.source)
            manifest.append({"id": m.id, "path": m.path, "operator": m.operator,
                             "line": m.line, "file": name})
        write_json(root / "manifest.json", manifest)
        _, logs = image.probe(
            MUTATE_SCRIPT,
            tests_dir=task_dir / "tests",
            solution_dir=task_dir / "solution",
            extra={"/mutants": root},
        )
    results = read_json(logs / "mutation.json", []) or []
    killed = sum(1 for r in results if r.get("killed"))
    return {
        "total": len(results),
        "killed": killed,
        "score": round(killed / len(results), 3) if results else None,
        "by_operator": _by_operator(results),
        "survivors": [
            {k: r[k] for k in ("id", "path", "operator", "line")}
            for r in results if not r.get("killed")
        ],
    }


def _by_operator(results: list[dict]) -> dict[str, str]:
    stats: dict[str, list[int]] = {}
    for r in results:
        bucket = stats.setdefault(r["operator"], [0, 0])
        bucket[0] += bool(r.get("killed"))
        bucket[1] += 1
    return {op: f"{k}/{n}" for op, (k, n) in sorted(stats.items())}
