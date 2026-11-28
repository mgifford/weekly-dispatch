"""Editorial pipeline: evidence -> story -> dialogue -> claims -> review."""

from .linter import apply_overrides, lint_script  # noqa: F401
from .writer import draft_dialogue  # noqa: F401

__all__ = ["apply_overrides", "lint_script", "draft_dialogue"]
