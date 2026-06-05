"""Checkstyle detector (Java)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FILE_LINE_RE = re.compile(
    r"\[(?:ERROR|WARN)\]\s+(?P<file>[^:\s]+\.java):(?P<line>\d+)(?::(?P<col>\d+))?"
)


class CheckstyleDetector(FailureDetector):
    """Recognize Checkstyle Maven / Gradle plugin failures."""

    name = "checkstyle"
    trigger_patterns = [
        r"maven-checkstyle-plugin",
        r"Checkstyle\b.*\b(?:errors|violations)",
        r"checkstyleMain",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        line_ranges: list[tuple[int, int]] = []
        for m in _FILE_LINE_RE.finditer(log):
            f = m.group("file")
            ln = int(m.group("line"))
            if f not in files:
                files.append(f)
            line_ranges.append((ln, ln))
        idx = log.find("Checkstyle")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 100) : idx + 1500]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "Checkstyle reports rule violations (style or convention) "
                "in the listed source file(s) and line(s)."
            ),
            suggested_fix_command=(
                "mvn -pl {module} checkstyle:check  # inspect, then edit "
                "the offending lines"
            ),
            suggested_fix_rationale=(
                "Checkstyle has no auto-fix mode — read each violation and "
                "edit the source per the project's checkstyle.xml rules."
            ),
        )
