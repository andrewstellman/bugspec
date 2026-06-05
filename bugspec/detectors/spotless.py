"""Spotless / google-java-format detector (Java / Maven + Gradle)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


# Spotless emits paths via a few different shapes:
#   "Step 'google-java-format' found problem in '<path>'" (Gradle)
#   "The following files had format violations:\n      <path>" (Maven, with
#       optional leading [ERROR] in batch mode)
#   "[ERROR]     <path>" — a stand-alone bracketed file path inside the
#       Spotless failure block on Maven.
_FILE_RE = re.compile(
    r"(?:"
    r"Step '[^']+' found problem in '(?P<f1>[^']+)'"
    r"|The following files? (?:had|have) format violations:\s*\n\s+(?P<f2>\S+)"
    r"|^\[ERROR\]\s{2,}(?P<f3>\S+\.(?:java|kt|scala|xml))$"
    r")",
    re.MULTILINE,
)


class SpotlessDetector(FailureDetector):
    """Recognize Spotless Maven plugin / Gradle plugin failures."""

    name = "spotless"
    trigger_patterns = [
        r"spotless-maven-plugin",
        r"spotlessCheck",
        r"Spotless\b.*\bformat",
        r"google-java-format",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _FILE_RE.finditer(log):
            f = m.group("f1") or m.group("f2") or m.group("f3")
            if f and f not in files:
                files.append(f)
        # Grab the BUILD FAILURE / spotless diff excerpt — a 30-line window.
        excerpt = ""
        for marker in (
            "spotless-maven-plugin",
            "Spotless check",
            "spotlessCheck",
            "format violations",
        ):
            idx = log.find(marker)
            if idx != -1:
                start = max(0, idx - 100)
                excerpt = log[start : idx + 1500]
                break
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "Spotless reports the file(s) do not match the project's "
                "configured formatter (commonly google-java-format)."
            ),
            suggested_fix_command="mvn -pl {module} spotless:apply",
            suggested_fix_rationale=(
                "Spotless's `apply` goal auto-formats the offending files "
                "in place per the project's google-java-format config."
            ),
        )
