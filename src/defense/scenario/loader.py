"""Load a scenario JSON file and validate it into core objects.

Validation never stops at the first problem: every error found is collected
with its JSON path (e.g. ``elevated_graph.edges[3].foot_time``) so the UI can
show the full list. A scenario is returned only when the error list is empty.
Non-fatal observations (e.g. candidates unreachable from the base) are
returned as warnings.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from defense.algorithms.traversal import connected, reachable
from defense.core.elevated import ElevatedGraph
from defense.core.maze import MazeGraph
from defense.core.models import (
    DEFAULT_ENEMIES,
    DEFAULT_UNITS,
    Bridge,
    ConvoyComposition,
    Corridor,
    ElevatedEdge,
    EnemyKind,
    EnemySpec,
    HelicopterSpec,
    MazeVertex,
    Parameters,
    Position,
    PositionKind,
    SoldierKind,
    TransportMode,
    UnitSpec,
)

MAX_TICK = 0.5  # seconds; coarser ticks would blur the attack frequencies
STATEMENT_TIME_LIMIT = 300.0  # seconds, fixed by the statement for victory by resistance


class ScenarioError(ValueError):
    """Raised when a scenario file cannot be loaded; ``errors`` lists every problem."""

    def __init__(self, errors: list[str]) -> None:
        super().__init__("escenario inválido:\n" + "\n".join(f"- {e}" for e in errors))
        self.errors = errors


@dataclass(slots=True)
class Scenario:
    name: str
    parameters: Parameters
    elevated: ElevatedGraph
    maze: MazeGraph
    units: dict[SoldierKind, UnitSpec]
    enemies: dict[EnemyKind, EnemySpec]
    convoy: ConvoyComposition
    helicopters: list[HelicopterSpec]
    warnings: list[str] = field(default_factory=list)


# ------------------------------------------------------------ public entry
def load_scenario(path: str | Path) -> Scenario:
    """Read, parse and validate a scenario file."""
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError as exc:
        raise ScenarioError([f"no se pudo leer el archivo: {exc}"]) from exc
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ScenarioError([f"JSON mal formado en la línea {exc.lineno}, columna {exc.colno}: {exc.msg}"]) from exc
    return parse_scenario(data)


def parse_scenario(data: Any) -> Scenario:
    """Validate an already decoded JSON document."""
    return _Parser().parse(data)


# ------------------------------------------------------------------ parser
class _Parser:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    # ---- primitive checks; each returns None and records an error on failure
    def _error(self, path: str, message: str) -> None:
        self.errors.append(f"{path}: {message}")

    def _obj(self, value: Any, path: str) -> dict | None:
        if not isinstance(value, dict):
            self._error(path, "debe ser un objeto")
            return None
        return value

    def _list(self, value: Any, path: str) -> list | None:
        if not isinstance(value, list):
            self._error(path, "debe ser una lista")
            return None
        return value

    def _id(self, obj: dict, key: str, path: str) -> str | None:
        value = obj.get(key)
        if not isinstance(value, str) or not value.strip():
            self._error(f"{path}.{key}", "debe ser un texto no vacío")
            return None
        return value

    def _number(
        self,
        obj: dict,
        key: str,
        path: str,
        *,
        minimum: float | None = None,
        strict: bool = False,
        integer: bool = False,
        default: Any = ...,
    ) -> float | int | None:
        """Finite number check; ``strict`` makes ``minimum`` exclusive."""
        full = f"{path}.{key}"
        if key not in obj:
            if default is ...:
                self._error(full, "es obligatorio")
            return None if default is ... else default
        value = obj[key]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            self._error(full, "debe ser un número")
            return None
        if not math.isfinite(value):
            self._error(full, "debe ser finito")
            return None
        if integer and not (isinstance(value, int) or float(value).is_integer()):
            self._error(full, "debe ser un entero")
            return None
        if minimum is not None and (value <= minimum if strict else value < minimum):
            relation = ">" if strict else ">="
            self._error(full, f"debe ser {relation} {minimum:g}")
            return None
        return int(value) if integer else float(value)

    # ------------------------------------------------------------- sections
    def parse(self, data: Any) -> Scenario:
        root = self._obj(data, "$")
        if root is None:
            raise ScenarioError(self.errors)

        name = root.get("name", "Unnamed scenario")
        if not isinstance(name, str):
            self._error("name", "debe ser un texto")
            name = "Unnamed scenario"

        params = self._parameters(root.get("parameters"))
        elevated = self._elevated(root.get("elevated_graph"))
        maze = self._maze(root.get("maze_graph"))
        units = self._units(root.get("units"))
        enemies = self._enemies(root.get("enemy_types"))
        convoy = self._convoy(root.get("convoy"))
        helicopters = self._helicopters(root.get("helicopters", []), elevated)

        if self.errors:
            raise ScenarioError(self.errors)
        assert params and elevated and maze and units and enemies and convoy is not None
        self._semantic_warnings(elevated)
        return Scenario(name, params, elevated, maze, units, enemies, convoy, helicopters, self.warnings)

    def _parameters(self, raw: Any) -> Parameters | None:
        obj = self._obj(raw, "parameters")
        if obj is None:
            return None
        p = "parameters"
        values = {
            "budget": self._number(obj, "budget", p, minimum=0, integer=True),
            "max_towers": self._number(obj, "max_towers", p, minimum=0, strict=True, integer=True),
            "d0": self._number(obj, "d0", p, minimum=0, strict=True),
            "alpha": self._number(obj, "alpha", p, minimum=0),
            "beta": self._number(obj, "beta", p, minimum=0),
            "time_limit": self._number(obj, "time_limit", p, minimum=0, strict=True, default=300.0),
            "tick": self._number(obj, "tick", p, minimum=0, strict=True, default=0.1),
        }
        tick = values["tick"]
        if tick is not None:
            # the clock only advances in ticks: 1 s must be a whole number of
            # ticks so the 1, 2 and 5 s attack periods of the statement are exact
            per_second = 1.0 / tick
            if tick > MAX_TICK + 1e-9 or abs(per_second - round(per_second)) > 1e-6:
                self._error(f"{p}.tick", f"debe dividir 1 s en partes iguales y ser <= {MAX_TICK} (por ejemplo 0.1, 0.2, 0.25 o 0.5)")
                values["tick"] = None
        if values["time_limit"] is not None and values["time_limit"] != STATEMENT_TIME_LIMIT:
            self.warnings.append(
                f"parameters.time_limit = {values['time_limit']:g} s: el enunciado fija {STATEMENT_TIME_LIMIT:g} s para la victoria por resistencia"
            )
        if any(v is None for v in values.values()):
            return None
        return Parameters(**values)  # type: ignore[arg-type]

    def _elevated(self, raw: Any) -> ElevatedGraph | None:
        obj = self._obj(raw, "elevated_graph")
        if obj is None:
            return None
        graph = ElevatedGraph()
        bases: list[str] = []
        vertices = self._list(obj.get("vertices"), "elevated_graph.vertices") or []
        for i, item in enumerate(vertices):
            path = f"elevated_graph.vertices[{i}]"
            v = self._obj(item, path)
            if v is None:
                continue
            vid = self._id(v, "id", path)
            x = self._number(v, "x", path, minimum=0, strict=True)
            y = self._number(v, "y", path, minimum=0, strict=True)
            kind_raw = v.get("type")
            try:
                kind = PositionKind(kind_raw)
            except ValueError:
                allowed = ", ".join(k.value for k in PositionKind)
                self._error(f"{path}.type", f"debe ser uno de: {allowed}")
                continue
            height = radius = 0.0
            if kind is PositionKind.TOWER_CANDIDATE:
                height = self._number(v, "height", path, minimum=0)
                radius = self._number(v, "watch_radius", path, minimum=0, strict=True)
            if None in (vid, x, y, height, radius):
                continue
            if graph.has_vertex(vid):
                self._error(f"{path}.id", f"id '{vid}' repetido en el grafo elevado")
                continue
            if kind is PositionKind.BASE:
                bases.append(vid)
                if len(bases) > 1:
                    continue  # reported below
            graph.add_vertex(Position(vid, x, y, kind, height, radius))
        if len(bases) != 1:
            self._error("elevated_graph.vertices", f"debe haber exactamente una base y hay {len(bases)}")

        edges = self._list(obj.get("edges"), "elevated_graph.edges") or []
        for i, item in enumerate(edges):
            self._elevated_edge(graph, item, f"elevated_graph.edges[{i}]")
        return graph

    def _elevated_edge(self, graph: ElevatedGraph, item: Any, path: str) -> None:
        e = self._obj(item, path)
        if e is None:
            return
        eid = self._id(e, "id", path)
        u = self._id(e, "from", path)
        v = self._id(e, "to", path)
        foot_ok, foot = self._optional_time(e, "foot_time", path)
        moto_ok, moto = self._optional_time(e, "moto_time", path)
        if e.get("foot_time") is None and e.get("moto_time") is None:
            self._error(path, "se requiere al menos foot_time o moto_time")
            return
        bridge = None
        if "bridge" in e:
            bridge = self._bridge(e["bridge"], f"{path}.bridge")
            if bridge is None:
                return
        if None in (eid, u, v) or not (foot_ok and moto_ok):
            return
        if not self._edge_structure(graph, eid, u, v, path, "grafo elevado"):
            return
        graph.add_edge(ElevatedEdge(eid, u, v, foot, moto, bridge))

    def _optional_time(self, e: dict, key: str, path: str) -> tuple[bool, float | None]:
        """Absent or null means the transport mode is not allowed on the edge."""
        if e.get(key) is None:
            return True, None
        value = self._number(e, key, path, minimum=0, strict=True)
        return value is not None, value

    def _bridge(self, raw: Any, path: str) -> Bridge | None:
        b = self._obj(raw, path)
        if b is None:
            return None
        max_r = self._number(b, "max_resistance", path, minimum=0, strict=True, integer=True)
        cur = self._number(b, "resistance", path, minimum=0, strict=True, integer=True, default=max_r)
        rebuild = self._number(b, "rebuild_time", path, minimum=0, strict=True)
        crew = self._number(b, "rebuild_crew", path, minimum=0, integer=True, default=0)
        if None in (max_r, cur, rebuild, crew):
            return None
        if cur > max_r:
            self._error(f"{path}.resistance", "no puede superar max_resistance")
            return None
        return Bridge(max_r, cur, rebuild, crew)

    def _edge_structure(self, graph, eid: str, u: str, v: str, path: str, label: str) -> bool:
        ok = True
        if graph.has_edge(eid):
            self._error(f"{path}.id", f"id de arista '{eid}' repetido en el {label}")
            ok = False
        for key, end in (("from", u), ("to", v)):
            if not graph.has_vertex(end):
                self._error(f"{path}.{key}", f"el vértice '{end}' no existe")
                ok = False
        if u == v:
            self._error(path, "no se permiten lazos (origen igual al destino)")
            ok = False
        return ok

    def _maze(self, raw: Any) -> MazeGraph | None:
        obj = self._obj(raw, "maze_graph")
        if obj is None:
            return None
        graph = MazeGraph()
        vertices = self._list(obj.get("vertices"), "maze_graph.vertices") or []
        for i, item in enumerate(vertices):
            path = f"maze_graph.vertices[{i}]"
            v = self._obj(item, path)
            if v is None:
                continue
            vid = self._id(v, "id", path)
            x = self._number(v, "x", path)
            y = self._number(v, "y", path)
            if None in (vid, x, y):
                continue
            if graph.has_vertex(vid):
                self._error(f"{path}.id", f"id '{vid}' repetido en el grafo del laberinto")
                continue
            graph.add_vertex(MazeVertex(vid, x, y))

        edges = self._list(obj.get("edges"), "maze_graph.edges") or []
        for i, item in enumerate(edges):
            path = f"maze_graph.edges[{i}]"
            e = self._obj(item, path)
            if e is None:
                continue
            eid = self._id(e, "id", path)
            u = self._id(e, "from", path)
            v = self._id(e, "to", path)
            length = self._number(e, "length", path, minimum=0, strict=True)
            speed = self._number(e, "speed", path, minimum=0, strict=True)
            if None in (eid, u, v, length, speed):
                continue
            if self._edge_structure(graph, eid, u, v, path, "grafo del laberinto"):
                graph.add_edge(Corridor(eid, u, v, length, speed))

        entrance = self._id(obj, "entrance", "maze_graph")
        exit_ = self._id(obj, "exit", "maze_graph")
        if entrance is None or exit_ is None:
            return graph
        missing = [t for t in (entrance, exit_) if not graph.has_vertex(t)]
        for t in missing:
            self._error("maze_graph", f"'{t}' no es un vértice del laberinto")
        if missing:
            return graph
        if entrance == exit_:
            self._error("maze_graph", "la entrada y la salida deben ser distintas")
            return graph
        graph.set_terminals(entrance, exit_)
        if not connected(graph, entrance, exit_):
            self._error("maze_graph", f"no hay camino entre la entrada '{entrance}' y la salida '{exit_}'")
        return graph

    def _units(self, raw: Any) -> dict[SoldierKind, UnitSpec] | None:
        units = dict(DEFAULT_UNITS)
        if raw is None:
            return units
        obj = self._obj(raw, "units")
        if obj is None:
            return None
        for key, spec in obj.items():
            path = f"units.{key}"
            try:
                kind = SoldierKind(key)
            except ValueError:
                self._error(path, "tipo de soldado desconocido")
                continue
            u = self._obj(spec, path)
            if u is None:
                continue
            base = DEFAULT_UNITS[kind]
            cost = self._number(u, "cost", path, minimum=0, integer=True, default=base.cost)
            dmg = self._number(u, "damage", path, minimum=0, strict=True, default=base.damage)
            rng = self._number(u, "range", path, minimum=0, strict=True, default=base.base_range)
            freq = self._number(u, "frequency", path, minimum=0, strict=True, default=base.frequency)
            if None not in (cost, dmg, rng, freq):
                units[kind] = UnitSpec(kind, cost, dmg, rng, freq)
                if units[kind] != base:
                    self.warnings.append(f"{path}: cambia la tabla de unidades del enunciado (costo, daño, alcance o frecuencia)")
        return units

    def _enemies(self, raw: Any) -> dict[EnemyKind, EnemySpec] | None:
        enemies = dict(DEFAULT_ENEMIES)
        if raw is None:
            return enemies
        obj = self._obj(raw, "enemy_types")
        if obj is None:
            return None
        for key, spec in obj.items():
            path = f"enemy_types.{key}"
            try:
                kind = EnemyKind(key)
            except ValueError:
                self._error(path, "tipo de máquina desconocido")
                continue
            s = self._obj(spec, path)
            if s is None:
                continue
            base = DEFAULT_ENEMIES[kind]
            hp = self._number(s, "max_hp", path, minimum=0, strict=True, default=base.max_hp)
            reward = self._number(s, "reward", path, minimum=0, integer=True, default=base.reward)
            if None not in (hp, reward):
                enemies[kind] = EnemySpec(kind, hp, reward)
                if enemies[kind] != base:
                    self.warnings.append(f"{path}: cambia la resistencia o la recompensa del enunciado")
        return enemies

    def _convoy(self, raw: Any) -> ConvoyComposition | None:
        obj = self._obj(raw, "convoy")
        if obj is None:
            return None
        counts: dict[EnemyKind, int] = {}
        for key in obj:
            try:
                EnemyKind(key)
            except ValueError:
                self._error(f"convoy.{key}", "tipo de máquina desconocido")
        for kind in EnemyKind:
            n = self._number(obj, kind.value, "convoy", minimum=0, integer=True, default=0)
            if n is not None:
                counts[kind] = n
        composition = ConvoyComposition(counts)
        if composition.total == 0:
            self._error("convoy", "debe tener al menos una máquina")
        return composition

    def _helicopters(self, raw: Any, elevated: ElevatedGraph | None) -> list[HelicopterSpec]:
        items = self._list(raw, "helicopters")
        result: list[HelicopterSpec] = []
        seen: set[str] = set()
        for i, item in enumerate(items or []):
            path = f"helicopters[{i}]"
            h = self._obj(item, path)
            if h is None:
                continue
            hid = self._id(h, "id", path)
            home = self._id(h, "home", path)
            speed = self._number(h, "speed", path, minimum=0, strict=True)
            cost = self._number(h, "cost", path, minimum=0, integer=True)
            uses = self._number(h, "max_uses", path, minimum=0, integer=True)
            if None in (hid, home, speed, cost, uses):
                continue
            if hid in seen:
                self._error(f"{path}.id", f"id de helicóptero '{hid}' repetido")
                continue
            seen.add(hid)
            if elevated is not None:
                if not elevated.has_vertex(home):
                    self._error(f"{path}.home", f"la posición '{home}' no existe")
                    continue
                if elevated.vertex(home).kind not in (PositionKind.BASE, PositionKind.HELIPAD):
                    self._error(f"{path}.home", "debe ser la base o un helipuerto")
                    continue
            result.append(HelicopterSpec(hid, home, speed, cost, uses))
        return result

    def _semantic_warnings(self, elevated: ElevatedGraph) -> None:
        on_foot = reachable(elevated, elevated.base_id, lambda e: e.allows(TransportMode.FOOT))
        candidates = list(elevated.candidates())
        if not candidates:
            self.warnings.append("el grafo elevado no tiene candidatos a torre")
        for c in candidates:
            if c.id not in on_foot:
                self.warnings.append(
                    f"el candidato '{c.id}' está fuera de la componente que se recorre a pie desde la base y no podrá seleccionarse"
                )
