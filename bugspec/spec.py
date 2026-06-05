"""Pydantic v2 models for the upstream-pr-tool YAML spec format.

Schema source of truth: design/Upstream_PR_Tool_Design.md (v2 post-Council),
"Spec format / Schema" section. Every field in the design's example YAML is
modelled here, including OPTIONAL fields.

Key invariants enforced at model-construction time:
  - `green_commits` and `artifacts.green_patches` are PARALLEL lists (same length).
  - `expected_exit` accepts exactly the literal "zero", the literal "nonzero",
    or an integer (exact-match return code).
  - `provenance.qpb` is an open dict — QPB v1.6.x may add arbitrary fields
    under that subkey without breaking the schema.

Artifact paths in the YAML are written RELATIVE to the spec file's directory.
`BugSpec.from_yaml(path)` loads + resolves; `validate_artifacts_exist()` then
reports which (if any) referenced files are missing on disk.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Union

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# --- Reusable types ----------------------------------------------------------

# `expected_exit` is a discriminated value: "zero", "nonzero", or an exact int.
# A custom validator (see CommandSpec / RedTestSpec / GreenTestSpec below)
# enforces the string options; pydantic's Union resolves int vs str natively.
ExpectedExit = Union[Literal["zero", "nonzero"], int]


def _validate_expected_exit(v: Any) -> Any:
    """Coerce + validate the `expected_exit` field.

    Accepts:
      - the string literals "zero" or "nonzero"
      - an integer (exact-match return code)
    Rejects any other string or type with a clear ValueError.
    """
    if isinstance(v, bool):
        # bool is a subclass of int in Python; reject explicitly so True/False
        # in YAML doesn't silently become exit code 1/0.
        raise ValueError(
            "expected_exit must be 'zero', 'nonzero', or an integer "
            f"(got bool: {v!r})"
        )
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        if v in ("zero", "nonzero"):
            return v
        raise ValueError(
            "expected_exit string must be 'zero' or 'nonzero' "
            f"(got {v!r})"
        )
    raise ValueError(
        "expected_exit must be 'zero', 'nonzero', or an integer "
        f"(got {type(v).__name__}: {v!r})"
    )


# --- Sub-models --------------------------------------------------------------


class UpstreamSpec(BaseModel):
    """Upstream repo identity (the PR target)."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    repo: str
    base_branch: str = "main"
    # Short SHA the patches were generated against. Optional: when present the
    # tool verifies upstream HEAD matches and fails-closed-in-batch / prompts in
    # TTY if it differs; when absent the SHA check is skipped (per design v2).
    expected_head_sha: str | None = None


class ForkSpec(BaseModel):
    """Fork identity + local clone location."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    repo: str
    # Where the fork is cloned locally. Optional: when absent the tool defaults
    # to <log-dir>/clones/<upstream.owner>-<upstream.repo>/ at runtime.
    clone_dir: str | None = None


class ArtifactsSpec(BaseModel):
    """Filesystem paths to the patches + PR-body + writeup.

    Paths are stored RELATIVE in the YAML. `BugSpec.from_yaml` resolves them
    against the spec file's directory and re-binds the resolved absolute paths.
    """

    model_config = ConfigDict(extra="forbid")

    red_patch: Path
    # LIST — parallel to BugSpec.green_commits. Single-fix bugs have one
    # element; refactor-then-fix bugs have 2+. Length-equality is enforced
    # in BugSpec.model_validator.
    green_patches: list[Path]
    pr_body: Path
    writeup: Path | None = None


class CommitSpec(BaseModel):
    """Commit message metadata (one per red / green commit)."""

    model_config = ConfigDict(extra="forbid")

    message: str


class CommandSpec(BaseModel):
    """Base shape for `red_test`, `green_test`, and `sanity_tests[i]`.

    All four match-fields (literal substring + regex × stdout + stderr) are
    optional; any combination may be set, and ALL must match for the test
    verification to pass.

    (Named `CommandSpec` rather than `TestCommandSpec` so pytest doesn't
    mis-collect it as a test class via the `Test*` prefix heuristic.)
    """

    model_config = ConfigDict(extra="forbid")

    command: str
    expected_exit: ExpectedExit
    expected_stdout_match: str | None = None
    expected_stdout_match_regex: str | None = None
    expected_stderr_match: str | None = None
    expected_stderr_match_regex: str | None = None
    # Default 1800s (30 min) per design — applies to test commands; git-op
    # timeouts are handled at the subprocess_runner layer.
    timeout_seconds: int = 1800

    @field_validator("expected_exit", mode="before")
    @classmethod
    def _normalize_expected_exit(cls, v: Any) -> Any:
        return _validate_expected_exit(v)


class SanityTestSpec(CommandSpec):
    """A `sanity_tests` entry — same shape as CommandSpec plus `name`."""

    name: str


class PRSpec(BaseModel):
    """PR opening parameters passed to `gh pr create`."""

    model_config = ConfigDict(extra="forbid")

    title: str
    draft: bool = False
    labels: list[str] = Field(default_factory=list)


class ProvenanceQPBSpec(BaseModel):
    """Reserved subkey for QPB v1.6.x structured fields.

    Open by design: accepts arbitrary keys so QPB can add metadata without
    needing a schema bump on this tool's side.
    """

    model_config = ConfigDict(extra="allow")


class ProvenanceSpec(BaseModel):
    """Optional provenance block — surfaced in the evidence display."""

    model_config = ConfigDict(extra="forbid")

    discovered_by: str | None = None
    run_directory: str | None = None
    related_prs: list[str] = Field(default_factory=list)
    qpb: ProvenanceQPBSpec | None = None


# --- Top-level model ---------------------------------------------------------


class BugSpec(BaseModel):
    """Top-level model — one BugSpec per YAML file."""

    model_config = ConfigDict(extra="forbid")

    bug_id: str
    title: str
    upstream: UpstreamSpec
    fork: ForkSpec
    artifacts: ArtifactsSpec
    branch: str
    red_commit: CommitSpec
    # LIST — parallel to artifacts.green_patches; see model_validator below.
    green_commits: list[CommitSpec]
    red_test: CommandSpec
    green_test: CommandSpec
    pr: PRSpec
    sanity_tests: list[SanityTestSpec] = Field(default_factory=list)
    provenance: ProvenanceSpec | None = None

    # The spec file's parent directory, captured at load time so artifact
    # paths can be resolved relative to it. Not part of the YAML; set by
    # `from_yaml` after construction.
    _spec_dir: Path | None = None

    @model_validator(mode="after")
    def _check_green_parallel_lists(self) -> "BugSpec":
        """Enforce: len(green_commits) == len(artifacts.green_patches)."""
        gc = len(self.green_commits)
        gp = len(self.artifacts.green_patches)
        if gc != gp:
            raise ValueError(
                "green_commits and artifacts.green_patches must be parallel "
                f"lists of the same length (got green_commits={gc}, "
                f"artifacts.green_patches={gp})"
            )
        if gc == 0:
            raise ValueError(
                "green_commits must have at least one entry "
                "(every bug needs at least one fix commit)"
            )
        return self

    # --- Loading + resolution -------------------------------------------------

    @classmethod
    def from_yaml(cls, path: str | Path) -> "BugSpec":
        """Load a spec from a YAML file and resolve artifact paths.

        Artifact paths in YAML are written relative to the spec file's
        directory; after construction we rewrite each artifact field to an
        absolute path anchored at that directory.
        """
        spec_path = Path(path).expanduser().resolve()
        if not spec_path.is_file():
            raise FileNotFoundError(f"Spec file not found: {spec_path}")

        with spec_path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)

        if not isinstance(data, dict):
            raise ValueError(
                f"Spec file {spec_path} must contain a YAML mapping at the "
                f"top level (got {type(data).__name__})"
            )

        spec = cls.model_validate(data)
        spec_dir = spec_path.parent
        # NB: model_config has extra="forbid" + no private attribute support
        # via plain assignment, so we use object.__setattr__ for the private
        # `_spec_dir` field.
        object.__setattr__(spec, "_spec_dir", spec_dir)
        spec._resolve_artifact_paths(spec_dir)
        return spec

    def _resolve_artifact_paths(self, spec_dir: Path) -> None:
        """Rewrite artifact paths to absolute, anchored at `spec_dir`."""
        a = self.artifacts
        a.red_patch = (spec_dir / a.red_patch).resolve()
        a.green_patches = [(spec_dir / p).resolve() for p in a.green_patches]
        a.pr_body = (spec_dir / a.pr_body).resolve()
        if a.writeup is not None:
            a.writeup = (spec_dir / a.writeup).resolve()

    @property
    def spec_dir(self) -> Path | None:
        """Directory the spec was loaded from (None if built in-memory)."""
        return self._spec_dir

    # --- Filesystem checks ----------------------------------------------------

    def validate_artifacts_exist(self) -> list[Path]:
        """Return the list of artifact files that do NOT exist on disk.

        Empty list means all artifacts are present. Caller decides whether a
        missing writeup (the only optional artifact) is fatal.
        """
        missing: list[Path] = []
        a = self.artifacts
        if not a.red_patch.is_file():
            missing.append(a.red_patch)
        for p in a.green_patches:
            if not p.is_file():
                missing.append(p)
        if not a.pr_body.is_file():
            missing.append(a.pr_body)
        if a.writeup is not None and not a.writeup.is_file():
            missing.append(a.writeup)
        return missing
