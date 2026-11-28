"""LLM Judge layer: temperature=0, strict JSON, Top 10 findings + exact code slices ONLY."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

from engine.config import (
    DEFAULT_LLM_MODEL,
    LLM_PRICE_EUR_PER_1M_INPUT,
    LLM_PRICE_EUR_PER_1M_OUTPUT,
)
from engine.models import Finding
from engine.scoring import DeterministicFinding


@dataclass
class JudgeResult:
    findings: list[Finding]
    llm_model: str | None
    input_tokens: int
    output_tokens: int
    cost_eur: float


def _extract_code_slice(repo_root: Path, rel_path: str, start_line: int, end_line: int, context: int = 8) -> str:
    """Read only the exact referenced line window (+ small context) for the LLM prompt."""
    abs_path = repo_root / rel_path
    try:
        lines = abs_path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    lo = max(1, start_line - context)
    hi = min(len(lines), end_line + context)
    numbered = [f"{ln}: {lines[ln - 1]}" for ln in range(lo, hi + 1)]
    return "\n".join(numbered)


def _build_prompt_payload(repo_root: Path, findings: list[DeterministicFinding]) -> list[dict]:
    items = []
    for f in findings:
        slices = []
        for ref in f.evidence_refs[:2]:
            snippet = _extract_code_slice(repo_root, ref.file, ref.start_line, ref.end_line)
            if snippet:
                slices.append(
                    {
                        "file": ref.file,
                        "lines": f"{ref.start_line}-{ref.end_line}",
                        "snippet": snippet[:1500],
                    }
                )
        items.append(
            {
                "id": f.id,
                "category": f.category,
                "title": f.title,
                "score": f.score,
                "deterministic_facts": f.deterministic_facts,
                "code_slices": slices,
            }
        )
    return items


def run_llm_judge(
    repo_root: Path,
    det_findings: list[DeterministicFinding],
    use_llm: bool = True,
    model: str = DEFAULT_LLM_MODEL,
) -> JudgeResult:
    """Enrich Top 10 deterministic findings with LLM diagnosis & fix, or use deterministic fallback."""
    api_key = os.environ.get("OPENAI_API_KEY")
    base_url = os.environ.get("OPENAI_BASE_URL")

    llm_map: dict[str, dict[str, str]] = {}
    used_model: str | None = None
    in_tokens = 0
    out_tokens = 0

    if use_llm and api_key and det_findings:
        try:
            from openai import OpenAI

            client = OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)
            payload = _build_prompt_payload(repo_root, det_findings)
            system_msg = (
                "You are a Principal Software Architect judging deterministically verified architectural findings. "
                "You MUST NOT invent facts, file paths, or metrics. Base your diagnosis strictly on the "
                "deterministic_facts and code_slices provided. Return ONLY valid JSON with shape: "
                '{"judgments": [{"id": "<finding_id>", "llm_diagnosis": "<2-3 crisp sentences>", '
                '"actionable_fix": "<concrete refactoring step with class/module names>"}]}'
            )
            resp = client.chat.completions.create(
                model=model,
                temperature=0,
                response_format={"type": "json_object"},
                messages=[
                    {"role": "system", "content": system_msg},
                    {"role": "user", "content": json.dumps(payload, indent=2)},
                ],
            )
            used_model = model
            if resp.usage:
                in_tokens = int(resp.usage.prompt_tokens or 0)
                out_tokens = int(resp.usage.completion_tokens or 0)
            content = resp.choices[0].message.content or "{}"
            parsed = json.loads(content)
            for item in parsed.get("judgments", []):
                if isinstance(item, dict) and "id" in item:
                    llm_map[item["id"]] = item
        except Exception as exc:
            # Never crash the deterministic pipeline on transient LLM failure
            used_model = f"{model} (fallback: {type(exc).__name__})"

    cost_eur = round(
        (in_tokens / 1_000_000) * LLM_PRICE_EUR_PER_1M_INPUT
        + (out_tokens / 1_000_000) * LLM_PRICE_EUR_PER_1M_OUTPUT,
        6,
    )

    final_findings: list[Finding] = []
    for rank, df in enumerate(det_findings, start=1):
        judged = llm_map.get(df.id, {})
        final_findings.append(
            Finding(
                id=df.id,
                rank=rank,
                category=df.category,
                severity=df.severity,
                title=df.title,
                score=df.score,
                score_breakdown=df.score_breakdown,
                deterministic_facts=df.deterministic_facts,
                llm_diagnosis=judged.get("llm_diagnosis") or df.default_diagnosis,
                actionable_fix=judged.get("actionable_fix") or df.default_fix,
                affected_nodes=df.affected_nodes,
                affected_edges=df.affected_edges,
                evidence_refs=df.evidence_refs,
            )
        )

    return JudgeResult(
        findings=final_findings,
        llm_model=used_model,
        input_tokens=in_tokens,
        output_tokens=out_tokens,
        cost_eur=cost_eur,
    )
