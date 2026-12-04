"""Maze graph GM: intersections joined by corridors travelled by the convoy."""

from __future__ import annotations

from defense.core.graph import GraphError, UndirectedGraph
from defense.core.models import Corridor, MazeVertex


class MazeGraph(UndirectedGraph[MazeVertex, Corridor]):
    """GM with distinguished entrance and exit vertices."""

    def __init__(self) -> None:
        super().__init__()
        self._entrance: str | None = None
        self._exit: str | None = None

    def set_terminals(self, entrance: str, exit_: str) -> None:
        for vid in (entrance, exit_):
            if vid not in self:
                raise GraphError(f"unknown maze vertex '{vid}'")
        if entrance == exit_:
            raise GraphError("entrance and exit must be different")
        self._entrance, self._exit = entrance, exit_

    @property
    def entrance(self) -> str:
        if self._entrance is None:
            raise GraphError("maze terminals not set")
        return self._entrance

    @property
    def exit(self) -> str:
        if self._exit is None:
            raise GraphError("maze terminals not set")
        return self._exit

    def point_at(self, corridor: Corridor, start: str, fraction: float) -> tuple[float, float]:
        """Point located ``fraction`` (0..1) of the way from ``start`` along the corridor."""
        a = self.vertex(start)
        b = self.vertex(self.other_end(corridor, start))
        return a.x + (b.x - a.x) * fraction, a.y + (b.y - a.y) * fraction

    def midpoint(self, corridor: Corridor) -> tuple[float, float]:
        return self.point_at(corridor, corridor.u, 0.5)
