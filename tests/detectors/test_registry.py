"""Tests for the detector registry shell (ALL_DETECTORS + run_all_detectors)."""

from __future__ import annotations

from .conftest import ALL_DETECTORS, run_all_detectors


def test_registry_has_20_detectors() -> None:
    """Per instruction 199 §Deliverable 3, the registry ships 20 detectors."""
    assert len(ALL_DETECTORS) == 20


def test_registry_names_are_unique() -> None:
    """Each detector's `name` attribute must be unique within the registry."""
    names = [cls.name for cls in ALL_DETECTORS]
    assert len(names) == len(set(names))


def test_run_all_detectors_handles_empty_log() -> None:
    """Empty log → no detector fires (registry returns []) without raising."""
    assert run_all_detectors("") == []


def test_run_all_detectors_handles_unrecognized_log() -> None:
    """A log that no detector recognizes returns []."""
    assert run_all_detectors("Hello world! Nothing interesting here.") == []


def test_run_all_detectors_returns_parsed_failures() -> None:
    """A log that matches at least one detector returns a non-empty list."""
    log = "would reformat src/foo.py\nOh no! 1 file would be reformatted."
    results = run_all_detectors(log)
    assert any(p.detector_name == "black" for p in results)
