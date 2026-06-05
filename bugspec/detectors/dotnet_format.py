"""dotnet format detector (.NET)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FILE_LINE_RE = re.compile(
    r"(?P<file>\S+\.cs)\((?P<line>\d+),(?P<col>\d+)\):\s+(?:error|warning)",
)


class DotnetFormatDetector(FailureDetector):
    """Recognize `dotnet format --verify-no-changes` failures.

    Confidence: medium — the fixture set is based on the documented
    output format; .NET formatters vary slightly across SDK versions.
    """

    name = "dotnet-format"
    trigger_patterns = [
        r"dotnet\s+format",
        r"Formatted code file",
        r"--verify-no-changes",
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
        return ParsedFailure(
            detector_name=self.name,
            confidence="medium",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=log[:1500],
            rationale=(
                "`dotnet format --verify-no-changes` reports the listed "
                "C# files do not match the project's editorconfig style."
            ),
            suggested_fix_command="dotnet format",
            suggested_fix_rationale=(
                "Running `dotnet format` without `--verify-no-changes` "
                "rewrites the files to the project's editorconfig style."
            ),
        )
