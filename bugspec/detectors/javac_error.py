"""javac compile-error detector (Java)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_ERROR_RE = re.compile(
    r"(?P<file>\S+\.java):(?P<line>\d+):\s+(?:error|warning):",
)


class JavacErrorDetector(FailureDetector):
    """Recognize javac compile errors (with or without -Werror)."""

    name = "javac-error"
    # Triggers anchor on javac-specific markers — a bare "1 error" line
    # is too permissive (it matches ruff's "Found 1 error" too), so we
    # require either a `.java:<line>:` location, the Maven COMPILATION
    # ERROR banner, or the Gradle `Task :compileJava FAILED` task line.
    trigger_patterns = [
        r"\.java:\d+:\s+error:",
        r"COMPILATION ERROR",
        r"compileJava\s+FAILED",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        line_ranges: list[tuple[int, int]] = []
        for m in _ERROR_RE.finditer(log):
            f = m.group("file")
            ln = int(m.group("line"))
            if f not in files:
                files.append(f)
            line_ranges.append((ln, ln))
        idx = log.find("COMPILATION ERROR")
        if idx == -1:
            idx = log.find("error:")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 100) : idx + 1500]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "javac reports compile errors in the listed Java files."
            ),
            suggested_fix_command=(
                "mvn -pl {module} compile  # reproduce locally + read the "
                "error"
            ),
            suggested_fix_rationale=(
                "Compile errors are not auto-fixable — read the javac "
                "message and edit the source. Common causes: missing "
                "import, wrong type, missing override."
            ),
        )
