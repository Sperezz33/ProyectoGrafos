"""Danger estimation for maze corridors and the convoy's route weights.

For a point q:          D(q) = sum(d_s * f_s) over soldiers s whose effective
                        range reaches q (artillery counts once per soldier).
For a corridor e:       mean of D at start, midpoint and end;
                        P(e) = mean * t(e)
                        w(e) = t(e) + alpha * P(e)

Only soldiers stationed in a tower are threats (soldiers in transit never
attack); the simulation builds the :class:`Threat` list accordingly.

Complexity: O(M * S) for M corridors and S active soldiers.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from defense.core.maze import MazeGraph
from defense.core.models import Corridor, euclidean

EPS = 1e-9


@dataclass(frozen=True, slots=True)
class Threat:
    """An active soldier seen from the maze: tower position, R_ef and d_s * f_s."""

    source_id: str
    x: float
    y: float
    reach: float
    damage_rate: float

    def covers(self, qx: float, qy: float) -> bool:
        return euclidean(self.x, self.y, qx, qy) <= self.reach + EPS


@dataclass(frozen=True, slots=True)
class CorridorDanger:
    corridor_id: str
    rates: tuple[float, float, float]  # D at start (u), midpoint, end (v)
    travel_time: float  # t(e)
    potential: float  # P(e)
    weight: float  # w(e)

    @property
    def mean_rate(self) -> float:
        return sum(self.rates) / 3.0


def damage_rate_at(qx: float, qy: float, threats: Iterable[Threat]) -> float:
    """D(q)."""
    return sum(t.damage_rate for t in threats if t.covers(qx, qy))


def corridor_danger(maze: MazeGraph, corridor: Corridor, threats: list[Threat], alpha: float) -> CorridorDanger:
    a = maze.vertex(corridor.u)
    b = maze.vertex(corridor.v)
    mx, my = maze.midpoint(corridor)
    rates = (
        damage_rate_at(a.x, a.y, threats),
        damage_rate_at(mx, my, threats),
        damage_rate_at(b.x, b.y, threats),
    )
    t = corridor.travel_time
    potential = (sum(rates) / 3.0) * t
    return CorridorDanger(corridor.id, rates, t, potential, t + alpha * potential)


def danger_map(maze: MazeGraph, threats: Iterable[Threat], alpha: float) -> dict[str, CorridorDanger]:
    """Danger data for every corridor, keyed by corridor id."""
    if alpha < 0:
        raise ValueError("alpha must be >= 0")
    active = list(threats)
    return {c.id: corridor_danger(maze, c, active, alpha) for c in maze.edges()}


def weights_of(dangers: Mapping[str, CorridorDanger]) -> dict[str, float]:
    return {cid: d.weight for cid, d in dangers.items()}
