"""Jest test-failure detector (JS/TS)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FAIL_RE = re.compile(r"FAIL\s+(?P<file>\S+\.(?:test|spec)\.(?:[jt]sx?))")


class JestTestDetector(FailureDetector):
    """Recognize Jest test failures."""

    name = "jest-test"
    trigger_patterns = [
        r"^FAIL\s+\S+\.(?:test|spec)\.",
        r"Tests:\s+\d+\s+failed",
        r"Test Suites:\s+\d+\s+failed",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _FAIL_RE.finditer(log):
            f = m.group("file")
            if f not in files:
                files.append(f)
        idx = log.find("FAIL ")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 50) : idx + 2000]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "Jest reports one or more failing tests in the listed "
                "spec files."
            ),
            suggested_fix_command=(
                'npx jest {test_path} -t "{test_name}" --verbose'
            ),
            suggested_fix_rationale=(
                "Re-run the failing tests with `--verbose` to see the "
                "expected/actual diffs, then decide whether the fix or "
                "an adjacent test needs updating."
            ),
        )
