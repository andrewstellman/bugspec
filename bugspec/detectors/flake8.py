"""flake8 detector (Python)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_RULE_RE = re.compile(
    r"(?P<file>\S+\.py):(?P<line>\d+):(?P<col>\d+):\s+(?P<code>[EWF]\d+)\b",
)


class Flake8Detector(FailureDetector):
    """Recognize flake8 failures."""

    name = "flake8"
    trigger_patterns = [
        r"\bflake8\b",
        r":\d+:\d+:\s+(?:E\d+|W\d+|F\d+)\b",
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
        excerpt_lines = [
            line for line in log.splitlines() if _RULE_RE.search(line)
        ][:60]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt="\n".join(excerpt_lines),
            rationale=(
                "flake8 reports style/lint violations in the listed Python "
                "files."
            ),
            suggested_fix_command=(
                "flake8 .  # then edit each reported line"
            ),
            suggested_fix_rationale=(
                "flake8 has no auto-fix mode — each violation must be "
                "addressed manually (or switch to ruff for auto-fixable "
                "subset)."
            ),
        )
