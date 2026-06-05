"""xUnit / NUnit / MSTest test-failure detector (.NET).

Confidence: medium — fixture set is derived from documented `dotnet test`
console-logger output across xunit / nunit / mstest. Real-world output
varies slightly across SDK versions.
"""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FAIL_RE = re.compile(r"\[FAIL\]\s+(?P<test>\S+)")
_FAILED_RE = re.compile(r"Failed\s+(?P<test>\S+(?:\.\S+)+)")


class XUnitTestDetector(FailureDetector):
    """Recognize `dotnet test` failures (xunit / nunit / mstest)."""

    name = "xunit-test"
    trigger_patterns = [
        r"Failed!\s+-\s+Failed:\s+[1-9]",
        r"\[FAIL\]\s+\S+",
        r"Tests Failed:\s+[1-9]",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        failed_tests: list[str] = []
        for pat in (_FAIL_RE, _FAILED_RE):
            for m in pat.finditer(log):
                t = m.group("test")
                if t and t not in failed_tests:
                    failed_tests.append(t)
        return ParsedFailure(
            detector_name=self.name,
            confidence="medium",
            file_paths=[],
            violation_excerpt=log[:1500],
            rationale=(
                "`dotnet test` reports one or more failing tests in the "
                "listed test names."
            ),
            suggested_fix_command=(
                'dotnet test {project} --filter '
                '"FullyQualifiedName~{test_class}"'
            ),
            suggested_fix_rationale=(
                "Re-run the failing tests with the --filter narrowed to "
                "the specific class and inspect the assertion output."
            ),
        )
