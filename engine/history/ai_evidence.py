"""Evidence of AI assistance from git history (#8), never a guess about who wrote a line.

A commit counts as AI-assisted when git itself says so: a `Co-authored-by:` trailer naming
an AI tool (Claude, Copilot, Cursor, Codex, Devin, Gemini, ChatGPT, Aider, CodeRabbit, ...) or
an author that is an AI agent account (e.g. `devin-ai-integration[bot]`,
`copilot-swe-agent[bot]`). Dependency and CI bots are not AI assistance.
"""

from __future__ import annotations

import re
import subprocess
import sys
from collections import Counter, defaultdict
from pathlib import Path

from engine.analysis.git_forensics import parse_numstat_path
from engine.core.models import AiAssistance, AiTouchedFile

AI_TOOLS = {
    "claude": "Claude", "anthropic": "Claude", "copilot": "Copilot", "cursor": "Cursor",
    "codex": "Codex", "devin": "Devin", "gemini": "Gemini", "chatgpt": "ChatGPT",
    "openai": "OpenAI", "aider": "Aider", "coderabbit": "CodeRabbit", "jules": "Jules",
}
_TRAILER = re.compile(r"^co-authored-by:\s*(.+)$", re.IGNORECASE | re.MULTILINE)
_TOOL = re.compile(r"\b(" + "|".join(AI_TOOLS) + r")", re.IGNORECASE)
_AI_AUTHOR = re.compile(r"(devin|copilot|claude|cursor|codex|jules|sweep)[-\w]*\[bot\]|^(devin|claude|codex)\b", re.IGNORECASE)

def tools_in_commit(author: str, body: str) -> set[str]:
    """AI tools a commit declares through its trailers or its author account."""
    tools = {AI_TOOLS[m.group(1).lower()] for line in _TRAILER.findall(body) for m in [_TOOL.search(line)] if m}
    if _AI_AUTHOR.search(author):
        found = _TOOL.search(author)
        tools.add(AI_TOOLS[found.group(1).lower()] if found else "AI agent")
    return tools

def analyze_ai_assistance(
    repo_root: Path, since: str, tracked_files: set[str], max_commits: int = 20000
) -> AiAssistance:
    """Commits since `since` (YYYY-MM-DD), split into AI-assisted vs other, per month and per file."""
    cmd = [
        "git", "-c", "core.quotePath=false", "-C", str(repo_root), "log", f"-n{max_commits}", "--no-merges",
        "--relative", "-M", f"--since={since}", "--format=__C__%x1f%H%x1f%an%x1f%aI%x1f%B%x1e", "--numstat",
    ]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=300, errors="replace").stdout
    except (subprocess.SubprocessError, OSError) as exc:
        print(f"[checkgpt] ai evidence: git log failed ({type(exc).__name__})", file=sys.stderr)
        return AiAssistance(since=since)

    monthly: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    tool_counts: Counter[str] = Counter()
    per_file_total: Counter[str] = Counter()
    per_file_ai: Counter[str] = Counter()
    per_file_tools: dict[str, Counter[str]] = defaultdict(Counter)
    ai_lines, other_lines, ai_commits, total = 0, 0, 0, 0

    for chunk in out.split("__C__\x1f")[1:]:
        header, _, numstat = chunk.partition("\x1e")
        parts = header.split("\x1f", 3)
        if len(parts) < 4:
            continue
        _sha, author, date, body = parts
        tools = tools_in_commit(author, body)
        month = date[:7]
        total += 1
        monthly[month][0] += 1
        lines = 0
        files: set[str] = set()
        for line in numstat.strip().splitlines():
            cols = line.split("\t")
            if len(cols) != 3:
                continue
            path, _prev = parse_numstat_path(cols[2])
            lines += sum(int(c) for c in cols[:2] if c.isdigit())
            if path in tracked_files:
                files.add(path)
        for path in files:
            per_file_total[path] += 1
        if tools:
            ai_commits += 1
            monthly[month][1] += 1
            tool_counts.update(tools)
            ai_lines += lines
            for path in files:
                per_file_ai[path] += 1
                per_file_tools[path].update(tools)
        else:
            other_lines += lines

    touched = sorted(per_file_ai, key=lambda p: (-per_file_ai[p], p))[:200]
    return AiAssistance(
        since=since,
        commits_total=total,
        ai_commits=ai_commits,
        ai_share_pct=round(100.0 * ai_commits / total, 1) if total else 0.0,
        tools=dict(sorted(tool_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        monthly=[{"month": m, "commits": v[0], "ai_commits": v[1]} for m, v in sorted(monthly.items())],
        avg_lines_ai=round(ai_lines / ai_commits, 1) if ai_commits else 0.0,
        avg_lines_other=round(other_lines / (total - ai_commits), 1) if total > ai_commits else 0.0,
        files=[
            AiTouchedFile(
                file=p,
                ai_commits=per_file_ai[p],
                commits=per_file_total[p],
                tools=sorted(per_file_tools[p]),
            )
            for p in touched
        ],
    )
