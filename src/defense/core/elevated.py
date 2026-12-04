"""Elevated graph GE: positions joined by roads and bridges used by soldiers."""

from __future__ import annotations

from collections.abc import Iterator

from defense.core.graph import GraphError, UndirectedGraph
from defense.core.models import ElevatedEdge, Position, PositionKind, euclidean


class ElevatedGraph(UndirectedGraph[Position, ElevatedEdge]):
    """GE. Exactly one base is enforced by the scenario validator."""

    def __init__(self) -> None:
        super().__init__()
        self._base_id: str | None = None

    def add_vertex(self, vertex: Position) -> None:
        if vertex.kind is PositionKind.BASE and self._base_id is not None:
            raise GraphError(f"second base '{vertex.id}' (base is '{self._base_id}')")
        super().add_vertex(vertex)
        if vertex.kind is PositionKind.BASE:
            self._base_id = vertex.id

    @property
    def base_id(self) -> str:
        if self._base_id is None:
            raise GraphError("elevated graph has no base")
        return self._base_id

    def candidates(self) -> Iterator[Position]:
        return (p for p in self.vertices() if p.is_candidate)

    def helipads(self) -> Iterator[Position]:
        return (p for p in self.vertices() if p.kind is PositionKind.HELIPAD)

    def bridges(self) -> Iterator[ElevatedEdge]:
        return (e for e in self.edges() if e.is_bridge)

    def distance(self, a: str, b: str) -> float:
        """Euclidean distance between two positions (helicopter flights)."""
        pa, pb = self.vertex(a), self.vertex(b)
        return euclidean(pa.x, pa.y, pb.x, pb.y)
