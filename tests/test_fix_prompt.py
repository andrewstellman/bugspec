"""Tests for the v0.3.1 fix-prompt markdown package generator.

Verifies the rendered markdown matches the structure in instruction 199
across three scenarios:
  1. Spotless failure (detector fired) — full failure-analysis block.
  2. Pytest failure (detector fired) — same structure, different runner.
  3. No detector fired — fallback "raw log dump" block.
"""

from __future__ import annotations

import pathlib

import pytest

from bugspec.detectors import run_all_detectors
from bugspec.fix_prompt import (
    BugspecPaths,
    CheckSummary,
    TargetRepoContext,
    fix_prompt_filename,
    render_fix_prompt,
)


# --- Fake spec --------------------------------------------------------------


class _FakeUpstream:
    owner = "google"
    repo = "gson"
    base_branch = "main"


class _FakeFork:
    clone_dir = "/home/me/gson-fork"


class _FakeArtifacts:
    def __init__(self, base: pathlib.Path) -> None:
        self.red_patch = base / "red.patch"
        self.green_patches = [base / "green.patch"]
        self.pr_body = base / "pr.md"


class _FakeSpec:
    """Minimal duck-type of BugSpec for the fix_prompt renderer."""

    bug_id = "BUG-001"
    title = "JsonTreeWriter accepts finite BigDecimal"
    branch = "qpb/bug-001-foo"
    vars = {"module": "gson", "test_path": "tests/test_x.py"}

    def __init__(self, base: pathlib.Path) -> None:
        self.upstream = _FakeUpstream()
        self.fork = _FakeFork()
        self.artifacts = _FakeArtifacts(base)


# --- Scenario fixtures ------------------------------------------------------


@pytest.fixture
def base_paths(tmp_path: pathlib.Path) -> pathlib.Path:
    """Write the spec/patch/PR-body files the renderer reads."""
    (tmp_path / "red.patch").write_text("--- red\n+++ red+\n")
    (tmp_path / "green.patch").write_text("--- green\n+++ green+\n")
    (tmp_path / "pr.md").write_text(
        "## Summary\nFix overflow bug.\n"
    )
    (tmp_path / "spec.yaml").write_text("bug_id: BUG-001\n")
    return tmp_path


def _bugspec_paths(base: pathlib.Path) -> BugspecPaths:
    return BugspecPaths(
        spec_path=base / "spec.yaml",
        red_patch_path=base / "red.patch",
        green_patch_paths=[base / "green.patch"],
        log_dir=base / "logs",
        fork_clone_dir=pathlib.Path("/home/me/gson-fork"),
    )


# --- Tests ------------------------------------------------------------------


def test_renders_spotless_failure_scenario(base_paths: pathlib.Path) -> None:
    """Spotless failure log → fix-prompt has detector pattern + spotless fix."""
    fixture = (
        pathlib.Path(__file__).parent
        / "fixtures" / "detectors" / "spotless_failure_1.txt"
    )
    log = fixture.read_text()
    parsed = run_all_detectors(log)
    assert any(p.detector_name == "spotless" for p in parsed)
    check = CheckSummary(
        name="Spotless / google-java-format",
        state="completed",
        conclusion="failure",
        details_url="https://github.com/google/gson/actions/runs/123/job/456",
    )
    markdown = render_fix_prompt(
        spec=_FakeSpec(base_paths),
        pr_url="https://github.com/google/gson/pull/3035",
        pr_owner="google",
        pr_repo="gson",
        base_branch="main",
        fork_clone_dir=pathlib.Path("/home/me/gson-fork"),
        ci_checks=[check],
        failed_logs={check.name: log},
        detected_failures={check.name: parsed},
        target_repo_context=TargetRepoContext(
            contributing_excerpt="Please run `mvn verify` before pushing.",
            detected_enforcers=["Spotless / Checkstyle (Java)"],
        ),
        bugspec_paths=_bugspec_paths(base_paths),
    )
    assert "# CI Fix Prompt — BUG-001" in markdown
    assert "https://github.com/google/gson/pull/3035" in markdown
    assert "spotless" in markdown.lower()
    assert "mvn -pl gson spotless:apply" in markdown
    assert "## Required outcome" in markdown
    assert "Option A — fix in-place" in markdown
    assert "Option B — fix patch source" in markdown


def test_renders_pytest_failure_scenario(base_paths: pathlib.Path) -> None:
    """Pytest failure log → fix-prompt has pytest detector + suggested command."""
    fixture = (
        pathlib.Path(__file__).parent
        / "fixtures" / "detectors" / "pytest_test_failure_1.txt"
    )
    log = fixture.read_text()
    parsed = run_all_detectors(log)
    assert any(p.detector_name == "pytest-test" for p in parsed)
    check = CheckSummary(
        name="Python tests",
        state="completed",
        conclusion="failure",
        details_url="https://github.com/foo/bar/actions/runs/777/job/888",
    )
    markdown = render_fix_prompt(
        spec=_FakeSpec(base_paths),
        pr_url="https://github.com/foo/bar/pull/42",
        pr_owner="foo",
        pr_repo="bar",
        base_branch="main",
        fork_clone_dir=pathlib.Path("/home/me/bar-fork"),
        ci_checks=[check],
        failed_logs={check.name: log},
        detected_failures={check.name: parsed},
        target_repo_context=TargetRepoContext(),
        bugspec_paths=_bugspec_paths(base_paths),
    )
    assert "pytest" in markdown.lower()
    # The runner-keyword should appear in the suggested fix block.
    assert "pytest tests/test_x.py" in markdown


def test_renders_fallback_when_no_detector_fires(
    base_paths: pathlib.Path,
) -> None:
    """No detector fires → fallback emits 'No specific failure pattern'."""
    log = "🤷 something went wrong, no recognizable pattern\nThe end."
    parsed = run_all_detectors(log)
    assert parsed == []
    check = CheckSummary(
        name="Mystery check",
        state="completed",
        conclusion="failure",
        details_url=None,
    )
    markdown = render_fix_prompt(
        spec=_FakeSpec(base_paths),
        pr_url="https://github.com/foo/bar/pull/9",
        pr_owner="foo",
        pr_repo="bar",
        base_branch="main",
        fork_clone_dir=None,
        ci_checks=[check],
        failed_logs={check.name: log},
        detected_failures={check.name: []},
        target_repo_context=TargetRepoContext(),
        bugspec_paths=_bugspec_paths(base_paths),
    )
    assert "No specific failure pattern detected by bugspec" in markdown
    assert "something went wrong" in markdown


def test_includes_ci_status_table(base_paths: pathlib.Path) -> None:
    """Even with no failures, the CI status section is rendered."""
    check = CheckSummary(
        name="Lint",
        state="completed",
        conclusion="success",
        details_url="https://github.com/foo/bar/actions/runs/1",
    )
    markdown = render_fix_prompt(
        spec=_FakeSpec(base_paths),
        pr_url="https://github.com/foo/bar/pull/9",
        pr_owner="foo",
        pr_repo="bar",
        base_branch="main",
        fork_clone_dir=None,
        ci_checks=[check],
        failed_logs={},
        detected_failures={},
        target_repo_context=TargetRepoContext(),
        bugspec_paths=_bugspec_paths(base_paths),
    )
    assert "## CI status — 1 checks" in markdown
    assert "| Lint" in markdown
    assert "(No failing checks at this time.)" in markdown


def test_fix_prompt_filename_is_iso_safe() -> None:
    """Filename pattern uses hyphens (no colons) so it's filesystem-safe."""
    name = fix_prompt_filename()
    assert name.startswith("ci_fix_prompt_")
    assert name.endswith(".md")
    assert ":" not in name


def test_substitute_vars_in_suggested_fix(
    base_paths: pathlib.Path,
) -> None:
    """`{module}` in suggested_fix_command is substituted from spec.vars."""
    fixture = (
        pathlib.Path(__file__).parent
        / "fixtures" / "detectors" / "spotless_failure_1.txt"
    )
    log = fixture.read_text()
    parsed = run_all_detectors(log)
    check = CheckSummary(
        name="Spotless", state="completed", conclusion="failure",
        details_url="https://github.com/g/r/actions/runs/1/job/1",
    )
    markdown = render_fix_prompt(
        spec=_FakeSpec(base_paths),
        pr_url="https://github.com/g/r/pull/1",
        pr_owner="g", pr_repo="r", base_branch="main",
        fork_clone_dir=pathlib.Path("/tmp/fork"),
        ci_checks=[check],
        failed_logs={check.name: log},
        detected_failures={check.name: parsed},
        target_repo_context=TargetRepoContext(),
        bugspec_paths=_bugspec_paths(base_paths),
    )
    # spec.vars["module"] = "gson"; the suggested fix should render with gson.
    assert "mvn -pl gson spotless:apply" in markdown
