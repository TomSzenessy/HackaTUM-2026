import { useMemo, useState } from "react";
import {
  FileCode2,
  Sparkles,
  CheckSquare,
  Wrench,
  Filter,
} from "lucide-react";
import type { EvidenceRef, Finding, FindingCategory } from "../types/report";

interface FindingsPanelProps {
  findings: Finding[];
  selectedFindingId: string | null;
  onSelectFinding: (finding: Finding, evidence?: EvidenceRef) => void;
}

const CATEGORY_META: Record<
  FindingCategory,
  { label: string; badge: string }
> = {
  cycle: {
    label: "Cycle",
    badge: "border-rose-500/50 bg-rose-500/15 text-rose-300",
  },
  layer_violation: {
    label: "Violation",
    badge: "border-amber-500/50 bg-amber-500/15 text-amber-300",
  },
  hotspot: {
    label: "Hotspot",
    badge: "border-orange-500/50 bg-orange-500/15 text-orange-300",
  },
  divergent_change: {
    label: "Co-Change",
    badge: "border-sky-500/50 bg-sky-500/15 text-sky-300",
  },
  misplaced_method: {
    label: "Misplaced",
    badge: "border-teal-500/50 bg-teal-500/15 text-teal-300",
  },
};

const SEVERITY_DOT: Record<string, string> = {
  critical: "bg-rose-500",
  high: "bg-amber-400",
  medium: "bg-sky-400",
  low: "bg-slate-400",
};

export function FindingsPanel({
  findings,
  selectedFindingId,
  onSelectFinding,
}: FindingsPanelProps) {
  const [categoryFilter, setCategoryFilter] = useState<FindingCategory | "all">("all");

  const filtered = useMemo(() => {
    if (categoryFilter === "all") return findings;
    return findings.filter((f) => f.category === categoryFilter);
  }, [findings, categoryFilter]);

  const presentCategories = useMemo(() => {
    const set = new Set(findings.map((f) => f.category));
    return (Object.keys(CATEGORY_META) as FindingCategory[]).filter((c) => set.has(c));
  }, [findings]);

  return (
    <aside
      aria-label="Top Actionable Architectural Findings"
      className="flex flex-col h-full border-l border-slate-800 bg-slate-950"
    >
      {/* Panel Header */}
      <div className="border-b border-slate-800 bg-slate-900/70 px-4 py-2.5 space-y-2">
        <div className="flex items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">
              Top {findings.length} Actionable Findings
            </h2>
            <p className="text-[11px] text-slate-400">
              Ranked by <code className="font-mono text-slate-300">Severity × Reach × Churn</code>
            </p>
          </div>
          <span className="rounded bg-slate-800 px-2 py-0.5 text-[11px] font-mono text-slate-300 tabular-nums">
            {filtered.length}/{findings.length}
          </span>
        </div>

        {/* Category Filter Pills */}
        {presentCategories.length > 1 && (
          <div className="flex flex-wrap items-center gap-1" role="group" aria-label="Filter findings by category">
            <Filter className="h-3 w-3 text-slate-500 mr-0.5" aria-hidden="true" />
            <button
              type="button"
              onClick={() => setCategoryFilter("all")}
              className={`rounded px-2 py-0.5 text-[11px] font-medium cursor-pointer ${
                categoryFilter === "all"
                  ? "bg-slate-200 text-slate-950"
                  : "bg-slate-900 text-slate-400 hover:text-slate-200 border border-slate-800"
              }`}
            >
              All
            </button>
            {presentCategories.map((cat) => (
              <button
                key={cat}
                type="button"
                onClick={() => setCategoryFilter(cat)}
                className={`rounded px-2 py-0.5 text-[11px] font-medium cursor-pointer border ${
                  categoryFilter === cat
                    ? CATEGORY_META[cat].badge
                    : "border-slate-800 bg-slate-900 text-slate-400 hover:text-slate-200"
                }`}
              >
                {CATEGORY_META[cat].label}
              </button>
            ))}
          </div>
        )}
      </div>

      {/* Findings List */}
      <div className="flex-1 overflow-y-auto divide-y divide-slate-800/80">
        {filtered.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400">
            No findings match this filter. Switch back to <strong>All</strong> to view all ranked items.
          </div>
        ) : (
          filtered.map((finding) => {
            const isSelected = finding.id === selectedFindingId;
            const catMeta = CATEGORY_META[finding.category];
            return (
              <article
                key={finding.id}
                onClick={() => onSelectFinding(finding)}
                className={`p-4 transition-colors cursor-pointer ${
                  isSelected
                    ? "bg-slate-900/95 ring-1 ring-inset ring-sky-500/60"
                    : "hover:bg-slate-900/50"
                }`}
              >
                {/* Header Row: Rank + Category + Score */}
                <div className="flex items-start justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="inline-flex h-5 w-6 items-center justify-center rounded bg-slate-800 text-[11px] font-bold text-slate-200 tabular-nums">
                      #{finding.rank}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide ${catMeta.badge}`}
                    >
                      <span
                        className={`h-1.5 w-1.5 rounded-full ${SEVERITY_DOT[finding.severity]}`}
                      />
                      {catMeta.label}
                    </span>
                  </div>

                  <div
                    className="shrink-0 text-right tabular-nums"
                    title={`Severity (${finding.score_breakdown.severity}) × Reach (${finding.score_breakdown.reach}) × Churn (${finding.score_breakdown.churn})`}
                  >
                    <div className="text-xs font-bold text-slate-100">
                      {finding.score.toFixed(1)}
                    </div>
                    <div className="text-[10px] text-slate-500 font-mono">
                      S:{finding.score_breakdown.severity} · R:{finding.score_breakdown.reach} · C:
                      {finding.score_breakdown.churn}
                    </div>
                  </div>
                </div>

                {/* Finding Title */}
                <h3 className="mt-2 text-sm font-semibold text-slate-100 leading-snug">
                  {finding.title}
                </h3>

                {/* 1. DETERMINISTIC FACTS FIRST */}
                <div className="mt-2.5 rounded-md border border-slate-800 bg-slate-950/80 p-2.5">
                  <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-emerald-400">
                    <CheckSquare className="h-3 w-3" aria-hidden="true" />
                    Deterministic Facts
                  </div>
                  <ul className="mt-1.5 space-y-1 text-xs text-slate-300 list-disc pl-4">
                    {finding.deterministic_facts.map((fact, idx) => (
                      <li key={idx} className="leading-relaxed">
                        {fact}
                      </li>
                    ))}
                  </ul>
                </div>

                {/* 2. LLM JUDGE DIAGNOSIS & ACTIONABLE FIX */}
                <div className="mt-2.5 space-y-2 text-xs">
                  <div>
                    <div className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-sky-400">
                      <Sparkles className="h-3 w-3" aria-hidden="true" />
                      LLM Judge Diagnosis
                    </div>
                    <p className="mt-0.5 text-slate-300 leading-relaxed">
                      {finding.llm_diagnosis}
                    </p>
                  </div>

                  <div className="rounded-md border border-slate-800/90 bg-slate-900/60 p-2">
                    <div className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-amber-300">
                      <Wrench className="h-3 w-3" aria-hidden="true" />
                      Actionable Fix
                    </div>
                    <p className="mt-0.5 text-slate-200 leading-relaxed">
                      {finding.actionable_fix}
                    </p>
                  </div>
                </div>

                {/* 3. CLICKABLE EVIDENCE REF CHIPS (TRACEABILITY TO EXACT LINE RANGE) */}
                {finding.evidence_refs.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                    {finding.evidence_refs.map((ref, idx) => {
                      const base = ref.file.split("/").pop() ?? ref.file;
                      return (
                        <button
                          key={`${ref.file}:${ref.start_line}-${ref.end_line}:${idx}`}
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectFinding(finding, ref);
                          }}
                          className="inline-flex items-center gap-1 rounded border border-slate-700 bg-slate-900 px-2 py-1 text-[11px] font-mono text-sky-300 hover:border-sky-500/70 hover:bg-sky-500/15 transition-colors cursor-pointer"
                        >
                          <FileCode2 className="h-3 w-3 shrink-0" aria-hidden="true" />
                          <span>
                            {base}:{ref.start_line}–{ref.end_line}
                          </span>
                        </button>
                      );
                    })}
                  </div>
                )}
              </article>
            );
          })
        )}
      </div>
    </aside>
  );
}
