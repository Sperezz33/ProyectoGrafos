"""The enemy convoy: a compact formation sharing one position and route."""

from __future__ import annotations

from dataclasses import dataclass

from defense.algorithms.convoy_navigation import NavigationDecision
from defense.core.maze import MazeGraph
from defense.core.models import Corridor, EnemyKind, EnemySpec
from defense.simulation.entities import Enemy


@dataclass(frozen=True, slots=True)
class ConvoyLeg:
    corridor: Corridor
    start: str
    end: str
    depart: float
    arrive: float


class Convoy:
    def __init__(self, maze: MazeGraph, enemies: list[Enemy]) -> None:
        self.maze = maze
        self.enemies = sorted(enemies, key=lambda e: e.id)
        self.vertex: str = maze.entrance  # last intersection reached
        self.previous: str | None = None
        self.leg: ConvoyLeg | None = None
        self.reached_exit = False
        self.decisions: list[NavigationDecision] = []
        self.visited: list[str] = [maze.entrance]

    @classmethod
    def build(cls, maze: MazeGraph, counts: dict[EnemyKind, int], specs: dict[EnemyKind, EnemySpec]) -> Convoy:
        """Create enemies with ids E01, E02, ... (tanks, then trucks, then robots)."""
        enemies: list[Enemy] = []
        for kind in (EnemyKind.TANK, EnemyKind.TRUCK, EnemyKind.ROBOT):
            for _ in range(counts.get(kind, 0)):
                spec = specs[kind]
                enemies.append(Enemy(f"E{len(enemies) + 1:02d}", spec, spec.max_hp))
        return cls(maze, enemies)

    # ----------------------------------------------------------------- state
    def alive(self) -> list[Enemy]:
        return [e for e in self.enemies if e.alive]

    @property
    def destroyed(self) -> bool:
        return not any(e.alive for e in self.enemies)

    @property
    def moving(self) -> bool:
        return self.leg is not None

    # -------------------------------------------------------------- movement
    def depart(self, decision: NavigationDecision, now: float) -> float:
        """Start travelling the chosen corridor; returns the arrival time."""
        if self.leg is not None:
            raise RuntimeError("the convoy never turns around inside a corridor")
        corridor = decision.corridor
        self.decisions.append(decision)
        self.leg = ConvoyLeg(corridor, self.vertex, decision.next_vertex, now, now + corridor.travel_time)
        return self.leg.arrive

    def arrive(self) -> str:
        if self.leg is None:
            raise RuntimeError("the convoy is not moving")
        self.previous = self.leg.start
        self.vertex = self.leg.end
        self.leg = None
        self.visited.append(self.vertex)
        if self.vertex == self.maze.exit:
            self.reached_exit = True
        return self.vertex

    def position(self, now: float) -> tuple[float, float]:
        if self.leg is None:
            v = self.maze.vertex(self.vertex)
            return v.x, v.y
        span = self.leg.arrive - self.leg.depart
        fraction = 1.0 if span <= 0 else min(1.0, max(0.0, (now - self.leg.depart) / span))
        return self.maze.point_at(self.leg.corridor, self.leg.start, fraction)
