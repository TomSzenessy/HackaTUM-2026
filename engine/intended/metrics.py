"""Interface for extra metrics on the intended graph (#39); no metric is registered yet."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

from engine.core.code import ParsedFile

if TYPE_CHECKING:
    from engine.analysis.graph import GraphAnalysis
    from engine.intended.model import IntendedArchitecture

MetricValues = dict  # dict[tuple[str, str] | str, float]: per intended edge or per intended node


@runtime_checkable
class IntendedMetric(Protocol):
    """A named metric over the intended graph.

    It runs at the end of `build_intended_graph`, after every provider's rules are on the
    graph and before any comparison. `actual` is the actual graph when the caller passed one
    (`analyze_architecture` always does) and None otherwise, so a metric must cope with both.
    It must be deterministic and must not modify its inputs. Keys `(source, target)` write to
    that intended edge's `metrics[name]`, a node key to that node's `metrics[name]`. A key is looked
    up in the selector graph (`module_graph`) first, then in the graph on actual modules
    (`resolved_module_graph`); keys in neither are ignored.
    """

    name: str

    def compute(
        self, intended: IntendedArchitecture, parsed_files: list[ParsedFile], actual: GraphAnalysis | None
    ) -> MetricValues: ...


DEFAULT_METRICS: tuple[IntendedMetric, ...] = ()
