"""Repository analysis: compact, LLM-friendly views of the starter repository."""

from __future__ import annotations

import ast
import re
from functools import cached_property

from .repo import RepoMirror

MAX_FILE_CHARS = 320_000  # ~80k tokens; core.py alone is ~130k chars


class RepoContext:
    def __init__(self, mirror: RepoMirror):
        self.mirror = mirror
        self.spec = mirror.spec

    @cached_property
    def source_files(self) -> list[str]:
        return [f for f in self.mirror.list_files(self.spec.package_dir) if f.endswith(".py")]

    def file(self, rel: str) -> str:
        return self.mirror.show(rel) or ""

    @cached_property
    def public_api(self) -> list[str]:
        init = self.file(f"{self.spec.package_dir}/__init__.py")
        return sorted(set(re.findall(r"import (\w+) as \1", init)))

    def outline(self, rel: str) -> str:
        """Classes/functions with signatures and first docstring line."""
        try:
            tree = ast.parse(self.file(rel))
        except SyntaxError:
            return ""
        lines: list[str] = [f"# {rel}"]

        def doc(node: ast.AST) -> str:
            text = ast.get_docstring(node) or ""
            first = text.strip().splitlines()[0] if text.strip() else ""
            return f"  # {first[:100]}" if first else ""

        def sig(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> str:
            return f"def {fn.name}({ast.unparse(fn.args)})"

        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                bases = ", ".join(ast.unparse(b) for b in node.bases)
                lines.append(f"class {node.name}({bases}):{doc(node)}")
                for item in node.body:
                    if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)):
                        if item.name.startswith("__") and item.name not in ("__init__", "__call__"):
                            continue
                        lines.append(f"    {sig(item)}{doc(item)}")
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                lines.append(f"{sig(node)}{doc(node)}")
        return "\n".join(lines)

    def outlines(self, files: list[str] | None = None) -> str:
        return "\n\n".join(self.outline(f) for f in (files or self.source_files))

    def full_files(self, files: list[str]) -> str:
        parts, total = [], 0
        for rel in files:
            text = self.file(rel)
            if not text:
                continue
            if total + len(text) > MAX_FILE_CHARS:
                parts.append(f'<file path="{rel}">\n[omitted for length - outline only]\n'
                             f"{self.outline(rel)}\n</file>")
                continue
            total += len(text)
            parts.append(f'<file path="{rel}">\n{text}</file>')
        return "\n\n".join(parts)

    @cached_property
    def changelog_head(self) -> str:
        text = self.file("CHANGES.md")
        sections = re.split(r"\n(?=## Version )", text)
        return "\n".join(sections[:4])[:12000]

    @cached_property
    def test_conventions(self) -> str:
        conftest = self.file(f"{self.spec.tests_dir}/conftest.py")
        sample = "\n".join(self.file(f"{self.spec.tests_dir}/test_options.py").splitlines()[:80])
        return (
            f"tests/conftest.py:\n```python\n{conftest}\n```\n\n"
            f"Excerpt of tests/test_options.py:\n```python\n{sample}\n```"
        )

    def resolve_files(self, wanted: list[str]) -> list[str]:
        """Keep only real source files; fall back to the main module set."""
        files = [f for f in wanted if f in self.source_files]
        init = f"{self.spec.package_dir}/__init__.py"
        if init not in files:
            files.append(init)
        return files
