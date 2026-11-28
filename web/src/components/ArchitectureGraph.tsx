import { useEffect, useMemo, useRef, useState } from "react";
import cytoscape, { type Core, type ElementDefinition } from "cytoscape";
import {
  ZoomIn,
  ZoomOut,
  Maximize,
  RefreshCw,
  ArrowLeft,
  Flame,
  ShieldAlert,
  GitBranch,
  Link2,
  FolderTree,
} from "lucide-react";
import type {
  ArchitectureGraph as ArchitectureGraphData,
  FileNode,
  Finding,
  GraphEdge,
  GraphOverlays,
  ModuleNode,
} from "../types/report";

interface ArchitectureGraphProps {
  graph: ArchitectureGraphData;
  selectedFinding: Finding | null;
  overlays: GraphOverlays;
  onToggleOverlay: (key: keyof GraphOverlays) => void;
  drillModuleId: string | null;
  onDrillModule: (moduleId: string | null) => void;
  onSelectFile?: (filePath: string) => void;
}

const LAYER_ORDER: Record<string, number> = {
  client: 0,
  web: 1,
  service: 2,
  repository: 3,
  domain: 4,
  shared: 5,
  unknown: 3,
};

const LAYER_COLORS: Record<string, string> = {
  client: "#0284c7", // sky-600
  web: "#0d9488", // teal-600
  service: "#334155", // slate-700
  repository: "#475569", // slate-600
  domain: "#1e293b", // slate-800
  shared: "#0f766e", // teal-700
  unknown: "#334155",
};

type InspectedItem =
  | { kind: "module"; data: ModuleNode }
  | { kind: "file"; data: FileNode }
  | { kind: "edge"; data: GraphEdge }
  | null;

export function ArchitectureGraph({
  graph,
  selectedFinding,
  overlays,
  onToggleOverlay,
  drillModuleId,
  onDrillModule,
  onSelectFile,
}: ArchitectureGraphProps) {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const cyRef = useRef<Core | null>(null);
  const [inspected, setInspected] = useState<InspectedItem>(null);

  const isFileMode = drillModuleId !== null;
  const activeModule = useMemo(
    () => graph.modules.find((m) => m.id === drillModuleId) ?? null,
    [graph.modules, drillModuleId]
  );

  // Build Cytoscape elements deterministically based on mode (Modules vs Drill-down Files)
  const elements = useMemo<ElementDefinition[]>(() => {
    const els: ElementDefinition[] = [];

    if (!isFileMode) {
      // Group modules by architectural layer for clean deterministic layered positioning
      const byRow = new Map<number, ModuleNode[]>();
      for (const m of graph.modules) {
        const row = LAYER_ORDER[m.layer] ?? 3;
        const arr = byRow.get(row) ?? [];
        arr.push(m);
        byRow.set(row, arr);
      }

      const sortedRows = [...byRow.keys()].sort((a, b) => a - b);
      sortedRows.forEach((rowKey, rowIdx) => {
        const mods = byRow.get(rowKey) ?? [];
        const spacingX = 210;
        const startX = -((mods.length - 1) * spacingX) / 2;
        mods.forEach((m, colIdx) => {
          const isHotspot = m.avg_lcom >= 0.6 || m.churn >= 400;
          const size = overlays.hotspots
            ? Math.min(82, 46 + Math.round(m.loc / 3000) + Math.round(m.avg_lcom * 18))
            : 54;
          els.push({
            data: {
              id: m.id,
              label: `${m.label}\n${(m.loc / 1000).toFixed(1)}k LOC`,
              layer: m.layer,
              fillColor:
                overlays.hotspots && isHotspot
                  ? "#7c2d12"
                  : LAYER_COLORS[m.layer] ?? "#334155",
              borderColor:
                overlays.cycles && m.in_cycle
                  ? "#f43f5e"
                  : overlays.violations && m.violation_count > 0
                    ? "#f59e0b"
                    : "#64748b",
              borderWidth:
                (overlays.cycles && m.in_cycle) ||
                (overlays.violations && m.violation_count > 0)
                  ? 3
                  : 1.5,
              size,
              rawType: "module",
            },
            position: { x: startX + colIdx * spacingX, y: rowIdx * 150 },
          });
        });
      });

      const modIdSet = new Set(graph.modules.map((m) => m.id));
      for (const e of graph.edges) {
        if (e.level !== "module") continue;
        if (!modIdSet.has(e.source) || !modIdSet.has(e.target)) continue;
        if (e.is_cochange && !overlays.cochange) continue;

        const isViolationVisible = overlays.violations && e.is_violation;
        const isCycleVisible = overlays.cycles && e.is_cycle;
        const color = isViolationVisible
          ? "#f59e0b"
          : isCycleVisible
            ? "#f43f5e"
            : e.is_cochange
              ? "#38bdf8"
              : "#475569";

        els.push({
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
            label: e.is_cochange ? `${e.weight}x co-chg` : `${e.weight}`,
            lineColor: color,
            lineStyle: e.is_cochange ? "dashed" : "solid",
            width: Math.min(5, Math.max(1.5, 1 + Math.log2(e.weight + 1))),
            rawType: "edge",
          },
        });
      }
    } else {
      // File drill-down mode: show files in drillModuleId + direct neighbors across module boundary
      const primaryFiles = graph.files.filter(
        (f) => drillModuleId === "__ALL__" || f.module === drillModuleId
      );
      const visibleIds = new Set(primaryFiles.map((f) => f.id));

      const relevantEdges = graph.edges.filter((e) => {
        if (e.level !== "file") return false;
        if (e.is_cochange && !overlays.cochange) return false;
        return visibleIds.has(e.source) || visibleIds.has(e.target);
      });

      for (const e of relevantEdges) {
        visibleIds.add(e.source);
        visibleIds.add(e.target);
      }

      const visibleFiles = graph.files.filter((f) => visibleIds.has(f.id));
      const cols = Math.max(2, Math.ceil(Math.sqrt(visibleFiles.length)));
      visibleFiles.forEach((f, idx) => {
        const col = idx % cols;
        const row = Math.floor(idx / cols);
        const isExternal = drillModuleId !== "__ALL__" && f.module !== drillModuleId;
        const isHotspot = f.lcom >= 0.7 || f.loc >= 600;
        els.push({
          data: {
            id: f.id,
            label: f.label,
            layer: f.layer,
            fillColor: isExternal
              ? "#0f172a"
              : overlays.hotspots && isHotspot
                ? "#7c2d12"
                : LAYER_COLORS[f.layer] ?? "#334155",
            borderColor:
              overlays.cycles && f.in_cycle
                ? "#f43f5e"
                : overlays.violations && f.violation_count > 0
                  ? "#f59e0b"
                  : isExternal
                    ? "#475569"
                    : "#94a3b8",
            borderWidth:
              (overlays.cycles && f.in_cycle) ||
              (overlays.violations && f.violation_count > 0)
                ? 3
                : 1.5,
            size: overlays.hotspots ? Math.min(72, 38 + Math.round(f.loc / 40)) : 46,
            rawType: "file",
          },
          position: { x: col * 240, y: row * 140 },
        });
      });

      for (const e of relevantEdges) {
        if (!visibleIds.has(e.source) || !visibleIds.has(e.target)) continue;
        const color =
          overlays.violations && e.is_violation
            ? "#f59e0b"
            : overlays.cycles && e.is_cycle
              ? "#f43f5e"
              : e.is_cochange
                ? "#38bdf8"
                : "#64748b";
        els.push({
          data: {
            id: e.id,
            source: e.source,
            target: e.target,
            label: e.is_cochange
              ? `${e.weight}x co-chg`
              : e.is_violation
                ? "VIOLATION"
                : "",
            lineColor: color,
            lineStyle: e.is_cochange ? "dashed" : "solid",
            width: e.is_violation || e.is_cycle ? 2.6 : 1.5,
            rawType: "edge",
          },
        });
      }
    }

    return els;
  }, [graph, isFileMode, drillModuleId, overlays]);

  // Initialize / update Cytoscape instance
  useEffect(() => {
    if (!containerRef.current) return;

    const moduleById = new Map(graph.modules.map((m) => [m.id, m]));
    const fileById = new Map(graph.files.map((f) => [f.id, f]));
    const edgeById = new Map(graph.edges.map((e) => [e.id, e]));

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      layout: { name: "preset", padding: 48, fit: true },
      minZoom: 0.35,
      maxZoom: 2.6,
      wheelSensitivity: 0.25,
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(fillColor)",
            "border-color": "data(borderColor)",
            "border-width": "data(borderWidth)",
            width: "data(size)",
            height: "data(size)",
            shape: "round-rectangle",
            label: "data(label)",
            "text-wrap": "wrap",
            "text-max-width": "140px",
            "font-size": "11px",
            "font-family": "ui-sans-serif, system-ui, sans-serif",
            color: "#e2e8f0",
            "text-valign": "bottom",
            "text-margin-y": 6,
            "text-background-color": "#020617",
            "text-background-opacity": 0.8,
            "text-background-padding": "2px",
            "transition-property": "opacity, border-width, border-color",
            "transition-duration": 180,
          },
        },
        {
          selector: "edge",
          style: {
            "curve-style": "bezier",
            "target-arrow-shape": "triangle",
            "target-arrow-color": "data(lineColor)",
            "line-color": "data(lineColor)",
            "line-style": "solid",
            width: "data(width)",
            label: "data(label)",
            "font-size": "10px",
            color: "#94a3b8",
            "text-background-color": "#020617",
            "text-background-opacity": 0.85,
            "text-background-padding": "2px",
            "arrow-scale": 0.9,
            "transition-property": "opacity, width",
            "transition-duration": 180,
          },
        },
        {
          selector: 'edge[lineStyle = "dashed"]',
          style: {
            "line-style": "dashed",
          },
        },
        {
          selector: ".dimmed",
          style: {
            opacity: 0.16,
          },
        },
        {
          selector: "node.highlighted",
          style: {
            "border-color": "#38bdf8",
            "border-width": 4,
            opacity: 1,
            "z-index": 20,
          },
        },
        {
          selector: "edge.highlighted",
          style: {
            width: 4,
            opacity: 1,
            "z-index": 20,
          },
        },
      ],
    });

    cy.on("tap", "node", (evt) => {
      const id = evt.target.id();
      const rawType = evt.target.data("rawType");
      if (rawType === "module") {
        const mod = moduleById.get(id);
        if (mod) setInspected({ kind: "module", data: mod });
      } else if (rawType === "file") {
        const file = fileById.get(id);
        if (file) {
          setInspected({ kind: "file", data: file });
          onSelectFile?.(file.id);
        }
      }
    });

    cy.on("dbltap", "node", (evt) => {
      if (evt.target.data("rawType") === "module") {
        onDrillModule(evt.target.id());
      }
    });

    cy.on("tap", "edge", (evt) => {
      const edge = edgeById.get(evt.target.id());
      if (edge) setInspected({ kind: "edge", data: edge });
    });

    cy.on("tap", (evt) => {
      if (evt.target === cy) setInspected(null);
    });

    cyRef.current = cy;
    return () => {
      cy.destroy();
      cyRef.current = null;
    };
  }, [elements, graph, onDrillModule, onSelectFile]);

  // Sync Finding highlight -> Cytoscape nodes & edges
  useEffect(() => {
    const cy = cyRef.current;
    if (!cy) return;

    cy.elements().removeClass("highlighted dimmed");
    if (!selectedFinding) {
      cy.fit(undefined, 48);
      return;
    }

    const targetNodeIds = new Set(selectedFinding.affected_nodes);
    const targetEdgeIds = new Set(selectedFinding.affected_edges);

    const matchedNodes = cy.nodes().filter((n) => targetNodeIds.has(n.id()));
    const matchedEdges = cy.edges().filter((e) => {
      if (targetEdgeIds.has(e.id())) return true;
      return targetNodeIds.has(e.source().id()) && targetNodeIds.has(e.target().id());
    });

    if (matchedNodes.length > 0 || matchedEdges.length > 0) {
      cy.elements().addClass("dimmed");
      matchedNodes.removeClass("dimmed").addClass("highlighted");
      matchedEdges.removeClass("dimmed").addClass("highlighted");
      // Also keep endpoints of highlighted edges visible
      matchedEdges.connectedNodes().removeClass("dimmed").addClass("highlighted");
      const focusSet = matchedNodes.union(matchedEdges).union(matchedEdges.connectedNodes());
      cy.animate({
        fit: { eles: focusSet, padding: 64 },
        duration: 240,
      });
    }
  }, [selectedFinding, elements]);

  return (
    <div className="relative flex flex-col h-full bg-slate-950 overflow-hidden">
      {/* Graph Controls Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900/70 px-3 py-2">
        <div className="flex items-center gap-2">
          {isFileMode ? (
            <button
              type="button"
              onClick={() => onDrillModule(null)}
              className="inline-flex items-center gap-1 rounded-md border border-slate-700 bg-slate-800 px-2 py-1 text-xs font-medium text-slate-100 hover:bg-slate-700 cursor-pointer"
            >
              <ArrowLeft className="h-3.5 w-3.5" aria-hidden="true" />
              All Modules
            </button>
          ) : (
            <span className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-200">
              <FolderTree className="h-3.5 w-3.5 text-sky-400" aria-hidden="true" />
              Intended vs. Actual Modules
            </span>
          )}

          {isFileMode && (
            <span className="text-xs text-slate-400">
              /{" "}
              <strong className="text-slate-100 font-mono">
                {drillModuleId === "__ALL__" ? "All Key Files" : activeModule?.id ?? drillModuleId}
              </strong>
            </span>
          )}

          {!isFileMode && graph.files.length > 0 && (
            <button
              type="button"
              onClick={() => onDrillModule("__ALL__")}
              className="rounded border border-slate-800 bg-slate-900 px-2 py-0.5 text-[11px] text-slate-400 hover:border-slate-700 hover:text-slate-200 cursor-pointer"
            >
              View Key Files ({graph.files.length})
            </button>
          )}
        </div>

        {/* Overlay Toggles */}
        <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Graph overlays">
          <OverlayToggle
            active={overlays.cycles}
            onClick={() => onToggleOverlay("cycles")}
            label="Cycles"
            activeClass="border-rose-500/60 bg-rose-500/15 text-rose-300"
            icon={<GitBranch className="h-3 w-3" />}
          />
          <OverlayToggle
            active={overlays.violations}
            onClick={() => onToggleOverlay("violations")}
            label="Violations"
            activeClass="border-amber-500/60 bg-amber-500/15 text-amber-300"
            icon={<ShieldAlert className="h-3 w-3" />}
          />
          <OverlayToggle
            active={overlays.hotspots}
            onClick={() => onToggleOverlay("hotspots")}
            label="Hotspots"
            activeClass="border-orange-500/60 bg-orange-500/15 text-orange-300"
            icon={<Flame className="h-3 w-3" />}
          />
          <OverlayToggle
            active={overlays.cochange}
            onClick={() => onToggleOverlay("cochange")}
            label="Co-Change"
            activeClass="border-sky-500/60 bg-sky-500/15 text-sky-300"
            icon={<Link2 className="h-3 w-3" />}
          />
        </div>
      </div>

      {/* Cytoscape Canvas */}
      <div className="relative flex-1 min-h-[280px]">
        <div
          ref={containerRef}
          className="h-full w-full"
          aria-label="Interactive codebase dependency graph"
        />

        {/* Zoom / Fit Controls (top-right inside canvas) */}
        <div className="absolute right-3 top-3 flex flex-col gap-1 rounded-md border border-slate-800 bg-slate-900/90 p-1">
          <button
            type="button"
            onClick={() => cyRef.current?.zoom(cyRef.current.zoom() * 1.25)}
            aria-label="Zoom in"
            className="rounded p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white cursor-pointer"
          >
            <ZoomIn className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => cyRef.current?.zoom(cyRef.current.zoom() * 0.8)}
            aria-label="Zoom out"
            className="rounded p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white cursor-pointer"
          >
            <ZoomOut className="h-3.5 w-3.5" />
          </button>
          <button
            type="button"
            onClick={() => cyRef.current?.fit(undefined, 48)}
            aria-label="Fit graph to view"
            className="rounded p-1.5 text-slate-300 hover:bg-slate-800 hover:text-white cursor-pointer"
          >
            <Maximize className="h-3.5 w-3.5" />
          </button>
          {selectedFinding && (
            <button
              type="button"
              onClick={() => cyRef.current?.fit(undefined, 48)}
              aria-label="Reset camera"
              className="rounded p-1.5 text-sky-400 hover:bg-slate-800 cursor-pointer"
            >
              <RefreshCw className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        {/* Legend (bottom-right) */}
        <div className="pointer-events-none absolute bottom-3 right-3 hidden sm:flex items-center gap-3 rounded-md border border-slate-800 bg-slate-950/90 px-2.5 py-1.5 text-[11px] text-slate-400">
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-rose-500" /> Cycle
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-2 rounded-full bg-amber-500" /> Violation
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="h-2 w-4 border-t-2 border-dashed border-sky-400" /> Co-Change
          </span>
          <span className="text-slate-500">Double-click module to drill down</span>
        </div>

        {/* Live Inspector Chip (bottom-left) */}
        {inspected && (
          <div className="absolute bottom-3 left-3 max-w-sm rounded-md border border-slate-700 bg-slate-900/95 p-3 text-xs shadow-lg">
            {inspected.kind === "module" && (
              <div className="space-y-1.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-mono font-semibold text-slate-100">
                    {inspected.data.id}
                  </span>
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] uppercase text-slate-300">
                    {inspected.data.layer}
                  </span>
                </div>
                <div className="grid grid-cols-3 gap-2 text-[11px] text-slate-300 tabular-nums">
                  <div>
                    <span className="text-slate-500">LOC:</span>{" "}
                    {inspected.data.loc.toLocaleString()}
                  </div>
                  <div>
                    <span className="text-slate-500">Fan-In:</span> {inspected.data.fan_in}
                  </div>
                  <div>
                    <span className="text-slate-500">Fan-Out:</span> {inspected.data.fan_out}
                  </div>
                  <div>
                    <span className="text-slate-500">LCOM:</span>{" "}
                    {inspected.data.avg_lcom.toFixed(2)}
                  </div>
                  <div>
                    <span className="text-slate-500">Churn:</span> {inspected.data.churn}
                  </div>
                  <div>
                    <span className="text-slate-500">Health:</span>{" "}
                    {inspected.data.health_score}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() => onDrillModule(inspected.data.id)}
                  className="mt-1 w-full rounded bg-sky-500/20 border border-sky-500/40 px-2 py-1 text-[11px] font-medium text-sky-200 hover:bg-sky-500/30 cursor-pointer"
                >
                  Drill down into {inspected.data.label} files →
                </button>
              </div>
            )}

            {inspected.kind === "file" && (
              <div className="space-y-1">
                <div className="font-mono font-semibold text-slate-100 break-all">
                  {inspected.data.label}
                </div>
                <div className="text-[11px] text-slate-400 font-mono truncate">
                  {inspected.data.id}
                </div>
                <div className="grid grid-cols-3 gap-2 pt-1 text-[11px] text-slate-300 tabular-nums">
                  <div>
                    <span className="text-slate-500">LOC:</span> {inspected.data.loc}
                  </div>
                  <div>
                    <span className="text-slate-500">LCOM:</span>{" "}
                    {inspected.data.lcom.toFixed(2)}
                  </div>
                  <div>
                    <span className="text-slate-500">Fan-In:</span> {inspected.data.fan_in}
                  </div>
                  <div>
                    <span className="text-slate-500">Fan-Out:</span> {inspected.data.fan_out}
                  </div>
                  <div>
                    <span className="text-slate-500">Churn:</span> {inspected.data.churn}
                  </div>
                  <div>
                    <span className="text-slate-500">Layer:</span> {inspected.data.layer}
                  </div>
                </div>
              </div>
            )}

            {inspected.kind === "edge" && (
              <div className="space-y-1">
                <div className="font-mono text-[11px] text-slate-200 break-all">
                  {inspected.data.source.split("/").pop()} →{" "}
                  {inspected.data.target.split("/").pop()}
                </div>
                <div className="flex flex-wrap gap-1.5 text-[10px]">
                  <span className="rounded bg-slate-800 px-1.5 py-0.5 text-slate-300">
                    {inspected.data.edge_type} (weight {inspected.data.weight})
                  </span>
                  {inspected.data.is_cycle && (
                    <span className="rounded bg-rose-500/20 text-rose-300 px-1.5 py-0.5">
                      Tarjan Cycle
                    </span>
                  )}
                  {inspected.data.is_violation && (
                    <span className="rounded bg-amber-500/20 text-amber-300 px-1.5 py-0.5">
                      Boundary Violation
                    </span>
                  )}
                </div>
                {inspected.data.rule_violated && (
                  <p className="text-[11px] text-amber-300/90 pt-0.5">
                    {inspected.data.rule_violated}
                  </p>
                )}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

function OverlayToggle({
  active,
  onClick,
  label,
  activeClass,
  icon,
}: {
  active: boolean;
  onClick: () => void;
  label: string;
  activeClass: string;
  icon: React.ReactNode;
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={`inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px] font-medium transition-colors cursor-pointer ${
        active
          ? activeClass
          : "border-slate-800 bg-slate-900 text-slate-500 hover:border-slate-700 hover:text-slate-300"
      }`}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}
