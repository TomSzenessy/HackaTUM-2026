import { TrendingDown, TrendingUp, AlertTriangle, CheckCircle2, Minus, X } from "lucide-react";
import type { SnapshotDiff } from "../types/report";

interface SnapshotDiffBarProps {
  diff: SnapshotDiff;
  onClose: () => void;
}

export function SnapshotDiffBar({ diff, onClose }: SnapshotDiffBarProps) {
  const isDecay = diff.classification === "AI-Induced Decay";
  const isHealthy = diff.classification === "Healthy Evolution";

  const badgeStyles = isDecay
    ? "border-rose-500/50 bg-rose-500/15 text-rose-300"
    : isHealthy
      ? "border-emerald-500/50 bg-emerald-500/15 text-emerald-300"
      : "border-amber-500/50 bg-amber-500/15 text-amber-300";

  const VerdictIcon = isDecay ? AlertTriangle : isHealthy ? CheckCircle2 : Minus;

  const netCycles = diff.new_cycles - diff.resolved_cycles;
  const netViolations = diff.new_violations - diff.resolved_violations;

  return (
    <section
      aria-label="Pre- vs. Post-March 2025 Architecture Snapshot Diff"
      className="border-b border-slate-800 bg-slate-900/90 px-4 py-3"
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1 max-w-4xl">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
              Snapshot Diff
            </span>
            <code className="rounded bg-slate-950 px-1.5 py-0.5 text-[11px] text-slate-300 font-mono">
              {diff.baseline_label} ({diff.baseline_sha.slice(0, 7)}) → {diff.current_label} (
              {diff.current_sha.slice(0, 7)})
            </code>
            <span
              className={`inline-flex items-center gap-1 rounded-full border px-2.5 py-0.5 text-xs font-semibold ${badgeStyles}`}
            >
              <VerdictIcon className="h-3.5 w-3.5" aria-hidden="true" />
              {diff.classification}
            </span>
          </div>
          <p className="text-xs text-slate-300 leading-relaxed">{diff.summary}</p>
        </div>

        <button
          type="button"
          onClick={onClose}
          aria-label="Close snapshot diff panel"
          className="rounded-md p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 cursor-pointer"
        >
          <X className="h-4 w-4" />
        </button>
      </div>

      {/* Delta Metrics Strip */}
      <div className="mt-3 grid grid-cols-2 sm:grid-cols-5 gap-2 tabular-nums">
        <MetricPill
          label="Cycles Delta"
          value={`${netCycles >= 0 ? "+" : ""}${netCycles}`}
          detail={`+${diff.new_cycles} new / -${diff.resolved_cycles} fixed`}
          tone={netCycles > 0 ? "bad" : netCycles < 0 ? "good" : "neutral"}
        />
        <MetricPill
          label="Violations Delta"
          value={`${netViolations >= 0 ? "+" : ""}${netViolations}`}
          detail={`+${diff.new_violations} new / -${diff.resolved_violations} fixed`}
          tone={netViolations > 0 ? "bad" : netViolations < 0 ? "good" : "neutral"}
        />
        <MetricPill
          label="Health Score"
          value={`${diff.health_delta >= 0 ? "+" : ""}${diff.health_delta.toFixed(1)}`}
          detail="overall index"
          tone={diff.health_delta < 0 ? "bad" : diff.health_delta > 0 ? "good" : "neutral"}
        />
        <MetricPill
          label="Churn Velocity"
          value={`${diff.churn_delta_pct >= 0 ? "+" : ""}${diff.churn_delta_pct.toFixed(1)}%`}
          detail="commit rate shift"
          tone={diff.churn_delta_pct > 20 ? "bad" : diff.churn_delta_pct < 0 ? "good" : "neutral"}
        />
        <MetricPill
          label="Codebase Growth"
          value={`${diff.loc_delta >= 0 ? "+" : ""}${(diff.loc_delta / 1000).toFixed(1)}k`}
          detail="analyzed LOC"
          tone="neutral"
        />
      </div>

      {/* Hotspot Shifts Table */}
      {diff.hotspot_shifts.length > 0 && (
        <div className="mt-3 overflow-x-auto rounded-md border border-slate-800 bg-slate-950/70">
          <table className="w-full text-left text-xs tabular-nums">
            <thead className="border-b border-slate-800 text-[11px] uppercase tracking-wider text-slate-400">
              <tr>
                <th className="px-3 py-1.5 font-medium">Target</th>
                <th className="px-3 py-1.5 font-medium">Metric</th>
                <th className="px-3 py-1.5 font-medium">Before → After</th>
                <th className="px-3 py-1.5 font-medium">Delta</th>
                <th className="px-3 py-1.5 font-medium">Interpretation</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-800/70 text-slate-200">
              {diff.hotspot_shifts.map((shift, idx) => {
                const isUp = shift.delta_pct > 0;
                const isHealth = shift.metric.toLowerCase().includes("health");
                const isGood = isHealth ? isUp : !isUp;
                return (
                  <tr key={`${shift.target}-${idx}`}>
                    <td className="px-3 py-1.5 font-mono text-[11px] text-slate-100">
                      {shift.target}
                    </td>
                    <td className="px-3 py-1.5 text-slate-400">{shift.metric}</td>
                    <td className="px-3 py-1.5 text-slate-300">
                      {shift.before} → <span className="font-semibold text-slate-100">{shift.after}</span>
                    </td>
                    <td className="px-3 py-1.5">
                      <span
                        className={`inline-flex items-center gap-0.5 font-semibold ${
                          isGood ? "text-emerald-400" : "text-rose-400"
                        }`}
                      >
                        {isUp ? (
                          <TrendingUp className="h-3 w-3" aria-hidden="true" />
                        ) : (
                          <TrendingDown className="h-3 w-3" aria-hidden="true" />
                        )}
                        {shift.delta_pct >= 0 ? "+" : ""}
                        {shift.delta_pct.toFixed(1)}%
                      </span>
                    </td>
                    <td className="px-3 py-1.5 text-slate-400">{shift.interpretation}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function MetricPill({
  label,
  value,
  detail,
  tone,
}: {
  label: string;
  value: string;
  detail: string;
  tone: "good" | "bad" | "neutral";
}) {
  const valColor =
    tone === "good"
      ? "text-emerald-400"
      : tone === "bad"
        ? "text-rose-400"
        : "text-slate-100";

  return (
    <div className="rounded-md border border-slate-800 bg-slate-950/70 px-3 py-2">
      <div className="text-[11px] text-slate-400">{label}</div>
      <div className={`text-sm font-bold ${valColor}`}>{value}</div>
      <div className="text-[10px] text-slate-500">{detail}</div>
    </div>
  );
}
