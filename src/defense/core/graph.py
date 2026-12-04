"""Generic undirected multigraph stored as adjacency maps.

Representation
--------------
* ``_vertices``:  vertex id -> vertex object                      O(1) lookup
* ``_edges``:     edge id   -> edge object                        O(1) lookup
* ``_adjacency``: vertex id -> {edge id -> neighbour vertex id}   O(deg) iteration

Adjacency maps (instead of a matrix) were chosen because both scenario graphs
are sparse (|E| = O(|V|)), so memory is O(|V| + |E|) and iterating the
neighbours of a vertex costs O(deg(v)) instead of O(|V|). Keying the inner map
by *edge id* (not by neighbour) allows parallel edges, e.g. a road and a bridge
joining the same two positions, while every edge keeps its identity for the
whole simulation.

Edges are never removed: availability (destroyed bridges, disabled transport
modes) is a property of the edge object that the algorithms query.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Generic, Protocol, TypeVar


class VertexLike(Protocol):
    @property
    def id(self) -> str: ...


class EdgeLike(Protocol):
    @property
    def id(self) -> str: ...

    @property
    def u(self) -> str: ...

    @property
    def v(self) -> str: ...


V = TypeVar("V", bound=VertexLike)
E = TypeVar("E", bound=EdgeLike)


class GraphError(ValueError):
    """Raised when an operation would break a structural invariant."""


class UndirectedGraph(Generic[V, E]):
    """Undirected multigraph without self-loops."""

    def __init__(self) -> None:
        self._vertices: dict[str, V] = {}
        self._edges: dict[str, E] = {}
        self._adjacency: dict[str, dict[str, str]] = {}

    # ------------------------------------------------------------------ build
    def add_vertex(self, vertex: V) -> None:
        """Insert a vertex. O(1)."""
        if vertex.id in self._vertices:
            raise GraphError(f"duplicate vertex id '{vertex.id}'")
        self._vertices[vertex.id] = vertex
        self._adjacency[vertex.id] = {}

    def add_edge(self, edge: E) -> None:
        """Insert an undirected edge between two existing vertices. O(1)."""
        if edge.id in self._edges:
            raise GraphError(f"duplicate edge id '{edge.id}'")
        for end in (edge.u, edge.v):
            if end not in self._vertices:
                raise GraphError(f"edge '{edge.id}' references unknown vertex '{end}'")
        if edge.u == edge.v:
            raise GraphError(f"edge '{edge.id}' is a self-loop on '{edge.u}'")
        self._edges[edge.id] = edge
        self._adjacency[edge.u][edge.id] = edge.v
        self._adjacency[edge.v][edge.id] = edge.u

    # ---------------------------------------------------------------- queries
    def vertex(self, vertex_id: str) -> V:
        try:
            return self._vertices[vertex_id]
        except KeyError:
            raise GraphError(f"unknown vertex '{vertex_id}'") from None

    def edge(self, edge_id: str) -> E:
        try:
            return self._edges[edge_id]
        except KeyError:
            raise GraphError(f"unknown edge '{edge_id}'") from None

    def has_vertex(self, vertex_id: str) -> bool:
        return vertex_id in self._vertices

    def has_edge(self, edge_id: str) -> bool:
        return edge_id in self._edges

    def vertices(self) -> Iterator[V]:
        """Vertices in insertion order."""
        return iter(self._vertices.values())

    def vertex_ids(self) -> Iterator[str]:
        return iter(self._vertices)

    def edges(self) -> Iterator[E]:
        """Edges in insertion order."""
        return iter(self._edges.values())

    def incident(self, vertex_id: str) -> Iterator[tuple[E, str]]:
        """Yield ``(edge, neighbour_id)`` for every edge touching the vertex. O(deg)."""
        if vertex_id not in self._adjacency:
            raise GraphError(f"unknown vertex '{vertex_id}'")
        for edge_id, neighbour in self._adjacency[vertex_id].items():
            yield self._edges[edge_id], neighbour

    def degree(self, vertex_id: str) -> int:
        if vertex_id not in self._adjacency:
            raise GraphError(f"unknown vertex '{vertex_id}'")
        return len(self._adjacency[vertex_id])

    @staticmethod
    def other_end(edge: E, vertex_id: str) -> str:
        """Return the endpoint of ``edge`` that is not ``vertex_id``."""
        if edge.u == vertex_id:
            return edge.v
        if edge.v == vertex_id:
            return edge.u
        raise GraphError(f"vertex '{vertex_id}' is not an endpoint of edge '{edge.id}'")

    @property
    def vertex_count(self) -> int:
        return len(self._vertices)

    @property
    def edge_count(self) -> int:
        return len(self._edges)

    def __contains__(self, vertex_id: object) -> bool:
        return vertex_id in self._vertices
