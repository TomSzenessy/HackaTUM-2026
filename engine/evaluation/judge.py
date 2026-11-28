"""LLM Judge layer: temperature=0, strict JSON, Top 10 findings + exact code slices ONLY."""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from engine.core.config import (
    DEFAULT_LLM_MODEL,
    JUDGE_MAX_TOKENS,
    JUDGE_TIMEOUT_SECONDS,
    LLM_PRICE_EUR_PER_1M_INPUT,
    LLM_PRICE_EUR_PER_1M_OUTPUT,
)
from engine.core.envfile import get_setting
from engine.core.models import Finding
from engine.evaluation.ranking import DeterministicFinding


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


SYSTEM_PROMPT = (
    "You are a Principal Software Architect judging deterministically verified architectural findings. "
    "You MUST NOT invent facts, file paths, or metrics. Base your diagnosis strictly on the "
    "deterministic_facts and code_slices provided. Return ONLY valid JSON with shape: "
    '{"judgments": [{"id": "<finding_id>", "llm_diagnosis": "<2-3 crisp sentences>", '
    '"actionable_fix": "<concrete refactoring step with class/module names>"}]}'
)


def _clean_text(value: Any) -> str | None:
    """Only a non-blank string is a usable judgement field; anything else falls back (#21)."""
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def parse_judgments(content: str) -> dict[str, dict[str, str]]:
    """Tolerantly parse the model answer into {finding_id: {field: text}}.

    Accepts {"judgments": [...]} or a bare top-level list; ignores non-dict items, missing ids,
    and non-string fields. Raises ValueError only when the content is not JSON at all.
    """
    try:
        parsed = json.loads(content or "{}")
    except json.JSONDecodeError as error:
        raise ValueError(f"LLM answer is not JSON: {error.msg}") from error
    items = parsed.get("judgments") if isinstance(parsed, dict) else parsed
    if not isinstance(items, list):
        return {}
    judged: dict[str, dict[str, str]] = {}
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        fields = {
            key: text
            for key in ("llm_diagnosis", "actionable_fix")
            if (text := _clean_text(item.get(key))) is not None
        }
        if fields:
            judged[item["id"]] = fields
    return judged


def default_cache_dir() -> Path:
    """Judge answers are cached outside git (#7): CHECKGPT_CACHE_DIR (environment or `.env`, #75) or
    <project>/.cache/checkgpt/judge."""
    override = get_setting("CHECKGPT_CACHE_DIR")
    return Path(override) if override else Path(__file__).resolve().parents[2] / ".cache" / "checkgpt" / "judge"


def judge_cache_key(model: str, determinism_hash: str, payload: list[dict]) -> str:
    """Same model + same deterministic analysis + same prompt => same answer, so reuse it."""
    raw = json.dumps({"model": model, "hash": determinism_hash, "system": SYSTEM_PROMPT, "payload": payload},
                     sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:32]


def _warn(message: str) -> None:
    print(f"[checkgpt] LLM judge: {message}", file=sys.stderr)


def run_llm_judge(
    repo_root: Path,
    det_findings: list[DeterministicFinding],
    use_llm: bool = True,
    model: str = DEFAULT_LLM_MODEL,
    client: Any | None = None,
    determinism_hash: str | None = None,
    cache_dir: Path | None = None,
) -> JudgeResult:
    """Enrich Top 10 deterministic findings with LLM diagnosis & fix, or use deterministic fallback.

    The key comes from the environment or the gitignored `.env` (OPENAI_API_KEY, optional
    OPENAI_BASE_URL); placeholders count as unset. Any provider or parsing failure falls back
    per finding and field to the deterministic text and is reported on stderr, never raised.
    """
    llm_map: dict[str, dict[str, str]] = {}
    used_model: str | None = None
    in_tokens = 0
    out_tokens = 0

    cache_path: Path | None = None
    if use_llm and det_findings and determinism_hash:
        payload_for_key = _build_prompt_payload(repo_root, det_findings)
        cache_path = (cache_dir or default_cache_dir()) / f"{judge_cache_key(model, determinism_hash, payload_for_key)}.json"
        if cache_path.is_file():
            try:
                cached = json.loads(cache_path.read_text(encoding="utf-8"))
                llm_map = {k: v for k, v in cached.get("judgments", {}).items() if isinstance(v, dict)}
                used_model = f"{model} (cached)"
                use_llm = False  # answered from cache: no request, no spend this run
            except (OSError, json.JSONDecodeError):
                cache_path.unlink(missing_ok=True)

    if use_llm and det_findings:
        if client is None:
            api_key = get_setting("OPENAI_API_KEY")
            base_url = get_setting("OPENAI_BASE_URL")
            if api_key:
                try:
                    from openai import OpenAI

                    client = OpenAI(api_key=api_key, base_url=base_url) if base_url else OpenAI(api_key=api_key)
                except Exception as exc:  # missing package or bad config
                    _warn(f"client unavailable ({type(exc).__name__}); using deterministic fallback")
            else:
                _warn("no OPENAI_API_KEY in environment or .env; using deterministic fallback")
        if client is not None:
            try:
                payload = _build_prompt_payload(repo_root, det_findings)
                resp = client.chat.completions.create(
                    model=model,
                    temperature=0,
                    max_tokens=JUDGE_MAX_TOKENS,
                    timeout=JUDGE_TIMEOUT_SECONDS,
                    response_format={"type": "json_object"},
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": json.dumps(payload, indent=2)},
                    ],
                )
                usage = getattr(resp, "usage", None)
                if usage:
                    # Tokens were spent even if the answer turns out unusable, so cost stays truthful.
                    in_tokens = int(getattr(usage, "prompt_tokens", 0) or 0)
                    out_tokens = int(getattr(usage, "completion_tokens", 0) or 0)
                content = resp.choices[0].message.content or "{}"
                llm_map = parse_judgments(content)
                used_model = model
                if cache_path is not None and llm_map:
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(
                        json.dumps({"model": model, "judgments": llm_map}, indent=1, sort_keys=True), encoding="utf-8"
                    )
            except Exception as exc:
                used_model = f"{model} (fallback: {type(exc).__name__})"
                _warn(f"request or parse failed ({type(exc).__name__}); using deterministic fallback")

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
