"""Light CLI tests using click's CliRunner."""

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
    assert "upstream-pr-tool" in r.output


def test_help_shows_subcommands() -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["--help"])
    assert r.exit_code == 0
    assert "process" in r.output
    assert "validate" in r.output
    assert "show" in r.output


def test_validate_ok_on_gson_spec() -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(GSON_SPEC)])
    assert r.exit_code == 0, r.output
    assert "OK" in r.output


def test_validate_fails_on_missing_artifacts(tmp_path: pathlib.Path) -> None:
    runner = CliRunner()
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(_spec_data()))  # no artifact files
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


# --- FINDING-3: validate accepts multiple paths ------------------------------


def _make_good_spec(tmp_path: pathlib.Path, name: str, bug_id: str) -> pathlib.Path:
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


def test_validate_single_path(valid_spec_path: pathlib.Path) -> None:
    """Preserve existing single-path behavior: 1 OK line, exit 0."""
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(valid_spec_path)])
    assert r.exit_code == 0, r.output
    assert "OK" in r.output
    # One line of output for one spec.
    ok_lines = [ln for ln in r.output.splitlines() if ln.startswith("OK")]
    assert len(ok_lines) == 1


def test_validate_multiple_paths(tmp_path: pathlib.Path) -> None:
    """Two valid paths → two OK lines, exit 0."""
    p1 = _make_good_spec(tmp_path, "a", "BUG-A")
    p2 = _make_good_spec(tmp_path, "b", "BUG-B")
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(p1), str(p2)])
    assert r.exit_code == 0, r.output
    ok_lines = [ln for ln in r.output.splitlines() if ln.startswith("OK")]
    assert len(ok_lines) == 2
    assert "BUG-A" in r.output
    assert "BUG-B" in r.output


def test_validate_exit_code_2_on_any_failure(tmp_path: pathlib.Path) -> None:
    """Mix of good and bad → exit 2, with OK and FAIL lines."""
    good = _make_good_spec(tmp_path, "good", "BUG-GOOD")
    # Bad spec: well-formed YAML but artifacts missing.
    bad_data = _spec_data()
    bad_data["bug_id"] = "BUG-BAD"
    bad_data["branch"] = "qpb/bug-bad"
    bad_data["artifacts"]["red_patch"] = "nonexistent.r.patch"
    bad_data["artifacts"]["green_patches"] = ["nonexistent.g.patch"]
    bad_data["artifacts"]["pr_body"] = "nonexistent.b.md"
    bad = tmp_path / "bad.yaml"
    bad.write_text(yaml.safe_dump(bad_data))
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", str(good), str(bad)])
    assert r.exit_code == 2, r.output
    assert "OK" in r.output
    assert "FAIL" in r.output


def test_validate_exit_code_0_on_all_pass(tmp_path: pathlib.Path) -> None:
    """Three valid paths → exit 0."""
    paths = [
        _make_good_spec(tmp_path, f"s{i}", f"BUG-{i}") for i in range(3)
    ]
    runner = CliRunner()
    r = runner.invoke(cli, ["validate", *[str(p) for p in paths]])
    assert r.exit_code == 0, r.output
    ok_lines = [ln for ln in r.output.splitlines() if ln.startswith("OK")]
    assert len(ok_lines) == 3


def test_show_prints_spec_fields(valid_spec_path: pathlib.Path) -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["show", str(valid_spec_path)])
    assert r.exit_code == 0
    assert "BUG-CLI" in r.output
    assert "qpb/bug-cli" in r.output


def test_process_unsafe_combo_refused(valid_spec_path: pathlib.Path) -> None:
    """`--skip-tests --auto-approve` exits 2 with the explicit message."""
    runner = CliRunner()
    r = runner.invoke(
        cli,
        ["process", str(valid_spec_path), "--skip-tests", "--auto-approve"],
    )
    assert r.exit_code == 2
    assert "Refusing" in r.output
    assert "no test verification and no human approval" in r.output


def test_process_dry_run_prints_steps(valid_spec_path: pathlib.Path) -> None:
    runner = CliRunner()
    r = runner.invoke(cli, ["process", str(valid_spec_path), "--dry-run"])
    assert r.exit_code == 0, r.output
    assert "Dry-run" in r.output
    assert "BUG-CLI" in r.output


@pytest.fixture
def two_spec_batch_dir(tmp_path: pathlib.Path) -> pathlib.Path:
    """A batch dir with two specs under specs/, with their artifacts."""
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


# --- v195: Progress integration ---------------------------------------------


def test_process_default_is_verbose(valid_spec_path: pathlib.Path) -> None:
    """`process --dry-run` (no flags) emits per-step progress markers."""
    runner = CliRunner()
    r = runner.invoke(cli, ["process", str(valid_spec_path), "--dry-run"])
    assert r.exit_code == 0, r.output
    # Per-step markers from the Progress class show up in dry-run mode.
    assert "[1/17]" in r.output
    assert "validate_spec" in r.output
    # The spec banner identifies the bug.
    assert "BUG-CLI" in r.output


def test_process_quiet_flag_suppresses_progress(
    valid_spec_path: pathlib.Path,
) -> None:
    """`process --dry-run --quiet` suppresses per-step lines but still
    emits the final status."""
    runner = CliRunner()
    r = runner.invoke(
        cli, ["process", str(valid_spec_path), "--dry-run", "--quiet"]
    )
    assert r.exit_code == 0, r.output
    # No per-step markers.
    assert "[1/17]" not in r.output
    assert "validate_spec" not in r.output
    # No spec banner.
    assert "BUG-CLI" not in r.output
    # Final status MUST still appear.
    assert "Status:" in r.output
    assert "SKIPPED" in r.output


def test_process_dir_default_is_verbose(
    two_spec_batch_dir: pathlib.Path,
) -> None:
    """`process-dir --dry-run` (no flags) emits per-step progress markers."""
    runner = CliRunner()
    r = runner.invoke(
        cli, ["process-dir", str(two_spec_batch_dir), "--dry-run"]
    )
    assert r.exit_code == 0, r.output
    # Each spec produces its own banner + step markers.
    assert "BUG-001" in r.output
    assert "BUG-002" in r.output
    assert "[1/17]" in r.output


def test_process_dir_quiet_flag_suppresses_per_step_output(
    two_spec_batch_dir: pathlib.Path,
) -> None:
    """`process-dir --dry-run --quiet` suppresses per-step output."""
    runner = CliRunner()
    r = runner.invoke(
        cli,
        ["process-dir", str(two_spec_batch_dir), "--dry-run", "--quiet"],
    )
    assert r.exit_code == 0, r.output
    # No per-step markers.
    assert "[1/17]" not in r.output
    # Batch outcome write line still emitted.
    assert "Batch outcome" in r.output or "batch_outcome.yaml" in r.output


def test_process_dir_writes_batch_outcome_yaml(
    two_spec_batch_dir: pathlib.Path,
) -> None:
    """`process-dir --dry-run` writes a batch_outcome.yaml with the
    expected shape and one entry per spec."""
    runner = CliRunner()
    r = runner.invoke(
        cli, ["process-dir", str(two_spec_batch_dir), "--dry-run"]
    )
    assert r.exit_code == 0, r.output

    batch_outcome = two_spec_batch_dir / "batch_outcome.yaml"
    assert batch_outcome.exists(), (
        f"expected batch_outcome.yaml at {batch_outcome}; "
        f"stdout was:\n{r.output}"
    )
    data = yaml.safe_load(batch_outcome.read_text())

    # Top-level shape
    for key in (
        "tool_version", "started_at", "ended_at",
        "total", "shipped", "failed", "skipped", "aborted", "specs",
    ):
        assert key in data, f"missing key: {key}"
    assert data["tool_version"] == "0.1.0"
    assert data["total"] == 2
    # Dry-run reports SKIPPED for each spec (workflow returns SKIPPED in
    # dry-run because nothing was actually pushed).
    assert data["skipped"] == 2
    assert data["shipped"] == 0
    assert data["failed"] == 0
    assert data["aborted"] == 0

    # Per-spec records
    assert len(data["specs"]) == 2
    bug_ids = {r["bug_id"] for r in data["specs"]}
    assert bug_ids == {"BUG-001", "BUG-002"}
    for record in data["specs"]:
        assert "status" in record
        assert "outcome_path" in record
        assert "pr_url" in record
        assert "error" in record
