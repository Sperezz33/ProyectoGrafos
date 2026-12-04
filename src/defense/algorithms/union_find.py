"""Disjoint-set forest used by Kruskal's algorithm."""

from __future__ import annotations

from collections.abc import Iterable


class DisjointSet:
    """Union-find with path compression and union by rank.

    Both optimisations together give amortised O(alpha(n)) per operation,
    where alpha is the inverse Ackermann function (< 5 for any practical n).
    """

    def __init__(self, items: Iterable[str] = ()) -> None:
        self._parent: dict[str, str] = {}
        self._rank: dict[str, int] = {}
        for item in items:
            self.add(item)

    def add(self, item: str) -> None:
        if item not in self._parent:
            self._parent[item] = item
            self._rank[item] = 0

    def find(self, item: str) -> str:
        """Representative of ``item``'s set (iterative path compression)."""
        root = item
        while self._parent[root] != root:
            root = self._parent[root]
        while self._parent[item] != root:
            self._parent[item], item = root, self._parent[item]
        return root

    def union(self, a: str, b: str) -> bool:
        """Merge the sets of ``a`` and ``b``; False if they were already joined."""
        ra, rb = self.find(a), self.find(b)
        if ra == rb:
            return False
        if self._rank[ra] < self._rank[rb]:
            ra, rb = rb, ra
        self._parent[rb] = ra
        if self._rank[ra] == self._rank[rb]:
            self._rank[ra] += 1
        return True

    def same(self, a: str, b: str) -> bool:
        return self.find(a) == self.find(b)
