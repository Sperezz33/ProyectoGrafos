"""Domain entities shared by every layer.

Static entities (positions, corridors, unit catalogues) are frozen dataclasses
because their identity and data must not change during a simulation. The only
mutable piece of infrastructure is :class:`Bridge`, whose resistance and state
change while its owning edge keeps the same identity.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import StrEnum


# ---------------------------------------------------------------------- enums
class PositionKind(StrEnum):
    BASE = "base"
    TOWER_CANDIDATE = "tower_candidate"
    TRANSIT = "transit"
    HELIPAD = "helipad"


class TransportMode(StrEnum):
    FOOT = "foot"
    MOTO = "moto"


class SoldierKind(StrEnum):
    INFANTRY = "infantry"
    SNIPER = "sniper"
    ARTILLERY = "artillery"


class EnemyKind(StrEnum):
    TANK = "tank"
    TRUCK = "truck"
    ROBOT = "robot"


class BridgeState(StrEnum):
    ENABLED = "enabled"
    DESTROYED = "destroyed"
    REBUILDING = "rebuilding"


# ------------------------------------------------------------------- geometry
def euclidean(ax: float, ay: float, bx: float, by: float) -> float:
    """Horizontal (2-D) Euclidean distance."""
    return math.hypot(ax - bx, ay - by)


def segment_distance(px: float, py: float, ax: float, ay: float, bx: float, by: float) -> float:
    """Shortest horizontal distance from point P to segment AB. O(1)."""
    dx, dy = bx - ax, by - ay
    length2 = dx * dx + dy * dy
    t = 0.0 if length2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / length2))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


# ------------------------------------------------------------- elevated graph
@dataclass(frozen=True, slots=True)
class Position:
    """Vertex of the elevated graph GE."""

    id: str
    x: float
    y: float
    kind: PositionKind
    height: float = 0.0  # z, only meaningful for tower candidates
    watch_radius: float = 0.0  # R_V, only meaningful for tower candidates

    @property
    def is_candidate(self) -> bool:
        return self.kind is PositionKind.TOWER_CANDIDATE


@dataclass(slots=True)
class Bridge:
    """Mutable state of a bridge edge."""

    max_resistance: int
    resistance: int
    rebuild_time: float
    rebuild_crew: int
    state: BridgeState = BridgeState.ENABLED

    @property
    def usable(self) -> bool:
        """A crossing can start only on an enabled bridge."""
        return self.state is BridgeState.ENABLED


@dataclass(frozen=True, slots=True)
class ElevatedEdge:
    """Undirected road or bridge of GE.

    ``foot_time`` / ``moto_time`` are ``None`` when that transport mode is not
    allowed on the edge.
    """

    id: str
    u: str
    v: str
    foot_time: float | None
    moto_time: float | None
    bridge: Bridge | None = None

    @property
    def is_bridge(self) -> bool:
        return self.bridge is not None

    def allows(self, mode: TransportMode) -> bool:
        return self.time_for(mode) is not None

    def time_for(self, mode: TransportMode) -> float | None:
        return self.foot_time if mode is TransportMode.FOOT else self.moto_time

    def is_available(self, mode: TransportMode) -> bool:
        """True when a new crossing with ``mode`` may start on this edge."""
        if not self.allows(mode):
            return False
        return self.bridge is None or self.bridge.usable


# ----------------------------------------------------------------- maze graph
@dataclass(frozen=True, slots=True)
class MazeVertex:
    """Vertex (intersection) of the maze graph GM."""

    id: str
    x: float
    y: float


@dataclass(frozen=True, slots=True)
class Corridor:
    """Undirected maze corridor; never destroyed."""

    id: str
    u: str
    v: str
    length: float
    speed: float

    @property
    def travel_time(self) -> float:
        """t(e) = l(e) / v(e)."""
        return self.length / self.speed


# ---------------------------------------------------------------- catalogues
@dataclass(frozen=True, slots=True)
class UnitSpec:
    kind: SoldierKind
    cost: int
    damage: float
    base_range: float
    frequency: float  # attacks per second

    @property
    def damage_rate(self) -> float:
        """d_s * f_s, used by the danger estimation."""
        return self.damage * self.frequency

    def effective_range(self, height: float, beta: float) -> float:
        """R_ef = R_base * (1 + beta * z)."""
        return self.base_range * (1.0 + beta * height)


@dataclass(frozen=True, slots=True)
class EnemySpec:
    kind: EnemyKind
    max_hp: float
    reward: int


@dataclass(frozen=True, slots=True)
class HelicopterSpec:
    id: str
    home: str  # base or helipad id in GE
    speed: float
    cost: int
    max_uses: int


@dataclass(frozen=True, slots=True)
class Parameters:
    budget: int
    max_towers: int  # K
    d0: float  # D_0, reference time for tower scoring
    alpha: float  # danger-to-time coefficient
    beta: float  # height range factor
    time_limit: float = 300.0
    tick: float = 0.1


# Default catalogues, taken from the project statement tables.
DEFAULT_UNITS: dict[SoldierKind, UnitSpec] = {
    SoldierKind.INFANTRY: UnitSpec(SoldierKind.INFANTRY, 100, 10, 5, 1.0),
    SoldierKind.SNIPER: UnitSpec(SoldierKind.SNIPER, 300, 50, 20, 0.5),
    SoldierKind.ARTILLERY: UnitSpec(SoldierKind.ARTILLERY, 500, 100, 15, 0.2),
}

DEFAULT_ENEMIES: dict[EnemyKind, EnemySpec] = {
    EnemyKind.TANK: EnemySpec(EnemyKind.TANK, 200, 150),
    EnemyKind.TRUCK: EnemySpec(EnemyKind.TRUCK, 100, 100),
    EnemyKind.ROBOT: EnemySpec(EnemyKind.ROBOT, 50, 50),
}

MAX_SOLDIERS_PER_TOWER = 3
MAX_HELICOPTER_PASSENGERS = 4
MAX_MOTO_PASSENGERS = 2


@dataclass(slots=True)
class ConvoyComposition:
    counts: dict[EnemyKind, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.counts.values())
