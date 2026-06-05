"""RuboCop detector (Ruby)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_OFFENSE_RE = re.compile(
    r"(?P<file>\S+\.rb):(?P<line>\d+):(?P<col>\d+):\s+[CWE]:",
)


class RubocopDetector(FailureDetector):
    """Recognize RuboCop failures."""

    name = "rubocop"
    trigger_patterns = [
        r"\d+\s+files?\s+inspected,\s+\d+\s+offenses?\s+detected",
        r"\bRuboCop\b",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        line_ranges: list[tuple[int, int]] = []
        for m in _OFFENSE_RE.finditer(log):
            f = m.group("file")
            ln = int(m.group("line"))
            if f not in files:
                files.append(f)
            line_ranges.append((ln, ln))
        excerpt_lines = [
            line for line in log.splitlines()
            if _OFFENSE_RE.search(line) or "offenses detected" in line
        ][:80]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt="\n".join(excerpt_lines),
            rationale=(
                "RuboCop reports cop offenses (style / lint / convention) "
                "in the listed Ruby files."
            ),
            suggested_fix_command=(
                "bundle exec rubocop -a  # auto-correct safe offenses"
            ),
            suggested_fix_rationale=(
                "`rubocop -a` auto-corrects the offenses RuboCop marks as "
                "safe; `-A` enables unsafe auto-corrections too — review "
                "the diff carefully."
            ),
        )
