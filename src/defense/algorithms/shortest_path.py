"""Dijkstra's single-source shortest paths over :class:`UndirectedGraph`.

Used for the convoy (weights w(e) on GM) and for soldiers (walking or moto time
on GE). Weights must be non-negative, which holds for every weight in the
project (times, and alpha * damage with alpha >= 0).

Priority queue: binary heap (``heapq``) with lazy deletion. Entries are
``(distance, vertex_id)`` so equal distances are popped in id order, making
results deterministic. Complexity O((V + E) log V), memory O(V + E).
"""

from __future__ import annotations

import heapq
import math
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from defense.core.graph import UndirectedGraph

Weight = Callable[[Any], float]
EdgeFilter = Callable[[Any], bool]


@dataclass(frozen=True, slots=True)
class Path:
    vertices: tuple[str, ...]
    edges: tuple[Any, ...]
    cost: float

    @property
    def first_edge(self) -> Any | None:
        return self.edges[0] if self.edges else None


@dataclass(slots=True)
class ShortestPaths:
    source: str
    distance: dict[str, float]
    previous: dict[str, tuple[Any, str]]  # vertex -> (edge used, predecessor)

    def reaches(self, target: str) -> bool:
        return target in self.distance

    def cost_to(self, target: str) -> float:
        return self.distance.get(target, math.inf)

    def path_to(self, target: str) -> Path | None:
        """Path source -> target, or None when unreachable. O(path length)."""
        if target not in self.distance:
            return None
        vertices = [target]
        edges = []
        current = target
        while current != self.source:
            edge, current = self.previous[current]
            edges.append(edge)
            vertices.append(current)
        return Path(tuple(reversed(vertices)), tuple(reversed(edges)), self.distance[target])

    def path_from(self, start: str) -> Path | None:
        """Path start -> source (graph is undirected), useful after a reverse search."""
        forward = self.path_to(start)
        if forward is None:
            return None
        return Path(tuple(reversed(forward.vertices)), tuple(reversed(forward.edges)), forward.cost)


def dijkstra(
    graph: UndirectedGraph,
    source: str,
    weight: Weight,
    edge_ok: EdgeFilter | None = None,
    target: str | None = None,
) -> ShortestPaths:
    """Shortest distances from ``source``; stops early once ``target`` is settled."""
    if source not in graph:
        raise ValueError(f"unknown source vertex '{source}'")
    distance: dict[str, float] = {source: 0.0}
    previous: dict[str, tuple[Any, str]] = {}
    settled: set[str] = set()
    heap: list[tuple[float, str]] = [(0.0, source)]

    while heap:
        d, current = heapq.heappop(heap)
        if current in settled:
            continue  # stale entry (lazy deletion)
        settled.add(current)
        if current == target:
            break
        for edge, neighbour in graph.incident(current):
            if neighbour in settled or (edge_ok is not None and not edge_ok(edge)):
                continue
            w = weight(edge)
            if w < 0:
                raise ValueError(f"negative weight on edge '{edge.id}'")
            candidate = d + w
            if candidate < distance.get(neighbour, math.inf):
                distance[neighbour] = candidate
                previous[neighbour] = (edge, current)
                heapq.heappush(heap, (candidate, neighbour))

    if target is not None:
        # Drop tentative (unsettled) labels so callers only see final distances.
        distance = {v: d for v, d in distance.items() if v in settled}
    return ShortestPaths(source, distance, previous)


def shortest_path(
    graph: UndirectedGraph,
    source: str,
    target: str,
    weight: Weight,
    edge_ok: EdgeFilter | None = None,
) -> Path | None:
    return dijkstra(graph, source, weight, edge_ok, target).path_to(target)
