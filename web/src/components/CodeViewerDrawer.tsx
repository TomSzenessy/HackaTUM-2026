import { useEffect, useMemo, useRef, useState } from "react";
import { FileCode2, Maximize2, Minimize2, X, AlertCircle } from "lucide-react";
import type { CodeSnippets, EvidenceRef, Finding } from "../types/report";
import { tokenizeLine } from "../utils/highlightCode";

interface CodeViewerDrawerProps {
  finding: Finding | null;
  activeEvidence: EvidenceRef | null;
  onSelectEvidence: (ref: EvidenceRef) => void;
  snippets: CodeSnippets;
  onClose: () => void;
}

const TOKEN_CLASSES: Record<string, string> = {
  plain: "text-slate-200",
  keyword: "text-sky-400 font-medium",
  type: "text-amber-300",
  string: "text-emerald-300",
  comment: "text-slate-500 italic",
  annotation: "text-cyan-300",
  number: "text-orange-300",
};

export function CodeViewerDrawer({
  finding,
  activeEvidence,
  onSelectEvidence,
  snippets,
  onClose,
}: CodeViewerDrawerProps) {
  const [expanded, setExpanded] = useState(false);
  const firstHighlightRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const evidence = activeEvidence ?? finding?.evidence_refs[0] ?? null;
  const sourceCode = evidence ? snippets[evidence.file] : undefined;

  const lines = useMemo(() => {
    if (!sourceCode) return [];
    return sourceCode.split("\n");
  }, [sourceCode]);

  useEffect(() => {
    if (firstHighlightRef.current) {
      firstHighlightRef.current.scrollIntoView({
        behavior: "smooth",
        block: "center",
      });
    }
  }, [evidence?.file, evidence?.start_line, evidence?.end_line]);

  if (!finding || !evidence) return null;

  const startLine = Math.max(1, evidence.start_line);
  const endLine = Math.max(startLine, evidence.end_line);

  return (
    <section
      aria-label="Evidence Code Viewer"
      className={`border-t border-slate-700 bg-slate-950 flex flex-col transition-[height] duration-200 ${
        expanded ? "h-[52vh]" : "h-[30vh] min-h-[210px]"
      }`}
    >
      {/* Drawer Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slate-800 bg-slate-900 px-3 py-1.5">
        <div className="flex items-center gap-2 min-w-0 overflow-x-auto">
          <FileCode2 className="h-4 w-4 shrink-0 text-sky-400" aria-hidden="true" />
          <div className="flex items-center gap-1">
            {finding.evidence_refs.map((ref, i) => {
              const isSelected =
                ref.file === evidence.file &&
                ref.start_line === evidence.start_line &&
                ref.end_line === evidence.end_line;
              const basename = ref.file.split("/").pop() ?? ref.file;
              return (
                <button
                  key={`${ref.file}:${ref.start_line}-${ref.end_line}:${i}`}
                  type="button"
                  onClick={() => onSelectEvidence(ref)}
                  className={`rounded px-2 py-1 text-xs font-mono transition-colors cursor-pointer whitespace-nowrap ${
                    isSelected
                      ? "bg-sky-500/20 text-sky-200 border border-sky-500/50"
                      : "text-slate-400 hover:bg-slate-800 hover:text-slate-200 border border-transparent"
                  }`}
                >
                  {basename}:{ref.start_line}–{ref.end_line}
                </button>
              );
            })}
          </div>
          <span className="hidden lg:inline text-[11px] font-mono text-slate-500 truncate">
            {evidence.file}
          </span>
          {evidence.note && (
            <span className="hidden xl:inline rounded bg-amber-500/10 border border-amber-500/30 px-2 py-0.5 text-[11px] text-amber-300 truncate">
              {evidence.note}
            </span>
          )}
        </div>

        <div className="flex items-center gap-1 shrink-0">
          <button
            type="button"
            onClick={() => setExpanded((v) => !v)}
            aria-label={expanded ? "Shrink code viewer" : "Expand code viewer"}
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 cursor-pointer"
          >
            {expanded ? <Minimize2 className="h-3.5 w-3.5" /> : <Maximize2 className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close code viewer (Esc)"
            className="rounded p-1 text-slate-400 hover:bg-slate-800 hover:text-slate-100 cursor-pointer"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      </div>

      {/* Code Content */}
      <div className="flex-1 overflow-auto font-mono text-xs leading-5 bg-slate-950">
        {!sourceCode ? (
          <div className="flex items-center gap-2 p-6 text-slate-400">
            <AlertCircle className="h-4 w-4 text-amber-400" />
            <span>
              Source snippet not found in <code>code_snippets.json</code> for{" "}
              <code>{evidence.file}</code>.
            </span>
          </div>
        ) : (
          <div className="py-2 min-w-max">
            {lines.map((line, idx) => {
              const lineNo = idx + 1;
              const isHighlighted = lineNo >= startLine && lineNo <= endLine;
              const tokens = tokenizeLine(line);
              return (
                <div
                  key={lineNo}
                  ref={lineNo === startLine ? firstHighlightRef : undefined}
                  className={`flex px-3 ${
                    isHighlighted
                      ? "bg-amber-500/15 border-l-2 border-amber-400"
                      : "border-l-2 border-transparent hover:bg-slate-900/60"
                  }`}
                >
                  <span
                    className={`w-12 shrink-0 select-none pr-4 text-right tabular-nums ${
                      isHighlighted ? "text-amber-300 font-semibold" : "text-slate-600"
                    }`}
                  >
                    {lineNo}
                  </span>
                  <span className="whitespace-pre">
                    {tokens.map((tok, tIdx) => (
                      <span key={tIdx} className={TOKEN_CLASSES[tok.type]}>
                        {tok.text}
                      </span>
                    ))}
                  </span>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </section>
  );
}
