"""Deterministic quality gates that run before the LLM review.

Execution-based checks prove that the spec, tests and solution agree; they do not
prove that the spec is *definite* or that the solution keeps the public API
backward compatible. These two checks catch the most common LLM failure modes
seen in real runs and feed them into the repair loop like any other problem:

* hedged specifications ("alternatively, or in addition ...", "(or a subclass)"):
  the agent would have to guess which variant the hidden tests expect;
* signature changes that reorder existing positional parameters (a new keyword
  inserted in the middle of `Parameter.__init__`), which silently break callers.
"""

from __future__ import annotations

import ast
import re

# Phrases that offer the implementer a choice instead of stating one behaviour.
_HEDGES = [
    r"\balternatively\b",
    r"\bor in addition\b",
    r"\bor both\b",
    r"\bif appropriate\b",
    r"\bor similar\b",
    r"\bor equivalent\b",
    r"\(or [^)]*\s[^)]*\)",  # "(or a subclass/instance)"; a bare "(or `None`)" is fine
]
_HEDGE_RE = re.compile("|".join(_HEDGES), re.I)
_PLAIN_HEDGE_RE = re.compile("|".join(_HEDGES[:-1]), re.I)


def _is_conditional_fallback(aside: str) -> bool:
    """`(or parameter names if flags are omitted)` states a rule, not a choice."""
    return (aside.startswith("(") and re.search(r"\bif\b", aside, re.I) is not None
            and not _PLAIN_HEDGE_RE.search(aside))


def _prose(markdown: str) -> str:
    """Instruction text without fenced code blocks (examples may contain anything)."""
    return re.sub(r"```.*?```", "", markdown, flags=re.S)


def spec_hedges(instruction: str) -> list[str]:
    return [m.group(0) for m in _HEDGE_RE.finditer(_prose(instruction))
            if not _is_conditional_fallback(m.group(0))]


def _positional_signatures(source: str) -> dict[str, list[str]]:
    sigs: dict[str, list[str]] = {}

    def visit(node: ast.AST, prefix: str) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.")
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                args = child.args
                sigs[prefix + child.name] = [a.arg for a in (*args.posonlyargs, *args.args)]

    visit(ast.parse(source), "")
    return sigs


def api_compat_problems(originals: dict[str, str | None], patched: dict[str, str]) -> list[str]:
    problems = []
    for path, new_src in patched.items():
        old_src = originals.get(path)
        if not old_src:
            continue
        try:
            old, new = _positional_signatures(old_src), _positional_signatures(new_src)
        except SyntaxError:
            continue  # execution checks report syntax errors
        for name, old_params in old.items():
            new_params = new.get(name)
            if new_params is not None and new_params[: len(old_params)] != old_params:
                problems.append(
                    f"Backward compatibility: {path}::{name} changes the order of existing "
                    f"positional parameters ({', '.join(old_params)} -> {', '.join(new_params)}). "
                    "Add new parameters after the existing ones or make them keyword-only, so "
                    "existing positional callers keep working."
                )
    return problems


def quality_problems(instruction: str, originals: dict[str, str | None],
                     patched: dict[str, str]) -> list[str]:
    problems = []
    hedges = spec_hedges(instruction)
    if hedges:
        quoted = "; ".join(f"'{h}'" for h in dict.fromkeys(hedges))
        problems.append(
            f"Ambiguous specification: it offers alternatives instead of one required "
            f"behaviour ({quoted}). Rewrite the <instruction> so every requirement states "
            "exactly one behaviour (one API shape, one exception type, one message), "
            "matching what the tests check and the reference solution does."
        )
    return problems + api_compat_problems(originals, patched)
