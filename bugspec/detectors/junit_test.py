"""JUnit / Maven Surefire test-failure detector (Java)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FAILED_TEST_RE = re.compile(
    r"\[ERROR\]\s+(?P<cls>[\w.]+)\.(?P<method>\w+)(?:\([^)]*\))?\s+",
)
_TESTS_RUN_RE = re.compile(
    r"Tests run:\s+\d+,\s+Failures:\s+\d+,\s+Errors:\s+\d+",
)


class JUnitTestDetector(FailureDetector):
    """Recognize Maven Surefire / JUnit test failure summaries."""

    name = "junit-test"
    trigger_patterns = [
        r"Tests run:\s+\d+,\s+Failures:\s+[1-9]",
        r"Tests run:\s+\d+,\s+Failures:\s+\d+,\s+Errors:\s+[1-9]",
        r"\[ERROR\]\s+Failures:",
        r"\[ERROR\]\s+Errors:",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        failed_classes: list[str] = []
        for m in _FAILED_TEST_RE.finditer(log):
            cls = m.group("cls")
            if cls and cls not in failed_classes:
                failed_classes.append(cls)
        idx = log.find("Failures:")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 200) : idx + 2000]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=[
                cls.replace(".", "/") + ".java" for cls in failed_classes
            ],
            violation_excerpt=excerpt.strip(),
            rationale=(
                "JUnit reports one or more test failures (the bug fix or "
                "the regression test may need adjustment, OR an adjacent "
                "test regressed)."
            ),
            suggested_fix_command=(
                "mvn -pl {module} test -Dtest={test_class}  # re-run locally"
            ),
            suggested_fix_rationale=(
                "Re-run the failing tests locally and inspect the assertion "
                "failure or stack trace to decide whether the fix is wrong "
                "or whether an existing test depended on the buggy behavior."
            ),
        )
