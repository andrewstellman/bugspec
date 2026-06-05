"""Black detector (Python)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_WOULD_REFORMAT_RE = re.compile(r"would reformat (?P<file>\S+\.py)")


class BlackDetector(FailureDetector):
    """Recognize `black --check` failures."""

    name = "black"
    trigger_patterns = [
        r"would reformat",
        r"Oh no!.*black",
        r"black\s+--check",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _WOULD_REFORMAT_RE.finditer(log):
            f = m.group("file")
            if f not in files:
                files.append(f)
        idx = log.find("would reformat")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 60) : idx + 1500]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "Black reports the listed Python files would be reformatted "
                "(they don't match its canonical style)."
            ),
            suggested_fix_command="black .",
            suggested_fix_rationale=(
                "`black <dir>` rewrites every file in place to Black's "
                "canonical style. Safe for formatting-only changes."
            ),
        )
