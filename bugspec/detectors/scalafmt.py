"""Scalafmt detector (Scala)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FILE_RE = re.compile(r"(?:\[error\]\s+|--- )(?P<file>\S+\.scala)\b")


class ScalafmtDetector(FailureDetector):
    """Recognize scalafmt --check failures."""

    name = "scalafmt"
    trigger_patterns = [
        r"scalafmt",
        r"scalafmtCheck",
        r"scalafmt --check",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _FILE_RE.finditer(log):
            f = m.group("file")
            if f not in files:
                files.append(f)
        return ParsedFailure(
            detector_name=self.name,
            confidence="medium",
            file_paths=files,
            violation_excerpt=log[:1500],
            rationale=(
                "Scalafmt reports the listed Scala files don't match the "
                "project's .scalafmt.conf style."
            ),
            suggested_fix_command="scalafmt  # or: sbt scalafmtAll",
            suggested_fix_rationale=(
                "Running `scalafmt` (or the sbt scalafmtAll task) rewrites "
                "the files in place to the project's configured style."
            ),
        )
