"""End-to-end deterministic tests for the Phase 1 analysis engine."""

from __future__ import annotations

import json
import subprocess
from pathlib import Path

from gittools import run_git

import duckdb

from engine.core.models import ArchitectureReport
from engine.run import main as cli_main


def _git(repo: Path, *args: str) -> str:
    return run_git(repo, *args)


def _create_synthetic_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "sample_artemis"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@hackatum.dev")
    _git(repo, "config", "user.name", "HackaTUM Tester")

    # Excluded files that MUST be filtered out
    (repo / "node_modules" / "pkg").mkdir(parents=True)
    (repo / "node_modules" / "pkg" / "index.ts").write_text("export const x = 1;\n")
    (repo / "src" / "main" / "webapp" / "i18n").mkdir(parents=True)
    (repo / "src" / "main" / "webapp" / "i18n" / "en.ts").write_text("export const en = {};\n")

    # Java module A: programming (service + repository with layer violation + web)
    p_svc = repo / "src/main/java/de/tum/cit/aet/artemis/programming/service/ProgService.java"
    p_repo = repo / "src/main/java/de/tum/cit/aet/artemis/programming/repository/ProgRepository.java"
    p_web = repo / "src/main/java/de/tum/cit/aet/artemis/programming/web/ProgResource.java"
    # Java module B: exam (closes cycle with programming)
    e_svc = repo / "src/main/java/de/tum/cit/aet/artemis/exam/service/ExamService.java"
    # ArchUnit test file
    arch_test = repo / "src/test/java/de/tum/cit/aet/artemis/ArtemisArchitectureTest.java"
    # TypeScript frontend file co-changed with ProgResource
    ts_cmp = repo / "src/main/webapp/app/exercises/prog-update.component.ts"
    ts_shared = repo / "src/main/webapp/app/shared/format.ts"

    for f in (p_svc, p_repo, p_web, e_svc, arch_test, ts_cmp, ts_shared):
        f.parent.mkdir(parents=True, exist_ok=True)

    p_svc.write_text(
        """package de.tum.cit.aet.artemis.programming.service;

import de.tum.cit.aet.artemis.exam.service.ExamService;

public class ProgService {
    private int fieldA;
    private int fieldB;
    private int fieldC;
    private ExamService examService;

    public int alpha() { return fieldA; }
    public int beta() { return fieldB; }
    public int gamma() { return fieldC; }
    public int delta() { return examService.getWindow(); }
}
"""
    )
    e_svc.write_text(
        """package de.tum.cit.aet.artemis.exam.service;

import de.tum.cit.aet.artemis.programming.service.ProgService;

public class ExamService {
    private ProgService progService;
    public int getWindow() { return 60; }
    public int callBack() { return progService.alpha(); }
}
"""
    )
    p_web.write_text(
        """package de.tum.cit.aet.artemis.programming.web;

import de.tum.cit.aet.artemis.programming.service.ProgService;

public class ProgResource {
    public static final int LIMIT = 50;
    private ProgService svc;
    public int handle() { return svc.alpha(); }
}
"""
    )
    p_repo.write_text(
        """package de.tum.cit.aet.artemis.programming.repository;

import de.tum.cit.aet.artemis.programming.web.ProgResource;

public class ProgRepository {
    public int limit() { return ProgResource.LIMIT; }
}
"""
    )
    arch_test.write_text(
        """package de.tum.cit.aet.artemis;

class ArtemisArchitectureTest {
    void rule() {
        noClasses().that().resideInAPackage("..repository..")
            .should().dependOnClassesThat().resideInAPackage("..web..");
    }
}
"""
    )
    ts_shared.write_text("export function fmt(x: string): string { return x.trim(); }\n")
    ts_cmp.write_text(
        """import { fmt } from '../shared/format';

export class ProgUpdateComponent {
    title = '';
    save(): string { return fmt(this.title); }
}
"""
    )

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial architecture")

    # Create 4 co-change commits touching ProgResource.java + prog-update.component.ts together
    for i in range(1, 5):
        p_web.write_text(p_web.read_text() + f"// change {i}\n")
        ts_cmp.write_text(ts_cmp.read_text() + f"// change {i}\n")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", f"sync form validation #{i}")

    return repo


def test_end_to_end_cli_and_determinism(tmp_path: Path) -> None:
    repo = _create_synthetic_repo(tmp_path)
    out1 = tmp_path / "out1"
    out2 = tmp_path / "out2"

    rc1 = cli_main(["--repo", str(repo), "--out", str(out1), "--no-llm"])
    rc2 = cli_main(["--repo", str(repo), "--out", str(out2), "--no-llm"])
    assert rc1 == 0
    assert rc2 == 0

    report1 = ArchitectureReport.model_validate_json((out1 / "report.json").read_text())
    report2 = ArchitectureReport.model_validate_json((out2 / "report.json").read_text())
    snippets1 = json.loads((out1 / "code_snippets.json").read_text())

    # 1. 100% deterministic hash across repeated runs
    assert report1.meta.determinism_hash == report2.meta.determinism_hash

    # 2. Aggressive filter excluded node_modules, i18n, and src/test
    file_ids = {f.id for f in report1.graph.files}
    assert all("node_modules" not in fid for fid in file_ids)
    assert all("/i18n/" not in fid for fid in file_ids)
    assert all("/src/test/" not in fid for fid in file_ids)
    assert report1.meta.analyzed_files == 6  # 4 Java + 2 TS

    # 3. ArchUnit rule detected
    assert report1.meta.archunit_rules_detected == 1

    # 4. Tarjan SCC cycle detected between java:programming and java:exam
    categories = {f.category for f in report1.findings}
    assert "cycle" in categories
    assert "layer_violation" in categories
    assert "divergent_change" in categories

    # 5. Every finding's evidence_refs file is present in code_snippets.json
    for finding in report1.findings:
        for ref in finding.evidence_refs:
            assert ref.file in snippets1

    # 6. Embedded DuckDB has the 4 core tables populated, plus the intended-architecture tables (#39)
    from engine.core.db import TABLES

    conn = duckdb.connect(str(out1 / "analysis.duckdb"), read_only=True)
    tables = {row[0] for row in conn.execute("SHOW TABLES").fetchall()}
    assert tables == set(TABLES)
    assert conn.execute("SELECT COUNT(*) FROM files_and_methods").fetchone()[0] > 6
    assert conn.execute("SELECT COUNT(*) FROM dependency_edges").fetchone()[0] >= 4
    assert conn.execute("SELECT COUNT(*) FROM commit_history").fetchone()[0] >= 8
    modules = conn.execute("SELECT COUNT(DISTINCT source_module) + 0 FROM dependency_edges").fetchone()[0]
    assert modules >= 1
    assert conn.execute(
        "SELECT COUNT(*) FROM files_and_methods WHERE method_name IS NOT NULL AND complexity < 1"
    ).fetchone()[0] == 0
    conn.close()


def test_snapshot_label_uses_checkout_history_and_attributes_lcom(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "test@hackatum.dev")
    _git(repo, "config", "user.name", "Test")
    source = repo / "Mixed.java"
    source.write_text("class SmallHelper {}\n")
    _git(repo, "add", "Mixed.java")
    _git(repo, "commit", "-m", "Add helper")
    _git(repo, "tag", "v1")
    source.write_text(
        "class SmallHelper {}\n"
        "class GodClass {\n"
        "  int a;\n  int b;\n"
        "  int alpha() { return a; }\n"
        "  int beta() { return b; }\n}\n"
    )
    _git(repo, "add", "Mixed.java")
    _git(repo, "commit", "-m", "Add a separate class")
    head = _git(repo, "rev-parse", "--short=12", "HEAD")
    for label in ("nightly", "v1"):
        out = tmp_path / label
        assert cli_main([
            "--repo", str(repo), "--out", str(out), "--snapshot", label, "--no-llm", "--no-embeddings",
        ]) == 0
        report = ArchitectureReport.model_validate_json((out / "report.json").read_text())
        assert report.meta.snapshot == label
        assert report.meta.commit_sha == head
        with duckdb.connect(str(out / "analysis.duckdb"), read_only=True) as db:
            assert db.execute(
                "SELECT snapshot, class_name, lcom FROM files_and_methods WHERE method_name IS NULL"
            ).fetchall() == [(label, "GodClass", 1.0)]
            assert db.execute(
                "SELECT DISTINCT snapshot FROM commit_history WHERE file_path = 'Mixed.java'"
            ).fetchall() == [(label,)]
