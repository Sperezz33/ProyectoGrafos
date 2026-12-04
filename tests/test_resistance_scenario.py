"""The siege scenario: the three end conditions depend on where the snipers go."""

from pathlib import Path

from defense.core.models import SoldierKind, TransportMode
from defense.scenario import load_scenario
from defense.simulation.engine import Outcome, Simulation

SCENARIO = Path(__file__).resolve().parent.parent / "scenarios" / "resistencia.json"


def play(*towers: str) -> Simulation:
    sim = Simulation(load_scenario(SCENARIO))
    for tower in towers:
        sid = sim.buy_soldier(SoldierKind.SNIPER).subject
        assert sim.order_ground_move([sid], tower, TransportMode.MOTO if tower in ("T1", "T2") else TransportMode.FOOT).ok
    sim.run_to_end()
    return sim


def test_undefended_gorge_is_a_defeat():
    sim = play()
    assert sim.outcome is Outcome.DEFEAT
    assert sim.convoy.visited == ["IN", "G1", "G2", "G3", "OUT"]


def test_guarding_both_gorge_exits_forces_the_long_detour():
    # at G1 the gorge is now dangerous: w(e) = t + alpha * P(e) makes the
    # northern detour cheaper, and it takes longer than the 300 s limit
    sim = play("T1", "T2")
    assert sim.outcome is Outcome.VICTORY_RESISTANCE
    assert sim.time == 300
    assert sim.convoy.visited[:3] == ["IN", "G1", "N1"]
    assert sim.convoy.alive()  # nobody destroyed them: they simply never arrived


def test_guarding_the_detour_too_sends_the_convoy_back_through_the_gorge():
    sim = play("T1", "T2", "T3")
    assert sim.outcome is Outcome.DEFEAT
    assert sim.convoy.visited == ["IN", "G1", "G2", "G3", "OUT"]
    assert len(sim.convoy.alive()) < len(sim.convoy.enemies)
