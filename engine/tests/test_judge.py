"""#21: the LLM judge tolerates malformed answers, bounds requests, and reads keys safely."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from engine.core.config import JUDGE_MAX_TOKENS, JUDGE_TIMEOUT_SECONDS
from engine.core.envfile import get_setting
from engine.evaluation.judge import run_llm_judge
from engine.core.models import EvidenceRef, ScoreBreakdown
from engine.evaluation.ranking import DeterministicFinding


def _finding(fid: str) -> DeterministicFinding:
    return DeterministicFinding(
        id=fid, category="cycle", severity="high", title=f"T {fid}", score=10.0,
        score_breakdown=ScoreBreakdown(severity=1, reach=1, churn=1),
        deterministic_facts=["fact"], affected_nodes=[], affected_edges=[],
        evidence_refs=[EvidenceRef(file="missing.java", start_line=1, end_line=1)],
        default_diagnosis="default diagnosis", default_fix="default fix",
    )


class FakeClient:
    def __init__(self, content: str, usage: tuple[int, int] = (1_000_000, 1_000_000), error: Exception | None = None):
        self.calls: list[dict[str, Any]] = []
        self._content, self._usage, self._error = content, usage, error
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if self._error:
            raise self._error
        return SimpleNamespace(
            usage=SimpleNamespace(prompt_tokens=self._usage[0], completion_tokens=self._usage[1]),
            choices=[SimpleNamespace(message=SimpleNamespace(content=self._content))],
        )


@pytest.mark.parametrize(
    "content",
    [
        json.dumps({"judgments": [{"id": "a", "llm_diagnosis": ["list"], "actionable_fix": "   "}]}),
        json.dumps({"judgments": None}),
        json.dumps([{"id": "a", "llm_diagnosis": 3}]),
        "not json at all",
    ],
)
def test_malformed_answers_fall_back_per_field(tmp_path: Path, content: str) -> None:
    result = run_llm_judge(tmp_path, [_finding("a")], client=FakeClient(content))
    assert result.findings[0].llm_diagnosis == "default diagnosis"
    assert result.findings[0].actionable_fix == "default fix"


def test_top_level_list_answer_is_accepted(tmp_path: Path) -> None:
    content = json.dumps([{"id": "a", "llm_diagnosis": "Real diagnosis.", "actionable_fix": 7}])
    result = run_llm_judge(tmp_path, [_finding("a")], client=FakeClient(content))
    assert result.findings[0].llm_diagnosis == "Real diagnosis."
    assert result.findings[0].actionable_fix == "default fix"


def test_valid_answer_updates_fields_cost_and_bounds_request(tmp_path: Path) -> None:
    content = json.dumps({"judgments": [{"id": "a", "llm_diagnosis": "D.", "actionable_fix": "F."}]})
    client = FakeClient(content)
    result = run_llm_judge(tmp_path, [_finding("a")], client=client)
    assert (result.findings[0].llm_diagnosis, result.findings[0].actionable_fix) == ("D.", "F.")
    assert result.cost_eur == pytest.approx(0.14 + 0.56)
    assert client.calls[0]["timeout"] == JUDGE_TIMEOUT_SECONDS
    assert client.calls[0]["max_tokens"] == JUDGE_MAX_TOKENS
    assert client.calls[0]["temperature"] == 0


def test_provider_failure_is_reported_not_raised(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    result = run_llm_judge(tmp_path, [_finding("a")], client=FakeClient("", error=TimeoutError("slow")))
    assert result.findings[0].llm_diagnosis == "default diagnosis"
    assert "fallback" in (result.llm_model or "")
    assert "TimeoutError" in capsys.readouterr().err


def test_env_file_placeholders_are_rejected(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text("OPENAI_API_KEY=<your-key>\nOPENAI_BASE_URL='https://example.test/v1'\n", encoding="utf-8")
    assert get_setting("OPENAI_API_KEY", env) is None
    assert get_setting("OPENAI_BASE_URL", env) == "https://example.test/v1"
    env.write_text("OPENAI_API_KEY=sk-test-123\n", encoding="utf-8")
    assert get_setting("OPENAI_API_KEY", env) == "sk-test-123"
    monkeypatch.setenv("OPENAI_API_KEY", "from-process")
    assert get_setting("OPENAI_API_KEY", env) == "from-process"


def test_second_run_is_served_from_cache(tmp_path: Path) -> None:
    content = json.dumps({"judgments": [{"id": "a", "llm_diagnosis": "Cached D.", "actionable_fix": "Cached F."}]})
    first_client = FakeClient(content)
    first = run_llm_judge(tmp_path, [_finding("a")], client=first_client, determinism_hash="sha256:x", cache_dir=tmp_path / "c")
    assert len(first_client.calls) == 1 and first.cost_eur > 0
    second_client = FakeClient("should not be called")
    second = run_llm_judge(tmp_path, [_finding("a")], client=second_client, determinism_hash="sha256:x", cache_dir=tmp_path / "c")
    assert second_client.calls == []
    assert second.findings[0].llm_diagnosis == "Cached D." and second.cost_eur == 0
    assert "cached" in (second.llm_model or "")
    third_client = FakeClient(content)
    run_llm_judge(tmp_path, [_finding("a")], client=third_client, determinism_hash="sha256:other", cache_dir=tmp_path / "c")
    assert len(third_client.calls) == 1  # a different analysis is a cache miss


def test_naive_llm_baseline_is_deterministic(tmp_path: Path) -> None:
    from engine.evaluation.cost import estimate_tokens, naive_llm_baseline
    from engine.core.code import SourceFile

    f = tmp_path / "A.java"
    f.write_text("x" * 4000, encoding="utf-8")
    tokens = estimate_tokens([SourceFile(rel_path="A.java", abs_path=f, language="java", module="m", layer="l")])
    assert tokens == 1000
    base = naive_llm_baseline(1_000_000)
    assert base["context_windows"] == 5 and base["cost_eur"] == pytest.approx(0.14)


def test_cache_dir_set_in_dotenv_is_used(tmp_path: Path, monkeypatch) -> None:
    """CHECKGPT_CACHE_DIR in `.env` counts like the process environment (#75)."""
    import engine.core.envfile as envfile
    from engine.evaluation.judge import default_cache_dir

    env_file = tmp_path / ".env"
    env_file.write_text(f"CHECKGPT_CACHE_DIR={tmp_path / 'cache'}\n", encoding="utf-8")
    monkeypatch.delenv("CHECKGPT_CACHE_DIR", raising=False)
    monkeypatch.setattr(envfile, "_default_env_path", lambda: env_file)
    assert default_cache_dir() == tmp_path / "cache"
