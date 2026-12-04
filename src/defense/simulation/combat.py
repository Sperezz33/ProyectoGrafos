"""One combat update: every stationed soldier that is ready and in range attacks.

Rules:
* Infantry and sniper hit the living enemy with the lowest current HP
  (ties by id). Artillery hits every living enemy in range.
* Since the convoy is a compact formation, "in range" is evaluated once per
  soldier against the convoy position.
* A soldier attacks at most every 1 / frequency seconds; after arriving at a
  tower it may attack in the next combat update.
* Dead enemies receive no further attacks; each kill is reported exactly once.

Complexity per update: O(S * N) for S stationed soldiers and N enemies.
"""

from __future__ import annotations

from dataclasses import dataclass

from defense.core.models import Position, SoldierKind, euclidean
from defense.simulation.entities import Enemy, Soldier

EPS = 1e-9


@dataclass(frozen=True, slots=True)
class Hit:
    enemy_id: str
    damage: float
    killed: bool


@dataclass(frozen=True, slots=True)
class Attack:
    time: float
    soldier_id: str
    tower_id: str
    hits: tuple[Hit, ...]


def resolve_combat(
    now: float,
    shooters: list[tuple[Soldier, Position]],
    convoy_xy: tuple[float, float],
    enemies: list[Enemy],
    beta: float,
) -> list[Attack]:
    attacks: list[Attack] = []
    cx, cy = convoy_xy
    for soldier, tower in sorted(shooters, key=lambda st: st[0].id):
        alive = [e for e in enemies if e.alive]
        if not alive:
            break
        if now + EPS < soldier.ready_at:
            continue
        if soldier.stationed_at is not None and now <= soldier.stationed_at + EPS:
            continue  # arrived during this very update: attacks from the next one
        reach = soldier.spec.effective_range(tower.height, beta)
        if euclidean(tower.x, tower.y, cx, cy) > reach + EPS:
            continue

        if soldier.kind is SoldierKind.ARTILLERY:
            targets = alive
        else:
            targets = [min(alive, key=lambda e: (e.hp, e.id))]

        hits = []
        for enemy in targets:
            dealt = min(enemy.hp, soldier.spec.damage)
            enemy.hp -= soldier.spec.damage
            killed = enemy.hp <= EPS
            if killed:
                enemy.hp = 0.0
                enemy.alive = False
                enemy.killed_at = now
            hits.append(Hit(enemy.id, dealt, killed))
            soldier.damage_dealt += dealt
        soldier.attacks += 1
        soldier.ready_at = now + 1.0 / soldier.spec.frequency
        attacks.append(Attack(now, soldier.id, tower.id, tuple(hits)))
    return attacks
