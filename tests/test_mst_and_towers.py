from pathlib import Path

import pytest

from defense.algorithms.mst import minimum_spanning_tree
from defense.algorithms.tower_selection import score, select_towers, watched_corridors
from defense.algorithms.union_find import DisjointSet
from defense.core.elevated import ElevatedGraph
from defense.core.maze import MazeGraph
from defense.core.models import (
    Bridge,
    BridgeState,
    Corridor,
    ElevatedEdge,
    MazeVertex,
    Position,
    PositionKind,
)
from defense.scenario import load_scenario

SCENARIOS = Path(__file__).resolve().parent.parent / "scenarios"


def pos(pid, x, y, kind=PositionKind.TRANSIT, z=0.0, rv=0.0):
    return Position(pid, x, y, kind, z, rv)


def cand(pid, x, y, rv):
    return pos(pid, x, y, PositionKind.TOWER_CANDIDATE, 1.0, rv)


# ------------------------------------------------------------------ union-find
def test_disjoint_set():
    ds = DisjointSet("abcd")
    assert ds.union("a", "b") and ds.union("c", "d")
    assert not ds.union("b", "a")
    assert ds.same("a", "b") and not ds.same("a", "c")
    assert ds.union("b", "d")
    assert ds.same("a", "c")


# ------------------------------------------------------------------------- MST
def test_equal_weights_use_declared_tie_break():
    g = ElevatedGraph()
    for v in (pos("A", 1, 1, PositionKind.BASE), pos("B", 2, 1), pos("C", 3, 1)):
        g.add_vertex(v)
    g.add_edge(ElevatedEdge("e1", "A", "B", 5, None))
    g.add_edge(ElevatedEdge("e2", "B", "C", 5, None))
    g.add_edge(ElevatedEdge("e3", "C", "A", 5, None))
    tree = minimum_spanning_tree(g)
    # order: (5,A,B,e1), (5,A,C,e3), (5,B,C,e2)
    assert [e.id for e in tree.edges] == ["e1", "e3"]
    assert [e.id for e in tree.rejected] == []  # loop stops once V-1 edges accepted
    assert tree.total_weight == 10


def test_mst_ignores_moto_only_destroyed_and_other_components():
    g = ElevatedGraph()
    for v in (pos("B", 1, 1, PositionKind.BASE), pos("X", 2, 2), pos("Y", 3, 3), pos("Z", 4, 4), pos("W", 5, 5)):
        g.add_vertex(v)
    g.add_edge(ElevatedEdge("bx", "B", "X", 4, 1))
    g.add_edge(ElevatedEdge("moto", "X", "Y", None, 1))  # not walkable
    broken = Bridge(2, 0, 10, 0, BridgeState.DESTROYED)
    g.add_edge(ElevatedEdge("br", "X", "Z", 1, 1, broken))  # destroyed bridge
    g.add_edge(ElevatedEdge("zw", "Z", "W", 1, 1))
    tree = minimum_spanning_tree(g)
    assert tree.vertices == {"B", "X"}
    assert tree.edge_ids() == {"bx"}


def test_mst_does_not_remove_graph_edges_and_rejects_cycle():
    g = ElevatedGraph()
    for v in (pos("B", 1, 1, PositionKind.BASE), pos("P", 2, 2), pos("Q", 3, 3), pos("R", 4, 4)):
        g.add_vertex(v)
    g.add_edge(ElevatedEdge("bp", "B", "P", 1, None))
    g.add_edge(ElevatedEdge("pq", "P", "Q", 2, None))
    g.add_edge(ElevatedEdge("bq", "B", "Q", 3, None))
    g.add_edge(ElevatedEdge("qr", "Q", "R", 4, None))
    tree = minimum_spanning_tree(g)
    assert [e.id for e in tree.edges] == ["bp", "pq", "qr"]
    assert [e.id for e in tree.rejected] == ["bq"]
    assert g.edge_count == 4
    assert tree.distance == {"B": 0, "P": 1, "Q": 3, "R": 7}
    assert tree.path_from_root("R") == ["B", "P", "Q", "R"]


def test_basic_scenario_tree_hand_checked():
    s = load_scenario(SCENARIOS / "basic.json")
    tree = minimum_spanning_tree(s.elevated)
    # g4 (T1-T3, 14) closes a cycle; g10 is moto-only.
    assert [e.id for e in tree.edges] == ["g5", "g8", "g2", "g6", "g3", "g7", "g1", "g9"]
    assert tree.total_weight == 78
    assert tree.distance == {
        "B": 0, "P1": 12, "T1": 20, "T2": 22, "P2": 28, "T5": 35, "T4": 37, "T3": 39, "H1": 52,
    }


# ------------------------------------------------------------ tower selection
def line_world(candidates, foot_times):
    """Maze on the x axis: a=[0,10] (len 10), b=[10,20] (len 10), c=[20,30] (len 20)."""
    m = MazeGraph()
    for i, x in enumerate((0, 10, 20, 30)):
        m.add_vertex(MazeVertex(f"m{i}", x, 0))
    m.add_edge(Corridor("a", "m0", "m1", 10, 1))
    m.add_edge(Corridor("b", "m1", "m2", 10, 1))
    m.add_edge(Corridor("c", "m2", "m3", 20, 1))
    m.set_terminals("m0", "m3")

    g = ElevatedGraph()
    g.add_vertex(pos("B", 1, 50, PositionKind.BASE))
    for c in candidates:
        g.add_vertex(c)
    for cid, t in foot_times.items():
        g.add_edge(ElevatedEdge(f"B-{cid}", "B", cid, t, None))
    return g, m


def test_coverage_uses_midpoint_distance():
    g, m = line_world([cand("P", 5, 5, 5), cand("Q", 20, 1, 6)], {"P": 1, "Q": 1})
    watched = watched_corridors(g, m)
    assert watched["P"] == {"a"}  # midpoint (5,0) exactly at R_V = 5
    assert watched["Q"] == {"b", "c"}  # midpoints (15,0) and (25,0) at ~5.1


def test_greedy_order_scores_and_recalculation():
    g, m = line_world(
        [cand("P", 5, 5, 6), cand("Q", 20, 1, 6), cand("R", 25, 3, 4)],
        {"P": 10, "Q": 40, "R": 5},
    )
    tree = minimum_spanning_tree(g)
    plan = select_towers(g, m, tree, max_towers=5, d0=10)
    # it1: P=10/2=5, Q=30/5=6, R=20/1.5=13.3 -> R
    # it2: P=5, Q=10/5=2 (c already covered) -> P
    # it3: Q=2 -> Q ; it4: nothing left
    assert plan.towers == ["R", "P", "Q"]
    assert [round(s.score, 4) for s in plan.steps] == [13.3333, 5.0, 2.0]
    assert plan.steps[1].new_coverage == 10 and plan.steps[1].newly_covered == ("a",)
    assert plan.steps[0].runner_up == "Q"
    assert plan.covered == {"a", "b", "c"} and plan.coverage_ratio == 1.0
    assert plan.stop_reason == "no candidate adds new coverage"


def test_stops_at_k():
    g, m = line_world(
        [cand("P", 5, 5, 6), cand("Q", 20, 1, 6), cand("R", 25, 3, 4)],
        {"P": 10, "Q": 40, "R": 5},
    )
    plan = select_towers(g, m, minimum_spanning_tree(g), max_towers=2, d0=10)
    assert plan.towers == ["R", "P"]
    assert plan.stop_reason == "reached K = 2"
    assert plan.covered_length == 30 and plan.total_length == 40


def test_stops_when_no_new_coverage():
    g, m = line_world([cand("P", 5, 5, 6), cand("BLIND", 5, 40, 1)], {"P": 1, "BLIND": 1})
    plan = select_towers(g, m, minimum_spanning_tree(g), max_towers=3, d0=10)
    assert plan.towers == ["P"]


def test_tie_break_by_tree_distance_then_id():
    # A: C=10, D=0 -> S=10 ; Bc: C=20, D=10 -> S=10 => tie, A has smaller D_T
    g, m = line_world([cand("A", 5, 5, 6), cand("Bc", 25, 3, 4)], {"A": 1e-12, "Bc": 10})
    plan = select_towers(g, m, minimum_spanning_tree(g), max_towers=1, d0=10)
    assert score(10, 1e-12, 10) == pytest.approx(score(20, 10, 10))
    assert plan.towers == ["A"]

    # identical score and distance -> lexicographic id ("X10" < "X2")
    g, m = line_world([cand("X2", 5, 5, 6), cand("X10", 5, 6, 6)], {"X2": 3, "X10": 3})
    plan = select_towers(g, m, minimum_spanning_tree(g), max_towers=1, d0=10)
    assert plan.towers == ["X10"]


def test_candidate_outside_tree_is_excluded():
    g, m = line_world([cand("P", 5, 5, 6)], {"P": 1})
    g.add_vertex(cand("ISLAND", 25, 3, 10))
    plan = select_towers(g, m, minimum_spanning_tree(g), max_towers=3, d0=10)
    assert plan.excluded == ["ISLAND"]
    assert "ISLAND" not in plan.towers


def test_basic_scenario_plan_invariants():
    s = load_scenario(SCENARIOS / "basic.json")
    tree = minimum_spanning_tree(s.elevated)
    plan = select_towers(s.elevated, s.maze, tree, s.parameters.max_towers, s.parameters.d0)
    assert 1 <= len(plan.towers) <= s.parameters.max_towers
    assert len(set(plan.towers)) == len(plan.towers)
    assert all(step.score > 0 for step in plan.steps)
    assert plan.covered == set().union(*(set(st.newly_covered) for st in plan.steps))
