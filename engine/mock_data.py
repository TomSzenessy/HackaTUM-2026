"""Generates realistic, Pydantic-validated mock datasets for 3 flagship 300k+ LOC repos
so the 3-Repo Switcher, Graph, Findings, Code Viewer, and Snapshot Diff work immediately.

Usage:
    python -m engine.mock_data --out-root web/public/data
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine.exporter import export_static_artifacts
from engine.models import (
    ArchitectureGraph,
    ArchitectureReport,
    EvidenceRef,
    FileNode,
    Finding,
    GraphEdge,
    HealthScores,
    HotspotShift,
    ModuleNode,
    ReportMeta,
    ScoreBreakdown,
    SnapshotDiff,
)


def build_mock_artemis() -> tuple[ArchitectureReport, dict[str, str]]:
    """Return a realistic ls1intum/Artemis report.json + code_snippets.json pair."""
    modules = [
        ModuleNode(
            id="java:core",
            label="core",
            layer="domain",
            language="java",
            file_count=312,
            loc=48200,
            fan_in=6,
            fan_out=3,
            avg_lcom=0.61,
            churn=410,
            in_cycle=True,
            violation_count=2,
            health_score=58.5,
        ),
        ModuleNode(
            id="java:programming",
            label="programming",
            layer="service",
            language="java",
            file_count=428,
            loc=79400,
            fan_in=4,
            fan_out=5,
            avg_lcom=0.72,
            churn=685,
            in_cycle=True,
            violation_count=4,
            health_score=46.2,
        ),
        ModuleNode(
            id="java:assessment",
            label="assessment",
            layer="service",
            language="java",
            file_count=196,
            loc=34100,
            fan_in=4,
            fan_out=4,
            avg_lcom=0.54,
            churn=290,
            in_cycle=True,
            violation_count=1,
            health_score=64.0,
        ),
        ModuleNode(
            id="java:exam",
            label="exam",
            layer="service",
            language="java",
            file_count=215,
            loc=39800,
            fan_in=3,
            fan_out=4,
            avg_lcom=0.59,
            churn=340,
            in_cycle=True,
            violation_count=2,
            health_score=61.4,
        ),
        ModuleNode(
            id="java:exercise",
            label="exercise",
            layer="service",
            language="java",
            file_count=244,
            loc=41500,
            fan_in=5,
            fan_out=4,
            avg_lcom=0.63,
            churn=365,
            in_cycle=False,
            violation_count=1,
            health_score=69.8,
        ),
        ModuleNode(
            id="java:communication",
            label="communication",
            layer="service",
            language="java",
            file_count=142,
            loc=22300,
            fan_in=2,
            fan_out=2,
            avg_lcom=0.38,
            churn=185,
            in_cycle=False,
            violation_count=0,
            health_score=84.5,
        ),
        ModuleNode(
            id="web:exercises",
            label="exercises (TS)",
            layer="client",
            language="typescript",
            file_count=380,
            loc=54600,
            fan_in=2,
            fan_out=3,
            avg_lcom=0.49,
            churn=510,
            in_cycle=False,
            violation_count=1,
            health_score=73.0,
        ),
        ModuleNode(
            id="web:exam",
            label="exam (TS)",
            layer="client",
            language="typescript",
            file_count=210,
            loc=31200,
            fan_in=1,
            fan_out=2,
            avg_lcom=0.44,
            churn=260,
            in_cycle=False,
            violation_count=0,
            health_score=79.5,
        ),
        ModuleNode(
            id="web:shared",
            label="shared (TS)",
            layer="shared",
            language="typescript",
            file_count=265,
            loc=29800,
            fan_in=3,
            fan_out=1,
            avg_lcom=0.35,
            churn=230,
            in_cycle=False,
            violation_count=0,
            health_score=88.0,
        ),
    ]

    f_prog_service = "src/main/java/de/tum/cit/aet/artemis/programming/service/ProgrammingExerciseService.java"
    f_prog_repo = "src/main/java/de/tum/cit/aet/artemis/programming/repository/ProgrammingExerciseRepository.java"
    f_prog_web = "src/main/java/de/tum/cit/aet/artemis/programming/web/ProgrammingExerciseResource.java"
    f_exam_service = "src/main/java/de/tum/cit/aet/artemis/exam/service/ExamDateService.java"
    f_assess_service = "src/main/java/de/tum/cit/aet/artemis/assessment/service/ResultService.java"
    f_core_course = "src/main/java/de/tum/cit/aet/artemis/core/domain/Course.java"
    f_web_prog = "src/main/webapp/app/exercises/programming/manage/programming-exercise-update.component.ts"
    f_web_exam = "src/main/webapp/app/exam/manage/exam-update.component.ts"

    files = [
        FileNode(
            id=f_prog_service,
            label="ProgrammingExerciseService.java",
            module="java:programming",
            layer="service",
            language="java",
            loc=1184,
            class_count=1,
            method_count=46,
            lcom=0.86,
            fan_in=29,
            fan_out=34,
            churn=84,
            in_cycle=True,
            violation_count=1,
        ),
        FileNode(
            id=f_prog_repo,
            label="ProgrammingExerciseRepository.java",
            module="java:programming",
            layer="repository",
            language="java",
            loc=342,
            class_count=1,
            method_count=28,
            lcom=0.41,
            fan_in=41,
            fan_out=9,
            churn=52,
            in_cycle=False,
            violation_count=1,
        ),
        FileNode(
            id=f_prog_web,
            label="ProgrammingExerciseResource.java",
            module="java:programming",
            layer="web",
            language="java",
            loc=620,
            class_count=1,
            method_count=24,
            lcom=0.58,
            fan_in=6,
            fan_out=22,
            churn=67,
            in_cycle=False,
            violation_count=0,
        ),
        FileNode(
            id=f_exam_service,
            label="ExamDateService.java",
            module="java:exam",
            layer="service",
            language="java",
            loc=418,
            class_count=1,
            method_count=19,
            lcom=0.64,
            fan_in=18,
            fan_out=14,
            churn=45,
            in_cycle=True,
            violation_count=1,
        ),
        FileNode(
            id=f_assess_service,
            label="ResultService.java",
            module="java:assessment",
            layer="service",
            language="java",
            loc=765,
            class_count=1,
            method_count=31,
            lcom=0.79,
            fan_in=24,
            fan_out=19,
            churn=61,
            in_cycle=True,
            violation_count=0,
        ),
        FileNode(
            id=f_core_course,
            label="Course.java",
            module="java:core",
            layer="domain",
            language="java",
            loc=512,
            class_count=1,
            method_count=38,
            lcom=0.71,
            fan_in=63,
            fan_out=12,
            churn=73,
            in_cycle=True,
            violation_count=1,
        ),
        FileNode(
            id=f_web_prog,
            label="programming-exercise-update.component.ts",
            module="web:exercises",
            layer="client",
            language="typescript",
            loc=845,
            class_count=1,
            method_count=29,
            lcom=0.74,
            fan_in=8,
            fan_out=27,
            churn=79,
            in_cycle=False,
            violation_count=0,
        ),
        FileNode(
            id=f_web_exam,
            label="exam-update.component.ts",
            module="web:exam",
            layer="client",
            language="typescript",
            loc=390,
            class_count=1,
            method_count=16,
            lcom=0.47,
            fan_in=5,
            fan_out=14,
            churn=38,
            in_cycle=False,
            violation_count=0,
        ),
    ]

    edges = [
        GraphEdge(
            id="mod:java:programming->java:assessment",
            source="java:programming",
            target="java:assessment",
            level="module",
            edge_type="import",
            weight=38,
            is_cycle=True,
        ),
        GraphEdge(
            id="mod:java:assessment->java:exam",
            source="java:assessment",
            target="java:exam",
            level="module",
            edge_type="import",
            weight=21,
            is_cycle=True,
        ),
        GraphEdge(
            id="mod:java:exam->java:programming",
            source="java:exam",
            target="java:programming",
            level="module",
            edge_type="import",
            weight=17,
            is_cycle=True,
        ),
        GraphEdge(
            id="mod:java:core->java:programming",
            source="java:core",
            target="java:programming",
            level="module",
            edge_type="archunit_violation",
            weight=9,
            is_cycle=True,
            is_violation=True,
            is_archunit_violation=True,
            rule_violated="archunit:ArtemisArchitectureTest#2: core must not depend on programming",
        ),
        GraphEdge(
            id="mod:java:programming->java:core",
            source="java:programming",
            target="java:core",
            level="module",
            edge_type="import",
            weight=64,
            is_cycle=True,
        ),
        GraphEdge(
            id="mod:java:exercise->java:core",
            source="java:exercise",
            target="java:core",
            level="module",
            edge_type="import",
            weight=47,
            is_cycle=False,
        ),
        GraphEdge(
            id="mod:java:communication->java:core",
            source="java:communication",
            target="java:core",
            level="module",
            edge_type="import",
            weight=28,
            is_cycle=False,
        ),
        GraphEdge(
            id="mod:web:exercises->web:shared",
            source="web:exercises",
            target="web:shared",
            level="module",
            edge_type="import",
            weight=53,
            is_cycle=False,
        ),
        GraphEdge(
            id="mod:web:exam->web:shared",
            source="web:exam",
            target="web:shared",
            level="module",
            edge_type="import",
            weight=31,
            is_cycle=False,
        ),
        GraphEdge(
            id="mod-cochange:java:programming<->web:exercises",
            source="java:programming",
            target="web:exercises",
            level="module",
            edge_type="cochange",
            weight=23,
            is_cochange=True,
        ),
        GraphEdge(
            id=f"file:{f_prog_repo}->{f_prog_web}",
            source=f_prog_repo,
            target=f_prog_web,
            level="file",
            edge_type="layer_violation",
            weight=1,
            is_violation=True,
            rule_violated="no-repository-to-web: Repository layer must not depend on web/controller layer.",
        ),
        GraphEdge(
            id=f"file:{f_core_course}->{f_prog_service}",
            source=f_core_course,
            target=f_prog_service,
            level="file",
            edge_type="archunit_violation",
            weight=1,
            is_cycle=True,
            is_violation=True,
            is_archunit_violation=True,
            rule_violated="archunit:ArtemisArchitectureTest#2: core must not depend on programming",
        ),
        GraphEdge(
            id=f"file:{f_prog_service}->{f_assess_service}",
            source=f_prog_service,
            target=f_assess_service,
            level="file",
            edge_type="import",
            weight=1,
            is_cycle=True,
        ),
        GraphEdge(
            id=f"file:{f_assess_service}->{f_exam_service}",
            source=f_assess_service,
            target=f_exam_service,
            level="file",
            edge_type="import",
            weight=1,
            is_cycle=True,
        ),
        GraphEdge(
            id=f"file:{f_exam_service}->{f_prog_service}",
            source=f_exam_service,
            target=f_prog_service,
            level="file",
            edge_type="import",
            weight=1,
            is_cycle=True,
        ),
        GraphEdge(
            id=f"cochange:{f_prog_web}<->{f_web_prog}",
            source=f_prog_web,
            target=f_web_prog,
            level="file",
            edge_type="cochange",
            weight=23,
            is_cochange=True,
        ),
    ]

    findings = [
        Finding(
            id="cycle-mod-1",
            rank=1,
            category="cycle",
            severity="critical",
            title="Circular module dependency: programming <-> assessment <-> exam",
            score=412.6,
            score_breakdown=ScoreBreakdown(severity=10.5, reach=11.0, churn=1315.0),
            deterministic_facts=[
                "Tarjan SCC detected a 3-module cycle: java:programming -> java:assessment -> java:exam -> java:programming.",
                "76 cross-module import edges close this strongly connected component.",
                "Combined module Fan-In = 11; combined Git churn = 1,315 commits in the last 2,000 commits.",
            ],
            llm_diagnosis=(
                "The three highest-churn backend domains form an indivisible dependency ring: "
                "ProgrammingExerciseService calls ResultService, which queries ExamDateService, "
                "which imports ProgrammingExerciseService to compute build-plan grace windows."
            ),
            actionable_fix=(
                "Introduce an ExamSchedulePort interface in java:core and invert the "
                "ExamDateService -> ProgrammingExerciseService back-edge (17 imports, weakest link in the SCC)."
            ),
            affected_nodes=[
                "java:programming",
                "java:assessment",
                "java:exam",
                f_prog_service,
                f_assess_service,
                f_exam_service,
            ],
            affected_edges=[
                "mod:java:programming->java:assessment",
                "mod:java:assessment->java:exam",
                "mod:java:exam->java:programming",
                f"file:{f_prog_service}->{f_assess_service}",
                f"file:{f_assess_service}->{f_exam_service}",
                f"file:{f_exam_service}->{f_prog_service}",
            ],
            evidence_refs=[
                EvidenceRef(
                    file=f_exam_service,
                    start_line=5,
                    end_line=18,
                    symbol="ExamDateService",
                    note="Back-edge closing the 3-module SCC",
                ),
                EvidenceRef(
                    file=f_prog_service,
                    start_line=4,
                    end_line=15,
                    symbol="ProgrammingExerciseService",
                    note="Forward edge to assessment",
                ),
            ],
        ),
        Finding(
            id="violation-archunit-1",
            rank=2,
            category="layer_violation",
            severity="critical",
            title="ArchUnit & domain violation: Course.java -> ProgrammingExerciseService.java",
            score=348.4,
            score_breakdown=ScoreBreakdown(severity=9.5, reach=92.0, churn=157.0),
            deterministic_facts=[
                f"{f_core_course} (layer=domain, module=java:core) imports {f_prog_service} (layer=service, module=java:programming) at line 4.",
                "Violates both intended layering (no-domain-to-service) and ArchUnit rule ArtemisArchitectureTest#2.",
                "Course.java has Fan-In = 63 (highest-reach entity in the codebase) and 73 commits of churn.",
            ],
            llm_diagnosis=(
                "The central JPA entity Course reaches up into a feature-module service to compute "
                "programming exercise defaults, pulling java:programming into every module that depends on java:core."
            ),
            actionable_fix=(
                "Move default-limit calculation out of Course.resolveDefaultBuildTimeout() into a "
                "ProgrammingExercisePolicy service in java:programming and delete the upward import."
            ),
            affected_nodes=["java:core", "java:programming", f_core_course, f_prog_service],
            affected_edges=[
                "mod:java:core->java:programming",
                f"file:{f_core_course}->{f_prog_service}",
            ],
            evidence_refs=[
                EvidenceRef(
                    file=f_core_course,
                    start_line=3,
                    end_line=13,
                    symbol="Course.resolveDefaultBuildTimeout",
                    note="Domain entity importing feature service",
                )
            ],
        ),
        Finding(
            id="hotspot-prog-service",
            rank=3,
            category="hotspot",
            severity="high",
            title="Low-cohesion god-file hotspot: ProgrammingExerciseService.java",
            score=296.8,
            score_breakdown=ScoreBreakdown(severity=11.1, reach=29.0, churn=84.0),
            deterministic_facts=[
                "1,184 LOC, 46 methods, LCOM = 0.86 (severe lack of cohesion).",
                "Fan-In = 29 dependents, Fan-Out = 34 imports across 5 modules.",
                "Git churn = 84 commits; touched in 14% of all backend feature PRs.",
            ],
            llm_diagnosis=(
                "ProgrammingExerciseService mixes VCS repository provisioning, CI build-plan templating, "
                "and grading-criteria validation in a single Spring bean with disjoint field clusters."
            ),
            actionable_fix=(
                "Extract BuildPlanLifecycleService and RepositoryProvisioningService behind a thin "
                "ProgrammingExerciseFacade to cut LCOM below 0.35 and halve Fan-Out."
            ),
            affected_nodes=["java:programming", f_prog_service],
            affected_edges=[],
            evidence_refs=[
                EvidenceRef(
                    file=f_prog_service,
                    start_line=8,
                    end_line=31,
                    symbol="ProgrammingExerciseService",
                    note="LOC=1184, LCOM=0.86, Fan-In=29",
                )
            ],
        ),
        Finding(
            id="violation-layer-2",
            rank=4,
            category="layer_violation",
            severity="high",
            title="Layering violation: ProgrammingExerciseRepository.java -> ProgrammingExerciseResource.java",
            score=214.2,
            score_breakdown=ScoreBreakdown(severity=8.0, reach=47.0, churn=119.0),
            deterministic_facts=[
                f"{f_prog_repo} (layer=repository) imports {f_prog_web} (layer=web) at line 4.",
                "Rule violated: no-repository-to-web (Repository layer must not depend on web/controller layer).",
                "Combined Fan-In = 47, combined churn = 119 commits.",
            ],
            llm_diagnosis=(
                "The JPA repository references a REST controller constant (MAX_IMPORT_BATCH_SIZE) "
                "defined inside ProgrammingExerciseResource, coupling persistence directly to HTTP transport."
            ),
            actionable_fix=(
                "Relocate MAX_IMPORT_BATCH_SIZE to ProgrammingExerciseConstants in java:programming/domain "
                "and remove the repository -> web import."
            ),
            affected_nodes=["java:programming", f_prog_repo, f_prog_web],
            affected_edges=[f"file:{f_prog_repo}->{f_prog_web}"],
            evidence_refs=[
                EvidenceRef(
                    file=f_prog_repo,
                    start_line=3,
                    end_line=11,
                    symbol="ProgrammingExerciseRepository",
                    note="Repository importing REST controller constant",
                )
            ],
        ),
        Finding(
            id="cochange-1",
            rank=5,
            category="divergent_change",
            severity="high",
            title="Hidden change coupling: ProgrammingExerciseResource.java <-> programming-exercise-update.component.ts",
            score=178.5,
            score_breakdown=ScoreBreakdown(severity=9.8, reach=14.0, churn=23.0),
            deterministic_facts=[
                "Committed together in 23 separate commits (64% co-change confidence).",
                "Zero static import edge between Java REST controller and Angular update component.",
                "Spans backend (java:programming) and frontend (web:exercises).",
            ],
            llm_diagnosis=(
                "Manual DTO validation rules and exercise form fields are duplicated across the Spring "
                "controller and Angular component, causing shotgun surgery on every schema tweak."
            ),
            actionable_fix=(
                "Generate TypeScript request/response DTOs and OpenAPI validators directly from "
                "the Spring OpenAPI spec in CI to eliminate manual lockstep edits."
            ),
            affected_nodes=["java:programming", "web:exercises", f_prog_web, f_web_prog],
            affected_edges=[
                "mod-cochange:java:programming<->web:exercises",
                f"cochange:{f_prog_web}<->{f_web_prog}",
            ],
            evidence_refs=[
                EvidenceRef(
                    file=f_prog_web,
                    start_line=10,
                    end_line=19,
                    symbol="ProgrammingExerciseResource.createProgrammingExercise",
                ),
                EvidenceRef(
                    file=f_web_prog,
                    start_line=11,
                    end_line=20,
                    symbol="ProgrammingExerciseUpdateComponent.save",
                ),
            ],
        ),
        Finding(
            id="misplaced-1",
            rank=6,
            category="misplaced_method",
            severity="medium",
            title="Misplaced method: ResultService.computeExamBonusPoints() belongs in ExamDateService",
            score=132.0,
            score_breakdown=ScoreBreakdown(severity=6.8, reach=24.0, churn=61.0),
            deterministic_facts=[
                "Gatekeeper triggered on ResultService (LOC=765, Fan-In=24, LCOM=0.79).",
                "Semantic outlier distance from ResultService centroid = 0.74; distance to ExamDateService = 0.21.",
                "Method references 0 fields of ResultService and 3 collaborators from java:exam.",
            ],
            llm_diagnosis=(
                "computeExamBonusPoints() operates exclusively on Exam and StudentExam objects and "
                "never accesses ResultService's assessment state, artificially inflating cross-module coupling."
            ),
            actionable_fix=(
                "Move computeExamBonusPoints() to ExamGradingService in java:exam and delegate from callers."
            ),
            affected_nodes=["java:assessment", "java:exam", f_assess_service, f_exam_service],
            affected_edges=["mod:java:assessment->java:exam", f"file:{f_assess_service}->{f_exam_service}"],
            evidence_refs=[
                EvidenceRef(
                    file=f_assess_service,
                    start_line=15,
                    end_line=20,
                    symbol="ResultService.computeExamBonusPoints",
                    note="Zero local field access; 3 exam-domain references",
                )
            ],
        ),
    ]

    snapshot_diff = SnapshotDiff(
        baseline_label="Pre-March 2025 (2025-02-28)",
        current_label="HEAD (2026-11)",
        baseline_sha="9f4c21a0b312",
        current_sha="e7a19d44c801",
        new_cycles=2,
        resolved_cycles=0,
        new_violations=4,
        resolved_violations=1,
        churn_delta_pct=34.2,
        loc_delta=41800,
        health_delta=-6.4,
        classification="AI-Induced Decay",
        summary=(
            "Since Feb 28, 2025, LOC grew by +41.8k (+12.3%) while cross-module cycles increased by +2 "
            "and layering violations grew net +3. High-churn service classes absorbed new methods "
            "without interface extraction, raising average LCOM from 0.49 to 0.56."
        ),
        hotspot_shifts=[
            HotspotShift(
                target="ProgrammingExerciseService.java",
                metric="LCOM",
                before=0.69,
                after=0.86,
                delta_pct=24.6,
                interpretation="11 new methods added without splitting existing responsibilities.",
            ),
            HotspotShift(
                target="java:programming <-> java:exam",
                metric="Cycle edges",
                before=8,
                after=17,
                delta_pct=112.5,
                interpretation="Direct service imports bypassed existing ArchUnit boundary.",
            ),
            HotspotShift(
                target="java:communication",
                metric="Module Health",
                before=78.0,
                after=84.5,
                delta_pct=8.3,
                interpretation="Healthy evolution: isolated behind clean DTO boundary.",
            ),
        ],
    )

    report = ArchitectureReport(
        meta=ReportMeta(
            repo_name="ls1intum/Artemis",
            commit_sha="e7a19d44c801",
            snapshot="HEAD",
            analyzed_loc=380900,
            analyzed_files=2392,
            analyzed_modules=len(modules),
            languages=["java", "typescript"],
            determinism_hash="sha256:7c9e4a10f2b8d301",
            llm_model="gpt-4o-mini",
            llm_input_tokens=4820,
            llm_output_tokens=1190,
            llm_cost_eur=0.0013,
            archunit_rules_detected=14,
            generated_at="2026-11-28T01:55:00+00:00",
        ),
        health_scores=HealthScores(
            overall=63.4,
            coupling=58.2,
            cohesion=61.5,
            modularity=64.8,
            evolutionary_stability=69.9,
        ),
        graph=ArchitectureGraph(modules=modules, files=files, edges=edges),
        findings=findings,
        snapshot_diff=snapshot_diff,
    )

    snippets: dict[str, str] = {
        f_exam_service: """package de.tum.cit.aet.artemis.exam.service;

import java.time.ZonedDateTime;
import org.springframework.stereotype.Service;
// Back-edge into programming module closes 3-module SCC:
import de.tum.cit.aet.artemis.programming.service.ProgrammingExerciseService;

@Service
public class ExamDateService {
    private final ProgrammingExerciseService programmingExerciseService;

    public ExamDateService(ProgrammingExerciseService programmingExerciseService) {
        this.programmingExerciseService = programmingExerciseService;
    }

    public ZonedDateTime getLatestIndividualExamEndDate(long examId) {
        int graceSeconds = programmingExerciseService.resolveGraceWindowSeconds(examId);
        return ZonedDateTime.now().plusSeconds(graceSeconds);
    }
}
""",
        f_prog_service: """package de.tum.cit.aet.artemis.programming.service;

import org.springframework.stereotype.Service;
import de.tum.cit.aet.artemis.assessment.service.ResultService;
import de.tum.cit.aet.artemis.core.domain.Course;

@Service
public class ProgrammingExerciseService {
    private final ResultService resultService;
    private String defaultBuildPlanTemplate;
    private int defaultGraceWindowSeconds = 120;

    public ProgrammingExerciseService(ResultService resultService) {
        this.resultService = resultService;
    }

    public void provisionVcsRepository(long exerciseId) {
        // Disjoint cluster A: VCS provisioning
        this.defaultBuildPlanTemplate = "java-gradle-" + exerciseId;
    }

    public int resolveGraceWindowSeconds(long examId) {
        // Disjoint cluster B: Exam grace-window calculation
        return this.defaultGraceWindowSeconds;
    }

    public double evaluateLatestResult(long submissionId) {
        // Disjoint cluster C: Assessment orchestration
        return resultService.computeScore(submissionId);
    }
}
""",
        f_core_course: """package de.tum.cit.aet.artemis.core.domain;

// VIOLATION: core domain entity imports feature-module service (ArchUnit #2)
import de.tum.cit.aet.artemis.programming.service.ProgrammingExerciseService;

public class Course {
    private Long id;
    private String title;

    public int resolveDefaultBuildTimeout(ProgrammingExerciseService svc) {
        return svc.resolveGraceWindowSeconds(this.id != null ? this.id : 0L);
    }

    public String getTitle() {
        return title;
    }
}
""",
        f_prog_repo: """package de.tum.cit.aet.artemis.programming.repository;

// VIOLATION: Repository layer imports REST controller constant
import de.tum.cit.aet.artemis.programming.web.ProgrammingExerciseResource;
import java.util.List;

public interface ProgrammingExerciseRepository {
    default int getBatchLimit() {
        return ProgrammingExerciseResource.MAX_IMPORT_BATCH_SIZE;
    }

    List<Long> findActiveExerciseIds(long courseId);
}
""",
        f_prog_web: """package de.tum.cit.aet.artemis.programming.web;

import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class ProgrammingExerciseResource {
    public static final int MAX_IMPORT_BATCH_SIZE = 50;

    @PostMapping("/api/programming-exercises")
    public String createProgrammingExercise(String title, boolean allowOnlineEditor) {
        if (title == null || title.isBlank()) {
            throw new IllegalArgumentException("Title required");
        }
        if (allowOnlineEditor && title.length() > 120) {
            throw new IllegalArgumentException("Title exceeds 120 chars");
        }
        return "created:" + title;
    }
}
""",
        f_web_prog: """import { Component } from '@angular/core';

@Component({
  selector: 'jhi-programming-exercise-update',
  template: '',
})
export class ProgrammingExerciseUpdateComponent {
  title = '';
  allowOnlineEditor = false;

  save(): boolean {
    // Duplicated validation rules co-changed 23x with ProgrammingExerciseResource.java
    if (!this.title || this.title.trim().length === 0) {
      return false;
    }
    if (this.allowOnlineEditor && this.title.length > 120) {
      return false;
    }
    return true;
  }
}
""",
        f_assess_service: """package de.tum.cit.aet.artemis.assessment.service;

import org.springframework.stereotype.Service;
import de.tum.cit.aet.artemis.exam.service.ExamDateService;

@Service
public class ResultService {
    private final ExamDateService examDateService;
    private double defaultWeight = 1.0;

    public ResultService(ExamDateService examDateService) {
        this.examDateService = examDateService;
    }

    // Misplaced method: 0 local field accesses, exclusively uses exam-domain logic
    public double computeExamBonusPoints(long examId, double rawPoints) {
        var endDate = examDateService.getLatestIndividualExamEndDate(examId);
        return endDate != null ? Math.min(10.0, rawPoints * 0.1) : 0.0;
    }

    public double computeScore(long submissionId) {
        return submissionId > 0 ? 100.0 * this.defaultWeight : 0.0;
    }
}
""",
    }
    return report, snippets


def build_mock_keycloak() -> tuple[ArchitectureReport, dict[str, str]]:
    """Return a realistic keycloak/keycloak 460k LOC IAM platform dataset."""
    modules = [
        ModuleNode(id="java:server-spi", label="server-spi", layer="domain", language="java", file_count=412, loc=61400, fan_in=5, fan_out=1, avg_lcom=0.39, churn=310, in_cycle=False, violation_count=0, health_score=86.2),
        ModuleNode(id="java:services", label="services", layer="service", language="java", file_count=785, loc=148200, fan_in=3, fan_out=4, avg_lcom=0.71, churn=820, in_cycle=True, violation_count=3, health_score=51.4),
        ModuleNode(id="java:model-jpa", label="model-jpa", layer="repository", language="java", file_count=348, loc=68900, fan_in=2, fan_out=3, avg_lcom=0.58, churn=430, in_cycle=True, violation_count=2, health_score=57.0),
        ModuleNode(id="java:federation", label="federation", layer="service", language="java", file_count=224, loc=44600, fan_in=2, fan_out=3, avg_lcom=0.52, churn=245, in_cycle=False, violation_count=0, health_score=74.8),
        ModuleNode(id="java:crypto", label="crypto", layer="shared", language="java", file_count=198, loc=36100, fan_in=4, fan_out=1, avg_lcom=0.33, churn=190, in_cycle=False, violation_count=0, health_score=89.5),
        ModuleNode(id="web:admin-ui", label="admin-ui (TS)", layer="client", language="typescript", file_count=610, loc=103200, fan_in=1, fan_out=2, avg_lcom=0.46, churn=590, in_cycle=False, violation_count=0, health_score=77.3),
    ]

    f_token = "services/src/main/java/org/keycloak/protocol/oidc/TokenManager.java"
    f_realm_jpa = "model/jpa/src/main/java/org/keycloak/models/jpa/RealmAdapter.java"
    f_admin_res = "services/src/main/java/org/keycloak/services/resources/admin/RealmAdminResource.java"
    f_admin_ui = "js/apps/admin-ui/src/realm-settings/SecurityDefenses.tsx"

    files = [
        FileNode(id=f_token, label="TokenManager.java", module="java:services", layer="service", language="java", loc=1640, class_count=1, method_count=54, lcom=0.88, fan_in=37, fan_out=41, churn=96, in_cycle=True, violation_count=0),
        FileNode(id=f_realm_jpa, label="RealmAdapter.java", module="java:model-jpa", layer="repository", language="java", loc=920, class_count=1, method_count=62, lcom=0.69, fan_in=28, fan_out=19, churn=74, in_cycle=True, violation_count=2),
        FileNode(id=f_admin_res, label="RealmAdminResource.java", module="java:services", layer="web", language="java", loc=780, class_count=1, method_count=33, lcom=0.61, fan_in=9, fan_out=26, churn=68, in_cycle=False, violation_count=0),
        FileNode(id=f_admin_ui, label="SecurityDefenses.tsx", module="web:admin-ui", layer="client", language="tsx", loc=410, class_count=0, method_count=14, lcom=0.41, fan_in=4, fan_out=12, churn=41, in_cycle=False, violation_count=0),
    ]

    edges = [
        GraphEdge(id="mod:java:services->java:model-jpa", source="java:services", target="java:model-jpa", level="module", edge_type="import", weight=52, is_cycle=True),
        GraphEdge(id="mod:java:model-jpa->java:services", source="java:model-jpa", target="java:services", level="module", edge_type="layer_violation", weight=14, is_cycle=True, is_violation=True, rule_violated="no-repository-to-service: Repository layer must not depend on service layer."),
        GraphEdge(id="mod:java:services->java:server-spi", source="java:services", target="java:server-spi", level="module", edge_type="import", weight=140),
        GraphEdge(id="mod:java:model-jpa->java:server-spi", source="java:model-jpa", target="java:server-spi", level="module", edge_type="import", weight=98),
        GraphEdge(id="mod:java:federation->java:server-spi", source="java:federation", target="java:server-spi", level="module", edge_type="import", weight=61),
        GraphEdge(id="mod:java:services->java:crypto", source="java:services", target="java:crypto", level="module", edge_type="import", weight=44),
        GraphEdge(id="mod-cochange:java:services<->web:admin-ui", source="java:services", target="web:admin-ui", level="module", edge_type="cochange", weight=19, is_cochange=True),
        GraphEdge(id=f"file:{f_realm_jpa}->{f_token}", source=f_realm_jpa, target=f_token, level="file", edge_type="layer_violation", weight=1, is_cycle=True, is_violation=True, rule_violated="no-repository-to-service: Repository layer must not depend on service layer."),
        GraphEdge(id=f"file:{f_token}->{f_realm_jpa}", source=f_token, target=f_realm_jpa, level="file", edge_type="import", weight=1, is_cycle=True),
        GraphEdge(id=f"cochange:{f_admin_res}<->{f_admin_ui}", source=f_admin_res, target=f_admin_ui, level="file", edge_type="cochange", weight=19, is_cochange=True),
    ]

    findings = [
        Finding(
            id="kc-cycle-1",
            rank=1,
            category="cycle",
            severity="critical",
            title="Bidirectional repository-service cycle: services <-> model-jpa",
            score=388.2,
            score_breakdown=ScoreBreakdown(severity=10.0, reach=5.0, churn=1250.0),
            deterministic_facts=[
                "Tarjan SCC detected a 2-module cycle between java:services and java:model-jpa (66 cross-module edges).",
                "14 edges from model-jpa into services also violate no-repository-to-service.",
                "Combined churn across both modules = 1,250 commits.",
            ],
            llm_diagnosis="RealmAdapter (JPA persistence) imports TokenManager defaults directly from services instead of reading through server-spi contracts.",
            actionable_fix="Move default OIDC token policy constants into server-spi and break the 14 model-jpa -> services imports.",
            affected_nodes=["java:services", "java:model-jpa", f_realm_jpa, f_token],
            affected_edges=["mod:java:services->java:model-jpa", "mod:java:model-jpa->java:services", f"file:{f_realm_jpa}->{f_token}"],
            evidence_refs=[EvidenceRef(file=f_realm_jpa, start_line=4, end_line=15, symbol="RealmAdapter.getAccessTokenLifespan")],
        ),
        Finding(
            id="kc-hotspot-1",
            rank=2,
            category="hotspot",
            severity="high",
            title="Low-cohesion god-file hotspot: TokenManager.java",
            score=319.4,
            score_breakdown=ScoreBreakdown(severity=11.4, reach=37.0, churn=96.0),
            deterministic_facts=[
                "1,640 LOC, 54 methods, LCOM = 0.88.",
                "Fan-In = 37 dependents, Fan-Out = 41 imports.",
                "96 commits touched TokenManager.java in the analyzed window.",
            ],
            llm_diagnosis="TokenManager combines JWT signing, refresh-token rotation, session-note hydration, and offline-token revocation in one high-fan-in class.",
            actionable_fix="Split into RefreshTokenRotator and AccessTokenBuilder behind the existing TokenManager facade.",
            affected_nodes=["java:services", f_token],
            affected_edges=[],
            evidence_refs=[EvidenceRef(file=f_token, start_line=6, end_line=22, symbol="TokenManager")],
        ),
        Finding(
            id="kc-cochange-1",
            rank=3,
            category="divergent_change",
            severity="medium",
            title="Hidden change coupling: RealmAdminResource.java <-> SecurityDefenses.tsx",
            score=144.8,
            score_breakdown=ScoreBreakdown(severity=8.9, reach=13.0, churn=19.0),
            deterministic_facts=[
                "19 shared commits (58% co-change confidence) with zero static import.",
                "Couples Java REST admin endpoint directly to React SecurityDefenses form.",
            ],
            llm_diagnosis="Brute-force header keys and CSP defaults are mirrored manually between the JAX-RS resource and React form schema.",
            actionable_fix="Publish a single JSON Schema for RealmSecurityHeaders consumed by both admin-ui and JAX-RS validation.",
            affected_nodes=["java:services", "web:admin-ui", f_admin_res, f_admin_ui],
            affected_edges=["mod-cochange:java:services<->web:admin-ui", f"cochange:{f_admin_res}<->{f_admin_ui}"],
            evidence_refs=[
                EvidenceRef(file=f_admin_res, start_line=4, end_line=14, symbol="RealmAdminResource"),
                EvidenceRef(file=f_admin_ui, start_line=3, end_line=14, symbol="SecurityDefenses"),
            ],
        ),
    ]

    snapshot_diff = SnapshotDiff(
        baseline_label="Pre-March 2025 (2025-02-28)",
        current_label="HEAD (2026-11)",
        baseline_sha="4a8e91c7d204",
        current_sha="c12f80a3e915",
        new_cycles=1,
        resolved_cycles=1,
        new_violations=2,
        resolved_violations=3,
        churn_delta_pct=11.4,
        loc_delta=24600,
        health_delta=1.8,
        classification="Mixed",
        summary="Storage SPI cleanup resolved 1 legacy cycle and 3 violations, but new OIDC feature additions grew TokenManager.java by +290 LOC and reintroduced 1 repository->service back-edge.",
        hotspot_shifts=[
            HotspotShift(target="TokenManager.java", metric="LOC", before=1350, after=1640, delta_pct=21.5, interpretation="Concentrated OIDC protocol additions in existing god class."),
            HotspotShift(target="java:crypto", metric="Module Health", before=83.0, after=89.5, delta_pct=7.8, interpretation="Healthy extraction of FIPS-compliant crypto providers."),
        ],
    )

    report = ArchitectureReport(
        meta=ReportMeta(
            repo_name="keycloak/keycloak",
            commit_sha="c12f80a3e915",
            snapshot="HEAD",
            analyzed_loc=462400,
            analyzed_files=2577,
            analyzed_modules=len(modules),
            languages=["java", "typescript", "tsx"],
            determinism_hash="sha256:4b12e9f8a7c30219",
            llm_model="gpt-4o-mini",
            llm_input_tokens=3410,
            llm_output_tokens=840,
            llm_cost_eur=0.0009,
            archunit_rules_detected=6,
            generated_at="2026-11-28T01:58:00+00:00",
        ),
        health_scores=HealthScores(overall=71.2, coupling=66.4, cohesion=68.0, modularity=74.5, evolutionary_stability=76.1),
        graph=ArchitectureGraph(modules=modules, files=files, edges=edges),
        findings=findings,
        snapshot_diff=snapshot_diff,
    )

    snippets = {
        f_realm_jpa: """package org.keycloak.models.jpa;

// VIOLATION: JPA persistence adapter imports service-layer TokenManager
import org.keycloak.protocol.oidc.TokenManager;

public class RealmAdapter {
    private int configuredLifespan;

    public int getAccessTokenLifespan() {
        if (configuredLifespan <= 0) {
            return TokenManager.DEFAULT_ACCESS_TOKEN_LIFESPAN;
        }
        return configuredLifespan;
    }
}
""",
        f_token: """package org.keycloak.protocol.oidc;

import org.keycloak.models.jpa.RealmAdapter;

public class TokenManager {
    public static final int DEFAULT_ACCESS_TOKEN_LIFESPAN = 300;
    private String signingAlg = "RS256";
    private boolean revokeRefreshToken = true;

    public String signAccessToken(RealmAdapter realm) {
        return signingAlg + ":" + realm.getAccessTokenLifespan();
    }

    public boolean shouldRevokeOnRefresh() {
        return revokeRefreshToken;
    }
}
""",
        f_admin_res: """package org.keycloak.services.resources.admin;

public class RealmAdminResource {
    public String updateSecurityHeaders(String csp, String xFrame) {
        if (csp == null || csp.isBlank()) {
            return "frame-src 'self'; frame-ancestors 'self';";
        }
        return csp + "|" + xFrame;
    }
}
""",
        f_admin_ui: """import React from 'react';

export function SecurityDefenses() {
  const defaultCsp = "frame-src 'self'; frame-ancestors 'self';";
  return (
    <form data-testid="security-defenses">
      <input name="contentSecurityPolicy" defaultValue={defaultCsp} />
    </form>
  );
}
""",
    }
    return report, snippets


def build_mock_calcom() -> tuple[ArchitectureReport, dict[str, str]]:
    """Return a realistic calcom/cal.com 318k LOC TypeScript monorepo showing Healthy Evolution."""
    modules = [
        ModuleNode(id="web:core", label="core", layer="domain", language="typescript", file_count=290, loc=49500, fan_in=5, fan_out=1, avg_lcom=0.31, churn=310, in_cycle=False, violation_count=0, health_score=89.4),
        ModuleNode(id="web:features", label="features", layer="service", language="typescript", file_count=740, loc=128400, fan_in=3, fan_out=3, avg_lcom=0.48, churn=610, in_cycle=False, violation_count=1, health_score=76.8),
        ModuleNode(id="web:trpc", label="trpc", layer="web", language="typescript", file_count=310, loc=52100, fan_in=2, fan_out=2, avg_lcom=0.36, churn=390, in_cycle=False, violation_count=0, health_score=84.2),
        ModuleNode(id="web:prisma", label="prisma", layer="repository", language="typescript", file_count=145, loc=24800, fan_in=4, fan_out=1, avg_lcom=0.28, churn=220, in_cycle=False, violation_count=0, health_score=91.0),
        ModuleNode(id="web:ui", label="ui", layer="client", language="tsx", file_count=412, loc=63200, fan_in=2, fan_out=1, avg_lcom=0.34, churn=405, in_cycle=False, violation_count=0, health_score=87.6),
    ]

    f_booking = "packages/features/bookings/lib/handleNewBooking.ts"
    f_avail = "packages/core/getUserAvailability.ts"

    files = [
        FileNode(id=f_booking, label="handleNewBooking.ts", module="web:features", layer="service", language="typescript", loc=790, class_count=0, method_count=18, lcom=0.68, fan_in=14, fan_out=28, churn=72, in_cycle=False, violation_count=0),
        FileNode(id=f_avail, label="getUserAvailability.ts", module="web:core", layer="domain", language="typescript", loc=420, class_count=0, method_count=11, lcom=0.32, fan_in=22, fan_out=9, churn=41, in_cycle=False, violation_count=0),
    ]

    edges = [
        GraphEdge(id="mod:web:trpc->web:features", source="web:trpc", target="web:features", level="module", edge_type="import", weight=88),
        GraphEdge(id="mod:web:features->web:core", source="web:features", target="web:core", level="module", edge_type="import", weight=74),
        GraphEdge(id="mod:web:features->web:prisma", source="web:features", target="web:prisma", level="module", edge_type="import", weight=65),
        GraphEdge(id="mod:web:ui->web:core", source="web:ui", target="web:core", level="module", edge_type="import", weight=49),
        GraphEdge(id="mod:web:trpc->web:core", source="web:trpc", target="web:core", level="module", edge_type="import", weight=37),
        GraphEdge(id=f"file:{f_booking}->{f_avail}", source=f_booking, target=f_avail, level="file", edge_type="import", weight=1),
    ]

    findings = [
        Finding(
            id="cal-hotspot-1",
            rank=1,
            category="hotspot",
            severity="medium",
            title="High-churn orchestration file: handleNewBooking.ts",
            score=148.5,
            score_breakdown=ScoreBreakdown(severity=7.4, reach=14.0, churn=72.0),
            deterministic_facts=[
                "790 LOC, 18 functions, Fan-In = 14, Fan-Out = 28.",
                "Touched in 72 commits; remaining top bottleneck after monorepo package split.",
            ],
            llm_diagnosis="handleNewBooking.ts coordinates seat checks, payment intents, and calendar webhooks sequentially inside one orchestrator.",
            actionable_fix="Extract seat validation and calendar dispatch into typed pipeline stages already established in packages/features/bookings/lib/service.",
            affected_nodes=["web:features", f_booking],
            affected_edges=[f"file:{f_booking}->{f_avail}"],
            evidence_refs=[EvidenceRef(file=f_booking, start_line=1, end_line=16, symbol="handleNewBooking")],
        ),
    ]

    snapshot_diff = SnapshotDiff(
        baseline_label="Pre-March 2025 (2025-02-28)",
        current_label="HEAD (2026-11)",
        baseline_sha="81c2b9f01e44",
        current_sha="d90a44f12b7c",
        new_cycles=0,
        resolved_cycles=3,
        new_violations=0,
        resolved_violations=5,
        churn_delta_pct=-14.8,
        loc_delta=31200,
        health_delta=11.6,
        classification="Healthy Evolution",
        summary="Despite +31.2k LOC added since Feb 28, 2025, enforcing package boundaries eliminated all 3 module cycles and 5 layering violations while lowering average churn per file by 14.8%.",
        hotspot_shifts=[
            HotspotShift(target="web:features <-> web:core", metric="Cycles", before=3, after=0, delta_pct=-100.0, interpretation="All 3 circular imports eliminated via clean domain interfaces."),
            HotspotShift(target="handleNewBooking.ts", metric="LOC", before=1120, after=790, delta_pct=-29.5, interpretation="Steady modular decomposition into single-purpose handlers."),
        ],
    )

    report = ArchitectureReport(
        meta=ReportMeta(
            repo_name="calcom/cal.com",
            commit_sha="d90a44f12b7c",
            snapshot="HEAD",
            analyzed_loc=318000,
            analyzed_files=1897,
            analyzed_modules=len(modules),
            languages=["typescript", "tsx"],
            determinism_hash="sha256:91d4c3e80ab5127f",
            llm_model="gpt-4o-mini",
            llm_input_tokens=1620,
            llm_output_tokens=390,
            llm_cost_eur=0.0004,
            archunit_rules_detected=0,
            generated_at="2026-11-28T02:00:00+00:00",
        ),
        health_scores=HealthScores(overall=85.8, coupling=84.0, cohesion=82.5, modularity=89.6, evolutionary_stability=86.4),
        graph=ArchitectureGraph(modules=modules, files=files, edges=edges),
        findings=findings,
        snapshot_diff=snapshot_diff,
    )

    snippets = {
        f_booking: """import { getUserAvailability } from "@calcom/core/getUserAvailability";

export async function handleNewBooking(input: { userId: number; eventTypeId: number }) {
  const availability = await getUserAvailability(input.userId);
  if (!availability.isAvailable) {
    throw new Error("NO_SLOTS_AVAILABLE");
  }
  // Orchestrates seats, payment hold, and calendar webhook dispatch
  return { status: "ACCEPTED", eventTypeId: input.eventTypeId };
}
""",
        f_avail: """export async function getUserAvailability(userId: number) {
  return { userId, isAvailable: true, slots: ["09:00", "10:00"] };
}
""",
    }
    return report, snippets


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate mock static artifacts for 3 flagship repos")
    parser.add_argument("--out-root", type=Path, default=Path("web/public/data"))
    args = parser.parse_args(argv)

    datasets = [
        ("artemis", "ls1intum/Artemis", "Java + Angular · 380k LOC", build_mock_artemis),
        ("keycloak", "keycloak/keycloak", "Java + React · 462k LOC", build_mock_keycloak),
        ("calcom", "calcom/cal.com", "TypeScript Monorepo · 318k LOC", build_mock_calcom),
    ]

    manifest = []
    for slug, label, subtitle, builder in datasets:
        report, snippets = builder()
        export_static_artifacts(args.out_root / slug, report, snippets)
        manifest.append(
            {
                "id": slug,
                "label": label,
                "subtitle": subtitle,
                "health": report.health_scores.overall,
                "drift": report.snapshot_diff.classification if report.snapshot_diff else None,
            }
        )
        print(f"[mock_data] Wrote {args.out_root / slug} ({len(report.findings)} findings)")

    manifest_path = args.out_root / "repos.json"
    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print(f"[mock_data] Wrote {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
