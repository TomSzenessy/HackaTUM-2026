"""Phase 3 tests: Gatekeeper selective embeddings, commit-message clustering, and Snapshot Diff."""

from __future__ import annotations

import subprocess
from pathlib import Path

from gittools import run_git

import duckdb

from engine.history.diff import classify_drift
from engine.run import run_pipeline


def _git(repo: Path, *args: str) -> str:
    return run_git(repo, *args)


def test_gatekeeper_misplaced_method_and_commit_clustering(tmp_path: Path) -> None:
    repo = tmp_path / "phase3_repo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "dev@hackatum.dev")
    _git(repo, "config", "user.name", "Dev")

    # Target class in billing module
    billing = repo / "src/main/java/com/acme/app/billing/service/InvoiceBillingService.java"
    # Suspicious low-cohesion god class in shipping module with a misplaced billing method
    shipping = repo / "src/main/java/com/acme/app/shipping/service/ParcelShippingService.java"
    # Dependents to push Fan-In of ParcelShippingService >= 2
    caller1 = repo / "src/main/java/com/acme/app/shipping/web/ShipmentController.java"
    caller2 = repo / "src/main/java/com/acme/app/shipping/web/TrackingController.java"

    for f in (billing, shipping, caller1, caller2):
        f.parent.mkdir(parents=True, exist_ok=True)

    billing.write_text(
        """package com.acme.app.billing.service;

public class InvoiceBillingService {
    private double taxRate;
    private String invoiceCurrency;
    private String vatNumber;

    public double calculateInvoiceTax(double subtotal) {
        return subtotal * taxRate;
    }

    public String formatInvoiceLedger(String customer) {
        return invoiceCurrency + ":" + vatNumber + ":" + customer;
    }

    public boolean verifyVatReceipt(String receipt) {
        return receipt != null && vatNumber != null;
    }
}
"""
    )

    shipping.write_text(
        """package com.acme.app.shipping.service;

import com.acme.app.billing.service.InvoiceBillingService;

public class ParcelShippingService {
    private String warehouseDock;
    private String carrierLabel;
    private int parcelWeightGrams;
    private String trackingBarcode;
    private InvoiceBillingService invoiceBillingService;

    public String assignWarehouseDock() {
        return warehouseDock;
    }

    public String printCarrierLabel() {
        return carrierLabel;
    }

    public int measureParcelWeight() {
        return parcelWeightGrams;
    }

    public String scanTrackingBarcode() {
        return trackingBarcode;
    }

    // Misplaced outlier method: belongs semantically in InvoiceBillingService!
    public String reconcileInvoiceVatLedger(double subtotal, String vatNumber, String invoiceCurrency) {
        double tax = invoiceBillingService.calculateInvoiceTax(subtotal);
        return invoiceCurrency + vatNumber + tax;
    }
}
"""
    )

    caller1.write_text(
        """package com.acme.app.shipping.web;
import com.acme.app.shipping.service.ParcelShippingService;
public class ShipmentController {
    private ParcelShippingService svc;
    public String go() { return svc.assignWarehouseDock(); }
}
"""
    )
    caller2.write_text(
        """package com.acme.app.shipping.web;
import com.acme.app.shipping.service.ParcelShippingService;
public class TrackingController {
    private ParcelShippingService svc;
    public String track() { return svc.scanTrackingBarcode(); }
}
"""
    )

    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial clean baseline")
    baseline_sha = _git(repo, "rev-parse", "HEAD")

    # Add 6 unrelated commits touching ParcelShippingService to trigger commit-message clustering
    unrelated_msgs = [
        "fix kubernetes helm chart memory probe timeout",
        "update oauth2 jwt token refresh expiration header",
        "adjust stripe invoice vat tax rounding precision",
        "redesign angular calendar dark theme css padding",
        "migrate postgres liquibase vacuum index tuning",
        "patch smtp email attachment bounce retry queue",
    ]
    for idx, msg in enumerate(unrelated_msgs, start=1):
        shipping.write_text(shipping.read_text() + f"// touch {idx}\n")
        _git(repo, "add", ".")
        _git(repo, "commit", "-m", msg)

    # Also introduce a new cycle & repository->web layer violation after baseline for Snapshot Diff
    bad_repo = repo / "src/main/java/com/acme/app/billing/repository/InvoiceRepository.java"
    bad_repo.parent.mkdir(parents=True, exist_ok=True)
    bad_repo.write_text(
        """package com.acme.app.billing.repository;
import com.acme.app.shipping.web.ShipmentController;
public class InvoiceRepository {
    public String bad(ShipmentController c) { return c.go(); }
}
"""
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "introduce layer violation and cycle after baseline")

    out_dir = tmp_path / "out"
    report = run_pipeline(
        repo_root=repo,
        out_dir=out_dir,
        use_llm=False,
        enable_embeddings=True,
        gatekeeper_min_loc=15,
        gatekeeper_min_fan_in=1,
        gatekeeper_min_lcom=0.6,
        baseline_ref=baseline_sha,
    )

    categories = {f.category for f in report.findings}
    assert "misplaced_method" in categories
    misplaced = [f for f in report.findings if f.category == "misplaced_method"][0]
    assert "reconcileInvoiceVatLedger" in misplaced.title
    assert "InvoiceBillingService" in misplaced.title

    assert "divergent_change" in categories

    # DuckDB vectors table must be populated selectively
    conn = duckdb.connect(str(out_dir / "analysis.duckdb"), read_only=True)
    vec_count = conn.execute("SELECT COUNT(*) FROM vectors").fetchone()[0]
    conn.close()
    assert vec_count > 0

    # Snapshot Diff must detect the newly introduced cycle + violation as AI-Induced Decay
    assert report.snapshot_diff is not None
    assert report.snapshot_diff.new_violations >= 1
    assert report.snapshot_diff.classification == "AI-Induced Decay"


def test_drift_classifier_healthy_vs_decay() -> None:
    assert classify_drift(0, 2, 0, 3, health_delta=8.5, churn_delta_pct=-12.0) == "Healthy Evolution"
    assert classify_drift(2, 0, 4, 0, health_delta=-7.2, churn_delta_pct=35.0) == "AI-Induced Decay"
    assert classify_drift(1, 1, 1, 1, health_delta=0.5, churn_delta_pct=5.0) == "Mixed"


def test_duckdb_vector_upsert_and_sql_cosine_search(tmp_path: Path) -> None:
    from engine.core.db import AnalysisDB

    db = AnalysisDB(tmp_path / "vec_test.duckdb")
    try:
        db.insert_vectors(
            [
                ("HEAD", "class", "billing::InvoiceService", [1.0, 0.0, 0.0]),
                ("HEAD", "class", "shipping::ParcelService", [0.0, 1.0, 0.0]),
                ("HEAD", "class", "auth::OAuthService", [0.0, 0.0, 1.0]),
            ]
        )
        # Re-inserting same key must upsert idempotently without duplicating rows
        db.insert_vectors([("HEAD", "class", "billing::InvoiceService", [0.98, 0.2, 0.0])])

        stats = db.vector_stats(snapshot="HEAD")
        assert stats == [{"snapshot": "HEAD", "entity_type": "class", "count": 3, "min_dim": 3, "max_dim": 3}]

        hits = db.query_nearest_neighbors(
            snapshot="HEAD",
            entity_type="class",
            query_embedding=[1.0, 0.0, 0.0],
            top_k=2,
            exclude_id="shipping::ParcelService",
        )
        assert hits[0][0] == "billing::InvoiceService"
        assert hits[0][1] > 0.95
        assert all(eid != "shipping::ParcelService" for eid, _ in hits)
    finally:
        db.close()


def test_file_inspections_populated_with_docs_and_exported(tmp_path: Path) -> None:
    from engine.export.ui_export import build_ui_bundle

    repo = tmp_path / "docrepo"
    repo.mkdir()
    _git(repo, "init")
    _git(repo, "config", "user.email", "dev@example.com")
    _git(repo, "config", "user.name", "Dev")

    (repo / "docs").mkdir()
    (repo / "docs/billing.md").write_text(
        "# Billing Architecture\n\nInvoiceBillingService handles ledger reconciliation and VAT totals.\n",
        encoding="utf-8",
    )
    f1 = repo / "src/main/java/com/acme/billing/service/InvoiceBillingService.java"
    f1.parent.mkdir(parents=True, exist_ok=True)
    f1.write_text(
        "package com.acme.billing.service;\n"
        "public class InvoiceBillingService { public int reconcileLedger() { return 1; } }\n",
        encoding="utf-8",
    )
    f2 = repo / "src/main/java/com/acme/billing/web/InvoiceController.java"
    f2.parent.mkdir(parents=True, exist_ok=True)
    f2.write_text(
        "package com.acme.billing.web;\n"
        "import com.acme.billing.service.InvoiceBillingService;\n"
        "public class InvoiceController { InvoiceBillingService svc; public int go() { return svc.reconcileLedger(); } }\n",
        encoding="utf-8",
    )
    _git(repo, "add", ".")
    _git(repo, "commit", "-m", "initial billing module and docs")

    out_dir = tmp_path / "out"
    report = run_pipeline(repo_root=repo, out_dir=out_dir, use_llm=False, enable_embeddings=True)
    svc_id = "src/main/java/com/acme/billing/service/InvoiceBillingService.java"
    ctrl_id = "src/main/java/com/acme/billing/web/InvoiceController.java"

    assert svc_id in report.file_inspections
    insp = report.file_inspections[svc_id]
    assert any(d.file_id == ctrl_id for d in insp.imported_by)
    assert any(d.path == "docs/billing.md" for d in insp.related_docs)

    ui_report, _, _ = build_ui_bundle(report, {}, slug="docrepo", name="DocRepo", description="Demo")
    assert svc_id in ui_report["file_inspections"]
    assert any(d["path"] == "docs/billing.md" for d in ui_report["file_inspections"][svc_id]["related_docs"])
