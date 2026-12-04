import pytest

from defense.core.models import DEFAULT_ENEMIES, DEFAULT_UNITS, EnemyKind, Position, PositionKind, SoldierKind
from defense.simulation.combat import resolve_combat
from defense.simulation.entities import Budget, BudgetError, Enemy, Soldier, SoldierState
from defense.simulation.events import EventKind, EventQueue

TOWER = Position("T", 0, 0, PositionKind.TOWER_CANDIDATE, height=0, watch_radius=10)


def soldier(sid, kind, ready=0.0, stationed=None):
    return Soldier(sid, DEFAULT_UNITS[kind], "T", SoldierState.STATIONED, ready_at=ready, stationed_at=stationed)


def enemies(*specs):
    return [Enemy(eid, DEFAULT_ENEMIES[k], hp) for eid, k, hp in specs]


def test_event_queue_orders_by_time_then_insertion():
    q = EventQueue()
    q.push(2.0, EventKind.CONVOY_ARRIVE, "c")
    q.push(1.0, EventKind.GROUND_ARRIVE, "g1")
    q.push(1.0, EventKind.HELI_ARRIVE, "h")
    assert [e.subject for e in q.pop_due(1.5)] == ["g1", "h"]
    assert q.peek_time() == 2.0 and len(q) == 1


def test_budget_never_negative_and_tracks_reservations():
    b = Budget(500)
    b.reserve(200)
    assert (b.available, b.reserved) == (300, 200)
    with pytest.raises(BudgetError):
        b.spend(301)
    b.commit(200)
    b.earn(50)
    assert (b.available, b.reserved, b.spent, b.earned) == (350, 0, 200, 50)


def test_infantry_targets_lowest_hp_with_id_tiebreak():
    foes = enemies(("E01", EnemyKind.TANK, 200), ("E02", EnemyKind.ROBOT, 30), ("E03", EnemyKind.ROBOT, 30))
    attacks = resolve_combat(1.0, [(soldier("S1", SoldierKind.INFANTRY), TOWER)], (3, 0), foes, 0)
    assert attacks[0].hits[0].enemy_id == "E02"
    assert foes[1].hp == 20


def test_artillery_hits_everyone_in_reach_and_rewards_kill_once():
    foes = enemies(("E01", EnemyKind.TANK, 200), ("E02", EnemyKind.ROBOT, 50))
    art = soldier("S1", SoldierKind.ARTILLERY)
    attacks = resolve_combat(0.0, [(art, TOWER)], (10, 0), foes, 0)
    assert [(h.enemy_id, h.killed) for h in attacks[0].hits] == [("E01", False), ("E02", True)]
    assert foes[1].alive is False and foes[1].hp == 0
    # cooldown 1 / 0.2 = 5 s ; a dead robot is never targeted again
    assert resolve_combat(4.9, [(art, TOWER)], (10, 0), foes, 0) == []
    later = resolve_combat(5.0, [(art, TOWER)], (10, 0), foes, 0)
    assert [h.enemy_id for h in later[0].hits] == ["E01"]


def test_out_of_range_and_height_bonus():
    foes = enemies(("E01", EnemyKind.ROBOT, 50))
    inf = soldier("S1", SoldierKind.INFANTRY)  # base range 5
    assert resolve_combat(0, [(inf, TOWER)], (6, 0), foes, beta=0) == []
    high = Position("H", 0, 0, PositionKind.TOWER_CANDIDATE, height=2, watch_radius=10)
    assert resolve_combat(0, [(inf, high)], (6, 0), foes, beta=0.1)  # 5 * 1.2 = 6


def test_soldier_attacks_only_from_next_update_after_arrival():
    foes = enemies(("E01", EnemyKind.ROBOT, 50))
    s = soldier("S1", SoldierKind.SNIPER, ready=8.0, stationed=8.0)
    assert resolve_combat(8.0, [(s, TOWER)], (1, 0), foes, 0) == []
    assert resolve_combat(8.1, [(s, TOWER)], (1, 0), foes, 0)
