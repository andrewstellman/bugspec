"""gofmt / goimports detector (Go)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


# `gofmt -l` prints one file path per line; `gofmt -d` prints unified diffs
# starting with `diff -u <file>.orig <file>`.
_FILE_RE = re.compile(r"^(?P<file>\S+\.go)$", re.MULTILINE)
_DIFF_RE = re.compile(r"^diff -u\s+(?P<file>\S+\.go)\.orig\s+\S+\.go", re.MULTILINE)


class GofmtDetector(FailureDetector):
    """Recognize gofmt / goimports failures."""

    name = "gofmt"
    trigger_patterns = [
        r"\bgofmt\b",
        r"\bgoimports\b",
        r"diff -u .+\.go\.orig",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _DIFF_RE.finditer(log):
            f = m.group("file")
            if f not in files:
                files.append(f)
        if not files:
            for m in _FILE_RE.finditer(log):
                f = m.group("file")
                if f not in files and not f.startswith("diff"):
                    files.append(f)
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files[:50],
            violation_excerpt=log[:1500],
            rationale=(
                "gofmt / goimports reports the listed Go files are not "
                "canonically formatted."
            ),
            suggested_fix_command="gofmt -w .",
            suggested_fix_rationale=(
                "`gofmt -w` rewrites every Go file in place to canonical "
                "format. Add `goimports -w .` if imports are also flagged."
            ),
        )
