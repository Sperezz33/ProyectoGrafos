import copy
import json
from pathlib import Path

import pytest

from defense.core.models import BridgeState, EnemyKind, SoldierKind, TransportMode
from defense.scenario import ScenarioError, load_scenario, parse_scenario

SCENARIOS = Path(__file__).resolve().parent.parent / "scenarios"


@pytest.fixture
def basic() -> dict:
    return json.loads((SCENARIOS / "basic.json").read_text(encoding="utf-8"))


def errors_of(data) -> list[str]:
    with pytest.raises(ScenarioError) as info:
        parse_scenario(data)
    return info.value.errors


def test_basic_scenario_loads():
    s = load_scenario(SCENARIOS / "basic.json")
    assert s.elevated.base_id == "B"
    assert s.elevated.vertex_count == 9 and s.elevated.edge_count == 10
    assert s.maze.entrance == "M0" and s.maze.exit == "M9"
    assert s.maze.edge("c1").travel_time == pytest.approx(6.0)
    assert s.convoy.total == 10 and s.convoy.counts[EnemyKind.TANK] == 2
    assert s.parameters.budget == 900
    assert s.units[SoldierKind.SNIPER].cost == 300
    assert s.parameters.max_towers == 3 and s.parameters.time_limit == 300
    g5 = s.elevated.edge("g5")
    assert g5.bridge.resistance == 3 and g5.bridge.state is BridgeState.ENABLED
    assert not s.elevated.edge("g4").allows(TransportMode.MOTO)
    assert not s.elevated.edge("g10").allows(TransportMode.FOOT)
    assert s.warnings == []


def test_every_scenario_file_is_valid():
    files = sorted(SCENARIOS.glob("*.json"))
    assert files
    for path in files:
        load_scenario(path)


@pytest.mark.parametrize(
    "name, expected",
    [
        ("muchos_errores.json", ["exactamente una base", "no se permiten lazos", "deben ser distintas", "tipo de máquina desconocido"]),
        ("laberinto_sin_camino.json", ["no hay camino entre la entrada"]),
        ("json_malformado.json", ["JSON mal formado en la línea 3"]),
    ],
)
def test_invalid_example_files(name, expected):
    with pytest.raises(ScenarioError) as info:
        load_scenario(SCENARIOS / "invalid" / name)
    for fragment in expected:
        assert any(fragment in e for e in info.value.errors), (fragment, info.value.errors)


def test_invalid_json_reports_position(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ScenarioError, match="línea 1"):
        load_scenario(bad)


def test_errors_are_collected_not_short_circuited(basic):
    basic["parameters"]["max_towers"] = 0
    basic["elevated_graph"]["vertices"][0]["x"] = -1
    basic["maze_graph"]["edges"][0]["speed"] = 0
    errors = errors_of(basic)
    assert any(e.startswith("parameters.max_towers") for e in errors)
    assert any(e.startswith("elevated_graph.vertices[0].x") for e in errors)
    assert any(e.startswith("maze_graph.edges[0].speed") for e in errors)


@pytest.mark.parametrize(
    "mutate, fragment",
    [
        (lambda d: d["elevated_graph"]["vertices"][1].update(type="base"), "exactamente una base"),
        (lambda d: d["elevated_graph"]["vertices"].pop(0), "exactamente una base"),
        (lambda d: d["elevated_graph"]["vertices"][2].update(id="P1"), "repetido"),
        (lambda d: d["elevated_graph"]["vertices"][4].pop("watch_radius"), "watch_radius: es obligatorio"),
        (lambda d: d["elevated_graph"]["vertices"][0].update(type="castle"), "debe ser uno de"),
        (lambda d: d["elevated_graph"]["edges"][0].update(to="ZZ"), "el vértice 'ZZ' no existe"),
        (lambda d: d["elevated_graph"]["edges"][0].update(to="B"), "no se permiten lazos"),
        (lambda d: d["elevated_graph"]["edges"][0].update(foot_time=None, moto_time=None), "al menos foot_time o moto_time"),
        (lambda d: d["elevated_graph"]["edges"][0].update(foot_time=float("inf")), "debe ser finito"),
        (lambda d: d["elevated_graph"]["edges"][4]["bridge"].update(resistance=9), "no puede superar"),
        (lambda d: d["elevated_graph"]["edges"][4]["bridge"].update(max_resistance=1.5), "debe ser un entero"),
        (lambda d: d["maze_graph"].update(exit="M0"), "deben ser distintas"),
        (lambda d: d["maze_graph"].update(exit="NOPE"), "no es un vértice del laberinto"),
        (lambda d: d["convoy"].update(tank=0, truck=0, robot=0), "al menos una máquina"),
        (lambda d: d["convoy"].update(dragon=2), "tipo de máquina desconocido"),
        (lambda d: d["helicopters"][0].update(home="T1"), "la base o un helipuerto"),
        (lambda d: d["parameters"].update(alpha=True), "debe ser un número"),
    ],
)
def test_rule_violations(basic, mutate, fragment):
    data = copy.deepcopy(basic)
    mutate(data)
    assert any(fragment in e for e in errors_of(data)), errors_of(data)


def test_maze_without_path_rejected(basic):
    basic["maze_graph"]["edges"] = [e for e in basic["maze_graph"]["edges"] if e["id"] != "c13"]
    assert any("no hay camino" in e for e in errors_of(basic))


def test_unreachable_candidate_is_a_warning(basic):
    basic["elevated_graph"]["vertices"].append(
        {"id": "X", "x": 90, "y": 55, "type": "tower_candidate", "height": 1, "watch_radius": 5}
    )
    s = parse_scenario(basic)
    assert any("'X'" in w for w in s.warnings)


def test_units_override_keeps_defaults(basic):
    basic["units"] = {"infantry": {"cost": 80}}
    s = parse_scenario(basic)
    assert s.units[SoldierKind.INFANTRY].cost == 80
    assert s.units[SoldierKind.INFANTRY].damage == 10
