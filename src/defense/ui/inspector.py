"""Map interaction: order hints, valid targets, map clicks, inspection panels and tooltips."""

from __future__ import annotations

from defense.algorithms.shortest_path import dijkstra, shortest_path
from defense.core.models import (
    MAX_HELICOPTER_PASSENGERS,
    BridgeState,
    PositionKind,
    SoldierKind,
    TransportMode,
)
from defense.simulation.engine import BRIDGE_STATE_NAMES, SOLDIER_NAMES, Phase
from defense.simulation.entities import SoldierState
from defense.ui.widgets import Theme
from defense.ui.config import KIND_NAMES, Mode, STATE_NAMES


class InspectorMixin:
    """Part of :class:`defense.ui.app.App`: what clicking or hovering the map does and explains."""

    def hint(self) -> str:
        """One-line instruction for the current mode, including what is still missing."""
        sim = self.sim
        n = len(self.hl.selected_soldiers)
        need = {
            Mode.FOOT: "Elige 1 soldado (clic en él o en la lista) y haz clic en un destino brillante.",
            Mode.MOTO: "Elige 1 o 2 soldados en la misma posición y haz clic en un destino brillante.",
            Mode.FLIGHT: f"Elige hasta {MAX_HELICOPTER_PASSENGERS} soldados en la base o un helipuerto y haz clic en una torre.",
            Mode.REBUILD: "Elige la cuadrilla en un extremo del puente caído y haz clic sobre el puente.",
        }
        if self.mode is Mode.INSPECT:
            if sim.phase is Phase.PLANNING and not sim.soldiers:
                return "Recluta con Q, W, E y envía soldados a las torres amarillas. Puedes cambiar las torres con Editar torres (6)."
            return "Haz clic en una posición, puente o corredor para ver sus datos. Clic en un soldado para seleccionarlo."
        if self.mode is Mode.TOWERS:
            if sim.phase is not Phase.PLANNING:
                return "Las torres quedaron fijas al iniciar el enfrentamiento; ya no se pueden cambiar."
            return (
                f"Clic en un candidato para agregar o quitar su torre ({len(sim.towers)} de K = {sim.params.max_towers}). "
                f"Cobertura actual {sim.coverage_ratio:.0%}."
            )
        if self.mode is Mode.ROUTE:
            return f"Origen {self.route_origin}: ahora elige el destino." if self.route_origin else "Haz clic en el origen y luego en el destino."
        text = need[self.mode]
        return f"{text}  Seleccionados: {n}." if n else text

    def _update_targets(self) -> None:
        """Highlight where the pending order may go, using the same rules as the engine."""
        sim, hl = self.sim, self.hl
        hl.valid_targets, hl.valid_edges = {}, set()
        if sim is None or not sim.accepts_orders:
            return
        if self.mode is Mode.TOWERS:
            if sim.phase is Phase.PLANNING:
                room = len(sim.towers) < sim.params.max_towers
                for p in sim.elevated.candidates():
                    if sim.tree.contains(p.id):
                        tower = sim.towers.get(p.id)
                        hl.valid_targets[p.id] = (not tower.occupants and not tower.reserved) if tower else room
            return
        if self.mode is Mode.REBUILD:
            hl.valid_edges = {
                e.id for e in sim.elevated.bridges() if e.bridge.state is BridgeState.DESTROYED and e.bridge.rebuild_crew > 0
            }
            return
        if self.mode not in (Mode.FOOT, Mode.MOTO, Mode.FLIGHT):
            return
        chosen = [sim.soldiers[s] for s in self.hl.selected_soldiers if s in sim.soldiers]
        if not chosen or not all(s.available for s in chosen) or len({s.vertex for s in chosen}) != 1:
            return
        origin, n = chosen[0].vertex, len(chosen)
        if self.mode is Mode.FLIGHT:
            heli = sim.transport.helicopters.get(self.flight_heli or "")
            pickup_ok = sim.elevated.vertex(origin).kind in (PositionKind.BASE, PositionKind.HELIPAD)
            ok = heli is not None and heli.operation is None and heli.uses_left > 0 and pickup_ok and n <= MAX_HELICOPTER_PASSENGERS
            ok = ok and sim.budget.can_afford(heli.spec.cost)
            hl.valid_targets = {t: ok for t in sim.towers if t != origin}
            return
        mode = TransportMode.FOOT if self.mode is Mode.FOOT else TransportMode.MOTO
        limit = 1 if mode is TransportMode.FOOT else 2
        reach = dijkstra(sim.elevated, origin, lambda e: e.time_for(mode), lambda e: e.is_available(mode))
        for tid, tower in sim.towers.items():
            if tid != origin:
                hl.valid_targets[tid] = n <= limit and tid in reach.distance and tower.free >= n

    def map_click(self, pos: tuple[int, int]) -> None:
        sim = self.sim
        soldier = self.renderer.soldier_at(pos)
        if soldier and self.mode not in (Mode.ROUTE, Mode.TOWERS):
            self.toggle_soldier(soldier)
            return
        vertex = self.renderer.vertex_at(sim, pos)
        edge = None if vertex else self.renderer.edge_at(sim, pos)
        selected = sorted(self.hl.selected_soldiers)

        if self.mode in (Mode.FOOT, Mode.MOTO) and vertex:
            mode = TransportMode.FOOT if self.mode is Mode.FOOT else TransportMode.MOTO
            result = sim.order_ground_move(selected, vertex, mode)
            self._report(result)
            if result.ok:
                self._warn_out_of_reach(selected, vertex)
        elif self.mode is Mode.FLIGHT and vertex:
            # pick the soldiers up where they stand; the helicopter flies there first if needed
            where = {sim.soldiers[s].vertex for s in selected if s in sim.soldiers}
            pickup = where.pop() if len(where) == 1 else None
            result = sim.order_flight(self.flight_heli, selected, vertex, pickup)
            self._report(result)
            if result.ok:
                self._warn_out_of_reach(selected, vertex)
        elif self.mode is Mode.REBUILD and edge:
            self._report(sim.start_rebuild(edge, selected))
        elif self.mode is Mode.ROUTE and vertex:
            self._route_query(vertex)
        elif self.mode is Mode.TOWERS and vertex and sim.elevated.vertex(vertex).is_candidate:
            self._report(sim.toggle_tower(vertex))
        else:
            self._inspect(pos, vertex, edge)

    def _report(self, result) -> None:
        self._say(result.message if result.ok else f"Orden rechazada: {result.message}", Theme.OK if result.ok else Theme.BAD)
        if result.ok:
            self.hl.selected_soldiers.clear()

    def _route_query(self, vertex: str) -> None:
        sim = self.sim
        if self.route_origin is None:
            self.route_origin = vertex
            self.hl.query_vertices, self.hl.query_edges = [vertex], set()
            return
        origin, self.route_origin = self.route_origin, None
        lines = []
        edges: set[str] = set()
        for mode, name in ((TransportMode.FOOT, "A pie"), (TransportMode.MOTO, "En moto")):
            path = shortest_path(
                sim.elevated, origin, vertex, weight=lambda e, m=mode: e.time_for(m), edge_ok=lambda e, m=mode: e.is_available(m)
            )
            if path is None:
                lines.append(f"{name}: sin ruta disponible.")
            else:
                lines.append(f"{name}: {' → '.join(path.vertices)}  ({path.cost:.1f} s)")
                if mode is TransportMode.FOOT or not edges:
                    edges |= {e.id for e in path.edges}
        if origin != vertex:
            d = sim.elevated.distance(origin, vertex)
            lines.append(f"Helicóptero (línea recta): {d:.1f} m")
        lines.append("Dijkstra sobre GE; solo aristas que permiten el medio y puentes habilitados.")
        self.hl.query_vertices, self.hl.query_edges = [origin, vertex], edges
        self.inspected = None
        self.info_title, self.info_lines = f"Rutas {origin} → {vertex}", lines
        self._say("Ruta calculada: resaltada en cian (se muestra la ruta a pie).", Theme.QUERY)

    def _inspect(self, pos, vertex: str | None, edge: str | None) -> None:
        sim = self.sim
        if vertex:
            self.inspected = ("vertex", vertex)
        elif edge:
            self.inspected = ("edge", edge)
        elif corridor := self.renderer.corridor_at(sim, pos):
            self.inspected = ("corridor", corridor)
        else:
            self.inspected = None
            self.info_title, self.info_lines = "", []
        self._refresh_info()

    def _refresh_info(self) -> None:
        """Inspected elements are re-read every frame so the box shows live data."""
        if self.inspected is None:
            return
        kind, key = self.inspected
        if kind == "vertex":
            self.info_title, self.info_lines = f"Posición {key}", self._vertex_info(key)
        elif kind == "edge":
            self.info_title, self.info_lines = f"Arista {key}", self._edge_info(key)
        else:
            self.info_title, self.info_lines = f"Corredor {key}", self._corridor_info(key)

    def _vertex_info(self, vid: str) -> list[str]:
        sim = self.sim
        p = sim.elevated.vertex(vid)
        lines = [f"Tipo: {KIND_NAMES[p.kind]}, ({p.x:g}, {p.y:g})"]
        if sim.tree.contains(vid):
            lines.append(f"D_T(B,{vid}) = {sim.tree.distance[vid]:.1f} s por {' → '.join(sim.tree.path_from_root(vid))}")
        else:
            lines.append("Fuera de la componente de la base: no seleccionable.")
        if p.is_candidate:
            lines.append(f"Altura z = {p.height:g}, radio de vigilancia R_V = {p.watch_radius:g}")
            lines.append(self._reach_line(vid))
            watched = sorted(sim.plan.watched_by.get(vid, ()))
            lines.append(f"Vigila: {', '.join(watched) or 'ningún corredor'}")
            step = next((s for s in sim.plan.steps if s.candidate == vid), None)
            if step:
                lines.append(
                    f"Elegida en la iteración {step.order}: S = {step.score:.2f} "
                    f"(C = {step.new_coverage:.1f}, D_T = {step.access_time:.1f}); segundo mejor: {step.runner_up or '—'}."
                )
                lines.append(f"Corredores nuevos cubiertos: {', '.join(step.newly_covered)}")
                if vid not in sim.towers:
                    lines.append("El usuario quitó esta torre de la propuesta.")
            elif vid in sim.towers:
                lines.append("Torre agregada por el usuario (el algoritmo no la propuso).")
            elif vid in sim.plan.excluded:
                lines.append("No seleccionada: fuera del árbol T_E.")
            else:
                lines.append("No seleccionada: otra posición tuvo mayor puntuación o no aportaba cobertura nueva.")
        tower = sim.towers.get(vid)
        if tower:
            lines.append(f"Torre: {len(tower.occupants)} ocupantes + {tower.reserved} reservas de {tower.capacity}.")
        here = [s.id for s in sim.soldiers.values() if s.vertex == vid and s.state is not SoldierState.TRANSIT]
        if here:
            lines.append(f"Soldados aquí: {', '.join(here)}")
        return lines

    def _reach_line(self, vid: str) -> str:
        """Which specialties would hit the convoy from this position, and where."""
        sim = self.sim
        p = sim.elevated.vertex(vid)
        parts = []
        for kind in SoldierKind:
            reach = sim.scenario.units[kind].effective_range(p.height, sim.params.beta)
            hits = sim.corridors_in_reach(vid, kind)
            parts.append(f"{SOLDIER_NAMES[kind]} {reach:.1f} ({', '.join(hits) if hits else 'no llega al laberinto'})")
        return "Alcance R_ef: " + "; ".join(parts)

    def _warn_out_of_reach(self, soldier_ids: list[str], tower: str) -> None:
        """After an accepted order: say if some of those soldiers will never fire from there."""
        sim = self.sim
        if tower not in sim.towers:
            return
        idle = sorted({SOLDIER_NAMES[sim.soldiers[s].kind] for s in soldier_ids if not sim.corridors_in_reach(tower, sim.soldiers[s].kind)})
        if idle:
            self._say(f"Aviso: desde {tower} {', '.join(idle)} no alcanza ningún corredor y no disparará.", Theme.WARN)

    def _edge_info(self, eid: str) -> list[str]:
        sim = self.sim
        e = sim.elevated.edge(eid)
        foot = f"{e.foot_time:g} s" if e.foot_time is not None else "no permitido"
        moto = f"{e.moto_time:g} s" if e.moto_time is not None else "no permitido"
        lines = [f"{e.u} — {e.v}, a pie: {foot}, moto: {moto}"]
        lines.append("Pertenece al MST." if eid in sim.tree.edge_ids() else "No pertenece al MST (se conserva en el grafo).")
        if e.is_bridge:
            b = e.bridge
            lines.append(f"Puente: {BRIDGE_STATE_NAMES[b.state]}, resistencia {b.resistance}/{b.max_resistance}.")
            lines.append(f"Reconstrucción: {b.rebuild_time:g} s con {b.rebuild_crew} soldado(s) (0 = automática).")
        return lines

    def _corridor_info(self, cid: str) -> list[str]:
        sim = self.sim
        c = sim.maze.edge(cid)
        d = sim.last_danger[cid]
        watchers = [t for t, cs in sim.plan.watched_by.items() if cid in cs and t in sim.towers]
        return [
            f"{c.u} — {c.v}, longitud {c.length:g}, velocidad {c.speed:g}, t(e) = {c.travel_time:.2f} s",
            f"D(inicio, medio, fin) = {d.rates[0]:.1f}, {d.rates[1]:.1f}, {d.rates[2]:.1f} daño/s",
            f"P(e) = {d.potential:.1f}, w(e) = t + α·P = {d.weight:.2f}",
            f"Vigilado por: {', '.join(watchers) or 'ninguna torre'}",
        ]

    def _hover(self, pos) -> list[str]:
        """Short tooltip for whatever is under the cursor."""
        sim = self.sim
        sid = self.renderer.soldier_at(pos)
        if sid:
            s = sim.soldiers[sid]
            return [f"{sid}, {SOLDIER_NAMES[s.kind]}", f"{STATE_NAMES[s.state]} en {s.vertex}; clic para seleccionar"]
        vid = self.renderer.vertex_at(sim, pos)
        if vid:
            tower = sim.towers.get(vid)
            if tower:
                reach = [SOLDIER_NAMES[k] for k in SoldierKind if sim.corridors_in_reach(vid, k)]
                return [
                    f"Torre {vid}",
                    f"{len(tower.occupants)} de {tower.capacity} soldados, {tower.reserved} en camino",
                    f"Alcanzan el laberinto: {', '.join(reach) if reach else 'ninguna especialidad'}",
                ]
            return [f"{vid}: {KIND_NAMES[sim.elevated.vertex(vid).kind]}"]
        eid = self.renderer.edge_at(sim, pos)
        if eid and sim.elevated.edge(eid).is_bridge:
            b = sim.elevated.edge(eid).bridge
            return [f"Puente {eid}", f"{BRIDGE_STATE_NAMES[b.state]}, resistencia {b.resistance}/{b.max_resistance}"]
        return []
