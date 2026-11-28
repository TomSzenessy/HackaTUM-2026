"""#23: bounded candidate classes, one read per file, explicit backend routing, CLI guards."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

import engine.evaluation.embedding_backends as backends
import engine.evaluation.embeddings as emb
from engine.evaluation.embedding_backends import embed_texts_detailed
from engine.evaluation.embeddings import MAX_CANDIDATE_CLASSES, candidate_classes
from engine.tools.embeddings_cli import main as emb_cli
from engine.core.code import ClassInfo, MethodInfo


def _pf(path: str, module: str, n_classes: int = 1):
    classes = [
        ClassInfo(name=f"C{i}", start_line=1, end_line=2, loc=2,
                  methods=[MethodInfo(f"C{i}", "a", 1, 1, 1), MethodInfo(f"C{i}", "b", 2, 2, 1)])
        for i in range(n_classes)
    ]
    return SimpleNamespace(source=SimpleNamespace(rel_path=path, module=module, abs_path=Path(path)), classes=classes)


def test_candidates_are_capped_and_neighbours_first() -> None:
    suspicious = _pf("s/S.java", "m:s")
    neighbour = _pf("n/N.java", "m:n")
    others = [_pf(f"o/O{i}.java", "m:s", 3) for i in range(1500)]  # 4,500 classes in the suspect's module
    graph = SimpleNamespace(edges=[SimpleNamespace(source_file="s/S.java", target_file="n/N.java")])
    picked = candidate_classes([(suspicious, suspicious.classes[0])], [suspicious, neighbour, *others], graph)
    assert len(picked) == MAX_CANDIDATE_CLASSES <= 250
    assert [pf.source.rel_path for pf, _ in picked[:2]] == ["s/S.java", "n/N.java"]


def test_each_file_is_read_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "A.java"
    f.write_text("\n".join(f"line {i}" for i in range(50)), encoding="utf-8")
    emb._file_lines.cache_clear()
    opened = []
    real_open = open
    monkeypatch.setattr("builtins.open", lambda *a, **k: (opened.append(a[0]), real_open(*a, **k))[1])
    pf = SimpleNamespace(source=SimpleNamespace(abs_path=f))
    for start in range(1, 40, 5):
        emb._read_code_window(pf, start, start + 3)
    assert opened.count(str(f)) == 1


def test_explicit_openai_backend_ignores_url_heuristics(monkeypatch: pytest.MonkeyPatch) -> None:
    called = {}
    monkeypatch.setattr(backends, "_embed_via_openai", lambda texts, model, base_url, api_key: called.setdefault("openai", [[1.0, 0.0]] * len(texts)))
    monkeypatch.setattr(backends, "_embed_via_ollama", lambda *a, **k: pytest.fail("routed to Ollama"))
    res = embed_texts_detailed(["x"], backend="openai", base_url="https://llm.example.test/custom", model="m")
    assert res.backend == "openai" and "openai" in called


def test_failed_backend_warns_before_tfidf_fallback(monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    def boom(*a, **k):
        raise ConnectionError("down")
    monkeypatch.setattr(backends, "_embed_via_ollama", boom)
    res = embed_texts_detailed(["alpha beta"], backend="ollama", truncate_dim=64)
    assert res.backend == "local-tfidf" and res.dimensions == 64
    assert "ollama backend failed (ConnectionError)" in capsys.readouterr().err


def test_search_on_missing_db_fails_without_creating_it(tmp_path: Path) -> None:
    missing = tmp_path / "missing.duckdb"
    assert emb_cli(["search", "--db", str(missing), "--query", "x", "--backend", "local-tfidf"]) != 0
    assert not missing.exists()


def test_embedding_settings_read_from_dotenv(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "EMBEDDING_BACKEND",
        "EMBEDDING_MODEL",
        "EMBEDDING_BASE_URL",
        "EMBEDDING_API_KEY",
        "OPENAI_API_KEY",
        "OPENAI_BASE_URL",
        "USE_REMOTE_EMBEDDINGS",
    ):
        monkeypatch.delenv(key, raising=False)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "EMBEDDING_BACKEND=openai\n"
        "EMBEDDING_MODEL=text-embedding-3-small\n"
        "EMBEDDING_BASE_URL=https://embed.example.test/v1\n"
        "EMBEDDING_API_KEY=secret-from-dotenv\n",
        encoding="utf-8",
    )
    import engine.core.envfile as envfile

    monkeypatch.setattr(envfile, "_default_env_path", lambda: env_file)
    captured: dict[str, object] = {}

    def fake_openai(texts, model, base_url, api_key):
        captured.update(model=model, base_url=base_url, api_key=api_key)
        return [[1.0, 0.0]] * len(texts)

    monkeypatch.setattr(backends, "_embed_via_openai", fake_openai)
    res = embed_texts_detailed(["hello world"])
    assert res.backend == "openai"
    assert captured == {
        "model": "text-embedding-3-small",
        "base_url": "https://embed.example.test/v1",
        "api_key": "secret-from-dotenv",
    }
