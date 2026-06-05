"""cargo test failure detector (Rust)."""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure


_FAILED_TEST_RE = re.compile(r"---- (?P<test>\S+) stdout ----")
_RESULT_RE = re.compile(r"test result: FAILED\.\s+\d+ passed; (?P<failed>\d+) failed")


class CargoTestDetector(FailureDetector):
    """Recognize `cargo test` failures."""

    name = "cargo-test"
    trigger_patterns = [
        r"test result: FAILED",
        r"---- \S+ stdout ----",
        r"^failures:$",
    ]

    def parse(self, log: str) -> ParsedFailure | None:
        failed_tests: list[str] = []
        for m in _FAILED_TEST_RE.finditer(log):
            t = m.group("test")
            if t and t not in failed_tests:
                failed_tests.append(t)
        idx = log.find("failures:")
        excerpt = ""
        if idx != -1:
            excerpt = log[max(0, idx - 100) : idx + 1500]
        return ParsedFailure(
            detector_name=self.name,
            confidence="high",
            file_paths=[],  # cargo test doesn't print file paths in summary
            violation_excerpt=excerpt.strip(),
            rationale=(
                "`cargo test` reports failing test(s). Test names are "
                "`<module_path>::<test_fn>`; map back to the source file "
                "by mod path."
            ),
            suggested_fix_command=(
                "cargo test --test {test_target} {test_name} -- --nocapture"
            ),
            suggested_fix_rationale=(
                "Re-run the failing tests with `--nocapture` to see "
                "println output and assertion details."
            ),
        )
