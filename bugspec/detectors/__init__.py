"""Failure-detector registry (bugspec v0.3.1).

20 detectors cover the common CI failure modes the
operator might hit on an upstream PR: style/format runners
(spotless, prettier, eslint, black, ruff, flake8, gofmt, rubocop,
dotnet-format, scalafmt, cargo fmt, checkstyle) + test runners
(junit, pytest, jest, go test, cargo test, rspec, xunit/nunit/mstest)
+ javac compile errors.

Each detector module exports one `FailureDetector` subclass with
`trigger_patterns` (cheap substring/regex pre-filter) + a `parse(log)`
method that returns a `ParsedFailure` (or None). The registry runs
each detector whose triggers match against the failed-check log and
returns every fired ParsedFailure for the fix-prompt renderer.
"""

from __future__ import annotations

import re

from .base import FailureDetector, ParsedFailure
from .black import BlackDetector
from .cargo_fmt import CargoFmtDetector
from .cargo_test import CargoTestDetector
from .checkstyle import CheckstyleDetector
from .dotnet_format import DotnetFormatDetector
from .eslint import ESLintDetector
from .flake8 import Flake8Detector
from .go_test import GoTestDetector
from .gofmt import GofmtDetector
from .javac_error import JavacErrorDetector
from .jest_test import JestTestDetector
from .junit_test import JUnitTestDetector
from .prettier import PrettierDetector
from .pytest_test import PytestTestDetector
from .rspec_test import RSpecTestDetector
from .rubocop import RubocopDetector
from .ruff import RuffDetector
from .scalafmt import ScalafmtDetector
from .spotless import SpotlessDetector
from .xunit_test import XUnitTestDetector


# Order is significant only insofar as renderer presentation: stable
# alphabetical-ish keeps deterministic output across runs.
ALL_DETECTORS: list[type[FailureDetector]] = [
    SpotlessDetector,
    CheckstyleDetector,
    PrettierDetector,
    ESLintDetector,
    BlackDetector,
    RuffDetector,
    Flake8Detector,
    GofmtDetector,
    RubocopDetector,
    DotnetFormatDetector,
    ScalafmtDetector,
    CargoFmtDetector,
    JUnitTestDetector,
    PytestTestDetector,
    JestTestDetector,
    GoTestDetector,
    CargoTestDetector,
    RSpecTestDetector,
    XUnitTestDetector,
    JavacErrorDetector,
]


def _any_trigger_matches(patterns: list[str], log: str) -> bool:
    for pat in patterns:
        try:
            if re.search(pat, log, re.MULTILINE):
                return True
        except re.error:
            # Defensive: a malformed pattern in a detector shouldn't take
            # the whole registry down — log it once and skip.
            continue
    return False


def run_all_detectors(log: str) -> list[ParsedFailure]:
    """Run every detector against `log`; return all ParsedFailures that fired.

    Empty list means no detector recognized the log — the fix-prompt
    renderer treats that as the "raw log dump + no pattern detected"
    fallback.
    """
    results: list[ParsedFailure] = []
    for cls in ALL_DETECTORS:
        det = cls()
        if not _any_trigger_matches(det.trigger_patterns, log):
            continue
        try:
            parsed = det.parse(log)
        except Exception:
            # Defensive: one buggy detector shouldn't sink the whole run.
            continue
        if parsed is not None:
            results.append(parsed)
    return results


__all__ = [
    "ALL_DETECTORS",
    "FailureDetector",
    "ParsedFailure",
    "run_all_detectors",
]
