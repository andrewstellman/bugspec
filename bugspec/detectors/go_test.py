"""go test failure detector (Go)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FAIL_RE = re.compile(r"--- FAIL: (?P<test>\S+)\s+\(.*\)")
_FAIL_FILE_RE = re.compile(r"\s+(?P<file>\S+\.go):(?P<line>\d+):")
_PKG_FAIL_RE = re.compile(r"^FAIL\s+(?P<pkg>\S+)\s+", re.MULTILINE)


class GoTestDetector(FailureDetector):
    """Recognize `go test` failures."""

    name = "go-test"
    trigger_patterns = [
        r"^--- FAIL:",
        r"^FAIL\s+\S+\s+",
        r"^FAIL$",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        line_ranges: list[tuple[int, int]] = []
        for m in _FAIL_FILE_RE.finditer(log):
            f = m.group("file")
            ln = int(m.group("line"))
            if f not in files:
                files.append(f)
            line_ranges.append((ln, ln))
        idx = log.find("--- FAIL")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 50) : idx + 2000]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "`go test` reports one or more failing tests in the listed "
                "files."
            ),
            suggested_fix_command=(
                "go test {package} -run {test_name} -v"
            ),
            suggested_fix_rationale=(
                "Re-run the failing tests with `-v` and inspect the t.Errorf "
                "output to decide whether the fix or an adjacent test needs "
                "updating."
            ),
        )
