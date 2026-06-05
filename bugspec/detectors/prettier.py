"""Prettier detector (JS/TS/CSS/etc.)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FILE_RE = re.compile(r"\[(?:warn|error)\]\s+(?P<file>\S+\.[a-zA-Z]+)")


class PrettierDetector(FailureDetector):
    """Recognize prettier --check failures."""

    name = "prettier"
    trigger_patterns = [
        r"Code style issues found in",
        r"prettier\s+--check",
        r"Forgot to run Prettier",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _FILE_RE.finditer(log):
            f = m.group("file")
            if f not in files:
                files.append(f)
        idx = log.find("Code style issues")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 80) : idx + 1500]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "Prettier reports formatting violations in the listed "
                "file(s); the project enforces `prettier --check` in CI."
            ),
            suggested_fix_command="npx prettier --write .",
            suggested_fix_rationale=(
                "`prettier --write` rewrites every file to the project's "
                "configured Prettier style; safe for formatting-only fixes."
            ),
        )
