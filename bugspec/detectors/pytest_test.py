"""pytest test-failure detector (Python)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FAILED_RE = re.compile(
    r"FAILED\s+(?P<file>\S+\.py)(?:::(?P<test>\S+))?",
)


class PytestTestDetector(FailureDetector):
    """Recognize pytest test-failure short summaries."""

    name = "pytest-test"
    trigger_patterns = [
        r"=+ FAILURES =+",
        r"=+ short test summary info =+",
        r"^FAILED\s+\S+::",
        r"\b\d+ failed\b",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _FAILED_RE.finditer(log):
            f = m.group("file")
            if f and f not in files:
                files.append(f)
        idx = log.find("= FAILURES =")
        if idx == -1:
            idx = log.find("short test summary")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 50) : idx + 2500]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "pytest reports one or more failing tests in the listed "
                "files."
            ),
            suggested_fix_command=(
                "pytest {test_path} -v  # re-run locally + inspect tracebacks"
            ),
            suggested_fix_rationale=(
                "Re-run locally with `-v` (and optionally `--pdb`) to see "
                "the full traceback. Decide whether the fix is wrong or "
                "an adjacent test needs updating."
            ),
        )
