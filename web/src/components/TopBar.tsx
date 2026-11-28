import {
  GitCompareArrows,
  ShieldCheck,
  Coins,
  Layers,
  ChevronDown,
} from "lucide-react";
import type { ArchitectureReport, RepoManifestEntry } from "../types/report";

interface TopBarProps {
  repos: RepoManifestEntry[];
  activeRepoId: string;
  onSelectRepo: (repoId: string) => void;
  report: ArchitectureReport | null;
  showDiff: boolean;
  onToggleDiff: () => void;
}

function scoreColor(score: number): string {
  if (score >= 80) return "text-emerald-400";
  if (score >= 65) return "text-amber-400";
  return "text-rose-400";
}

function scoreBarColor(score: number): string {
  if (score >= 80) return "bg-emerald-500";
  if (score >= 65) return "bg-amber-500";
  return "bg-rose-500";
}

export function TopBar({
  repos,
  activeRepoId,
  onSelectRepo,
  report,
  showDiff,
  onToggleDiff,
}: TopBarProps) {
  const health = report?.health_scores;
  const meta = report?.meta;
  const hasDiff = Boolean(report?.snapshot_diff);

  return (
    <header className="sticky top-0 z-30 border-b border-slate-800 bg-slate-950/95 backdrop-blur-sm">
      <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-2.5">
        {/* Left: Brand + 3-Repo Switcher */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex items-center gap-2 pr-3 border-r border-slate-800">
            <div className="flex h-7 w-7 items-center justify-center rounded-md bg-slate-900 border border-slate-700 text-sky-400">
              <Layers className="h-4 w-4" aria-hidden="true" />
            </div>
            <div className="leading-tight">
              <div className="text-sm font-semibold tracking-tight text-slate-100">
                ArchJudge
              </div>
              <div className="text-[11px] text-slate-400">
                Architecture Visualizer &amp; Judge
              </div>
            </div>
          </div>

          <div className="relative">
            <label htmlFor="repo-switcher" className="sr-only">
              Select repository
            </label>
            <select
              id="repo-switcher"
              value={activeRepoId}
              onChange={(e) => onSelectRepo(e.target.value)}
              className="appearance-none rounded-md border border-slate-700 bg-slate-900 py-1.5 pl-3 pr-8 text-sm font-medium text-slate-100 hover:border-slate-600 focus:border-sky-500 focus:outline-none cursor-pointer"
            >
              {repos.map((r) => (
                <option key={r.id} value={r.id} className="bg-slate-900 text-slate-100">
                  {r.label} ({r.subtitle})
                </option>
              ))}
            </select>
            <ChevronDown
              className="pointer-events-none absolute right-2.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400"
              aria-hidden="true"
            />
          </div>

          {meta && (
            <div className="hidden xl:flex items-center gap-2 text-xs text-slate-400 tabular-nums">
              <span>{meta.analyzed_files.toLocaleString()} files</span>
              <span className="text-slate-700">·</span>
              <span>{(meta.analyzed_loc / 1000).toFixed(1)}k LOC</span>
              <span className="text-slate-700">·</span>
              <span>{meta.analyzed_modules} modules</span>
              {meta.archunit_rules_detected > 0 && (
                <>
                  <span className="text-slate-700">·</span>
                  <span className="text-amber-400/90">
                    {meta.archunit_rules_detected} ArchUnit rules
                  </span>
                </>
              )}
            </div>
          )}
        </div>

        {/* Center: Health Scorecard */}
        {health && (
          <div
            className="flex items-center gap-3 rounded-md border border-slate-800 bg-slate-900/80 px-3 py-1.5"
            aria-label="Architecture Health Scorecard"
          >
            <div className="flex items-baseline gap-1.5 pr-2.5 border-r border-slate-800">
              <span className="text-[11px] uppercase tracking-wider text-slate-400">
                Health
              </span>
              <span
                className={`text-base font-bold tabular-nums ${scoreColor(health.overall)}`}
              >
                {health.overall.toFixed(1)}
              </span>
              <span className="text-[11px] text-slate-500">/100</span>
            </div>

            <div className="hidden md:flex items-center gap-3 text-[11px] tabular-nums">
              {[
                { label: "Coupling", val: health.coupling },
                { label: "Cohesion", val: health.cohesion },
                { label: "Modularity", val: health.modularity },
                { label: "Stability", val: health.evolutionary_stability },
              ].map((m) => (
                <div key={m.label} className="flex flex-col gap-0.5 min-w-[58px]">
                  <div className="flex items-center justify-between gap-1.5">
                    <span className="text-slate-400">{m.label}</span>
                    <span className={`font-semibold ${scoreColor(m.val)}`}>
                      {Math.round(m.val)}
                    </span>
                  </div>
                  <div className="h-1 w-full rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${scoreBarColor(m.val)}`}
                      style={{ width: `${Math.max(4, Math.min(100, m.val))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* Right: Determinism + LLM Cost + Pre/Post-March 2025 Diff Toggle */}
        <div className="flex items-center gap-2">
          {meta && (
            <div
              className="hidden sm:flex items-center gap-2.5 rounded-md border border-slate-800 bg-slate-900/80 px-2.5 py-1.5 text-[11px] text-slate-300 tabular-nums"
              title={`Deterministic core hash: ${meta.determinism_hash} | LLM: ${meta.llm_model ?? "deterministic"} (${meta.llm_input_tokens} in / ${meta.llm_output_tokens} out)`}
            >
              <span className="inline-flex items-center gap-1 text-emerald-400">
                <ShieldCheck className="h-3.5 w-3.5" aria-hidden="true" />
                <code className="font-mono">{meta.determinism_hash.slice(0, 15)}</code>
              </span>
              <span className="text-slate-700">|</span>
              <span className="inline-flex items-center gap-1 text-sky-300">
                <Coins className="h-3.5 w-3.5" aria-hidden="true" />
                <span>€{meta.llm_cost_eur.toFixed(4)}</span>
              </span>
            </div>
          )}

          <button
            type="button"
            disabled={!hasDiff}
            onClick={onToggleDiff}
            aria-pressed={showDiff}
            className={`inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1.5 text-xs font-medium transition-colors cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed ${
              showDiff
                ? "border-sky-500/70 bg-sky-500/15 text-sky-200"
                : "border-slate-700 bg-slate-900 text-slate-200 hover:border-slate-600 hover:bg-slate-800"
            }`}
          >
            <GitCompareArrows className="h-3.5 w-3.5" aria-hidden="true" />
            <span>Pre/Post-Mar 2025</span>
          </button>
        </div>
      </div>
    </header>
  );
}
