import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, RotateCcw } from "lucide-react";
import { loadRepoArtifacts, loadRepoManifest } from "./data/loader";
import type {
  ArchitectureReport,
  CodeSnippets,
  EvidenceRef,
  Finding,
  GraphOverlays,
  RepoManifestEntry,
} from "./types/report";
import { TopBar } from "./components/TopBar";
import { SnapshotDiffBar } from "./components/SnapshotDiffBar";
import { ArchitectureGraph } from "./components/ArchitectureGraph";
import { FindingsPanel } from "./components/FindingsPanel";
import { CodeViewerDrawer } from "./components/CodeViewerDrawer";

export default function App() {
  const [repos, setRepos] = useState<RepoManifestEntry[]>([]);
  const [activeRepoId, setActiveRepoId] = useState<string>("artemis");
  const [report, setReport] = useState<ArchitectureReport | null>(null);
  const [snippets, setSnippets] = useState<CodeSnippets>({});
  const [loading, setLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);

  const [selectedFinding, setSelectedFinding] = useState<Finding | null>(null);
  const [activeEvidence, setActiveEvidence] = useState<EvidenceRef | null>(null);
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [showDiff, setShowDiff] = useState<boolean>(false);
  const [drillModuleId, setDrillModuleId] = useState<string | null>(null);

  const [overlays, setOverlays] = useState<GraphOverlays>({
    cycles: true,
    violations: true,
    hotspots: false,
    cochange: true,
  });

  // Load 3-repo manifest once on mount
  useEffect(() => {
    loadRepoManifest().then((entries) => {
      setRepos(entries);
      if (entries.length > 0 && !entries.some((e) => e.id === activeRepoId)) {
        setActiveRepoId(entries[0].id);
      }
    });
  }, []);

  // Load static report.json + code_snippets.json whenever activeRepoId changes
  const fetchArtifacts = useCallback((repoId: string) => {
    setLoading(true);
    setError(null);
    setSelectedFinding(null);
    setActiveEvidence(null);
    setDrawerOpen(false);
    setDrillModuleId(null);

    loadRepoArtifacts(repoId)
      .then(({ report: rep, snippets: snip }) => {
        setReport(rep);
        setSnippets(snip);
        setLoading(false);
      })
      .catch((err: unknown) => {
        setError(err instanceof Error ? err.message : String(err));
        setLoading(false);
      });
  }, []);

  useEffect(() => {
    fetchArtifacts(activeRepoId);
  }, [activeRepoId, fetchArtifacts]);

  const handleToggleOverlay = useCallback((key: keyof GraphOverlays) => {
    setOverlays((prev) => ({ ...prev, [key]: !prev[key] }));
  }, []);

  const handleSelectFinding = useCallback(
    (finding: Finding, evidence?: EvidenceRef) => {
      setSelectedFinding(finding);
      const targetEv = evidence ?? finding.evidence_refs[0] ?? null;
      setActiveEvidence(targetEv);
      if (targetEv) {
        setDrawerOpen(true);
      }
    },
    []
  );

  const handleSelectFileInGraph = useCallback(
    (filePath: string) => {
      if (!report) return;
      const matchingFinding = report.findings.find(
        (f) =>
          f.affected_nodes.includes(filePath) ||
          f.evidence_refs.some((r) => r.file === filePath)
      );
      if (matchingFinding) {
        const ref =
          matchingFinding.evidence_refs.find((r) => r.file === filePath) ??
          matchingFinding.evidence_refs[0];
        handleSelectFinding(matchingFinding, ref);
      }
    },
    [report, handleSelectFinding]
  );

  return (
    <div className="flex h-screen flex-col bg-slate-950 text-slate-100 overflow-hidden">
      <TopBar
        repos={repos}
        activeRepoId={activeRepoId}
        onSelectRepo={setActiveRepoId}
        report={report}
        showDiff={showDiff}
        onToggleDiff={() => setShowDiff((v) => !v)}
      />

      {showDiff && report?.snapshot_diff && (
        <SnapshotDiffBar
          diff={report.snapshot_diff}
          onClose={() => setShowDiff(false)}
        />
      )}

      {/* Main Split-Screen Workspace */}
      {error ? (
        <main className="flex flex-1 items-center justify-center p-8">
          <div className="max-w-md rounded-lg border border-rose-500/40 bg-slate-900 p-6 text-center space-y-3">
            <AlertTriangle className="mx-auto h-7 w-7 text-rose-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Failed to load static analysis artifacts
            </h2>
            <p className="text-xs text-slate-400 font-mono">{error}</p>
            <button
              type="button"
              onClick={() => fetchArtifacts(activeRepoId)}
              className="inline-flex items-center gap-1.5 rounded-md border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700 cursor-pointer"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Retry
            </button>
          </div>
        </main>
      ) : loading || !report ? (
        <main className="grid flex-1 grid-cols-1 lg:grid-cols-12 overflow-hidden">
          <div className="lg:col-span-7 p-6 animate-pulse space-y-4">
            <div className="h-8 w-64 rounded bg-slate-900" />
            <div className="h-[60vh] rounded-lg bg-slate-900/70 border border-slate-800" />
          </div>
          <div className="lg:col-span-5 border-l border-slate-800 p-4 animate-pulse space-y-3">
            <div className="h-6 w-48 rounded bg-slate-900" />
            <div className="h-36 rounded bg-slate-900/70" />
            <div className="h-36 rounded bg-slate-900/70" />
          </div>
        </main>
      ) : (
        <div className="flex flex-1 flex-col min-h-0 overflow-hidden">
          <main className="grid flex-1 grid-cols-1 lg:grid-cols-12 min-h-0 overflow-hidden">
            {/* Left Panel: Hierarchical Architecture Graph */}
            <section className="lg:col-span-7 xl:col-span-8 min-h-0 overflow-hidden">
              <ArchitectureGraph
                graph={report.graph}
                selectedFinding={selectedFinding}
                overlays={overlays}
                onToggleOverlay={handleToggleOverlay}
                drillModuleId={drillModuleId}
                onDrillModule={setDrillModuleId}
                onSelectFile={handleSelectFileInGraph}
              />
            </section>

            {/* Right Panel: Top 10 Actionable Findings */}
            <section className="lg:col-span-5 xl:col-span-4 min-h-0 overflow-hidden">
              <FindingsPanel
                findings={report.findings}
                selectedFindingId={selectedFinding?.id ?? null}
                onSelectFinding={handleSelectFinding}
              />
            </section>
          </main>

          {/* Bottom Slide-Over Code Viewer Drawer */}
          {drawerOpen && selectedFinding && (
            <CodeViewerDrawer
              finding={selectedFinding}
              activeEvidence={activeEvidence}
              onSelectEvidence={(ref) => setActiveEvidence(ref)}
              snippets={snippets}
              onClose={() => setDrawerOpen(false)}
            />
          )}
        </div>
      )}
    </div>
  );
}
