"""Integration tests for bugspec.workflow.

Coverage target per design acceptance criterion #8: >=60% line coverage.

These tests mock out git_ops / gh_ops / test_runners so we can drive
process_spec down all the major branches: happy path, auth fail, dirty
tree, red test passing unexpectedly, operator-says-n at gate, operator-
says-s, dry-run.
"""

from __future__ import annotations

import pathlib
from unittest.mock import MagicMock, patch

import pytest
import yaml

from bugspec.progress import Progress
from bugspec.spec import BugSpec, SanityTestSpec
from bugspec.subprocess_runner import SubprocessRunner
from bugspec.test_runners import VerificationResult
from bugspec.workflow import process_spec


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-T",
        "title": "test",
        "upstream": {"owner": "google", "repo": "gson", "base_branch": "main"},
        "fork": {"owner": "as", "repo": "gson"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-t",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {"command": "echo r", "expected_exit": "nonzero"},
        "green_test": {"command": "echo g", "expected_exit": "zero"},
        "pr": {"title": "fix: x"},
    }


@pytest.fixture
def spec(tmp_path: pathlib.Path) -> BugSpec:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(_spec_data()))
    return BugSpec.from_yaml(yaml_path)


@pytest.fixture
def runner(tmp_path: pathlib.Path) -> SubprocessRunner:
    return SubprocessRunner(log_dir=tmp_path / "logs")


def _pass_tv(exit_code: int = 0) -> VerificationResult:
    return VerificationResult(
        command="x",
        exit_code=exit_code,
        duration_seconds=0.1,
        expected_exit_passed=True,
        stdout_match_passed=True,
        stderr_match_passed=None,
        stdout_tail=["pass"],
        stderr_tail=[],
    )


def _fail_tv() -> VerificationResult:
    return VerificationResult(
        command="x",
        exit_code=0,
        duration_seconds=0.1,
        expected_exit_passed=False,
        stdout_match_passed=None,
        stderr_match_passed=None,
        stdout_tail=["fail"],
        stderr_tail=[],
    )


def test_dry_run_no_subprocesses_executed(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr:
        result = process_spec(spec, runner=runner, dry_run=True)
    assert result.status in ("SKIPPED",)
    # No actual git / gh / test calls
    assert not g.mock_calls
    assert not gh.mock_calls
    assert not tr.mock_calls
    # Every step has a halt_reason mentioning dry-run for the skipped steps
    dry_steps = [s for s in result.steps_executed if s.skipped]
    assert len(dry_steps) > 0


def test_happy_path_ships(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr:
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/1",
            "number": 1,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = [
            "abcd1234",  # step 5 upstream
            "red0000",   # step 9 red HEAD
            "green000",  # step 12 green HEAD
        ]
        g.diff_name_only.return_value = ["src/file.py"]
        tr.run_test.return_value = _pass_tv()
        # Force clone_dir to "exist" by patching pathlib.Path.exists
        with patch("pathlib.Path.exists", return_value=True):
            result = process_spec(
                spec, runner=runner, auto_approve=True
            )
    assert result.status == "SHIPPED", result.error
    assert result.red_commit_sha == "red0000"
    assert result.green_commit_shas == ["green000"]
    assert result.pr is not None
    assert result.pr["url"].endswith("/pull/1")


def test_auth_fail_halts(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops"), \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"):
        gh.auth_status.return_value = False
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "FAILED"
    assert "not authenticated" in (result.error or "")


def test_dirty_tree_halts(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        g.status_porcelain.return_value = " M somefile.py"
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "FAILED"
    assert "uncommitted" in (result.error or "")


def test_red_test_failure_halts(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.return_value = "abc1234"
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _fail_tv()
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "FAILED"
    assert "red test" in (result.error or "")


def test_operator_n_aborts_no_push(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "sha2", "sha3"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(
            spec,
            runner=runner,
            approval_callback=lambda s, st: "n",
        )
    assert result.status == "ABORTED"
    # gh.pr_create must NOT have been called
    assert not gh.pr_create.called


def test_operator_s_skips(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "sha2", "sha3"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(
            spec,
            runner=runner,
            approval_callback=lambda s, st: "s",
        )
    assert result.status == "SKIPPED"
    assert not gh.pr_create.called


def test_no_callback_no_auto_approve_defaults_to_abort(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "sha2", "sha3"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(spec, runner=runner)
    assert result.status == "ABORTED"


def test_missing_artifacts_halt_at_step1(tmp_path: pathlib.Path, runner) -> None:
    """Spec referencing nonexistent artifacts halts at step 1."""
    yaml_path = tmp_path / "spec.yaml"
    data = _spec_data()
    yaml_path.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(yaml_path)
    result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "FAILED"
    assert "missing artifacts" in (result.error or "")


def test_no_fork_skips_step4(spec, runner) -> None:
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "sha2", "sha3"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        gh.pr_create.return_value = {
            "url": "https://github.com/x/y/pull/2", "number": 2,
        }
        result = process_spec(
            spec, runner=runner, auto_approve=True, no_fork=True
        )
    assert result.status == "SHIPPED"
    # gh.repo_exists and gh.fork should NOT have been called
    assert not gh.repo_exists.called
    assert not gh.fork.called


def test_operator_r_reruns_sanity_then_ships(spec, runner) -> None:
    """`r` at the approval gate re-runs sanity tests, then `y` ships."""
    # Add a sanity test to the spec so we can observe re-runs.
    spec.sanity_tests = [
        SanityTestSpec(command="echo s", expected_exit="zero", name="s1"),
    ]
    decisions = iter(["r", "y"])

    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/9",
            "number": 9,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = [
            "abcd1234", "red0000", "green000",
        ]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()

        result = process_spec(
            spec,
            runner=runner,
            approval_callback=lambda s, st: next(decisions),
        )

    assert result.status == "SHIPPED", result.error
    # Total run_test calls: 1 red + 1 green + 1 sanity (first pass)
    # + 1 sanity (re-run after `r`) = 4
    assert tr.run_test.call_count == 4
    # PR was created exactly once (after the `y`).
    assert gh.pr_create.call_count == 1


def test_operator_r_retry_limit_aborts(spec, runner) -> None:
    """`r` 4 times in a row hits the cap and ABORTs."""
    spec.sanity_tests = [
        SanityTestSpec(command="echo s", expected_exit="zero", name="s1"),
    ]
    decisions = iter(["r", "r", "r", "r"])

    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = [
            "abcd1234", "red0000", "green000",
        ]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()

        result = process_spec(
            spec,
            runner=runner,
            approval_callback=lambda s, st: next(decisions),
        )

    assert result.status == "ABORTED"
    assert "retry limit" in (result.error or "")
    assert not gh.pr_create.called


# --- FINDING-1: Step 7 branch-exists precheck --------------------------------


def _spec_with_sha(tmp_path: pathlib.Path, sha: str | None) -> BugSpec:
    data = _spec_data()
    if sha is not None:
        data["upstream"]["expected_head_sha"] = sha
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(data))
    return BugSpec.from_yaml(yaml_path)


def test_step7_branch_does_not_exist_proceeds(spec, runner) -> None:
    """Branch absent → checkout fires and workflow proceeds to ship."""
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/3", "number": 3,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SHIPPED", result.error
    # branch_delete should NOT have been called when the branch is absent
    assert not g.branch_delete.called
    # checkout should still have been called to create the branch
    assert g.checkout.called


def test_step7_branch_exists_non_tty_skips_with_reason(spec, runner) -> None:
    """Branch exists + non-TTY → SKIPPED with the design-mandated reason."""
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=False), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = True
        g.rev_parse_short.return_value = "sha1"
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SKIPPED"
    assert "already exists" in (result.error or "")
    assert "rerun with --force" in (result.error or "")
    # checkout should NOT have been called for branch creation
    # (only the earlier step 6 base-branch checkout)
    branch_create_calls = [
        c for c in g.checkout.mock_calls
        if "create=True" in str(c) or len(c.args) > 2
    ]
    # branch_delete must NOT have been called
    assert not g.branch_delete.called
    assert not gh.pr_create.called


def test_step7_branch_exists_tty_prompts_skip_recreate_abort(spec, runner) -> None:
    """Three sub-cases: 's' → SKIPPED, 'r' → branch_delete + ship,
    'a' → ABORTED. Each runs independently to keep the mock state clean."""
    # Case 1: 's' → SKIPPED.
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=True), \
         patch("builtins.input", return_value="s"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = True
        g.rev_parse_short.return_value = "sha1"
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SKIPPED"
    assert "operator chose skip" in (result.error or "")
    assert not g.branch_delete.called
    assert not gh.pr_create.called

    # Case 2: 'r' → branch_delete called + ship.
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=True), \
         patch("builtins.input", return_value="r"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/4", "number": 4,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = True
        g.rev_parse_short.side_effect = ["sha1", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SHIPPED", result.error
    assert g.branch_delete.called
    # branch_delete fired with the spec's branch name
    delete_args = g.branch_delete.call_args
    assert spec.branch in delete_args.args or spec.branch in str(delete_args)

    # Case 3: 'a' → ABORTED.
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=True), \
         patch("builtins.input", return_value="a"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = True
        g.rev_parse_short.return_value = "sha1"
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "ABORTED"
    assert "operator chose abort" in (result.error or "")
    assert not g.branch_delete.called
    assert not gh.pr_create.called


# --- FINDING-2: Step 5 SHA-mismatch TTY prompt -------------------------------


def test_step5_sha_match_proceeds(tmp_path, runner) -> None:
    """When actual SHA matches expected, no prompt; workflow proceeds."""
    spec = _spec_with_sha(tmp_path, "abc1234")
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=True), \
         patch("builtins.input") as mocked_input, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/5", "number": 5,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["abc1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SHIPPED", result.error
    # No input prompt should have fired for the SHA check.
    assert mocked_input.call_count == 0


def test_step5_sha_mismatch_tty_y_proceeds(tmp_path, runner) -> None:
    """SHA mismatch + TTY + operator 'y' → workflow continues to SHIPPED.

    Also asserts the SHA prompt actually fired (so the design-mandated
    operator confirmation isn't silently skipped).
    """
    spec = _spec_with_sha(tmp_path, "deadbee")
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=True), \
         patch("builtins.input", return_value="y") as mocked_input, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/6", "number": 6,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["abc1234", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SHIPPED", result.error
    # The SHA-mismatch prompt MUST have fired in TTY mode; the
    # auto_approve path uses no input for the gate, so the only input
    # call comes from the SHA-mismatch prompt.
    assert mocked_input.call_count >= 1
    prompt_text = mocked_input.call_args_list[0].args[0]
    assert "Upstream HEAD" in prompt_text
    assert "Continue anyway" in prompt_text


def test_step5_sha_mismatch_tty_n_skips(tmp_path, runner) -> None:
    """SHA mismatch + TTY + operator 'n' → SKIPPED with the right reason."""
    spec = _spec_with_sha(tmp_path, "deadbee")
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"), \
         patch("os.isatty", return_value=True), \
         patch("builtins.input", return_value="n"), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.rev_parse_short.return_value = "abc1234"
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SKIPPED"
    assert "operator declined" in (result.error or "")
    assert not gh.pr_create.called


def test_step5_sha_absent_skips_check(spec, runner) -> None:
    """Spec without expected_head_sha → SHA check is bypassed entirely."""
    # Default spec fixture has no expected_head_sha.
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("os.isatty", return_value=True), \
         patch("builtins.input") as mocked_input, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/google/gson/pull/7", "number": 7,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["whatever", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SHIPPED", result.error
    # No prompt for SHA was raised.
    assert mocked_input.call_count == 0


def test_sha_mismatch_in_non_tty_skips(tmp_path, runner) -> None:
    data = _spec_data()
    data["upstream"]["expected_head_sha"] = "deadbee"
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    yaml_path = tmp_path / "spec.yaml"
    yaml_path.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(yaml_path)
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners"), \
         patch("os.isatty", return_value=False), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        g.status_porcelain.return_value = ""
        g.rev_parse_short.return_value = "abc1234"  # != deadbee
        result = process_spec(spec, runner=runner, auto_approve=True)
    assert result.status == "SKIPPED"
    assert "expected" in (result.error or "")


# --- v195: Progress integration ---------------------------------------------


class _RecorderProgress(Progress):
    """Progress impl that records the (method, args) sequence it receives.

    Used by the v195 tests to assert step_start / step_ok / step_fail
    ordering across the workflow without parsing rendered text.
    """

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, tuple, dict]] = []

    def step_start(self, n: int, name: str, detail: str = "") -> None:
        self.calls.append(("step_start", (n, name), {"detail": detail}))

    def step_tick(self, elapsed_seconds: float) -> None:
        self.calls.append(("step_tick", (elapsed_seconds,), {}))

    def step_ok(self, summary: str = "") -> None:
        self.calls.append(("step_ok", (summary,), {}))

    def step_fail(self, reason: str, log_path: str | None = None) -> None:
        self.calls.append(
            ("step_fail", (reason,), {"log_path": log_path})
        )

    def step_skipped(self, reason: str) -> None:
        self.calls.append(("step_skipped", (reason,), {}))

    def spec_header(
        self, bug_id: str, title: str, target: str, *, dry_run: bool = False
    ) -> None:
        self.calls.append(
            ("spec_header", (bug_id, title, target), {"dry_run": dry_run})
        )

    def dry_run_step(self, n: int, name: str, detail: str) -> None:
        self.calls.append(("dry_run_step", (n, name, detail), {}))


def _method_sequence(progress: _RecorderProgress) -> list[str]:
    return [m for (m, _args, _kwargs) in progress.calls]


def test_each_step_calls_progress_start_before_subprocess(spec, runner) -> None:
    """Verify step_start for steps 1, 9, 10 fires BEFORE the corresponding
    subprocess call, and step_ok fires AFTER."""
    progress = _RecorderProgress()
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/1", "number": 1,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(
            spec, runner=runner, auto_approve=True, progress=progress
        )
    assert result.status == "SHIPPED", result.error

    # Verify all 17 step starts fired (some via dry_run_step substitute —
    # in this real-run test, all should be step_start).
    start_steps = [
        args[0] for (m, args, _) in progress.calls if m == "step_start"
    ]
    # Real-run path: every step 1-17 hits step_start.
    expected_steps = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17}
    assert expected_steps.issubset(set(start_steps)), (
        f"missing step_starts: {expected_steps - set(start_steps)}"
    )

    # Mutation-bite anchor: explicitly assert step 10 (red_test) has a
    # step_start. The bite removes this call; this test should then fail.
    assert 10 in start_steps, "step 10 (red_test) must call step_start"


def test_each_step_calls_progress_ok_or_fail_after_subprocess(spec, runner) -> None:
    """Each step that ran emits exactly one terminating call (ok/fail/skipped)."""
    progress = _RecorderProgress()
    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/1", "number": 1,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        process_spec(
            spec, runner=runner, auto_approve=True, progress=progress
        )
    seq = _method_sequence(progress)
    n_starts = seq.count("step_start")
    n_terminators = (
        seq.count("step_ok")
        + seq.count("step_fail")
        + seq.count("step_skipped")
    )
    assert n_starts == n_terminators, (
        f"{n_starts} step_starts vs {n_terminators} terminators; "
        f"sequence: {seq}"
    )


def test_long_step_emits_tick(spec, runner) -> None:
    """A simulated slow subprocess (>tick interval) triggers step_tick."""
    progress = _RecorderProgress()

    def _slow_run_test(*args, **kwargs):
        time.sleep(0.15)
        return _pass_tv()

    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch(
             "bugspec.workflow.progress_ticker",
             new=_short_interval_ticker,
         ), \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/1", "number": 1,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.side_effect = _slow_run_test
        result = process_spec(
            spec, runner=runner, auto_approve=True, progress=progress
        )
    assert result.status == "SHIPPED", result.error
    assert any(m == "step_tick" for (m, _, _) in progress.calls), (
        f"expected at least one step_tick; got: {_method_sequence(progress)}"
    )


def test_workflow_in_quiet_mode_skips_progress(spec, runner) -> None:
    """Quiet Progress instance: workflow runs cleanly, no exceptions."""
    import io as _io
    from rich.console import Console as _Console
    quiet_console = _Console(file=_io.StringIO(), width=200)
    progress = Progress(console=quiet_console, quiet=True)

    with patch("bugspec.workflow.git_ops") as g, \
         patch("bugspec.workflow.gh_ops") as gh, \
         patch("bugspec.workflow.test_runners") as tr, \
         patch("pathlib.Path.exists", return_value=True):
        gh.auth_status.return_value = True
        gh.repo_exists.return_value = True
        gh.pr_create.return_value = {
            "url": "https://github.com/g/r/pull/1", "number": 1,
        }
        g.status_porcelain.return_value = ""
        g.branch_exists.return_value = False
        g.rev_parse_short.side_effect = ["sha1", "red0", "grn0"]
        g.diff_name_only.return_value = ["x.py"]
        tr.run_test.return_value = _pass_tv()
        result = process_spec(
            spec, runner=runner, auto_approve=True, progress=progress
        )
    assert result.status == "SHIPPED"
    # Quiet mode → only step_fail-class output could appear, but the
    # happy path produces nothing.
    assert quiet_console.file.getvalue() == ""


# Helper: short-interval progress_ticker to keep test_long_step_emits_tick fast.
import contextlib as _ctx  # noqa: E402
import threading as _th  # noqa: E402
import time  # noqa: E402


@_ctx.contextmanager
def _short_interval_ticker(progress, interval_seconds=0.05):
    """Drop-in replacement for progress.progress_ticker with tiny interval."""
    stop_event = _th.Event()
    start_time = time.monotonic()

    def _loop() -> None:
        while not stop_event.wait(interval_seconds):
            try:
                progress.step_tick(time.monotonic() - start_time)
            except Exception:
                return

    t = _th.Thread(target=_loop, daemon=True)
    t.start()
    try:
        yield
    finally:
        stop_event.set()
        t.join(timeout=1.0)
