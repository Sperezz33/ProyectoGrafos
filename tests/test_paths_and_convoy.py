from pathlib import Path

import pytest

from defense.algorithms.convoy_navigation import decide_next_corridor, initial_route
from defense.algorithms.danger import Threat, damage_rate_at, danger_map, weights_of
from defense.algorithms.shortest_path import dijkstra, shortest_path
from defense.core.maze import MazeGraph
from defense.core.models import Corridor, MazeVertex
from defense.scenario import load_scenario

SCENARIOS = Path(__file__).resolve().parent.parent / "scenarios"


def maze(vertices, corridors, entrance, exit_):
    m = MazeGraph()
    for vid, x, y in vertices:
        m.add_vertex(MazeVertex(vid, x, y))
    for cid, u, v, length, speed in corridors:
        m.add_edge(Corridor(cid, u, v, length, speed))
    m.set_terminals(entrance, exit_)
    return m


def t(c):
    return c.travel_time


# -------------------------------------------------------------------- dijkstra
def test_dijkstra_distances_and_path():
    m = maze(
        [("s", 0, 0), ("a", 1, 0), ("b", 2, 0), ("e", 3, 0)],
        [("sa", "s", "a", 4, 1), ("sb", "s", "b", 1, 1), ("ba", "b", "a", 2, 1), ("ae", "a", "e", 1, 1)],
        "s",
        "e",
    )
    sp = dijkstra(m, "s", t)
    assert sp.distance == {"s": 0, "b": 1, "a": 3, "e": 4}
    path = sp.path_to("e")
    assert path.vertices == ("s", "b", "a", "e") and path.cost == 4
    assert [c.id for c in path.edges] == ["sb", "ba", "ae"]
    assert sp.path_from("e").vertices == ("e", "a", "b", "s")


def test_dijkstra_equal_cost_is_deterministic_and_filters_edges():
    m = maze(
        [("s", 0, 0), ("x", 1, 1), ("y", 1, -1), ("e", 2, 0)],
        [("sy", "s", "y", 1, 1), ("sx", "s", "x", 1, 1), ("ye", "y", "e", 1, 1), ("xe", "x", "e", 1, 1)],
        "s",
        "e",
    )
    # x and y both at distance 1: the heap settles x first (id order), so x relaxes e first
    assert shortest_path(m, "s", "e", t).vertices == ("s", "x", "e")
    assert shortest_path(m, "s", "e", t, edge_ok=lambda c: c.id != "sx").vertices == ("s", "y", "e")
    assert shortest_path(m, "s", "e", t, edge_ok=lambda c: c.id not in {"sy", "sx"}) is None


def test_dijkstra_rejects_negative_weights():
    m = maze([("s", 0, 0), ("e", 1, 0)], [("c", "s", "e", 1, 1)], "s", "e")
    with pytest.raises(ValueError):
        dijkstra(m, "s", lambda c: -1)


def test_basic_initial_route_hand_checked():
    s = load_scenario(SCENARIOS / "basic.json")
    route = initial_route(s.maze)
    # via M3-M5-M7: 6 + 6 + 8.333 + 10.267 + 10 = 40.6 < 41 (via M6)
    assert route.vertices == ("M0", "M1", "M3", "M5", "M7", "M9")
    assert route.cost == pytest.approx(40.6)


# ---------------------------------------------------------------------- danger
def test_danger_formula_hand_checked():
    m = maze([("u", 0, 0), ("v", 10, 0)], [("c", "u", "v", 10, 2)], "u", "v")
    threats = [Threat("s1", 0, 3, 5, 10.0)]  # reaches start (3) but not midpoint (5.83)
    d = danger_map(m, threats, alpha=0.6)["c"]
    assert d.rates == (10.0, 0.0, 0.0)
    assert d.travel_time == 5
    assert d.potential == pytest.approx(10 / 3 * 5)
    assert d.weight == pytest.approx(5 + 0.6 * 50 / 3)


def test_damage_rate_sums_every_soldier_in_reach_once():
    threats = [Threat("inf", 0, 0, 5, 10.0), Threat("art", 0, 0, 15, 20.0), Threat("far", 50, 50, 5, 99)]
    assert damage_rate_at(3, 4, threats) == 30.0  # distance exactly 5 counts
    assert damage_rate_at(10, 0, threats) == 20.0


def test_alpha_zero_means_pure_time():
    s = load_scenario(SCENARIOS / "basic.json")
    weights = weights_of(danger_map(s.maze, [Threat("x", 20, 40, 100, 1000)], alpha=0))
    assert all(weights[c.id] == pytest.approx(c.travel_time) for c in s.maze.edges())


# ------------------------------------------------------------------ navigation
def square():
    # P -1- C -10- A -1- E ,  P -1- E
    return maze(
        [("P", 0, 0), ("C", 1, 0), ("A", 1, 1), ("E", 0, 1)],
        [("pc", "P", "C", 1, 1), ("ca", "C", "A", 10, 1), ("ae", "A", "E", 1, 1), ("pe", "P", "E", 1, 1)],
        "P",
        "E",
    )


def test_navigation_follows_best_route():
    m = square()
    w = {c.id: c.travel_time for c in m.edges()}
    d = decide_next_corridor(m, "C", previous="A", weights=w)
    assert d.corridor.id == "pc" and d.next_vertex == "P"
    assert d.planned_path == ("C", "P", "E")
    assert d.chosen.cost == 2 and not d.backtrack_avoided and not d.forced_backtrack


def test_navigation_avoids_backtrack_when_alternative_exists():
    m = square()
    w = {c.id: c.travel_time for c in m.edges()}
    d = decide_next_corridor(m, "C", previous="P", weights=w)
    assert d.best.neighbour == "P"  # optimum would return
    assert d.next_vertex == "A" and d.chosen.cost == 11
    assert d.planned_path == ("C", "A", "E")
    assert d.backtrack_avoided and not d.forced_backtrack


def test_navigation_forced_backtrack_in_dead_end():
    m = maze(
        [("S", 0, 0), ("D", 1, 0), ("E", -1, 0)],
        [("sd", "S", "D", 1, 1), ("se", "S", "E", 1, 1)],
        "S",
        "E",
    )
    w = {c.id: 1.0 for c in m.edges()}
    d = decide_next_corridor(m, "D", previous="S", weights=w)
    assert d.next_vertex == "S" and d.forced_backtrack


def test_danger_reroutes_convoy():
    s = load_scenario(SCENARIOS / "basic.json")
    calm = weights_of(danger_map(s.maze, [], alpha=1))
    assert decide_next_corridor(s.maze, "M1", "M0", calm).next_vertex == "M3"
    # a strong defender above the M3/M5 branch pushes the convoy elsewhere
    hot = weights_of(danger_map(s.maze, [Threat("art", 30, 48, 15, 20)], alpha=1))
    decision = decide_next_corridor(s.maze, "M1", "M0", hot)
    assert decision.next_vertex != "M3"
    assert "M3" not in decision.planned_path


def test_cannot_decide_at_exit():
    m = square()
    with pytest.raises(ValueError):
        decide_next_corridor(m, "E", None, {c.id: 1 for c in m.edges()})
