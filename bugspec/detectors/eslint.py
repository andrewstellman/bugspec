"""ESLint detector (JS/TS)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FILE_RE = re.compile(r"^(?P<file>(?:\./|/)?\S+\.(?:js|jsx|ts|tsx))$", re.MULTILINE)
_LINE_RE = re.compile(
    r"^\s*(?P<line>\d+):(?P<col>\d+)\s+(?:error|warning)\s+(?P<msg>.+?)\s{2,}",
    re.MULTILINE,
)


class ESLintDetector(FailureDetector):
    """Recognize ESLint failures (eslint <files> exit nonzero)."""

    name = "eslint"
    trigger_patterns = [
        r"\bproblems?\s+\(\d+\s+errors?,\s+\d+\s+warnings?\)",
        r"eslint\s+(?:--|src|\.)",
        r"\bRule\s+'[^']+'\s+is",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        files: list[str] = []
        for m in _FILE_RE.finditer(log):
            f = m.group("file").lstrip("./")
            if f not in files:
                files.append(f)
        line_ranges: list[tuple[int, int]] = []
        for m in _LINE_RE.finditer(log):
            ln = int(m.group("line"))
            line_ranges.append((ln, ln))
        idx = log.find("problems")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 400) : idx + 800]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=files,
            line_ranges=line_ranges,
            violation_excerpt=excerpt.strip(),
            rationale=(
                "ESLint reports rule violations in the listed files. "
                "Some rules are auto-fixable; others require manual edits."
            ),
            suggested_fix_command=(
                "npx eslint --fix .  # auto-fix what's safe; review the rest"
            ),
            suggested_fix_rationale=(
                "`eslint --fix` auto-applies the fix for any rule with a "
                "registered fixer; remaining violations need manual edits."
            ),
        )
