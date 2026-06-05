"""bugspec — automate the file-an-upstream-PR workflow from a YAML spec.

v0.2.0 — two-pass UX redesign. Pass 1 (steps 1-14) runs through sanity
tests and prints an annotated log tree; pass 2 (steps 15-17) pushes the
branch and opens the PR. The state machine in workflow.detect_state
dispatches between the two passes based on the on-disk outcome.yaml.
"""

__version__ = "0.2.0"
