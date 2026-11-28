"""Four coarse zones for the map's first view (#41): Frontend, API, Logic, Data.

A module's zone comes from the layers of its files, weighted by lines of code. Files whose layer is
unknown or shared do not vote; a module with no voting file is Logic, because most code that names
no layer is application logic. The layer names come from the engine's language plugins.
"""

from __future__ import annotations

from collections import Counter

ZONES = ("Frontend", "API", "Logic", "Data")
LAYER_ZONE = {
    "client": 0, "frontend": 0, "ui": 0,
    "web": 1, "controller": 1, "api": 1,
    "service": 2, "domain": 2, "core": 2,
    "repository": 3, "data": 3, "persistence": 3,
}
DEFAULT = ZONES.index("Logic")


def module_zone(files: list[tuple[str, int]]) -> int:
    """Index into ZONES for a module given (layer, lines of code) of its files."""
    votes: Counter[int] = Counter()
    for layer, loc in files:
        zone = LAYER_ZONE.get(layer)
        if zone is not None:
            votes[zone] += max(1, loc)
    if not votes:
        return DEFAULT
    best = max(votes.values())
    return min(z for z, v in votes.items() if v == best)  # ties go to the earlier zone: deterministic
