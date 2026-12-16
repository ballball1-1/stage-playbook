"""Stage Playbook standalone CLI and tooling library (Python 3.9+ stdlib only)."""

from pathlib import Path

VERSION = "0.4.0"
REPO_ROOT = Path(__file__).resolve().parent.parent
CORE_SKILLS = ("sp", "sp-shape", "sp-verify", "sp-retro", "sp-board")
SUB_SKILLS = ("sp-shape", "sp-verify", "sp-retro", "sp-board")
