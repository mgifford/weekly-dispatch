"""Optional LLM editorial writer — deliberate stub.

The architecture reserves this seam, but shipping an untested prompt path that
can hallucinate numbers would undermine the claim registry. Until the adapter is
implemented and tested against the same linter/claim gates, `--writer llm`
fails with a clear message rather than silently falling back.
"""

from __future__ import annotations

from ..config import Runtime
from ..util import DispatchError


def draft_with_llm(*, evidence: dict, focus: dict, bright: dict | None, runtime: Runtime) -> dict:
    raise DispatchError(
        "The LLM editorial writer is not implemented in this build. "
        "Use the default deterministic writer, or implement dispatch/editorial/llm.py "
        "and prove its output passes lint and claim verification before enabling it."
    )
