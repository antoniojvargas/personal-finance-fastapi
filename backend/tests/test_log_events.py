"""AST guard ensuring every structured log call uses a unique, stable snake_case event."""

from __future__ import annotations

import ast
import re
from collections import defaultdict
from pathlib import Path

_LOG_LEVELS = frozenset({"debug", "info", "warning", "warn", "error", "exception", "critical"})
_EVENT_NAME_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_SRC_ROOT = Path(__file__).parent.parent / "src" / "finance"


def _collect_log_events() -> tuple[dict[str, list[str]], list[str]]:
    events: dict[str, list[str]] = defaultdict(list)
    non_literal: list[str] = []

    for path in sorted(_SRC_ROOT.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        rel = path.relative_to(_SRC_ROOT)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in _LOG_LEVELS
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "logger"
                and node.args
            ):
                first_arg = node.args[0]
                loc = f"{rel}:{node.lineno}"
                if isinstance(first_arg, ast.Constant) and isinstance(first_arg.value, str):
                    events[first_arg.value].append(loc)
                else:
                    non_literal.append(f"{loc} -> {ast.unparse(first_arg)}")

    return events, non_literal


def test_log_events_are_static_snake_case_and_unique() -> None:
    events, non_literal = _collect_log_events()
    assert events, "Expected to find logger calls in backend/src/finance"
    assert not non_literal, f"Log calls must use static string literal events: {non_literal}"

    invalid = {
        name: locs for name, locs in sorted(events.items()) if not _EVENT_NAME_RE.match(name)
    }
    assert not invalid, f"Log events must be stable snake_case identifiers: {invalid}"

    duplicates = {name: locs for name, locs in sorted(events.items()) if len(locs) > 1}
    assert not duplicates, f"Duplicate log event names found: {duplicates}"
