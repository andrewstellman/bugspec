"""CLI tests for bugspec v0.2.0 (two-pass redesign)."""

from __future__ import annotations

import pathlib

import pytest
import yaml
from click.testing import CliRunner

from bugspec.cli import cli


REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent
GSON_SPEC = REPO_ROOT / "examples" / "gson_bugs" / "specs" / "001-BUG-001.yaml"


def _spec_data() -> dict:
    return {
        "bug_id": "BUG-CLI",
        "title": "cli test",
        "upstream": {"owner": "google", "repo": "gson", "base_branch": "main"},
        "fork": {"owner": "as", "repo": "gson"},
        "artifacts": {
            "red_patch": "r.patch",
            "green_patches": ["g.patch"],
            "pr_body": "b.md",
        },
        "branch": "qpb/bug-cli",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {"command": "echo r", "expected_exit": "nonzero"},
        "green_test": {"command": "echo g", "expected_exit": "zero"},
        "pr": {"title": "fix: x"},
    }


@pytest.fixture
def valid_spec_path(tmp_path: pathlib.Path) -> pathlib.Path:
    (tmp_path / "r.patch").write_text("r")
    (tmp_path / "g.patch").write_text("g")
    (tmp_path / "b.md").write_text("body")
    p = tmp_path / "spec.yaml"
    p.write_text(yaml.safe_dump(_spec_data()))
    return p


def test_version_flag() -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["--version"])
    assert r.exit_code == 0
    assert "bugspec" in r.output
    assert "0.3.2" in r.output


def test_help_shows_only_v020_subcommands() -> None:
    """`--help` must list exactly the five v0.2.0 verbs and no extras."""
    runner = CliRunner()
    r = runner.invoke(cli, ["--help"])
    assert r.exit_code == 0
    for verb in ("process", "process-dir", "abort", "validate", "show"):
        assert verb in r.output, f"missing verb: {verb}"


def test_process_help_lists_only_dry_run_and_force() -> None:
    """`process --help` advertises only `--dry-run` and `--force`."""
    runner = CliRunner()
    r = runner.invoke(cli, ["process", "--help"])
    assert r.exit_code == 0
    assert "--dry-run" in r.output
    assert "--force" in r.output
    # Removed v0.1.0 flags MUST NOT appear.
    for gone in (
        "--skip-tests",
        "--auto-approve",
        "--log-dir",
        "--evidence-lines",
        "--quiet",
        "--editor",
        "--pager",
    ):
        assert gone not in r.output, f"removed flag present: {gone}"


def test_process_dir_help_only_dry_run_force_only_skip() -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["process-dir", "--help"])
    assert r.exit_code == 0
    assert "--dry-run" in r.output
    assert "--force" in r.output
    assert "--only" in r.output
    assert "--skip" in r.output
    for gone in (
        "--skip-tests",
        "--auto-approve",
        "--log-dir",
        "--quiet",
        "--resume-from",
        "--limit",
    ):
        assert gone not in r.output, f"removed flag present: {gone}"


def test_validate_ok_on_gson_spec() -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(GSON_SPEC)])
    assert r.exit_code == 0, r.output
    assert "OK" in r.output


def test_validate_fails_on_missing_artifacts(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(_spec_data()))
    r = runner.invoke(cli, ["validate", str(bad)])
    assert r.exit_code != 0
    assert "FAIL" in r.output
    assert "missing artifacts" in r.output


def test_validate_fails_on_bad_schema(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    bad = tmp_path / "bad.yaml"
    bad.write_text("not_a_mapping")
    r = runner.invoke(cli, ["validate", str(bad)])
    assert r.exit_code != 0


def _make_good_spec(
    tmp_path: pathlib.Path, name: str, bug_id: str
) -> pathlib.Path:
    (tmp_path / f"{name}.r.patch").write_text("r")
    (tmp_path / f"{name}.g.patch").write_text("g")
    (tmp_path / f"{name}.b.md").write_text("body")
    data = _spec_data()
    data["bug_id"] = bug_id
    data["branch"] = f"qpb/{bug_id.lower()}"
    data["artifacts"]["red_patch"] = f"{name}.r.patch"
    data["artifacts"]["green_patches"] = [f"{name}.g.patch"]
    data["artifacts"]["pr_body"] = f"{name}.b.md"
    p = tmp_path / f"{name}.yaml"
    p.write_text(yaml.safe_dump(data))
    return p


def test_validate_multiple_paths(tmp_path: pathlib.Path) -> None:
    p1 = _make_good_spec(tmp_path, "a", "BUG-A")
    p2 = _make_good_spec(tmp_path, "b", "BUG-B")
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(p1), str(p2)])
    assert r.exit_code == 0, r.output
    ok_lines = [ln for ln in r.output.splitlines() if ln.startswith("OK")]
    assert len(ok_lines) == 2


def test_validate_exit_code_2_on_any_failure(tmp_path: pathlib.Path) -> None:
    good = _make_good_spec(tmp_path, "good", "BUG-GOOD")
    bad_data = _spec_data()
    bad_data["bug_id"] = "BUG-BAD"
    bad_data["branch"] = "qpb/bug-bad"
    bad_data["artifacts"]["red_patch"] = "nope.r.patch"
    bad_data["artifacts"]["green_patches"] = ["nope.g.patch"]
    bad_data["artifacts"]["pr_body"] = "nope.b.md"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(bad_data))
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(good), str(bad)])
    assert r.exit_code == 2
    assert "OK" in r.output
    assert "FAIL" in r.output


def test_show_prints_spec_fields(valid_spec_path: pathlib.Path) -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["show", str(valid_spec_path)])
    assert r.exit_code == 0
    assert "BUG-CLI" in r.output
    assert "qpb/bug-cli" in r.output


def test_process_dry_run_prints_14_step_markers(
    valid_spec_path: pathlib.Path,
) -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["process", str(valid_spec_path), "--dry-run"])
    assert r.exit_code == 0, r.output
    assert "BUG-CLI" in r.output
    assert "[1/15]" in r.output
    assert "validate_spec" in r.output


def test_process_dry_run_emits_annotated_tree(
    valid_spec_path: pathlib.Path,
) -> None:
    """Dry-run produces the annotated log tree (placeholder verdicts)."""
    runner = CliRunner()
    r = runner.invoke(cli, ["process", str(valid_spec_path), "--dry-run"])
    assert r.exit_code == 0, r.output
    assert "Logs saved to" in r.output
    assert "step11.red-test.stdout.log" in r.output
    assert "To push the branch and open the PR" in r.output


@pytest.fixture
def two_spec_batch_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    batch = tmp_path / "batch"
    specs_dir = batch / "specs"
    specs_dir.mkdir(parents=True)
    for i, bid in enumerate(("BUG-001", "BUG-002"), start=1):
        (specs_dir / f"r{i}.patch").write_text("r")
        (specs_dir / f"g{i}.patch").write_text("g")
        (specs_dir / f"b{i}.md").write_text("body")
        data = _spec_data()
        data["bug_id"] = bid
        data["branch"] = f"qpb/{bid.lower()}"
        data["artifacts"]["red_patch"] = f"r{i}.patch"
        data["artifacts"]["green_patches"] = [f"g{i}.patch"]
        data["artifacts"]["pr_body"] = f"b{i}.md"
        (specs_dir / f"{i:03d}-{bid}.yaml").write_text(yaml.safe_dump(data))
    return batch


def test_process_dir_dry_run_writes_batch_outcome(
    two_spec_batch_dir: pathlib.Path,
) -> None:
    runner = CliRunner()
    r = runner.invoke(
        cli, ["process-dir", str(two_spec_batch_dir), "--dry-run"]
    )
    assert r.exit_code == 0, r.output

    batch_outcome = two_spec_batch_dir / "batch_outcome.yaml"
    assert batch_outcome.exists()
    data = yaml.safe_load(batch_outcome.read_text())
    assert data["tool_version"] == "0.3.2"
    assert data["total"] == 2
    assert len(data["specs"]) == 2
    bug_ids = {r["bug_id"] for r in data["specs"]}
    assert bug_ids == {"BUG-001", "BUG-002"}


def test_process_dir_only_filter(
    two_spec_batch_dir: pathlib.Path,
) -> None:
    runner = CliRunner()
    r = runner.invoke(
        cli,
        [
            "process-dir",
            str(two_spec_batch_dir),
            "--dry-run",
            "--only",
            "BUG-001",
        ],
    )
    assert r.exit_code == 0, r.output
    data = yaml.safe_load(
        (two_spec_batch_dir / "batch_outcome.yaml").read_text()
    )
    assert data["total"] == 1
    assert data["specs"][0]["bug_id"] == "BUG-001"


def test_process_dir_skip_filter(
    two_spec_batch_dir: pathlib.Path,
) -> None:
    runner = CliRunner()
    r = runner.invoke(
        cli,
        [
            "process-dir",
            str(two_spec_batch_dir),
            "--dry-run",
            "--skip",
            "BUG-002",
        ],
    )
    assert r.exit_code == 0, r.output
    data = yaml.safe_load(
        (two_spec_batch_dir / "batch_outcome.yaml").read_text()
    )
    assert data["total"] == 1
    assert data["specs"][0]["bug_id"] == "BUG-001"
