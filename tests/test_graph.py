import pytest

from defense.algorithms.traversal import connected, reachable
from defense.core.elevated import ElevatedGraph
from defense.core.graph import GraphError
from defense.core.maze import MazeGraph
from defense.core.models import (
    Bridge,
    BridgeState,
    Corridor,
    ElevatedEdge,
    MazeVertex,
    Position,
    PositionKind,
    TransportMode,
)


def build_elevated() -> ElevatedGraph:
    g = ElevatedGraph()
    g.add_vertex(Position("B", 1, 1, PositionKind.BASE))
    g.add_vertex(Position("A", 4, 5, PositionKind.TOWER_CANDIDATE, 2, 10))
    g.add_vertex(Position("C", 8, 1, PositionKind.TRANSIT))
    g.add_edge(ElevatedEdge("road", "B", "A", 5, 2))
    g.add_edge(ElevatedEdge("bridge", "B", "A", 3, 1, Bridge(1, 1, 10, 0)))
    g.add_edge(ElevatedEdge("moto_only", "A", "C", None, 4))
    return g


def test_parallel_edges_keep_identity():
    g = build_elevated()
    incident = {e.id: n for e, n in g.incident("B")}
    assert incident == {"road": "A", "bridge": "A"}
    assert g.degree("A") == 3
    assert g.edge_count == 3


def test_duplicate_ids_and_self_loops_rejected():
    g = build_elevated()
    with pytest.raises(GraphError):
        g.add_vertex(Position("A", 2, 2, PositionKind.TRANSIT))
    with pytest.raises(GraphError):
        g.add_edge(ElevatedEdge("road", "A", "C", 1, 1))
    with pytest.raises(GraphError):
        g.add_edge(ElevatedEdge("loop", "A", "A", 1, 1))
    with pytest.raises(GraphError):
        g.add_edge(ElevatedEdge("ghost", "A", "Z", 1, 1))


def test_single_base_enforced():
    g = build_elevated()
    assert g.base_id == "B"
    with pytest.raises(GraphError):
        g.add_vertex(Position("B2", 3, 3, PositionKind.BASE))


def test_destroyed_bridge_unavailable_but_kept():
    g = build_elevated()
    bridge = g.edge("bridge")
    assert bridge.is_available(TransportMode.MOTO)
    bridge.bridge.state = BridgeState.DESTROYED
    assert not bridge.is_available(TransportMode.FOOT)
    assert g.has_edge("bridge")  # identity and data survive destruction


def test_transport_mode_filter_in_reachability():
    g = build_elevated()
    assert reachable(g, "B") == {"B", "A", "C"}
    on_foot = reachable(g, "B", lambda e: e.is_available(TransportMode.FOOT))
    assert on_foot == {"B", "A"}


def test_maze_terminals_and_geometry():
    m = MazeGraph()
    m.add_vertex(MazeVertex("in", 0, 0))
    m.add_vertex(MazeVertex("out", 10, 0))
    m.add_vertex(MazeVertex("lone", -5, -5))
    c = Corridor("c", "in", "out", 20, 4)
    m.add_edge(c)
    m.set_terminals("in", "out")
    assert c.travel_time == 5
    assert m.midpoint(c) == (5, 0)
    assert m.point_at(c, "out", 0.25) == (7.5, 0)
    assert connected(m, "in", "out")
    assert not connected(m, "in", "lone")
    with pytest.raises(GraphError):
        m.set_terminals("in", "in")
