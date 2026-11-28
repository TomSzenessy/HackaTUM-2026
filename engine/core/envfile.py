"""Read the gitignored `.env` file as plain data (never sourced, executed or interpolated).

Process environment variables always win over the file. Values that are still template
placeholders (`<...>`) or empty count as unset, so an unfilled `.env.example` copy never
sends a placeholder key to a provider.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

_LINE = re.compile(r"^\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*?)\s*$")
_PLACEHOLDER = re.compile(r"^<[^>]*>$")


def _default_env_path() -> Path:
    return Path(__file__).resolve().parents[2] / ".env"  # engine/core/envfile.py -> repository root


def read_env_file(path: Path | None = None) -> dict[str, str]:
    """Parse KEY=VALUE lines; quotes are stripped, comments and malformed lines ignored."""
    env_path = path or _default_env_path()
    try:
        text = env_path.read_text(encoding="utf-8")
    except OSError:
        return {}
    values: dict[str, str] = {}
    for raw in text.splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        match = _LINE.match(raw)
        if not match:
            continue
        key, value = match.group(1), match.group(2)
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        elif " #" in value:
            value = value.split(" #", 1)[0].rstrip()
        values[key] = value
    return values


def is_usable(value: str | None) -> bool:
    return bool(value and value.strip() and not _PLACEHOLDER.match(value.strip()))


def get_setting(name: str, env_path: Path | None = None) -> str | None:
    """Process environment first, then `.env`; placeholders and blanks are None."""
    value = os.environ.get(name)
    if is_usable(value):
        return value.strip()  # type: ignore[union-attr]
    value = read_env_file(env_path).get(name)
    return value.strip() if is_usable(value) else None
