"""Shared helpers for tests/detectors/test_<name>.py.

Each detector test verifies:
  (a) trigger matches both `<name>_failure_1.txt` and `<name>_failure_2.txt`
      via run_all_detectors
  (b) trigger does NOT match `<name>_unrelated.txt`
  (c) parsed.file_paths contains at least one expected path for failure_1
  (d) parsed.suggested_fix_command contains the expected runner identifier
"""

from __future__ import annotations

from pathlib import Path

from bugspec.detectors import (
    ALL_DETECTORS,
    FailureDetector,
    ParsedFailure,
    run_all_detectors,
)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "detectors"


def load_fixture(stem: str) -> str:
    """Return the contents of tests/fixtures/detectors/<stem>.txt."""
    path = FIXTURES_DIR / f"{stem}.txt"
    return path.read_text(encoding="utf-8")


def find_parsed(
    log: str, detector_name: str
) -> ParsedFailure | None:
    """Run the registry; return the ParsedFailure for `detector_name` or None."""
    for parsed in run_all_detectors(log):
        if parsed.detector_name == detector_name:
            return parsed
    return None


__all__ = [
    "ALL_DETECTORS",
    "FailureDetector",
    "ParsedFailure",
    "find_parsed",
    "load_fixture",
    "run_all_detectors",
]
