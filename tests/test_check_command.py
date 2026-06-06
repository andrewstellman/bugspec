"""Tests for the v0.3.1 `bugspec check` subcommand.

Mocks `gh pr checks`, `gh run view`, and `gh api` so the tests don't
need network or a real PR. Covers:

  - Precondition: outcome.yaml missing or pass2.pr_url absent → error.
  - Snapshot (non-watch) path: all success → exit 0; any failure → exit 1
    and fix-prompt package written; any pending/running → exit 2.
  - Watch path: polling loop terminates when all checks reach terminal
    state, and SIGINT raises KeyboardInterrupt cleanly.
  - Timeout enforcement: --timeout sec elapses → loop breaks with warning.
  - PR URL parsing (owner/repo/number extraction).
  - run_id extraction from a GitHub Actions `link` URL.
"""

from __future__ import annotations

import json
import pathlib
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from click.testing import CliRunner

from bugspec import ci_check
from bugspec.cli import cli


# --- Helpers ---------------------------------------------------------------


def _make_outcome(
    spec_path: pathlib.Path,
    *,
    bug_id: str,
    pr_url: str | None = None,
) -> pathlib.Path:
    data = {
        "bug_id": bug_id,
        "spec_path": str(spec_path),
        "started_at": "2026-06-05T00:00:00Z",
        "pass1": {"status": "PASS1_COMPLETE", "head_sha": "abc123"},
        "pass2": {"status": "SUCCESS", "pr_url": pr_url},
    }
    out_path = spec_path.parent / f"{bug_id}.outcome.yaml"
    out_path.write_text(yaml.safe_dump(data, sort_keys=False))
    return out_path


def _write_spec(tmp_path: pathlib.Path, bug_id: str = "BUG-T1") -> pathlib.Path:
    spec_path = tmp_path / "spec.yaml"
    spec_dict = {
        "bug_id": bug_id,
        "title": "Tiny",
        "upstream": {"owner": "octo", "repo": "foo"},
        "fork": {"owner": "me", "repo": "foo"},
        "artifacts": {
            "red_patch": "red.patch",
            "green_patches": ["green.patch"],
            "pr_body": "pr.md",
        },
        "branch": "x",
        "red_commit": {"message": "test:"},
        "green_commits": [{"message": "fix:"}],
        "red_test": {"command": "true", "expected_exit": "nonzero"},
        "green_test": {"command": "true", "expected_exit": "zero"},
        "pr": {"title": "fix"},
    }
    spec_path.write_text(yaml.safe_dump(spec_dict))
    (tmp_path / "red.patch").write_text("a\n")
    (tmp_path / "green.patch").write_text("a\n")
    (tmp_path / "pr.md").write_text("body\n")
    return spec_path


def _gh_check_row(
    name: str, state: str, bucket: str | None, details_url: str | None = None
) -> dict[str, Any]:
    return {
        "name": name,
        "state": state,
        "bucket": bucket,
        "startedAt": "2026-06-05T00:00:00Z",
        "completedAt": (
            "2026-06-05T00:01:00Z" if bucket and bucket != "pending" else None
        ),
        "link": details_url or "https://github.com/octo/foo/actions/runs/1/job/2",
        "workflow": "ci.yml",
        "description": "Test check",
        "event": "pull_request",
    }


# --- PR URL parsing --------------------------------------------------------


def test_parse_pr_url_canonical() -> None:
    owner, repo, num = ci_check._parse_pr_url(
        "https://github.com/google/gson/pull/3035"
    )
    assert (owner, repo, num) == ("google", "gson", 3035)


def test_parse_pr_url_without_scheme() -> None:
    owner, repo, num = ci_check._parse_pr_url(
        "github.com/foo/bar/pull/9"
    )
    assert (owner, repo, num) == ("foo", "bar", 9)


def test_parse_pr_url_rejects_bad_shape() -> None:
    with pytest.raises(ValueError):
        ci_check._parse_pr_url("https://example.com/not-a-pr")


def test_extract_run_id_from_details_url() -> None:
    assert ci_check.extract_run_id(
        "https://github.com/foo/bar/actions/runs/123456789/job/987"
    ) == "123456789"


def test_extract_run_id_returns_none_for_bad_url() -> None:
    assert ci_check.extract_run_id(None) is None
    assert ci_check.extract_run_id("https://example.com/foo") is None


# --- Precondition errors ---------------------------------------------------


def test_resolve_outcome_missing_file(tmp_path: pathlib.Path) -> None:
    spec_path = _write_spec(tmp_path)
    with pytest.raises(ci_check.CheckPreconditionError):
        ci_check.resolve_outcome(spec_path, "BUG-T1")


def test_resolve_outcome_no_pr_url(tmp_path: pathlib.Path) -> None:
    spec_path = _write_spec(tmp_path)
    _make_outcome(spec_path, bug_id="BUG-T1", pr_url=None)
    with pytest.raises(ci_check.CheckPreconditionError) as exc:
        ci_check.resolve_outcome(spec_path, "BUG-T1")
    assert "Pass 2 hasn't run yet" in str(exc.value)


def test_resolve_outcome_success(tmp_path: pathlib.Path) -> None:
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    res = ci_check.resolve_outcome(spec_path, "BUG-T1")
    assert res.owner == "octo"
    assert res.repo == "foo"
    assert res.number == 5


# --- gh_pr_checks parsing --------------------------------------------------


def test_gh_pr_checks_parses_json(tmp_path: pathlib.Path) -> None:
    rows = [
        _gh_check_row("Lint", "completed", "pass"),
        _gh_check_row("Tests", "completed", "fail"),
    ]
    fake_proc = type(
        "P", (), {"returncode": 0, "stdout": json.dumps(rows), "stderr": ""}
    )()
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ):
        out = ci_check.gh_pr_checks("o", "r", 1)
    assert len(out) == 2
    assert out[0].name == "Lint"
    assert out[0].category == "success"
    assert out[1].category == "failure"
    assert out[1].is_failure is True


def test_gh_pr_checks_handles_gh_exit_8_with_payload() -> None:
    """`gh pr checks` exits 8 when some checks fail but still emits JSON."""
    rows = [_gh_check_row("Lint", "completed", "fail")]
    fake_proc = type(
        "P", (), {"returncode": 8, "stdout": json.dumps(rows), "stderr": ""}
    )()
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ):
        out = ci_check.gh_pr_checks("o", "r", 1)
    assert len(out) == 1
    assert out[0].category == "failure"


def test_gh_pr_checks_raises_when_stdout_empty() -> None:
    fake_proc = type(
        "P", (), {"returncode": 1, "stdout": "", "stderr": "auth"}
    )()
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ):
        with pytest.raises(RuntimeError):
            ci_check.gh_pr_checks("o", "r", 1)


# --- check_pr_status (non-watch wrapper) -----------------------------------


def test_check_pr_status_returns_categorized_results(
    tmp_path: pathlib.Path,
) -> None:
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows = [
        _gh_check_row("Lint", "completed", "pass"),
        _gh_check_row("Style", "completed", "fail"),
        _gh_check_row("Build", "in_progress", "pending"),
    ]
    fake_proc = type(
        "P", (), {"returncode": 0, "stdout": json.dumps(rows), "stderr": ""}
    )()
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ):
        poll = ci_check.check_pr_status(spec_path, bug_id="BUG-T1")
    assert len(poll.checks) == 3
    assert poll.exit_code() == 1  # any failure → 1


def test_check_pr_status_exit_code_2_when_pending(
    tmp_path: pathlib.Path,
) -> None:
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows = [
        _gh_check_row("Lint", "completed", "pass"),
        _gh_check_row("Build", "in_progress", "pending"),
    ]
    fake_proc = type(
        "P", (), {"returncode": 0, "stdout": json.dumps(rows), "stderr": ""}
    )()
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ):
        poll = ci_check.check_pr_status(spec_path, bug_id="BUG-T1")
    assert poll.exit_code() == 2


def test_check_pr_status_exit_code_0_when_all_success(
    tmp_path: pathlib.Path,
) -> None:
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows = [_gh_check_row("Lint", "completed", "pass")]
    fake_proc = type(
        "P", (), {"returncode": 0, "stdout": json.dumps(rows), "stderr": ""}
    )()
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ):
        poll = ci_check.check_pr_status(spec_path, bug_id="BUG-T1")
    assert poll.exit_code() == 0


# --- watch_pr_checks ------------------------------------------------------


def test_watch_terminates_when_all_terminal(tmp_path: pathlib.Path) -> None:
    """Watch loop exits as soon as every check reaches a terminal state."""
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows_terminal = [_gh_check_row("Lint", "completed", "pass")]
    fake_proc = type(
        "P", (), {
            "returncode": 0,
            "stdout": json.dumps(rows_terminal),
            "stderr": "",
        }
    )()
    # Use interval=0 so the loop doesn't actually sleep between polls.
    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ), patch.object(ci_check.time, "sleep", lambda *_: None):
        poll = ci_check.watch_pr_checks(
            spec_path,
            bug_id="BUG-T1",
            interval_seconds=0,
            timeout_seconds=5,
        )
    assert poll.exit_code() == 0


def test_watch_respects_timeout(tmp_path: pathlib.Path) -> None:
    """Pending checks → loop breaks once timeout_seconds elapses."""
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows_pending = [_gh_check_row("Build", "in_progress", "pending")]
    fake_proc = type(
        "P", (), {
            "returncode": 0,
            "stdout": json.dumps(rows_pending),
            "stderr": "",
        }
    )()
    # Skip real sleeping; mock time so the loop sees elapsed > timeout.
    seq = [0.0, 10.0, 20.0, 50.0]

    def _fake_monotonic() -> float:
        return seq.pop(0) if seq else 100.0

    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ), patch.object(
        ci_check.time, "sleep", lambda *_: None
    ), patch.object(
        ci_check.time, "monotonic", side_effect=_fake_monotonic
    ):
        poll = ci_check.watch_pr_checks(
            spec_path,
            bug_id="BUG-T1",
            interval_seconds=0,
            timeout_seconds=15,
        )
    # Final poll's exit-code categorizes pending → 2.
    assert poll.exit_code() == 2


def test_watch_sigint_raises_keyboardinterrupt(
    tmp_path: pathlib.Path,
) -> None:
    """A SIGINT mid-loop surfaces as KeyboardInterrupt for the CLI."""
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows_pending = [_gh_check_row("Build", "in_progress", "pending")]
    fake_proc = type(
        "P", (), {
            "returncode": 0,
            "stdout": json.dumps(rows_pending),
            "stderr": "",
        }
    )()

    def _raise_sigint(*_args, **_kw):
        raise KeyboardInterrupt

    with patch.object(
        ci_check.subprocess, "run", return_value=fake_proc
    ), patch.object(
        ci_check.time, "sleep", _raise_sigint
    ):
        with pytest.raises(KeyboardInterrupt):
            ci_check.watch_pr_checks(
                spec_path,
                bug_id="BUG-T1",
                interval_seconds=0,
                timeout_seconds=15,
            )


# --- CLI integration -------------------------------------------------------


def test_cli_check_help_lists_flags() -> None:
    runner = CliRunner()
    result = runner.invoke(cli, ["check", "--help"])
    assert result.exit_code == 0
    assert "--watch" in result.output
    assert "--interval" in result.output
    assert "--timeout" in result.output


def test_cli_check_exits_1_on_missing_outcome(
    tmp_path: pathlib.Path,
) -> None:
    spec_path = _write_spec(tmp_path)
    runner = CliRunner()
    result = runner.invoke(cli, ["check", str(spec_path)])
    assert result.exit_code == 1
    assert "outcome.yaml" in result.output or "outcome" in result.output


def test_cli_check_writes_fix_prompt_on_failure(
    tmp_path: pathlib.Path,
) -> None:
    """A failing check causes the CLI to write a fix-prompt markdown file."""
    spec_path = _write_spec(tmp_path)
    _make_outcome(
        spec_path, bug_id="BUG-T1",
        pr_url="https://github.com/octo/foo/pull/5",
    )
    rows = [
        _gh_check_row(
            "Spotless",
            "completed",
            "fail",
            details_url="https://github.com/octo/foo/actions/runs/9/job/8",
        ),
    ]

    def _fake_subprocess_run(cmd, *args, **kwargs):
        # gh pr checks → return our JSON. gh run view / gh api → empty.
        joined = " ".join(cmd) if isinstance(cmd, list) else str(cmd)
        if "pr checks" in joined:
            return type(
                "P", (), {
                    "returncode": 0,
                    "stdout": json.dumps(rows),
                    "stderr": "",
                }
            )()
        if "run view" in joined:
            return type(
                "P", (), {
                    "returncode": 0,
                    "stdout": (
                        "[ERROR] Failed to execute goal "
                        "com.diffplug.spotless:spotless-maven-plugin:2.30.0"
                        ":check on project gson"
                    ),
                    "stderr": "",
                }
            )()
        # gh api → return empty so target_repo_context is empty.
        return type(
            "P", (), {"returncode": 1, "stdout": "", "stderr": ""}
        )()

    with patch.object(ci_check.subprocess, "run", side_effect=_fake_subprocess_run):
        runner = CliRunner()
        result = runner.invoke(cli, ["check", str(spec_path)])
    assert result.exit_code == 1
    log_dir = spec_path.parent / "logs" / "BUG-T1"
    written = list(log_dir.glob("ci_fix_prompt_*.md"))
    assert written, f"no fix-prompt file in {log_dir}"
    body = written[0].read_text()
    assert "spotless" in body.lower()
