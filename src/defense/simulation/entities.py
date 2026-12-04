"""Runtime entities: soldiers, towers, enemies and the budget."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum

from defense.core.models import MAX_SOLDIERS_PER_TOWER, EnemySpec, Position, SoldierKind, UnitSpec


class SoldierState(StrEnum):
    IDLE = "idle"  # waiting at a vertex that is not an occupied tower slot
    STATIONED = "stationed"  # inside a tower; the only state that attacks
    TRANSIT = "transit"  # walking or riding a motorcycle
    BLOCKED = "blocked"  # ground move stopped: no route until connectivity changes
    AIRBORNE = "airborne"  # assigned to a helicopter operation
    REBUILDING = "rebuilding"  # part of a bridge reconstruction crew


AVAILABLE_STATES = (SoldierState.IDLE, SoldierState.STATIONED)


@dataclass(slots=True)
class Soldier:
    id: str
    spec: UnitSpec
    vertex: str | None  # last vertex reached (None never happens on the ground)
    state: SoldierState = SoldierState.IDLE
    ready_at: float = 0.0  # earliest time of the next attack
    stationed_at: float | None = None  # arrival time at the current tower
    task: str | None = None  # id of the ground move / flight / bridge it belongs to
    attacks: int = 0
    damage_dealt: float = 0.0

    @property
    def kind(self) -> SoldierKind:
        return self.spec.kind

    @property
    def available(self) -> bool:
        return self.state in AVAILABLE_STATES


@dataclass(slots=True)
class Tower:
    """A selected tower. Capacity counts present occupants plus confirmed reservations."""

    position: Position
    occupants: list[str] = field(default_factory=list)
    reserved: int = 0
    capacity: int = MAX_SOLDIERS_PER_TOWER

    @property
    def id(self) -> str:
        return self.position.id

    @property
    def free(self) -> int:
        return self.capacity - len(self.occupants) - self.reserved


@dataclass(slots=True)
class Enemy:
    id: str
    spec: EnemySpec
    hp: float
    alive: bool = True
    killed_at: float | None = None

    @property
    def kind(self):
        return self.spec.kind


@dataclass(frozen=True, slots=True)
class CommandResult:
    """Outcome of a user command. When ``ok`` is False the state was not modified."""

    ok: bool
    message: str
    subject: str | None = None  # id of the created soldier / group / operation

    @staticmethod
    def fail(message: str) -> CommandResult:
        return CommandResult(False, message)


class BudgetError(ValueError):
    pass


@dataclass(slots=True)
class Budget:
    """Money split into available and reserved; no operation may go negative."""

    available: int
    reserved: int = 0
    spent: int = 0
    earned: int = 0

    def can_afford(self, amount: int) -> bool:
        return 0 <= amount <= self.available

    def spend(self, amount: int) -> None:
        if not self.can_afford(amount):
            raise BudgetError(f"cannot spend {amount}, available {self.available}")
        self.available -= amount
        self.spent += amount

    def reserve(self, amount: int) -> None:
        if not self.can_afford(amount):
            raise BudgetError(f"cannot reserve {amount}, available {self.available}")
        self.available -= amount
        self.reserved += amount

    def commit(self, amount: int) -> None:
        """Turn a reservation into an expense."""
        if amount > self.reserved:
            raise BudgetError(f"cannot commit {amount}, reserved {self.reserved}")
        self.reserved -= amount
        self.spent += amount

    def earn(self, amount: int) -> None:
        self.available += amount
        self.earned += amount
