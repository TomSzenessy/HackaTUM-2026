"""Cost contrast (#13): the analysed source as LLM input vs. what the pipeline actually sends.

Token counts use the common ~4 characters per token heuristic over the exact bytes of every
analysed source file (deterministic, no tokenizer download). Prices are the configured judge
input price, so the comparison uses the same model the pipeline pays for.
"""

from __future__ import annotations

import math
from collections.abc import Iterable

from engine.core.config import LLM_PRICE_EUR_PER_1M_INPUT
from engine.core.code import SourceFile

CHARS_PER_TOKEN = 4
CONTEXT_WINDOW_TOKENS = 200_000


def estimate_tokens(files: Iterable[SourceFile]) -> int:
    total = 0
    for sf in files:
        try:
            total += sf.abs_path.stat().st_size
        except OSError:
            continue
    return total // CHARS_PER_TOKEN


def naive_llm_baseline(tokens: int) -> dict[str, float | int]:
    """One read of the whole analysed source: tokens, EUR at the judge's input price, context windows needed."""
    return {
        "tokens": tokens,
        "cost_eur": round(tokens / 1_000_000 * LLM_PRICE_EUR_PER_1M_INPUT, 4),
        "context_windows": math.ceil(tokens / CONTEXT_WINDOW_TOKENS) if tokens else 0,
    }
