"""Breadth-first traversals implemented over :class:`UndirectedGraph`."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from typing import Any

from defense.core.graph import UndirectedGraph

EdgeFilter = Callable[[Any], bool]


def reachable(graph: UndirectedGraph, source: str, edge_ok: EdgeFilter | None = None) -> set[str]:
    """Vertices reachable from ``source`` using only edges accepted by ``edge_ok``.

    BFS with a FIFO queue: O(|V| + |E|) time, O(|V|) extra memory.
    """
    seen = {source}
    queue = deque([source])
    while queue:
        current = queue.popleft()
        for edge, neighbour in graph.incident(current):
            if neighbour in seen or (edge_ok is not None and not edge_ok(edge)):
                continue
            seen.add(neighbour)
            queue.append(neighbour)
    return seen


def connected(graph: UndirectedGraph, a: str, b: str, edge_ok: EdgeFilter | None = None) -> bool:
    return b in reachable(graph, a, edge_ok)
