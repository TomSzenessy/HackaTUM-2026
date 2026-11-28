"""CLI for inspecting, querying, and live-testing the DuckDB embeddings database.

Usage:
    # Run an end-to-end live test with local google/embeddinggemma-2 (270M text-only) + DuckDB SQL vector search:
    python -m engine.tools.embeddings_cli test-live --backend local-st --model google/embeddinggemma-2 --truncate-dim 256

    # Inspect vector counts and dimensions stored in an analysis.duckdb file:
    python -m engine.tools.embeddings_cli stats --db path/to/analysis.duckdb

    # Semantic nearest-neighbor search directly in DuckDB (`list_cosine_similarity`):
    python -m engine.tools.embeddings_cli search --db path/to/analysis.duckdb --query "invoice vat tax" --backend local-st
"""

from __future__ import annotations

import argparse
import json
import sys
import subprocess
import tempfile
from pathlib import Path

from engine.core.db import AnalysisDB
from engine.evaluation.embedding_backends import (
    DEFAULT_HF_EMBEDDING_MODEL,
    DEFAULT_TRUNCATE_DIM,
    cosine_similarity,
    embed_texts_detailed,
)
from engine.run import run_pipeline


def _cmd_stats(db_path: Path, snapshot: str | None) -> int:
    if not db_path.is_file():
        print(f"error: no DuckDB database at {db_path}", file=sys.stderr)
        return 2
    db = AnalysisDB(db_path)
    try:
        stats = db.vector_stats(snapshot=snapshot)
    finally:
        db.close()
    print(json.dumps({"db": str(db_path), "vectors": stats}, indent=2))
    return 0


def _cmd_search(
    db_path: Path,
    query: str,
    entity_type: str,
    snapshot: str,
    top_k: int,
    backend: str,
    model: str,
    url: str | None,
    truncate_dim: int | None,
) -> int:
    if not db_path.is_file():
        print(f"error: no DuckDB database at {db_path}", file=sys.stderr)
        return 2
    res = embed_texts_detailed(
        [f"task: code retrieval | query: {query}"],
        model=model,
        base_url=url,
        backend=backend,
        truncate_dim=truncate_dim,
        strict=True,
    )
    db = AnalysisDB(db_path)
    try:
        stored = {row["max_dim"] for row in db.vector_stats(snapshot) if row["entity_type"] == entity_type}
        if stored and res.dimensions not in stored:
            print(
                f"error: query vector has {res.dimensions}d but stored {entity_type} vectors are "
                f"{sorted(stored)}d; pass --truncate-dim to match",
                file=sys.stderr,
            )
            return 3
        hits = db.query_nearest_neighbors(
            snapshot=snapshot,
            entity_type=entity_type,
            query_embedding=res.vectors[0],
            top_k=top_k,
        )
    finally:
        db.close()
    print(
        json.dumps(
            {
                "backend": res.backend,
                "model": res.model,
                "dimensions": res.dimensions,
                "elapsed_ms": res.elapsed_ms,
                "query": query,
                "entity_type": entity_type,
                "hits": [{"entity_id": eid, "cosine_similarity": sim} for eid, sim in hits],
            },
            indent=2,
        )
    )
    return 0


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "commit.gpgsign=false", "-c", "user.name=checkGPT", "-c", "user.email=demo@checkgpt.invalid",
         "-C", str(repo), *args],
        check=True, capture_output=True, text=True,
    )


def _cmd_test_live(
    backend: str,
    model: str,
    url: str | None,
    truncate_dim: int | None,
    out_db: Path | None,
) -> int:
    """Run a live end-to-end test of EmbeddingGemma 2 + DuckDB vectors + Gatekeeper + SQL search."""
    probe = embed_texts_detailed(
        [
            "title: InvoiceBillingService | text: calculate VAT tax and format ledger invoice",
            "title: ParcelShippingService | text: assign warehouse dock and scan carrier barcode",
            "title: reconcileInvoiceVatLedger | text: compute VAT tax subtotal for invoice ledger",
        ],
        model=model,
        base_url=url,
        backend=backend,
        truncate_dim=truncate_dim,
        strict=True,
    )
    sim_invoice = round(cosine_similarity(probe.vectors[2], probe.vectors[0]), 4)
    sim_shipping = round(cosine_similarity(probe.vectors[2], probe.vectors[1]), 4)
    print(
        f"[probe] Loaded {probe.backend}:{probe.model} "
        f"({probe.dimensions}d, {probe.elapsed_ms:.1f} ms for 3 texts)"
    )
    print(
        f"[probe] Sanity cosine similarity: "
        f"reconcileInvoiceVatLedger <-> InvoiceBillingService = {sim_invoice} "
        f"vs. ParcelShippingService = {sim_shipping}"
    )

    with tempfile.TemporaryDirectory(prefix="checkgpt_emb_live_") as tmp:
        tmp_path = Path(tmp)
        repo = tmp_path / "demo_repo"
        repo.mkdir()
        _git(repo, "init")
        _git(repo, "config", "user.email", "demo@hackatum.dev")
        _git(repo, "config", "user.name", "HackaTUM Demo")

        billing = repo / "src/main/java/com/acme/app/billing/service/InvoiceBillingService.java"
        shipping = repo / "src/main/java/com/acme/app/shipping/service/ParcelShippingService.java"
        auth = repo / "src/main/java/com/acme/app/auth/service/OAuthSessionService.java"
        caller1 = repo / "src/main/java/com/acme/app/shipping/web/ShipmentController.java"
        caller2 = repo / "src/main/java/com/acme/app/shipping/web/TrackingController.java"
        for f in (billing, shipping, auth, caller1, caller2):
            f.parent.mkdir(parents=True, exist_ok=True)

        billing.write_text(
            """package com.acme.app.billing.service;

public class InvoiceBillingService {
    private double vatRate;
    private String invoiceCurrency;
    private String taxJurisdiction;

    public double calculateInvoiceTax(double netAmount) {
        return netAmount * vatRate;
    }

    public String formatInvoiceLedger(String customerId, double total) {
        return invoiceCurrency + ":" + taxJurisdiction + ":" + customerId + ":" + total;
    }

    public boolean verifyVatReceipt(String receiptId) {
        return receiptId != null && taxJurisdiction != null;
    }
}
"""
        )
        auth.write_text(
            """package com.acme.app.auth.service;

public class OAuthSessionService {
    private String signingSecret;
    private int tokenTtlSeconds;

    public String issueJwtToken(String userId) {
        return signingSecret + ":" + userId + ":" + tokenTtlSeconds;
    }

    public boolean validateRefreshToken(String token) {
        return token != null && token.startsWith(signingSecret);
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

    // Semantically misplaced method: belongs in InvoiceBillingService
    public String reconcileInvoiceVatLedger(double netAmount, String customerId) {
        double tax = invoiceBillingService.calculateInvoiceTax(netAmount);
        return invoiceBillingService.formatInvoiceLedger(customerId, netAmount + tax);
    }
}
"""
        )
        caller1.write_text(
            """package com.acme.app.shipping.web;
import com.acme.app.shipping.service.ParcelShippingService;
public class ShipmentController {
    private ParcelShippingService svc;
    public String dock() { return svc.assignWarehouseDock(); }
}
"""
        )
        caller2.write_text(
            """package com.acme.app.shipping.web;
import com.acme.app.shipping.service.ParcelShippingService;
public class TrackingController {
    private ParcelShippingService svc;
    public String scan() { return svc.scanTrackingBarcode(); }
}
"""
        )

        _git(repo, "add", ".")
        _git(repo, "commit", "-m", "initial billing, auth, and shipping modules")

        for idx, msg in enumerate(
            [
                "fix kubernetes pod liveness probe timeout on staging cluster",
                "update oauth2 jwt refresh token rotation expiration window",
                "fix stripe vat invoice rounding precision for euro ledger",
                "redesign angular dark mode calendar spacing and font tokens",
                "tune postgres liquibase migration index vacuum settings",
                "retry smtp bounce queue for transactional password reset emails",
            ],
            start=1,
        ):
            shipping.write_text(shipping.read_text() + f"// commit {idx}\n")
            _git(repo, "add", ".")
            _git(repo, "commit", "-m", msg)

        out_dir = tmp_path / "out"
        db_file = out_db if out_db else (out_dir / "analysis.duckdb")
        report = run_pipeline(
            repo_root=repo,
            out_dir=out_dir,
            db_path=db_file,
            use_llm=False,
            enable_embeddings=True,
            gatekeeper_min_loc=15,
            gatekeeper_min_fan_in=1,
            gatekeeper_min_lcom=0.6,
            embedding_model=model,
            embedding_url=url,
            embedding_backend=backend,
            embedding_truncate_dim=truncate_dim,
        )

        db = AnalysisDB(db_file)
        try:
            stats = db.vector_stats(snapshot="HEAD")
            q = embed_texts_detailed(
                ["task: code retrieval | query: calculate VAT invoice tax and ledger"],
                model=model,
                base_url=url,
                backend=backend,
                truncate_dim=truncate_dim,
                strict=True,
            )
            class_hits = db.query_nearest_neighbors(
                snapshot="HEAD",
                entity_type="class",
                query_embedding=q.vectors[0],
                top_k=3,
            )
            method_hits = db.query_nearest_neighbors(
                snapshot="HEAD",
                entity_type="method",
                query_embedding=q.vectors[0],
                top_k=3,
            )
        finally:
            db.close()

        print("\n=== DuckDB Vector Table Stats ===")
        print(json.dumps(stats, indent=2))

        print("\n=== DuckDB SQL Semantic Search: 'calculate VAT invoice tax and ledger' ===")
        print("Top classes:", [(k.split("::")[-1], s) for k, s in class_hits])
        print("Top methods:", [(k.split("::")[-1], s) for k, s in method_hits])

        print("\n=== Phase 3 Findings Detected ===")
        for f in report.findings:
            if f.category in ("misplaced_method", "divergent_change"):
                print(f"- [{f.category}] {f.title} (score={f.score})")
                for fact in f.deterministic_facts:
                    print(f"    * {fact}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="checkGPT DuckDB Embeddings Database CLI")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_stats = sub.add_parser("stats", help="Show vector table counts and dimensions")
    p_stats.add_argument("--db", required=True, type=Path)
    p_stats.add_argument("--snapshot", default=None)

    p_search = sub.add_parser("search", help="Run DuckDB SQL cosine similarity search")
    p_search.add_argument("--db", required=True, type=Path)
    p_search.add_argument("--query", required=True)
    p_search.add_argument("--entity-type", default="class", choices=["class", "method", "commit_cluster"])
    p_search.add_argument("--snapshot", default="HEAD")
    p_search.add_argument("--top-k", type=int, default=5)
    p_search.add_argument("--backend", default="local-st", choices=["local-st", "ollama", "openai", "local-tfidf"])
    p_search.add_argument("--model", default=DEFAULT_HF_EMBEDDING_MODEL)
    p_search.add_argument("--url", default=None)
    p_search.add_argument("--truncate-dim", type=int, default=DEFAULT_TRUNCATE_DIM)

    p_live = sub.add_parser("test-live", help="Run live end-to-end test with EmbeddingGemma 2 + DuckDB")
    p_live.add_argument("--backend", default="local-st", choices=["local-st", "ollama", "openai", "local-tfidf"])
    p_live.add_argument("--model", default=DEFAULT_HF_EMBEDDING_MODEL)
    p_live.add_argument("--url", default=None)
    p_live.add_argument("--truncate-dim", type=int, default=DEFAULT_TRUNCATE_DIM)
    p_live.add_argument("--db", type=Path, default=None, help="Optional persistent path for analysis.duckdb")

    args = parser.parse_args(argv)
    if args.cmd == "stats":
        return _cmd_stats(args.db, args.snapshot)
    if args.cmd == "search":
        return _cmd_search(
            args.db, args.query, args.entity_type, args.snapshot, args.top_k,
            args.backend, args.model, args.url, args.truncate_dim,
        )
    if args.cmd == "test-live":
        return _cmd_test_live(args.backend, args.model, args.url, args.truncate_dim, args.db)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
