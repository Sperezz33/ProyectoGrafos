import copy
import json
from pathlib import Path

import pytest

from defense.core.models import BridgeState, SoldierKind, TransportMode
from defense.scenario import parse_scenario
from defense.simulation.engine import Outcome, Phase, Simulation
from defense.simulation.entities import SoldierState

SCENARIOS = Path(__file__).resolve().parent.parent / "scenarios"
FOOT, MOTO = TransportMode.FOOT, TransportMode.MOTO
INF, SNI, ART = SoldierKind.INFANTRY, SoldierKind.SNIPER, SoldierKind.ARTILLERY


@pytest.fixture
def data() -> dict:
    return json.loads((SCENARIOS / "basic.json").read_text(encoding="utf-8"))


def sim_of(data, *, slow_convoy=True, budget=None, **edits) -> Simulation:
    d = copy.deepcopy(data)
    if slow_convoy:  # keep the convoy far from the exit while we test logistics
        for c in d["maze_graph"]["edges"]:
            c["speed"] = 0.01
    if budget is not None:
        d["parameters"]["budget"] = budget
    for edge_id, bridge in edits.items():
        edge = next(e for e in d["elevated_graph"]["edges"] if e["id"] == edge_id)
        edge["bridge"].update(bridge)
    return Simulation(parse_scenario(d))


def buy(sim, kind, n=1):
    return [sim.buy_soldier(kind).subject for _ in range(n)]


def snapshot(sim):
    return (
        sim.budget.available,
        sim.budget.reserved,
        {sid: (s.state, s.vertex) for sid, s in sim.soldiers.items()},
        {t.id: (list(t.occupants), t.reserved) for t in sim.towers.values()},
        len(sim.events),
    )


# ------------------------------------------------------------------- planning
def test_planning_phase_builds_tree_and_towers(data):
    sim = sim_of(data)
    assert sim.phase is Phase.PLANNING
    assert list(sim.towers) == ["T1", "T2", "T3"]
    assert sim.tree.total_weight == 78


def test_buy_soldier_and_budget_guard(data):
    sim = sim_of(data, budget=600)
    assert sim.buy_soldier(ART).ok
    before = snapshot(sim)
    result = sim.buy_soldier(SNI)
    assert not result.ok and "insuficiente" in result.message
    assert snapshot(sim) == before
    assert sim.soldiers["S01"].vertex == "B"


# ------------------------------------------------------------- ground moves
def test_ground_rules_reject_without_changing_state(data):
    sim = sim_of(data, budget=5000)
    a, b, c = buy(sim, INF, 3)
    before = snapshot(sim)
    assert not sim.order_ground_move([a, b], "T1", FOOT).ok  # foot: one soldier
    assert not sim.order_ground_move([a, b, c], "T1", MOTO).ok  # moto: max two
    assert not sim.order_ground_move([a], "B", FOOT).ok  # same position
    assert not sim.order_ground_move([a], "NOPE", FOOT).ok
    assert not sim.order_ground_move([a, a], "T1", MOTO).ok
    assert snapshot(sim) == before


def test_foot_move_timing_and_arrival(data):
    sim = sim_of(data)
    (s,) = buy(sim, INF)
    assert sim.order_ground_move([s], "T1", FOOT).ok  # B-P1-T1 = 12 + 8
    sim.start()
    sim.run_until(19.9)
    assert sim.soldiers[s].state is SoldierState.TRANSIT
    assert sim.threats() == []  # soldiers in transit never threaten
    sim.run_until(20.0)
    assert sim.soldiers[s].state is SoldierState.STATIONED
    assert sim.towers["T1"].occupants == [s] and sim.towers["T1"].reserved == 0
    assert len(sim.threats()) == 1


def test_capacity_counts_reservations(data):
    sim = sim_of(data, budget=5000)
    a, b, c, d = buy(sim, INF, 4)
    assert sim.order_ground_move([a, b], "T1", MOTO).ok
    assert sim.order_ground_move([c], "T1", FOOT).ok
    assert sim.towers["T1"].free == 0
    result = sim.order_ground_move([d], "T1", FOOT)
    assert not result.ok and "capacidad" in result.message


# ----------------------------------------------------------------- bridges
def test_moto_wears_bridge_and_walkers_replan(data):
    sim = sim_of(data, g5={"max_resistance": 1, "rebuild_crew": 0, "rebuild_time": 20})
    rider, walker = buy(sim, INF, 2)
    assert sim.order_ground_move([rider], "P2", MOTO).ok  # B-P1-T2-P2: 5+4+2 = 11
    assert sim.order_ground_move([walker], "P2", FOOT).ok  # planned B-P1-T2-(g5)-P2
    sim.start()
    sim.run_until(11.0)
    bridge = sim.elevated.edge("g5").bridge
    assert bridge.resistance == 0 and bridge.state is BridgeState.REBUILDING
    assert sim.elevated.has_edge("g5")
    # the walker is still on g1 when g5 falls: it re-plans at the next vertex, P1 (t = 12)
    sim.run_until(12.0)
    assert any("G2 recalcula desde P1" in e.message for e in sim.entries)
    # P1-T1-T3-P2 on foot: 8+14+11 = 33 -> arrives at 45
    sim.run_until(44.9)
    assert sim.soldiers[walker].vertex != "P2"
    sim.run_until(45.0)
    assert sim.soldiers[walker].vertex == "P2" and sim.soldiers[walker].state is SoldierState.IDLE
    # automatic rebuild at 11 + 20
    assert bridge.state is BridgeState.ENABLED and bridge.resistance == 1


def test_foot_does_not_wear_bridges(data):
    sim = sim_of(data, g5={"max_resistance": 1})
    (s,) = buy(sim, INF)
    sim.order_ground_move([s], "P2", FOOT)  # B-P1-T2-P2 on foot = 28
    sim.start()
    sim.run_until(30)
    assert sim.elevated.edge("g5").bridge.resistance == 1


def test_blocked_group_resumes_after_rebuild(data):
    sim = sim_of(data, g8={"max_resistance": 1, "rebuild_crew": 0, "rebuild_time": 25})
    first, second = buy(sim, INF, 2)
    sim.order_ground_move([first], "T5", MOTO)  # 5+4+2+3 = 14 -> destroys g8 at 14
    sim.start()
    sim.run_until(5.0)
    assert sim.order_ground_move([second], "T5", MOTO).ok  # reaches P2 at 16
    sim.run_until(16.0)
    assert sim.soldiers[second].state is SoldierState.BLOCKED
    assert sim.soldiers[second].vertex == "P2"
    sim.run_until(39.0)  # rebuilt at 14 + 25, then 3 s on g8
    assert sim.soldiers[second].state is SoldierState.TRANSIT
    sim.run_until(42.0)
    assert sim.soldiers[second].vertex == "T5"
    assert sim.elevated.edge("g8").bridge.resistance == 0  # second rider wore it again
    assert sim.elevated.edge("g8").bridge.state is BridgeState.REBUILDING


def test_rebuild_with_crew(data):
    sim = sim_of(data, budget=5000, g8={"max_resistance": 1, "rebuild_crew": 2, "rebuild_time": 25})
    rider, w1, w2 = buy(sim, INF, 3)
    sim.order_ground_move([rider], "T5", MOTO)
    sim.order_ground_move([w1, w2], "P2", MOTO)  # 11 s, B-P1-T2-P2 (does not cross g8)
    sim.start()
    sim.run_until(20)
    bridge = sim.elevated.edge("g8").bridge
    assert bridge.state is BridgeState.DESTROYED  # waits for its crew
    assert not sim.start_rebuild("g8", [w1]).ok  # needs exactly 2
    assert not sim.start_rebuild("g5", [w1, w2]).ok  # not destroyed
    assert sim.start_rebuild("g8", [w1, w2]).ok
    assert sim.soldiers[w1].state is SoldierState.REBUILDING
    sim.run_until(45)
    assert bridge.state is BridgeState.ENABLED
    assert sim.soldiers[w1].state is SoldierState.IDLE and sim.soldiers[w1].vertex == "P2"


# ------------------------------------------------------------- helicopters
def test_flight_distributes_surplus_and_charges_once(data):
    sim = sim_of(data, budget=5000)
    first = buy(sim, INF, 2)
    assert sim.order_flight("HELI-1", first, "T3").ok
    sim.start()
    sim.run_until(15)
    assert sorted(sim.towers["T3"].occupants) == sorted(first)
    assert sim.budget.spent == 200 + 200 and sim.budget.reserved == 0

    spent_before = sim.budget.spent
    group = buy(sim, INF, 4)
    result = sim.order_flight("HELI-1", group, "T3")
    assert result.ok and sim.budget.reserved == 200
    assert sim.transport.helicopters["HELI-1"].uses_left == 1
    sim.run_until(60)
    # T3 had one free slot; nearest tower with room from T3 is T1 (20.6 < 23.4 to T2)
    assert len(sim.towers["T3"].occupants) == 3
    assert sorted(sim.towers["T1"].occupants) == sorted(group[1:])
    assert sim.budget.spent - spent_before == 400 + 200  # 4 infantry + one flight
    assert sim.transport.helicopters["HELI-1"].operation is None
    assert sim.transport.helicopters["HELI-1"].location == "B"


def test_flight_without_room_returns_to_base(data):
    d = copy.deepcopy(data)
    d["helicopters"][0]["max_uses"] = 5
    sim = sim_of(d, budget=10_000)
    for tower in ("T1", "T2", "T3"):
        team = buy(sim, INF, 3)
        assert sim.order_flight("HELI-1", team, tower).ok
        sim.start()
        sim.run_until(sim.time + 30)
    (extra,) = buy(sim, INF)
    assert sim.order_flight("HELI-1", [extra], "T2").ok
    sim.run_until(sim.time + 40)
    assert sim.soldiers[extra].vertex == "B" and sim.soldiers[extra].state is SoldierState.IDLE
    assert all(t.free == 0 for t in sim.towers.values())


def test_flight_checks(data):
    sim = sim_of(data, budget=300)
    (s,) = buy(sim, INF)
    assert not sim.order_flight("HELI-9", [s], "T1").ok
    assert not sim.order_flight("HELI-1", [s], "P2").ok  # not a tower
    assert not sim.order_flight("HELI-1", [s], "T1", pickup="T2").ok  # pickup not base/helipad
    sim.budget.available = 100
    assert not sim.order_flight("HELI-1", [s], "T1").ok  # cannot afford 200


def test_simultaneous_flights_respect_reservations(data):
    d = copy.deepcopy(data)
    d["helicopters"].append({"id": "HELI-2", "home": "B", "speed": 10, "cost": 200, "max_uses": 3})
    sim = sim_of(d, budget=5000)
    a = buy(sim, INF, 3)
    b = buy(sim, INF, 2)
    assert sim.order_flight("HELI-1", a, "T1").ok
    assert sim.order_flight("HELI-2", b, "T1").ok
    assert sim.towers["T1"].reserved == 3  # the second flight could not reserve
    sim.start()
    sim.run_until(40)
    assert sorted(sim.towers["T1"].occupants) == sorted(a)
    assert all(sim.soldiers[s].vertex in ("T2", "T3") for s in b)
    assert all(len(t.occupants) <= 3 for t in sim.towers.values())


# ---------------------------------------------------------------- endings
def test_undefended_convoy_reaches_exit(data):
    sim = sim_of(data, slow_convoy=False)
    assert sim.run_to_end() is Outcome.DEFEAT
    assert sim.time == pytest.approx(40.6, abs=0.11)
    assert sim.convoy.visited == ["M0", "M1", "M3", "M5", "M7", "M9"]
    sim.step()
    assert sim.time == pytest.approx(40.6, abs=0.11)  # finished: no more updates


def test_victory_by_resistance(data):
    d = copy.deepcopy(data)
    d["parameters"]["time_limit"] = 10
    sim = sim_of(d)
    assert sim.run_to_end() is Outcome.VICTORY_RESISTANCE
    assert sim.time == pytest.approx(10)


def test_victory_by_elimination_rewards_each_kill_once(data):
    sim = sim_of(data, slow_convoy=False, budget=2000)
    team = buy(sim, ART, 2)
    sim.order_ground_move(team, "T1", MOTO)
    assert sim.run_to_end() is Outcome.VICTORY_ELIMINATION
    rewards = sum(e.spec.reward for e in sim.convoy.enemies)
    assert sim.budget.earned == rewards == 2 * 150 + 3 * 100 + 5 * 50
    kills = [h for a in sim.attacks for h in a.hits if h.killed]
    assert len(kills) == len(sim.convoy.enemies)
    assert not sim.buy_soldier(INF).ok  # finished: commands rejected


def test_attacks_resolve_before_exit_presence(data):
    sim = sim_of(data)
    sim.start()
    for enemy in sim.convoy.enemies:
        enemy.alive = False
    sim.convoy.reached_exit = True
    sim._check_end()
    assert sim.outcome is Outcome.VICTORY_ELIMINATION


def test_convoy_reroutes_around_defended_branch(data):
    sim = sim_of(data, slow_convoy=False)
    art = buy(sim, ART)
    sim.order_ground_move(art, "T3", FOOT)  # T3 watches the M3/M5 branch; arrives t=39
    # instead, station it instantly to test the decision at M1 (arrival time 6)
    sim.start()
    sim.run_until(5.0)
    assert sim.convoy.decisions[0].planned_path[:3] == ("M0", "M1", "M3")
    soldier = sim.soldiers[art[0]]
    sim.transport.moves.clear()
    soldier.state, soldier.vertex, soldier.task = SoldierState.STATIONED, "T3", None
    sim.towers["T3"].reserved = 0
    sim.towers["T3"].occupants.append(soldier.id)
    sim.run_until(6.0)
    decision = sim.convoy.decisions[-1]
    assert decision.at == "M1" and decision.next_vertex != "M3"


# ------------------------------------------------------------- audit fixes
def test_ground_move_replans_at_next_vertex_when_a_later_bridge_falls(data):
    # Moto B -> T4 plans B, P1, T2, (g5), P2, T4 = 14 s. g5 collapses while the
    # moto is still on g1: the group must re-plan on reaching P1 (t = 5) and take
    # P1, B, H1, T4 (31 s), not continue to T2 first.
    sim = sim_of(data)
    sid = buy(sim, INF)[0]
    assert sim.order_ground_move([sid], "T4", MOTO).ok
    sim.start()
    sim.run_until(1.0)
    sim.elevated.edge("g5").bridge.state = BridgeState.DESTROYED
    sim.run_until(6.0)
    assert any("recalcula desde P1" in e.message for e in sim.entries)
    sim.run_until(35.9)
    assert sim.soldiers[sid].vertex != "T4"
    sim.run_until(36.1)
    assert sim.soldiers[sid].vertex == "T4"


def test_step_stops_when_the_convoy_reaches_the_exit(data):
    # With a coarse tick the arrival falls inside a step; the step must end at
    # the arrival instant so no later attack can turn the defeat into a victory.
    d = copy.deepcopy(data)
    d["parameters"]["tick"] = 0.5  # the coarsest tick the loader accepts
    reference = Simulation(parse_scenario(copy.deepcopy(data)))
    reference.run_to_end()
    sim = Simulation(parse_scenario(d))
    assert sim.run_to_end() is Outcome.DEFEAT
    assert sim.time == pytest.approx(reference.time)
    assert sim.time % 0.5 != pytest.approx(0.0)  # ended inside a step, not at its end


# ------------------------------------------------------------ tower editing
def test_user_can_edit_towers_during_planning(data):
    sim = sim_of(data)
    assert list(sim.towers) == ["T1", "T2", "T3"] and not sim.towers_edited
    proposal_coverage = sim.coverage_ratio
    assert proposal_coverage == pytest.approx(sim.plan.coverage_ratio)

    full = sim.toggle_tower("T4")  # K = 3 already used
    assert not full.ok and "K = 3" in full.message
    assert sim.toggle_tower("T3").ok
    assert sim.toggle_tower("T4").ok
    assert sorted(sim.towers) == ["T1", "T2", "T4"] and sim.towers_edited
    assert sim.coverage_ratio != pytest.approx(proposal_coverage)
    assert any("Torre T4 agregada por el usuario" in e.message for e in sim.entries)

    assert sim.restore_proposal().ok
    assert sorted(sim.towers) == ["T1", "T2", "T3"]
    assert sim.coverage_ratio == pytest.approx(proposal_coverage)


def test_tower_edit_rules(data):
    sim = sim_of(data)
    assert not sim.toggle_tower("P1").ok  # not a candidate
    sid = buy(sim, INF)[0]
    assert sim.order_ground_move([sid], "T1", FOOT).ok  # T1 now holds a reservation
    before = (list(sim.towers), sim.covered_length, len(sim.entries))
    refused = sim.toggle_tower("T1")
    assert not refused.ok and "en camino" in refused.message
    assert (list(sim.towers), sim.covered_length, len(sim.entries)) == before
    sim.start()
    assert not sim.toggle_tower("T2").ok  # fixed once the battle starts
    assert not sim.restore_proposal().ok


def test_outside_tree_candidate_cannot_become_a_tower():
    d = json.loads((SCENARIOS / "complex.json").read_text(encoding="utf-8"))
    sim = Simulation(parse_scenario(d))
    refused = sim.toggle_tower("C8")
    assert not refused.ok and "T_E" in refused.message


def test_reach_query_tells_which_specialties_can_fire(data):
    sim = sim_of(data)
    assert sim.corridors_in_reach("T1", SNI)  # snipers reach the maze from T1
    assert not sim.corridors_in_reach("T3", INF)  # T3 is 8 units away; infantry reaches 5 * (1 + 0.1 * 1) = 5.5


def test_loader_rejects_ticks_that_distort_attack_frequencies(data):
    from defense.scenario.loader import ScenarioError

    for bad in (0.3, 0.7, 2.0):
        d = copy.deepcopy(data)
        d["parameters"]["tick"] = bad
        with pytest.raises(ScenarioError):
            parse_scenario(d)
    d = copy.deepcopy(data)
    d["parameters"]["tick"] = 0.25
    assert parse_scenario(d).parameters.tick == 0.25
