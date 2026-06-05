"""ABC + dataclass for failure detectors (bugspec v0.3.1).

A detector is a small, runner-specific module that recognizes a CI
failure log emitted by a particular tool (Spotless, prettier, pytest,
go test, etc.). Each detector advertises one or more trigger patterns
that suggest "this log came from MY runner"; the registry runs every
detector whose triggers match against the failed log, and each
matching detector parses out the file paths, line ranges, violation
excerpt, and an actionable suggested fix command.

The output (`ParsedFailure`) is the input to `bugspec.fix_prompt`'s
markdown generator. Detectors are tolerant — they return `None` from
`parse()` if the log shape doesn't fit, and the registry simply moves
on.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class ParsedFailure:
    """Structured output of one detector's parse() call.

    Field semantics:
      detector_name — short identifier the markdown generator displays
        ("spotless", "pytest", etc.).
      confidence — `"high"`, `"medium"`, or `"low"`. Detectors with
        fabricated / partially-verified fixtures set this to "low" so
        the operator knows to double-check the AI's interpretation.
      file_paths — affected source files, repo-relative if possible.
      line_ranges — list of `(start_line, end_line)` tuples; empty when
        the runner doesn't surface a precise location.
      violation_excerpt — the literal log excerpt the AI should read.
      rationale — one sentence: what's wrong.
      suggested_fix_command — the canonical fix command for this runner
        (e.g. `mvn -pl {module} spotless:apply`); the `{module}` and
        other placeholders are substituted by the fix_prompt renderer
        using the spec's `vars` dict.
      suggested_fix_rationale — one sentence: why this fix works.
    """

    detector_name: str
    confidence: str = "high"
    file_paths: list[str] = field(default_factory=list)
    line_ranges: list[tuple[int, int]] = field(default_factory=list)
    violation_excerpt: str = ""
    rationale: str = ""
    suggested_fix_command: str = ""
    suggested_fix_rationale: str = ""


class FailureDetector(ABC):
    """Base class every detector inherits from.

    Concrete subclasses set `name` + `trigger_patterns` as class
    attributes and implement `parse`. The registry instantiates each
    detector once per `run_all_detectors(log)` invocation.
    """

    # Short identifier used in markdown output + tests.
    name: str = "base"
    # Substrings or regex patterns that, if ANY match, indicate the log
    # is a candidate for this detector. Conservative — false positives
    # are tolerated since each match still has to survive parse().
    trigger_patterns: list[str] = []

    @abstractmethod
    def parse(self, log: str) -> ParsedFailure | None:
        """Parse the log; return None if this detector doesn't apply."""
