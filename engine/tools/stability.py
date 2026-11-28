"""Ranking-stability probe (#17): does the top 10 survive small parameter changes?

Runs the deterministic pipeline (no LLM, no embeddings) several times with different
`--max-commits` values and reports the Jaccard similarity of the top-K finding sets.

Usage:
    python -m engine.tools.stability --repo /path/to/Artemis --max-commits 800 1000 1200
"""

from __future__ import annotations

import argparse
import itertools
import json
import tempfile
from pathlib import Path

from engine.run import run_pipeline


def jaccard(a: set[str], b: set[str]) -> float:
    return 1.0 if not a and not b else len(a & b) / len(a | b)


def top_sets(repo: Path, values: list[int], top_k: int) -> dict[int, list[str]]:
    sets: dict[int, list[str]] = {}
    for value in values:
        with tempfile.TemporaryDirectory(prefix="checkgpt_stability_") as tmp:
            report = run_pipeline(
                repo_root=repo,
                out_dir=Path(tmp),
                max_commits=value,
                top_k=top_k,
                use_llm=False,
                enable_embeddings=False,
            )
        sets[value] = [f.id for f in report.findings]
    return sets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Top-K ranking stability across --max-commits values")
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--max-commits", type=int, nargs="+", default=[800, 1000, 1200])
    parser.add_argument("--top-k", type=int, default=10)
    args = parser.parse_args(argv)
    sets = top_sets(args.repo, args.max_commits, args.top_k)
    pairs = {
        f"{a}-{b}": round(jaccard(set(sets[a]), set(sets[b])), 3)
        for a, b in itertools.combinations(args.max_commits, 2)
    }
    print(json.dumps({"top_k": args.top_k, "jaccard": pairs, "min": min(pairs.values()), "sets": sets}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
