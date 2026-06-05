"""Unit tests for bugspec.spec.

Coverage target per design acceptance criterion #5: >=90% line coverage on
spec.py. The tests parametrize loading of all 4 gson example specs, exercise
the expected_exit validator (string + int + reject), prove the parallel-list
constraint, prove provenance.qpb is open, and check artifact-path resolution
+ existence reporting.
"""

from __future__ import annotations

from pathlib import Path

import pytest
import yaml
from pydantic import ValidationError

from bugspec.spec import (
    BugSpec,
    CommitSpec,
    ProvenanceQPBSpec,
    ProvenanceSpec,
    CommandSpec,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
GSON_SPECS_DIR = REPO_ROOT / "examples" / "gson_bugs" / "specs"


# --- Helpers -----------------------------------------------------------------


def _minimal_spec_dict() -> dict:
    """Build a minimal valid spec mapping for in-memory testing."""
    return {
        "bug_id": "BUG-TEST",
        "title": "test spec",
        "upstream": {
            "owner": "google",
            "repo": "gson",
            "base_branch": "main",
        },
        "fork": {
            "owner": "andrewstellman",
            "repo": "gson",
        },
        "artifacts": {
            "red_patch": "patches/red.patch",
            "green_patches": ["patches/green.patch"],
            "pr_body": "pr_descriptions/BUG.md",
        },
        "branch": "qpb/bug-test",
        "red_commit": {"message": "test: red"},
        "green_commits": [{"message": "fix: green"}],
        "red_test": {
            "command": "true",
            "expected_exit": "nonzero",
        },
        "green_test": {
            "command": "true",
            "expected_exit": "zero",
        },
        "pr": {
            "title": "fix: thing",
        },
    }


# --- Parametrized: load all 4 gson specs -------------------------------------


@pytest.mark.parametrize(
    "spec_path",
    # Match BUG-spec files only. Excludes `<bug_id>.outcome.yaml`
    # files that the tool writes alongside specs after a real run.
    sorted(p for p in GSON_SPECS_DIR.glob("*.yaml")
           if not p.name.endswith(".outcome.yaml")),
    ids=lambda p: p.name,
)
def test_load_gson_spec(spec_path: Path) -> None:
    """Each of the 4 gson example specs loads cleanly."""
    spec = BugSpec.from_yaml(spec_path)
    assert spec.bug_id.startswith("BUG-00")
    assert spec.upstream.owner == "google"
    assert spec.upstream.repo == "gson"
    assert spec.upstream.base_branch == "main"
    assert spec.fork.owner == "andrewstellman"
    assert len(spec.green_commits) == len(spec.artifacts.green_patches) == 1
    assert spec.red_test.expected_exit == "nonzero"
    assert spec.green_test.expected_exit == "zero"
    assert spec.green_test.expected_stdout_match_regex == (
        r"Tests run: [1-9]\d*, Failures: 0, Errors: 0"
    )
    assert spec.red_test.timeout_seconds == 1800
    # spec_dir is captured by from_yaml
    assert spec.spec_dir == spec_path.parent


def test_all_gson_artifacts_present() -> None:
    """validate_artifacts_exist() returns [] for every example spec.

    Excludes `<bug_id>.outcome.yaml` files written by the tool after
    real runs — those are output, not input."""
    for spec_path in sorted(GSON_SPECS_DIR.glob("*.yaml")):
        if spec_path.name.endswith(".outcome.yaml"):
            continue
        spec = BugSpec.from_yaml(spec_path)
        missing = spec.validate_artifacts_exist()
        assert missing == [], f"{spec_path.name}: missing {missing}"


# --- expected_exit validator -------------------------------------------------


def test_expected_exit_accepts_literal_zero() -> None:
    t = CommandSpec(command="x", expected_exit="zero")
    assert t.expected_exit == "zero"


def test_expected_exit_accepts_literal_nonzero() -> None:
    t = CommandSpec(command="x", expected_exit="nonzero")
    assert t.expected_exit == "nonzero"


def test_expected_exit_accepts_integer() -> None:
    t = CommandSpec(command="x", expected_exit=1)
    assert t.expected_exit == 1
    t2 = CommandSpec(command="x", expected_exit=137)
    assert t2.expected_exit == 137


def test_expected_exit_rejects_other_strings() -> None:
    with pytest.raises(ValidationError) as exc_info:
        CommandSpec(command="x", expected_exit="success")
    assert "expected_exit" in str(exc_info.value)


def test_expected_exit_rejects_bool() -> None:
    # bool is a subclass of int in Python — make sure True/False don't
    # silently mean exit code 1/0.
    with pytest.raises(ValidationError):
        CommandSpec(command="x", expected_exit=True)


def test_expected_exit_rejects_none() -> None:
    with pytest.raises(ValidationError):
        CommandSpec(command="x", expected_exit=None)


def test_expected_exit_rejects_list() -> None:
    with pytest.raises(ValidationError):
        CommandSpec(command="x", expected_exit=[0])


# --- Parallel-lists constraint -----------------------------------------------


def test_green_commits_must_match_green_patches_length() -> None:
    data = _minimal_spec_dict()
    data["artifacts"]["green_patches"] = ["a.patch", "b.patch"]
    data["green_commits"] = [{"message": "only one"}]
    with pytest.raises(ValidationError) as exc_info:
        BugSpec.model_validate(data)
    assert "parallel" in str(exc_info.value)


def test_green_commits_cannot_be_empty() -> None:
    data = _minimal_spec_dict()
    data["artifacts"]["green_patches"] = []
    data["green_commits"] = []
    with pytest.raises(ValidationError) as exc_info:
        BugSpec.model_validate(data)
    assert "at least one" in str(exc_info.value)


def test_refactor_then_fix_two_commits_two_patches() -> None:
    data = _minimal_spec_dict()
    data["artifacts"]["green_patches"] = ["a.patch", "b.patch"]
    data["green_commits"] = [
        {"message": "refactor: prep"},
        {"message": "fix: actual"},
    ]
    spec = BugSpec.model_validate(data)
    assert len(spec.green_commits) == 2
    assert len(spec.artifacts.green_patches) == 2


# --- provenance.qpb open subkey ---------------------------------------------


def test_provenance_qpb_accepts_arbitrary_fields() -> None:
    data = _minimal_spec_dict()
    data["provenance"] = {
        "discovered_by": "QPB v1.5.8",
        "qpb": {
            "bug_class": "code-spec divergence",
            "confidence": "high",
            "qpb_commit_sha": "a33befa",
            "discovered_at": "2026-06-04T22:56Z",
            # A field nobody knew about yet — should be accepted.
            "future_field_we_havent_invented": {"nested": 42},
        },
    }
    spec = BugSpec.model_validate(data)
    assert spec.provenance is not None
    assert spec.provenance.qpb is not None
    # The model_config = extra="allow" means arbitrary keys land in model_extra
    extras = spec.provenance.qpb.model_dump()
    assert extras["bug_class"] == "code-spec divergence"
    assert extras["future_field_we_havent_invented"] == {"nested": 42}


def test_provenance_qpb_can_be_omitted_entirely() -> None:
    data = _minimal_spec_dict()
    data["provenance"] = {"discovered_by": "human"}
    spec = BugSpec.model_validate(data)
    assert spec.provenance is not None
    assert spec.provenance.qpb is None


def test_provenance_qpb_standalone_model() -> None:
    # Cover ProvenanceQPBSpec construction directly to catch open-config drift.
    p = ProvenanceQPBSpec.model_validate({"anything": 1, "else": "ok"})
    dumped = p.model_dump()
    assert dumped == {"anything": 1, "else": "ok"}


def test_provenance_can_be_omitted_entirely() -> None:
    spec = BugSpec.model_validate(_minimal_spec_dict())
    assert spec.provenance is None


# --- validate_artifacts_exist ------------------------------------------------


def test_validate_artifacts_exist_reports_missing(tmp_path: Path) -> None:
    """Spec referencing nonexistent files reports them all in the list."""
    spec_yaml = tmp_path / "spec.yaml"
    data = _minimal_spec_dict()
    # Reference files we never create.
    data["artifacts"] = {
        "red_patch": "missing_red.patch",
        "green_patches": ["missing_green.patch"],
        "pr_body": "missing_body.md",
        "writeup": "missing_writeup.md",
    }
    spec_yaml.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(spec_yaml)
    missing = spec.validate_artifacts_exist()
    # All four artifact paths missing.
    assert len(missing) == 4
    assert all(isinstance(p, Path) for p in missing)
    names = {p.name for p in missing}
    assert names == {
        "missing_red.patch",
        "missing_green.patch",
        "missing_body.md",
        "missing_writeup.md",
    }


def test_validate_artifacts_exist_empty_when_all_present(tmp_path: Path) -> None:
    """When all referenced files exist, missing list is empty."""
    spec_yaml = tmp_path / "spec.yaml"
    (tmp_path / "red.patch").write_text("red")
    (tmp_path / "green.patch").write_text("green")
    (tmp_path / "body.md").write_text("body")
    data = _minimal_spec_dict()
    data["artifacts"] = {
        "red_patch": "red.patch",
        "green_patches": ["green.patch"],
        "pr_body": "body.md",
        # Writeup omitted — proves the optional-artifact path skip works.
    }
    spec_yaml.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(spec_yaml)
    assert spec.validate_artifacts_exist() == []


def test_validate_artifacts_exist_writeup_missing(tmp_path: Path) -> None:
    """A configured-but-missing writeup IS reported."""
    spec_yaml = tmp_path / "spec.yaml"
    (tmp_path / "red.patch").write_text("red")
    (tmp_path / "green.patch").write_text("green")
    (tmp_path / "body.md").write_text("body")
    data = _minimal_spec_dict()
    data["artifacts"] = {
        "red_patch": "red.patch",
        "green_patches": ["green.patch"],
        "pr_body": "body.md",
        "writeup": "nope.md",
    }
    spec_yaml.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(spec_yaml)
    missing = spec.validate_artifacts_exist()
    assert len(missing) == 1
    assert missing[0].name == "nope.md"


# --- Artifact path resolution ------------------------------------------------


def test_artifact_paths_resolved_relative_to_spec_dir(tmp_path: Path) -> None:
    """Paths in YAML are resolved against the spec file's parent directory."""
    nested = tmp_path / "subdir"
    nested.mkdir()
    spec_yaml = nested / "spec.yaml"
    (nested / "r.patch").write_text("r")
    (nested / "g.patch").write_text("g")
    (nested / "b.md").write_text("b")
    data = _minimal_spec_dict()
    data["artifacts"] = {
        "red_patch": "r.patch",
        "green_patches": ["g.patch"],
        "pr_body": "b.md",
    }
    spec_yaml.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(spec_yaml)
    # Resolved absolute paths anchored at the spec's directory.
    assert spec.artifacts.red_patch == (nested / "r.patch").resolve()
    assert spec.artifacts.green_patches[0] == (nested / "g.patch").resolve()
    assert spec.artifacts.pr_body == (nested / "b.md").resolve()
    assert spec.artifacts.writeup is None
    assert spec.spec_dir == nested


def test_relative_parent_paths_resolved(tmp_path: Path) -> None:
    """`../patches/x.patch` syntax (as used in real specs) resolves."""
    specs_dir = tmp_path / "specs"
    patches_dir = tmp_path / "patches"
    descs_dir = tmp_path / "pr_descriptions"
    specs_dir.mkdir()
    patches_dir.mkdir()
    descs_dir.mkdir()
    (patches_dir / "red.patch").write_text("r")
    (patches_dir / "green.patch").write_text("g")
    (descs_dir / "body.md").write_text("b")
    spec_yaml = specs_dir / "spec.yaml"
    data = _minimal_spec_dict()
    data["artifacts"] = {
        "red_patch": "../patches/red.patch",
        "green_patches": ["../patches/green.patch"],
        "pr_body": "../pr_descriptions/body.md",
    }
    spec_yaml.write_text(yaml.safe_dump(data))
    spec = BugSpec.from_yaml(spec_yaml)
    assert spec.validate_artifacts_exist() == []


# --- File-not-found / shape errors -------------------------------------------


def test_from_yaml_raises_for_missing_spec_file(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        BugSpec.from_yaml(tmp_path / "does_not_exist.yaml")


def test_from_yaml_raises_when_top_level_is_not_mapping(tmp_path: Path) -> None:
    spec_yaml = tmp_path / "spec.yaml"
    spec_yaml.write_text("- a\n- b\n")  # list at top level, not mapping
    with pytest.raises(ValueError) as exc_info:
        BugSpec.from_yaml(spec_yaml)
    assert "mapping" in str(exc_info.value)


def test_unknown_top_level_field_rejected() -> None:
    """`extra="forbid"` at the top level catches typos."""
    data = _minimal_spec_dict()
    data["mystery_field"] = "oops"
    with pytest.raises(ValidationError):
        BugSpec.model_validate(data)


def test_missing_required_field_rejected() -> None:
    data = _minimal_spec_dict()
    del data["bug_id"]
    with pytest.raises(ValidationError) as exc_info:
        BugSpec.model_validate(data)
    assert "bug_id" in str(exc_info.value)


# --- Misc model surface ------------------------------------------------------


def test_pr_defaults() -> None:
    """PR draft defaults to False; labels defaults to []."""
    spec = BugSpec.model_validate(_minimal_spec_dict())
    assert spec.pr.draft is False
    assert spec.pr.labels == []


def test_sanity_tests_default_empty() -> None:
    spec = BugSpec.model_validate(_minimal_spec_dict())
    assert spec.sanity_tests == []


def test_sanity_test_requires_name() -> None:
    data = _minimal_spec_dict()
    data["sanity_tests"] = [
        {"command": "x", "expected_exit": "zero"}  # name missing
    ]
    with pytest.raises(ValidationError):
        BugSpec.model_validate(data)


def test_commit_spec_directly() -> None:
    c = CommitSpec(message="hello")
    assert c.message == "hello"


def test_provenance_spec_directly() -> None:
    p = ProvenanceSpec()
    assert p.discovered_by is None
    assert p.related_prs == []
    assert p.qpb is None


def test_spec_dir_none_for_in_memory_spec() -> None:
    spec = BugSpec.model_validate(_minimal_spec_dict())
    assert spec.spec_dir is None
