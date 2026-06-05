"""Shared helpers for tests/profiles/test_<name>.py.

Each profile test verifies:
  (a) loads from YAML
  (b) renders command correctly with sample vars
  (c) red regex matches red fixture, NOT green fixture
  (d) green regex matches green fixture, NOT red fixture
  (e) required-var validation fires when a var is missing
"""

from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FIXTURES_DIR = REPO_ROOT / "tests" / "fixtures" / "profiles"


def load_fixture(profile_name: str, colour: str) -> str:
    """Return the contents of `tests/fixtures/profiles/<name>_<red|green>.txt`."""
    path = FIXTURES_DIR / f"{profile_name}_{colour}.txt"
    return path.read_text(encoding="utf-8")


def regex_matches_any_line(pattern: str, text: str) -> bool:
    """True if the multiline-aware regex finds a match in `text`.

    Each profile's regexes are evaluated against the runner's full stdout
    text — same semantics as evidence.find_regex_match_in_log. We use
    `re.MULTILINE` so `^` / `$` anchors work per-line.
    """
    compiled = re.compile(pattern, re.MULTILINE)
    return compiled.search(text) is not None
