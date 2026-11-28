import type {
  ArchitectureReport,
  CodeSnippets,
  RepoManifestEntry,
} from "../types/report";

const DEFAULT_REPOS: RepoManifestEntry[] = [
  {
    id: "artemis",
    label: "ls1intum/Artemis",
    subtitle: "Java + Angular · 380k LOC",
    health: 63.4,
    drift: "AI-Induced Decay",
  },
];

export async function loadRepoManifest(): Promise<RepoManifestEntry[]> {
  try {
    const res = await fetch("/data/repos.json");
    if (!res.ok) return DEFAULT_REPOS;
    const data = (await res.json()) as RepoManifestEntry[];
    return Array.isArray(data) && data.length > 0 ? data : DEFAULT_REPOS;
  } catch {
    return DEFAULT_REPOS;
  }
}

export async function loadRepoArtifacts(repoId: string): Promise<{
  report: ArchitectureReport;
  snippets: CodeSnippets;
}> {
  const [repRes, snipRes] = await Promise.all([
    fetch(`/data/${repoId}/report.json`),
    fetch(`/data/${repoId}/code_snippets.json`),
  ]);

  if (!repRes.ok) {
    throw new Error(`Could not load /data/${repoId}/report.json (HTTP ${repRes.status})`);
  }
  if (!snipRes.ok) {
    throw new Error(
      `Could not load /data/${repoId}/code_snippets.json (HTTP ${snipRes.status})`
    );
  }

  const [report, snippets] = (await Promise.all([
    repRes.json(),
    snipRes.json(),
  ])) as [ArchitectureReport, CodeSnippets];

  return { report, snippets };
}
