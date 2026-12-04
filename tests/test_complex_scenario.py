"""End-to-end checks on the second (complex) scenario."""

from pathlib import Path

import pytest

from defense.core.models import SoldierKind, TransportMode
from defense.scenario import load_scenario
from defense.simulation.engine import Outcome, Simulation

SCENARIOS = Path(__file__).resolve().parent.parent / "scenarios"


@pytest.fixture
def sim() -> Simulation:
    return Simulation(load_scenario(SCENARIOS / "complex.json"))


def test_structure_and_warning():
    s = load_scenario(SCENARIOS / "complex.json")
    assert s.maze.vertex_count == 22 and s.maze.edge_count == 26
    assert s.elevated.vertex_count == 15 and s.elevated.edge_count == 20
    assert len(list(s.elevated.bridges())) == 4
    assert len(s.helicopters) == 2
    assert any("'C8'" in w for w in s.warnings)  # reachable only by motorcycle


def test_planning_excludes_moto_only_candidate(sim):
    assert len(sim.tree.vertices) == 14 and len(sim.tree.edges) == 13
    assert "C8" not in sim.tree.vertices and sim.plan.excluded == ["C8"]
    assert len(sim.towers) == 5
    assert sim.plan.stop_reason == "reached K = 5"
    scores = [step.score for step in sim.plan.steps]
    assert all(s > 0 for s in scores)


def test_undefended_convoy_loses(sim):
    assert sim.run_to_end() is Outcome.DEFEAT
    assert sim.convoy.visited == list(sim.initial_route.vertices)


def test_convoy_avoids_defended_tower(sim):
    team = [sim.buy_soldier(SoldierKind.ARTILLERY).subject for _ in range(2)]
    first_tower = sim.plan.towers[0]
    assert sim.order_ground_move(team, first_tower, TransportMode.MOTO).ok
    sim.run_to_end()
    undefended = Simulation(load_scenario(SCENARIOS / "complex.json"))
    undefended.run_to_end()
    # danger-weighted routing makes the convoy take a different, slower route
    assert sim.convoy.visited != undefended.convoy.visited
    assert sim.time > undefended.time + 10
