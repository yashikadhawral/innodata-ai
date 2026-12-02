"""Feature-category taxonomy used to force *substantive* variation between tasks.

Each generated task comes from a different category, so tasks differ in the
subsystem they touch, the behaviour they add and how they are observed by tests
(parsing vs. rendering vs. validation vs. dispatch vs. tooling ...). A seeded
shuffle decides the order, so runs are repeatable and different seeds explore
different parts of the codebase.
"""

from __future__ import annotations

import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Category:
    key: str
    title: str
    description: str
    files: tuple[str, ...]
    observed_via: str


CLICK_CATEGORIES: tuple[Category, ...] = (
    Category(
        "param-types", "New or extended parameter type",
        "Add a new click.ParamType (or new options on an existing type) that parses, "
        "normalises and validates a specific kind of value.",
        ("src/click/types.py", "src/click/__init__.py"),
        "converted values and BadParameter messages",
    ),
    Category(
        "option-behaviour", "Option / argument value handling",
        "New keyword arguments or behaviour on click.Option / click.Argument / "
        "click.Parameter that change how values are collected, counted, split, "
        "transformed or defaulted.",
        ("src/click/core.py", "src/click/decorators.py"),
        "values received by the command callback",
    ),
    Category(
        "help-output", "Help page rendering",
        "Change or extend how help pages, usage lines, option tables, sections or "
        "epilogs are rendered.",
        ("src/click/core.py", "src/click/formatting.py"),
        "the text of --help output",
    ),
    Category(
        "env-defaults", "Environment variables and default sources",
        "How values are read from environment variables, default_map or other "
        "default sources, and how that source is exposed to the application.",
        ("src/click/core.py",),
        "values/sources observed under different environments",
    ),
    Category(
        "constraints", "Cross-parameter validation rules",
        "Declarative relationships between parameters (mutually exclusive, "
        "co-required, conditional requirements ...) validated with clear errors.",
        ("src/click/core.py", "src/click/decorators.py", "src/click/exceptions.py"),
        "exit codes and usage-error messages",
    ),
    Category(
        "command-dispatch", "Groups and sub-command dispatch",
        "How groups resolve, list, alias, hide, order or chain sub-commands.",
        ("src/click/core.py", "src/click/decorators.py"),
        "which sub-command runs and how groups list commands",
    ),
    Category(
        "testing-utilities", "CliRunner testing utilities",
        "New capabilities of click.testing.CliRunner / Result that make CLIs "
        "easier to test.",
        ("src/click/testing.py",),
        "attributes and behaviour of CliRunner / Result",
    ),
    Category(
        "terminal-ui", "Terminal UI helpers",
        "Behaviour of prompt, confirm, style/secho, echo, progress bars and related "
        "helpers (testable through CliRunner input/output).",
        ("src/click/termui.py", "src/click/utils.py"),
        "interactive input/output transcripts",
    ),
    Category(
        "shell-completion", "Shell completion",
        "Completion candidates and completion behaviour for parameters and commands.",
        ("src/click/shell_completion.py", "src/click/types.py", "src/click/core.py"),
        "completion items returned for partial input",
    ),
)


def category_order(seed: int) -> list[Category]:
    order = list(CLICK_CATEGORIES)
    random.Random(seed).shuffle(order)
    return order


def by_key(key: str) -> Category:
    for category in CLICK_CATEGORIES:
        if category.key == key:
            return category
    raise KeyError(key)
