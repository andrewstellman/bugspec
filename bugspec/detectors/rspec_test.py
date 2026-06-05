"""RSpec test-failure detector (Ruby)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FILE_LINE_RE = re.compile(r"# (?P<file>\S+\.rb):(?P<line>\d+)\b")
_FAILURE_RE = re.compile(r"\d+ examples?,\s+(?P<f>\d+) failures?")


class RSpecTestDetector(FailureDetector):
    """Recognize RSpec failures."""

    name = "rspec-test"
    trigger_patterns = [
        r"\d+ examples?,\s+[1-9]\d* failures?",
        r"^Failures:$",
        r"\s+rspec\s+\./?",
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
        idx = log.find("Failures:")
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
                "RSpec reports failing examples in the listed spec files."
            ),
            suggested_fix_command=(
                'bundle exec rspec {test_path} -e "{test_name}"'
            ),
            suggested_fix_rationale=(
                "Re-run the failing examples locally and inspect the "
                "expectation failures."
            ),
        )
