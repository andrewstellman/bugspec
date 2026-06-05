"""cargo fmt detector (Rust)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_DIFF_RE = re.compile(
    r"Diff in (?P<file>\S+\.rs) at line (?P<line>\d+)",
)


class CargoFmtDetector(FailureDetector):
    """Recognize `cargo fmt --check` failures."""

    name = "cargo-fmt"
    trigger_patterns = [
        r"cargo\s+fmt",
        r"Diff in .+\.rs at line",
        r"rustfmt\b",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        line_ranges: list[tuple[int, int]] = []
        for m in _DIFF_RE.finditer(log):
            f = m.group("file")
            ln = int(m.group("line"))
            if f not in files:
                files.append(f)
            line_ranges.append((ln, ln))
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=log[:1500],
            rationale=(
                "`cargo fmt --check` reports the listed Rust files do not "
                "match rustfmt canonical format."
            ),
            suggested_fix_command="cargo fmt",
            suggested_fix_rationale=(
                "`cargo fmt` without `--check` rewrites every file in "
                "place to rustfmt canonical format."
            ),
        )
