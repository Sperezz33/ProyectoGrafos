"""Minimum spanning tree T_E of the base's walking component in GE (Kruskal).

Weight of an edge = walking time. Only edges that currently allow walking take
part, so the "component containing the base" is the walking component.

Tie-break for equivalent trees: edges are processed in the total order
``(foot_time, min(u, v), max(u, v), edge id)``. Since the order is total,
Kruskal always returns the same tree for the same scenario.

Complexity: BFS O(V + E) + sort O(E log E) + E union-find operations
O(E alpha(V)) + distance pass over the tree O(V)  =>  O(E log E).
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field

from defense.algorithms.traversal import reachable
from defense.algorithms.union_find import DisjointSet
from defense.core.elevated import ElevatedGraph
from defense.core.models import ElevatedEdge, TransportMode


def _walkable(edge: ElevatedEdge) -> bool:
    return edge.is_available(TransportMode.FOOT)


def kruskal_order(edge: ElevatedEdge) -> tuple[float, str, str, str]:
    a, b = sorted((edge.u, edge.v))
    return edge.foot_time, a, b, edge.id  # type: ignore[return-value]


@dataclass(slots=True)
class SpanningTree:
    """T_E plus the data the tower planner and the UI need from it."""

    root: str
    vertices: set[str]
    edges: list[ElevatedEdge]  # in the order Kruskal accepted them
    rejected: list[ElevatedEdge]  # considered but discarded (would close a cycle)
    total_weight: float
    distance: dict[str, float] = field(default_factory=dict)  # D_T(B, p)
    parent: dict[str, str | None] = field(default_factory=dict)

    def contains(self, vertex_id: str) -> bool:
        return vertex_id in self.vertices

    def edge_ids(self) -> set[str]:
        return {e.id for e in self.edges}

    def path_from_root(self, vertex_id: str) -> list[str]:
        """Vertices on the tree path B -> vertex_id."""
        if vertex_id not in self.parent:
            return []
        path: list[str] = []
        current: str | None = vertex_id
        while current is not None:
            path.append(current)
            current = self.parent[current]
        return path[::-1]


def minimum_spanning_tree(graph: ElevatedGraph) -> SpanningTree:
    base = graph.base_id
    component = reachable(graph, base, _walkable)

    candidates = [
        e for e in graph.edges() if _walkable(e) and e.u in component and e.v in component
    ]
    candidates.sort(key=kruskal_order)

    sets = DisjointSet(component)
    accepted: list[ElevatedEdge] = []
    rejected: list[ElevatedEdge] = []
    for edge in candidates:
        if len(accepted) == len(component) - 1:
            break
        if sets.union(edge.u, edge.v):
            accepted.append(edge)
        else:
            rejected.append(edge)

    tree = SpanningTree(
        root=base,
        vertices=component,
        edges=accepted,
        rejected=rejected,
        total_weight=sum(e.foot_time for e in accepted),  # type: ignore[misc]
    )
    _root_tree(tree)
    return tree


def _root_tree(tree: SpanningTree) -> None:
    """Fill parent pointers and D_T(B, p) with a BFS over the tree edges."""
    adjacency: dict[str, list[tuple[str, float]]] = {v: [] for v in tree.vertices}
    for e in tree.edges:
        adjacency[e.u].append((e.v, e.foot_time))  # type: ignore[arg-type]
        adjacency[e.v].append((e.u, e.foot_time))  # type: ignore[arg-type]

    tree.distance = {tree.root: 0.0}
    tree.parent = {tree.root: None}
    queue = deque([tree.root])
    while queue:
        current = queue.popleft()
        for neighbour, weight in adjacency[current]:
            if neighbour not in tree.distance:
                tree.distance[neighbour] = tree.distance[current] + weight
                tree.parent[neighbour] = current
                queue.append(neighbour)
