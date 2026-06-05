"""Ruff detector (Python)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_RULE_RE = re.compile(
    r"(?P<file>\S+\.py):(?P<line>\d+):(?P<col>\d+):\s+(?P<code>[A-Z]+\d+)\s+",
)


class RuffDetector(FailureDetector):
    """Recognize ruff check failures."""

    name = "ruff"
    trigger_patterns = [
        r"Found \d+ errors?",
        r"ruff\s+check",
        r"\[\*\]\s+\d+\s+(?:fixable)",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        line_ranges: list[tuple[int, int]] = []
        for m in _RULE_RE.finditer(log):
            f = m.group("file")
            ln = int(m.group("line"))
            if f not in files:
                files.append(f)
            line_ranges.append((ln, ln))
        idx = log.find("Found")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 800) : idx + 400]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "Ruff reports lint violations in the listed Python files."
            ),
            suggested_fix_command=(
                "ruff check --fix .  # auto-fix the safe violations"
            ),
            suggested_fix_rationale=(
                "`ruff check --fix` rewrites for any rule with a registered "
                "auto-fix; remaining violations need manual edits."
            ),
        )
