"""Pygame application: scenario loading, planning inspection, orders and live simulation.

The UI only reads the simulation state and calls its public commands; every
rule lives in ``defense.simulation`` / ``defense.algorithms``.

Layout (1360 x 820):
    HUD (top)        scenario, budget, clock, convoy strength, kills, play controls
    map (left)       both graphs with sprites, layer toggles, toasts, order hint
    sidebar (right)  Operaciones (recruit cards, order buttons, troops), Planificación, Indicadores
    log (bottom)     what happened and why
"""

from __future__ import annotations

import math
import time
from enum import StrEnum

import pygame

from defense.algorithms.shortest_path import dijkstra, shortest_path
from defense.core.models import MAX_HELICOPTER_PASSENGERS, BridgeState, PositionKind, SoldierKind, TransportMode
from defense.scenario import ScenarioError, load_scenario
from defense.simulation.engine import (
    BRIDGE_STATE_NAMES,
    ENEMY_NAMES,
    SOLDIER_NAMES,
    Outcome,
    Phase,
    Simulation,
    stop_reason_es,
)
from defense.simulation.entities import SoldierState
from defense.ui import sprites
from defense.ui.camera import Camera
from defense.ui.effects import Effects
from defense.ui.renderer import Highlights, MapRenderer, ViewOptions
from defense.ui.widgets import Button, Theme, draw_text, font, wrap

WIDTH, HEIGHT = 1360, 820
HUD_H = 64
SIDEBAR_W = 400
LOG_H = 150
FPS = 60
SPEEDS = (1, 2, 4, 8)
TOAST_SECONDS = 3.5

STATE_NAMES = {
    SoldierState.IDLE: "en espera",
    SoldierState.STATIONED: "en torre",
    SoldierState.TRANSIT: "en camino",
    SoldierState.BLOCKED: "detenido",
    SoldierState.AIRBORNE: "en vuelo",
    SoldierState.REBUILDING: "reconstruyendo",
}
STATE_COLORS = {
    SoldierState.IDLE: Theme.CHALK_DIM,
    SoldierState.STATIONED: Theme.SIGNAL,
    SoldierState.TRANSIT: Theme.QUERY,
    SoldierState.BLOCKED: Theme.OXIDE,
    SoldierState.AIRBORNE: Theme.QUERY,
    SoldierState.REBUILDING: Theme.BRIDGE_REBUILD,
}
KIND_NAMES = {
    PositionKind.BASE: "base",
    PositionKind.TOWER_CANDIDATE: "candidato a torre",
    PositionKind.TRANSIT: "tránsito",
    PositionKind.HELIPAD: "helipuerto",
}
CATEGORY_COLORS = {
    "planificación": Theme.MST,
    "convoy": Theme.ROUTE,
    "combate": (255, 140, 110),
    "transporte": Theme.QUERY,
    "puente": Theme.BRIDGE_OK,
    "presupuesto": Theme.WARN,
    "fin": Theme.OK,
}
BUY_KEYS = {pygame.K_q: SoldierKind.INFANTRY, pygame.K_w: SoldierKind.SNIPER, pygame.K_e: SoldierKind.ARTILLERY}
BUY_LABELS = {SoldierKind.INFANTRY: "Q", SoldierKind.SNIPER: "W", SoldierKind.ARTILLERY: "E"}


class Mode(StrEnum):
    INSPECT = "Inspeccionar"
    FOOT = "A pie"
    MOTO = "En moto"
    FLIGHT = "Vuelo"
    REBUILD = "Reconstruir"
    ROUTE = "Consultar ruta"
    TOWERS = "Editar torres"


MODE_ICONS = {
    Mode.INSPECT: "inspect",
    Mode.FOOT: "foot",
    Mode.MOTO: "moto",
    Mode.FLIGHT: "heli",
    Mode.REBUILD: "rebuild",
    Mode.ROUTE: "route",
    Mode.TOWERS: "tower",
}
MODE_KEYS = {pygame.K_1: Mode.INSPECT, pygame.K_2: Mode.FOOT, pygame.K_3: Mode.MOTO, pygame.K_4: Mode.REBUILD, pygame.K_5: Mode.ROUTE, pygame.K_6: Mode.TOWERS}
MODE_KEY_LABELS = {Mode.INSPECT: "1", Mode.FOOT: "2", Mode.MOTO: "3", Mode.REBUILD: "4", Mode.ROUTE: "5", Mode.TOWERS: "6"}


class Tab(StrEnum):
    OPS = "Operaciones"
    PLAN = "Planificación"
    STATS = "Indicadores"


def ask_scenario_path() -> str | None:
    """Native file dialog; the scenario path is never hard-coded."""
    import tkinter as tk
    from tkinter import filedialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    path = filedialog.askopenfilename(
        title="Seleccionar escenario",
        filetypes=[("Escenarios JSON", "*.json"), ("Todos los archivos", "*.*")],
    )
    root.destroy()
    return path or None


class App:
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("La derrota del dictador General P. Tardo")
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        self.clock = pygame.time.Clock()
        map_w = WIDTH - SIDEBAR_W
        self.map_rect = pygame.Rect(0, HUD_H, map_w, HEIGHT - HUD_H - LOG_H)
        self.log_rect = pygame.Rect(0, HEIGHT - LOG_H, map_w, LOG_H)
        self.side_rect = pygame.Rect(map_w, HUD_H, SIDEBAR_W, HEIGHT - HUD_H)
        # leave room at the top for layer toggles and at the bottom for the order hint
        self.camera = Camera(pygame.Rect(self.map_rect.x, self.map_rect.y + 34, map_w, self.map_rect.height - 34 - 46))
        self.renderer = MapRenderer(self.camera)
        self.effects = Effects()
        self.view = ViewOptions()
        self.hl = Highlights()

        self.sim: Simulation | None = None
        self.scenario_name = ""
        self.scenario_path: str | None = None
        self.paused = True
        self.speed = 1
        self.accumulator = 0.0
        self.mode = Mode.INSPECT
        self.tab = Tab.OPS
        self.flight_heli: str | None = None
        self.route_origin: str | None = None
        self.message: tuple[str, tuple[int, int, int]] = ("Carga un escenario para comenzar.", Theme.MUTED)
        self.toasts: list[tuple[str, tuple[int, int, int], float]] = []
        self.info_title = ""
        self.info_lines: list[str] = []
        self.inspected: tuple[str, str] | None = None
        self.errors: list[str] = []
        self.log_scroll = 0
        self.soldier_scroll = 0
        self.buttons: list[Button] = []
        self.soldier_rows: list[tuple[pygame.Rect, str]] = []
        self.hover_text: list[str] = []
        self.running = True

    @staticmethod
    def now() -> float:
        return time.perf_counter()

    # ================================================================ loop
    def run(self) -> None:
        while self.running:
            real_dt = self.clock.tick(FPS) / 1000.0
            self._layout()
            for event in pygame.event.get():
                self._handle(event)
            self._advance(real_dt)
            self._draw()
            pygame.display.flip()
        pygame.quit()

    def _advance(self, real_dt: float) -> None:
        """Logical clock advances in fixed ticks, independent of the frame rate."""
        sim = self.sim
        if sim is None or self.paused or sim.phase is not Phase.RUNNING:
            self.accumulator = 0.0
            return
        self.accumulator += real_dt * self.speed
        steps = 0
        while self.accumulator >= sim.params.tick and steps < 400:
            sim.step()
            self.accumulator -= sim.params.tick
            steps += 1
        if sim.phase is Phase.FINISHED:
            self.paused = True
            self._say(f"Simulación terminada: {sim.outcome.value}.", Theme.OK if sim.outcome is not Outcome.DEFEAT else Theme.BAD)

    # ============================================================ actions
    def _say(self, text: str, color=Theme.TEXT) -> None:
        self.message = (text, color)
        self.toasts.append((text, color, self.now()))
        self.toasts = self.toasts[-4:]

    def load(self) -> None:
        path = ask_scenario_path()
        if path:
            self.open_scenario(path)

    def restart(self) -> None:
        """Reload the current file from disk: a clean simulation with the same scenario."""
        if self.scenario_path:
            self.open_scenario(self.scenario_path)
            self._say(f"Escenario '{self.scenario_name}' reiniciado: vuelve a la planificación.", Theme.OK)

    def open_scenario(self, path: str) -> None:
        try:
            scenario = load_scenario(path)
        except ScenarioError as exc:
            self.errors = exc.errors
            self._say(f"El escenario tiene {len(exc.errors)} error(es); no se cargó.", Theme.BAD)
            return
        self.sim = Simulation(scenario)
        self.scenario_name = scenario.name
        self.scenario_path = path
        pts = [(p.x, p.y) for p in scenario.elevated.vertices()] + [(v.x, v.y) for v in scenario.maze.vertices()]
        self.camera.fit(pts)
        self.effects.reset()
        self.paused = True
        self.mode = Mode.INSPECT
        self.flight_heli = None
        self.hl = Highlights()
        self.info_title, self.info_lines, self.inspected = "", [], None
        self.log_scroll = self.soldier_scroll = 0
        self.toasts = []
        warn = f" Advertencias: {'; '.join(scenario.warnings)}" if scenario.warnings else ""
        self._say(f"Escenario '{scenario.name}' listo. Recluta soldados, envíalos a las torres y pulsa Iniciar.{warn}", Theme.OK)
        self.tab = Tab.OPS

    def toggle_run(self) -> None:
        sim = self.sim
        if sim is None or sim.phase is Phase.FINISHED:
            return
        if sim.phase is Phase.PLANNING:
            sim.start()
            if self.mode is Mode.TOWERS:
                self.set_mode(Mode.INSPECT)
            self.paused = False
            self._say("¡Comienza el enfrentamiento! Las torres ya no pueden cambiar.", Theme.OK)
            return
        self.paused = not self.paused

    def single_step(self) -> None:
        sim = self.sim
        if sim is None or sim.phase is Phase.FINISHED:
            return
        if sim.phase is Phase.PLANNING:
            self.toggle_run()
        self.paused = True
        sim.step()

    def buy(self, kind: SoldierKind) -> None:
        result = self.sim.buy_soldier(kind)
        self._say(result.message if result.ok else f"No se pudo reclutar: {result.message}", Theme.OK if result.ok else Theme.BAD)
        if result.ok:
            self.hl.selected_soldiers = {result.subject}

    def set_mode(self, mode: Mode, heli: str | None = None) -> None:
        self.mode = mode
        self.flight_heli = heli
        self.route_origin = None
        self.hl.query_vertices, self.hl.query_edges = [], set()

    def toggle_soldier(self, sid: str) -> None:
        self.hl.selected_soldiers.symmetric_difference_update({sid})

    def select_at_base(self) -> None:
        sim = self.sim
        here = [s.id for s in sim.soldiers.values() if s.available and s.vertex == sim.elevated.base_id]
        self.hl.selected_soldiers = set(here)
        self._say(f"{len(here)} soldado(s) seleccionados en la base." if here else "No hay soldados libres en la base.", Theme.MUTED)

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

    # ======================================================== valid targets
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

    # ========================================================= map clicks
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
            self._report(sim.order_ground_move(selected, vertex, mode))
        elif self.mode is Mode.FLIGHT and vertex:
            self._report(sim.order_flight(self.flight_heli, selected, vertex))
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
                return [f"Torre {vid}", f"{len(tower.occupants)} de {tower.capacity} soldados, {tower.reserved} en camino"]
            return [f"{vid}: {KIND_NAMES[sim.elevated.vertex(vid).kind]}"]
        eid = self.renderer.edge_at(sim, pos)
        if eid and sim.elevated.edge(eid).is_bridge:
            b = sim.elevated.edge(eid).bridge
            return [f"Puente {eid}", f"{BRIDGE_STATE_NAMES[b.state]}, resistencia {b.resistance}/{b.max_resistance}"]
        return []

    # ============================================================== events
    def _handle(self, event: pygame.event.Event) -> None:
        if event.type == pygame.QUIT:
            self.running = False
            return
        if self.errors:
            if event.type in (pygame.MOUSEBUTTONDOWN, pygame.KEYDOWN):
                self.errors = []
            return
        if event.type == pygame.KEYDOWN:
            self._key(event.key)
            return
        if event.type == pygame.MOUSEWHEEL:
            mouse = pygame.mouse.get_pos()
            if self.log_rect.collidepoint(mouse):
                self.log_scroll = max(0, self.log_scroll + event.y)
            elif self.side_rect.collidepoint(mouse):
                self.soldier_scroll = max(0, self.soldier_scroll - event.y)
            return
        if event.type == pygame.MOUSEMOTION and self.sim:
            inside = self.camera.viewport.collidepoint(event.pos)
            self.hl.hovered_vertex = self.renderer.vertex_at(self.sim, event.pos) if inside else None
            self.hl.hovered_edge = None if self.hl.hovered_vertex or not inside else self.renderer.edge_at(self.sim, event.pos)
            self.hover_text = self._hover(event.pos) if inside else []
            return
        if event.type != pygame.MOUSEBUTTONDOWN:
            return
        for button in self.buttons:
            if button.handle(event):
                return
        if event.button == 1:
            for rect, sid in self.soldier_rows:
                if rect.collidepoint(event.pos):
                    self.toggle_soldier(sid)
                    return
        if self.sim and self.camera.viewport.collidepoint(event.pos):
            if event.button == 3:
                self.hl.selected_soldiers.clear()
                self.set_mode(Mode.INSPECT)
            elif event.button == 1:
                self.map_click(event.pos)

    def _key(self, key: int) -> None:
        sim = self.sim
        if key == pygame.K_SPACE:
            self.toggle_run()
        elif key == pygame.K_RIGHT:
            self.single_step()
        elif sim is None:
            return
        elif key == pygame.K_r:
            self.restart()
        elif key == pygame.K_ESCAPE:
            self.hl.selected_soldiers.clear()
            self.set_mode(Mode.INSPECT)
        elif key in MODE_KEYS:
            self.set_mode(MODE_KEYS[key])
        elif key in BUY_KEYS and sim.accepts_orders:
            self.buy(BUY_KEYS[key])
        elif key == pygame.K_b:
            self.select_at_base()
        elif key == pygame.K_h:
            free = [h.id for h in sim.transport.helicopters.values() if h.operation is None and h.uses_left > 0]
            if free:
                self.set_mode(Mode.FLIGHT, free[0])

    # ============================================================== layout
    def _layout(self) -> None:
        """Rebuild the button list for the current state (cheap, done every frame)."""
        b: list[Button] = []
        sim = self.sim
        # --- play controls, right side of the HUD
        x = WIDTH - 16
        if sim:
            for s in reversed(SPEEDS):
                x -= 36
                b.append(Button(pygame.Rect(x, 16, 32, 32), f"x{s}", lambda s=s: setattr(self, "speed", s), active=lambda s=s: self.speed == s, size=13))
            x -= 46
            b.append(self._icon_button(pygame.Rect(x, 16, 40, 32), "step", self.single_step, enabled=lambda: sim.phase is not Phase.FINISHED))
            x -= 58
            playing = sim.phase is Phase.RUNNING and not self.paused
            b.append(
                self._icon_button(
                    pygame.Rect(x, 10, 52, 44),
                    "pause" if playing else "play",
                    self.toggle_run,
                    enabled=lambda: sim.phase is not Phase.FINISHED,
                    strong=True,
                )
            )
            x -= 46
            b.append(self._icon_button(pygame.Rect(x, 16, 40, 32), "restart", self.restart))
        x -= 46
        b.append(self._icon_button(pygame.Rect(x, 16, 40, 32), "load", self.load))

        if sim:
            # --- layer toggles on the map
            lx = self.map_rect.x + 10
            for attr, name in (("mst", "MST"), ("coverage", "Cobertura"), ("danger", "Peligro"), ("convoy_route", "Ruta del convoy")):
                w = font(13).size(name)[0] + 18
                b.append(
                    Button(
                        pygame.Rect(lx, self.map_rect.y + 6, w, 24),
                        name,
                        lambda a=attr: setattr(self.view, a, not getattr(self.view, a)),
                        active=lambda a=attr: getattr(self.view, a),
                        size=13,
                    )
                )
                lx += w + 4
            # --- result panel button
            if sim.phase is Phase.FINISHED:
                center = self.camera.viewport.center
                b.append(Button(pygame.Rect(center[0] - 100, center[1] + 72, 200, 40), "Jugar de nuevo", self.restart, size=16, active=lambda: True))
            # --- sidebar tabs
            tx = self.side_rect.x + 16
            for tab in Tab:
                tw = font(15).size(tab.value)[0] + 8
                b.append(
                    Button(pygame.Rect(tx, self.side_rect.y + 10, tw, 26), tab.value, lambda t=tab: setattr(self, "tab", t),
                           active=lambda t=tab: self.tab is t, size=15, variant="tab")
                )
                tx += tw + 22
            if self.tab is Tab.OPS:
                b.extend(self._ops_buttons())
        else:
            c = self.map_rect.center
            b.append(Button(pygame.Rect(self.map_rect.x + 56, c[1] + 80, 220, 46), "Cargar escenario", self.load, size=17, active=lambda: True))
        self.buttons = b

    def _icon_button(self, rect, name, action, enabled=lambda: True, strong=False) -> Button:
        def paint(surface, r, hovered, active, ok):
            bg = Theme.SIGNAL if strong and ok else (Theme.PANEL_ALT if hovered else Theme.PANEL)
            ink = Theme.PANEL if strong and ok else (Theme.CHALK if ok else Theme.RULE)
            pygame.draw.rect(surface, bg, r, border_radius=4)
            if not strong:
                pygame.draw.rect(surface, Theme.CHALK_DIM if hovered else Theme.RULE, r, 1, border_radius=4)
            sprites.icon(surface, name, r.center, ink, 1.2 if strong else 0.9)

        return Button(rect, name, action, enabled=enabled, painter=paint)

    def _ops_buttons(self) -> list[Button]:
        sim = self.sim
        x0, y = self.side_rect.x + 14, self.side_rect.y + 70
        out = []
        # --- recruit cards
        for i, kind in enumerate(SoldierKind):
            spec = sim.scenario.units[kind]

            def paint(surface, r, hovered, active, ok, kind=kind, spec=spec):
                pygame.draw.rect(surface, Theme.PANEL_ALT if hovered else Theme.PANEL, r, border_radius=6)
                pygame.draw.rect(surface, Theme.SOLDIER[kind.value] if ok else Theme.RULE, r, 2 if hovered else 1, border_radius=6)
                sprites.soldier(surface, (r.centerx, r.y + 30), kind.value, 2.3)
                draw_text(surface, BUY_LABELS[kind], (r.x + 7, r.y + 4), 12, Theme.CHALK_DIM, bold=True)
                name = font(14, True).render(SOLDIER_NAMES[kind].capitalize(), True, Theme.CHALK if ok else Theme.CHALK_DIM)
                surface.blit(name, name.get_rect(midtop=(r.centerx, r.y + 54)))
                sprites.icon(surface, "coin", (r.x + 34, r.y + 85), Theme.SIGNAL if ok else Theme.OXIDE, 0.7)
                cost = font(14, True).render(str(spec.cost), True, Theme.SIGNAL if ok else Theme.OXIDE)
                surface.blit(cost, (r.x + 45, r.y + 77))
                stats = font(11).render(f"daño {spec.damage:g}, alcance {spec.base_range:g}", True, Theme.CHALK_DIM)
                surface.blit(stats, stats.get_rect(midtop=(r.centerx, r.y + 96)))

            out.append(
                Button(
                    pygame.Rect(x0 + i * 126, y, 118, 114),
                    SOLDIER_NAMES[kind],
                    lambda k=kind: self.buy(k),
                    enabled=lambda c=spec.cost: sim.accepts_orders and sim.budget.can_afford(c),
                    painter=paint,
                )
            )
        # --- order buttons
        y += 146
        order_modes = [Mode.INSPECT, Mode.FOOT, Mode.MOTO, Mode.REBUILD, Mode.ROUTE]
        for i, mode in enumerate(order_modes):
            col, row = i % 3, i // 3
            out.append(self._mode_button(pygame.Rect(x0 + col * 126, y + row * 50, 118, 44), mode))
        out.append(
            Button(
                pygame.Rect(x0 + 2 * 126, y + 50, 118, 44),
                "Todos en base",
                self.select_at_base,
                enabled=lambda: sim.accepts_orders,
                painter=self._text_card("Libres en base", "B"),
            )
        )
        planning = lambda: sim.phase is Phase.PLANNING  # noqa: E731
        tower_mode = self._mode_button(pygame.Rect(x0, y + 100, 118, 44), Mode.TOWERS)
        tower_mode.enabled = planning
        out.append(tower_mode)
        out.append(
            Button(
                pygame.Rect(x0 + 126, y + 100, 244, 44),
                "Restaurar propuesta",
                lambda: self._report(sim.restore_proposal()),
                enabled=lambda: sim.phase is Phase.PLANNING and sim.towers_edited,
                painter=self._icon_card("undo", "Restaurar propuesta", "vuelve a las torres del algoritmo"),
            )
        )
        # --- helicopters
        y += 158
        for i, heli in enumerate(sim.transport.helicopters.values()):
            col, row = i % 3, i // 3

            def paint(surface, r, hovered, active, ok, heli=heli):
                bg = Theme.CHALK if active else (Theme.PANEL_ALT if hovered else Theme.PANEL)
                ink = Theme.PANEL if active else (Theme.CHALK if ok else Theme.RULE)
                pygame.draw.rect(surface, bg, r, border_radius=4)
                pygame.draw.rect(surface, Theme.RULE, r, 1, border_radius=4)
                sprites.helicopter(surface, (r.x + 22, r.centery), 0.8, rotor=0.6)
                surface.blit(font(13, True).render(heli.id, True, ink), (r.x + 42, r.y + 5))
                for k in range(heli.spec.max_uses):
                    pip = pygame.Rect(r.x + 42 + k * 9, r.y + 25, 7, 7)
                    pygame.draw.rect(surface, Theme.SIGNAL if k < heli.uses_left else Theme.RULE, pip, 0 if k < heli.uses_left else 1)
                cost = font(11).render(f"{heli.spec.cost}", True, Theme.SIGNAL if not active else Theme.PANEL)
                surface.blit(cost, cost.get_rect(topright=(r.right - 6, r.y + 23)))

            out.append(
                Button(
                    pygame.Rect(x0 + col * 126, y + row * 46, 118, 40),
                    heli.id,
                    lambda h=heli.id: self.set_mode(Mode.FLIGHT, h),
                    enabled=lambda h=heli: h.operation is None and h.uses_left > 0 and sim.accepts_orders,
                    active=lambda h=heli.id: self.mode is Mode.FLIGHT and self.flight_heli == h,
                    painter=paint,
                )
            )
        return out

    def _mode_button(self, rect, mode: Mode) -> Button:
        def paint(surface, r, hovered, active, ok):
            bg = Theme.CHALK if active else (Theme.PANEL_ALT if hovered else Theme.PANEL)
            ink = Theme.PANEL if active else (Theme.CHALK if ok else Theme.RULE)
            pygame.draw.rect(surface, bg, r, border_radius=4)
            pygame.draw.rect(surface, Theme.CHALK if active else Theme.RULE, r, 1, border_radius=4)
            sprites.icon(surface, MODE_ICONS[mode], (r.x + 20, r.centery), ink, 0.85)
            surface.blit(font(13, True).render(mode.value, True, ink), (r.x + 38, r.y + 8))
            surface.blit(font(11).render(f"tecla {MODE_KEY_LABELS[mode]}", True, Theme.RULE if active else Theme.CHALK_DIM), (r.x + 38, r.y + 25))

        return Button(rect, mode.value, lambda: self.set_mode(mode), active=lambda: self.mode is mode, painter=paint)

    @staticmethod
    def _icon_card(icon: str, title: str, note: str):
        def paint(surface, r, hovered, active, ok):
            pygame.draw.rect(surface, Theme.PANEL_ALT if hovered else Theme.PANEL, r, border_radius=4)
            pygame.draw.rect(surface, Theme.RULE, r, 1, border_radius=4)
            ink = Theme.CHALK if ok else Theme.RULE
            sprites.icon(surface, icon, (r.x + 20, r.centery), ink, 0.85)
            surface.blit(font(13, True).render(title, True, ink), (r.x + 38, r.y + 8))
            surface.blit(font(11).render(note, True, Theme.CHALK_DIM if ok else Theme.RULE), (r.x + 38, r.y + 25))

        return paint

    @staticmethod
    def _text_card(title: str, key: str):
        def paint(surface, r, hovered, active, ok):
            pygame.draw.rect(surface, Theme.PANEL_ALT if hovered else Theme.PANEL, r, border_radius=4)
            pygame.draw.rect(surface, Theme.RULE, r, 1, border_radius=4)
            sprites.base(surface, (r.x + 20, r.centery + 2), 0.75)
            surface.blit(font(13, True).render(title, True, Theme.CHALK if ok else Theme.RULE), (r.x + 38, r.y + 8))
            surface.blit(font(11).render(f"tecla {key}", True, Theme.CHALK_DIM), (r.x + 38, r.y + 25))

        return paint

    # ================================================================ draw
    def _draw(self) -> None:
        screen = self.screen
        screen.fill(Theme.PANEL)
        mouse = pygame.mouse.get_pos()
        sim = self.sim
        now = self.now()
        if sim is None:
            self._draw_welcome(screen, now)
        else:
            self._update_targets()
            self.renderer.draw(screen, sim, self.view, self.hl, now)
            self.effects.sync(sim, self.camera, now)
            self.effects.draw(screen, now, self.camera.viewport)
            self._draw_map_chrome(screen)
            self._draw_info(screen)
            self._draw_log(screen)
            self._draw_sidebar(screen)
            if sim.phase is Phase.FINISHED:
                self._draw_result(screen)
            self._draw_hud(screen)
        pygame.draw.line(screen, Theme.RULE, (0, HUD_H), (WIDTH, HUD_H))
        pygame.draw.line(screen, Theme.RULE, self.side_rect.topleft, self.side_rect.bottomleft)
        for button in self.buttons:
            button.draw(screen, mouse)
        if sim:
            self._draw_toasts(screen, now)
            self._draw_tooltip(screen, mouse)
        if self.errors:
            self._draw_errors(screen)

    def _draw_welcome(self, screen, now: float) -> None:
        screen.fill(Theme.PLAN, self.map_rect.union(self.log_rect))
        x0, y0 = self.map_rect.x + 56, self.map_rect.y + 70
        draw_text(screen, "La derrota del dictador", (x0, y0), 46, Theme.CHALK, bold=True)
        draw_text(screen, "General P. Tardo", (x0, y0 + 58), 46, Theme.SIGNAL, bold=True)
        draw_text(
            screen,
            "Defiende el corredor: recluta soldados, súbelos a las torres y detén el convoy de máquinas antes de que "
            "llegue a la salida. Puedes moverlos a pie, en moto o en helicóptero.",
            (x0, y0 + 136),
            17,
            Theme.CHALK_DIM,
            width=560,
        )
        # a small parade of the cast
        y = self.map_rect.bottom + 40
        sprites.base(screen, (x0 + 20, y), 1.6)
        sprites.tower(screen, (x0 + 90, y - 4), 1.7)
        for i, kind in enumerate(("infantry", "sniper", "artillery")):
            sprites.soldier(screen, (x0 + 150 + i * 34, y), kind, 2.0)
        sprites.helicopter(screen, (x0 + 290, y - 30), 1.4, rotor=now * 20)
        sprites.tank(screen, (x0 + 420, y), 1.8, math.pi)
        sprites.truck(screen, (x0 + 470, y), 1.8, math.pi)
        sprites.robot(screen, (x0 + 515, y), 1.8, math.pi, phase=now * 8)
        draw_text(screen, "Barra espaciadora: iniciar o pausar.  R: reiniciar.  Q, W, E: reclutar.", (x0, HEIGHT - 40), 13, Theme.CHALK_DIM)
        self._draw_how_to(screen)
        pygame.draw.rect(screen, Theme.PANEL, (0, 0, WIDTH, HUD_H))
        draw_text(screen, "Puesto de mando", (16, 20), 20, Theme.CHALK, bold=True)

    def _draw_how_to(self, screen) -> None:
        x, y = self.side_rect.x + 24, self.side_rect.y + 36
        w = SIDEBAR_W - 48
        draw_text(screen, "Cómo jugar", (x, y), 20, Theme.CHALK, bold=True)
        y += 44
        steps = [
            ("load", "Carga un escenario", "Un archivo JSON con el mapa, el presupuesto y el convoy."),
            ("tower", "Revisa las torres", "El algoritmo las propone; antes de iniciar puedes cambiarlas con Editar torres (6)."),
            ("coin", "Recluta", "Q, W o E compran infantería, francotirador o artillero en la base."),
            ("foot", "Ocupa las torres", "Selecciona soldados y elige un destino brillante: a pie, en moto o en helicóptero."),
            ("play", "Inicia el combate", "Con la barra espaciadora. Las torres disparan al convoy que pasa en su alcance."),
            ("rebuild", "Reacciona", "Reinvierte las recompensas, reconstruye puentes y mueve tropas mientras avanza."),
        ]
        for n, (icon, title, body) in enumerate(steps, 1):
            pygame.draw.circle(screen, Theme.PANEL_ALT, (x + 14, y + 12), 16)
            sprites.icon(screen, icon, (x + 14, y + 12), Theme.SIGNAL, 0.9)
            draw_text(screen, f"{n}. {title}", (x + 42, y), 15, Theme.CHALK, bold=True)
            y += 22 + draw_text(screen, body, (x + 42, y + 22), 13, Theme.CHALK_DIM, width=w - 42) + 12

    def _draw_hud(self, screen) -> None:
        sim = self.sim
        pygame.draw.rect(screen, Theme.PANEL, (0, 0, WIDTH, HUD_H))
        draw_text(screen, self.scenario_name, (16, 8), 19, Theme.CHALK, bold=True)
        if sim.phase is Phase.PLANNING:
            phase = ("Planificación", Theme.MINT)
        elif sim.phase is Phase.RUNNING:
            phase = ("En pausa", Theme.CHALK_DIM) if self.paused else ("En combate", Theme.OXIDE)
        else:
            phase = (sim.outcome.value.capitalize(), Theme.OXIDE if sim.outcome is Outcome.DEFEAT else Theme.MINT)
        chip = font(12, True).render(phase[0], True, Theme.PANEL)
        rect = chip.get_rect(topleft=(18, 38))
        pygame.draw.rect(screen, phase[1], rect.inflate(10, 4), border_radius=8)
        screen.blit(chip, rect)

        x = 330
        b = sim.budget
        sprites.icon(screen, "coin", (x, 32), Theme.SIGNAL, 1.1)
        draw_text(screen, f"{b.available}", (x + 16, 14), 24, Theme.SIGNAL, bold=True)
        draw_text(screen, f"reservado {b.reserved}", (x + 16, 42), 11, Theme.CHALK_DIM)

        x += 150
        sprites.icon(screen, "clock", (x, 32), Theme.CHALK, 1.1)
        draw_text(screen, f"{sim.time:.1f} s", (x + 16, 14), 22, Theme.CHALK, bold=True)
        bar = pygame.Rect(x + 16, 46, 110, 5)
        pygame.draw.rect(screen, Theme.PANEL_ALT, bar)
        pygame.draw.rect(screen, Theme.CHALK, (bar.x, bar.y, int(bar.width * min(1.0, sim.time / sim.params.time_limit)), bar.height))

        x += 160
        alive = sim.convoy.alive()
        total = len(sim.convoy.enemies)
        sprites.tank(screen, (x, 30), 1.1)
        draw_text(screen, f"{len(alive)}/{total}", (x + 18, 14), 22, Theme.OXIDE, bold=True)
        hp = sum(e.hp for e in alive)
        max_hp = sum(e.spec.max_hp for e in sim.convoy.enemies)
        bar = pygame.Rect(x + 18, 46, 90, 5)
        pygame.draw.rect(screen, Theme.PANEL_ALT, bar)
        pygame.draw.rect(screen, Theme.OXIDE, (bar.x, bar.y, int(bar.width * hp / max_hp), bar.height))

        x += 130
        sprites.icon(screen, "skull", (x, 30), Theme.CHALK, 1.0)
        draw_text(screen, f"{total - len(alive)}", (x + 14, 14), 22, Theme.CHALK, bold=True)
        draw_text(screen, "destruidas", (x + 14, 42), 11, Theme.CHALK_DIM)

    def _draw_map_chrome(self, screen) -> None:
        sim = self.sim
        # order hint bar at the bottom of the map
        bar = pygame.Rect(self.map_rect.x, self.map_rect.bottom - 42, self.map_rect.width, 42)
        pygame.draw.rect(screen, Theme.PANEL, bar)
        pygame.draw.line(screen, Theme.RULE, bar.topleft, bar.topright)
        mode = self.mode.value + (f" con {self.flight_heli}" if self.mode is Mode.FLIGHT else "")
        sprites.icon(screen, MODE_ICONS[self.mode], (bar.x + 24, bar.centery), Theme.SIGNAL, 0.9)
        tag = font(14, True).render(mode, True, Theme.SIGNAL)
        screen.blit(tag, (bar.x + 44, bar.y + 12))
        draw_text(screen, self.hint(), (bar.x + 56 + tag.get_width(), bar.y + 13), 13, Theme.CHALK, width=bar.width - tag.get_width() - 80)
        del sim

    def _draw_toasts(self, screen, now: float) -> None:
        self.toasts = [t for t in self.toasts if now - t[2] < TOAST_SECONDS]
        # stack upward from the bottom-right corner of the map, newest at the bottom
        y = self.map_rect.bottom - 54
        for text, color, born in reversed(self.toasts):
            age = now - born
            alpha = 255 if age < TOAST_SECONDS - 0.6 else int(255 * (TOAST_SECONDS - age) / 0.6)
            fnt = font(14, True)
            lines = wrap(text, fnt, 380)
            h = len(lines) * (fnt.get_linesize() + 2) + 12
            w = max(fnt.size(line)[0] for line in lines) + 28
            box = pygame.Surface((w, h), pygame.SRCALPHA)
            box.fill((*Theme.PANEL, int(alpha * 0.95)))
            pygame.draw.rect(box, (*color, alpha), (0, 0, 4, h))
            for i, line in enumerate(lines):
                label = fnt.render(line, True, Theme.CHALK)
                label.set_alpha(alpha)
                box.blit(label, (16, 6 + i * (fnt.get_linesize() + 2)))
            y -= h
            screen.blit(box, (self.map_rect.right - w - 12, y))
            y -= 6

    def _draw_tooltip(self, screen, mouse) -> None:
        if not self.hover_text or self.errors:
            return
        fnt = font(13)
        w = max(fnt.size(t)[0] for t in self.hover_text) + 16
        h = len(self.hover_text) * (fnt.get_linesize() + 1) + 10
        x = min(mouse[0] + 16, self.map_rect.right - w - 4)
        y = mouse[1] + 18
        pygame.draw.rect(screen, Theme.PANEL, (x, y, w, h), border_radius=4)
        pygame.draw.rect(screen, Theme.CHALK_DIM, (x, y, w, h), 1, border_radius=4)
        for i, t in enumerate(self.hover_text):
            screen.blit(fnt.render(t, True, Theme.CHALK if i == 0 else Theme.CHALK_DIM), (x + 8, y + 5 + i * (fnt.get_linesize() + 1)))

    def _draw_info(self, screen) -> None:
        self._refresh_info()
        if not self.info_title:
            return
        width = 420
        fnt = font(13)
        lines = [l for line in self.info_lines for l in wrap(line, fnt, width - 28)]
        height = 34 + len(lines) * (fnt.get_linesize() + 2)
        rect = pygame.Rect(self.map_rect.right - width - 12, self.map_rect.y + 40, width, height)
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        surf.fill((*Theme.PANEL, 242))
        screen.blit(surf, rect)
        pygame.draw.line(screen, Theme.SIGNAL, rect.topleft, (rect.x, rect.bottom - 1), 3)
        draw_text(screen, self.info_title, (rect.x + 14, rect.y + 8), 15, Theme.CHALK, bold=True)
        y = rect.y + 32
        for line in lines:
            draw_text(screen, line, (rect.x + 14, y), 13, Theme.CHALK_DIM)
            y += fnt.get_linesize() + 2

    def _draw_log(self, screen) -> None:
        sim = self.sim
        pygame.draw.rect(screen, Theme.PANEL, self.log_rect)
        draw_text(screen, "Bitácora", (self.log_rect.x + 14, self.log_rect.y + 7), 15, Theme.CHALK, bold=True)
        draw_text(screen, "qué ocurrió y por qué; usa la rueda para ver entradas anteriores", (self.log_rect.x + 92, self.log_rect.y + 10), 12, Theme.CHALK_DIM)
        fnt = font(13)
        line_h = fnt.get_linesize() + 1
        time_x, cat_x, msg_x = self.log_rect.x + 62, self.log_rect.x + 74, self.log_rect.x + 176
        msg_w = self.log_rect.right - msg_x - 14
        rows: list[tuple[str, str, tuple[int, int, int], str]] = []
        for entry in sim.entries:
            color = CATEGORY_COLORS.get(entry.category, Theme.CHALK)
            for i, line in enumerate(wrap(entry.message, fnt, msg_w)):
                rows.append((f"{entry.time:.1f}" if i == 0 else "", entry.category if i == 0 else "", color, line))
        capacity = (self.log_rect.height - 34) // line_h
        self.log_scroll = min(self.log_scroll, max(0, len(rows) - capacity))
        end = len(rows) - self.log_scroll
        y = self.log_rect.y + 32
        for stamp, category, color, line in rows[max(0, end - capacity) : end]:
            if stamp:
                t = fnt.render(stamp, True, Theme.CHALK_DIM)
                screen.blit(t, t.get_rect(topright=(time_x, y)))
                screen.blit(fnt.render(category.capitalize(), True, color), (cat_x, y))
            screen.blit(fnt.render(line, True, Theme.CHALK), (msg_x, y))
            y += line_h

    def _draw_sidebar(self, screen) -> None:
        x, y = self.side_rect.x + 16, self.side_rect.y + 48
        w = SIDEBAR_W - 32
        self.soldier_rows = []
        pygame.draw.line(screen, Theme.RULE, (self.side_rect.x, self.side_rect.y + 40), (self.side_rect.right, self.side_rect.y + 40))
        if self.tab is Tab.OPS:
            self._sidebar_ops(screen, x, y, w)
        elif self.tab is Tab.PLAN:
            self._sidebar_plan(screen, x, y, w)
        else:
            self._sidebar_stats(screen, x, y, w)

    def _sidebar_ops(self, screen, x, y, w) -> None:
        sim = self.sim
        draw_text(screen, "Reclutar", (x, y), 15, Theme.CHALK, bold=True)
        draw_text(screen, "aparecen en la base", (x + 76, y + 3), 12, Theme.CHALK_DIM)
        draw_text(screen, "Órdenes", (x, y + 140), 15, Theme.CHALK, bold=True)
        draw_text(screen, "elige soldados y luego el destino en el mapa", (x + 70, y + 143), 12, Theme.CHALK_DIM)
        rows_heli = (len(sim.transport.helicopters) + 2) // 3
        y = self.side_rect.y + 70 + 146 + 158 + rows_heli * 46 + 8
        sel = len(self.hl.selected_soldiers)
        draw_text(screen, f"Tropas ({len(sim.soldiers)})", (x, y), 15, Theme.CHALK, bold=True)
        draw_text(screen, f"{sel} seleccionado(s)" if sel else "clic para seleccionar", (x + 96, y + 3), 12, Theme.QUERY if sel else Theme.CHALK_DIM)
        y += 24
        row_h = 28
        ids = sorted(sim.soldiers)
        capacity = max(1, (self.side_rect.bottom - y - 8) // row_h)
        self.soldier_scroll = min(self.soldier_scroll, max(0, len(ids) - capacity))
        for sid in ids[self.soldier_scroll : self.soldier_scroll + capacity]:
            s = sim.soldiers[sid]
            rect = pygame.Rect(x, y, w, row_h - 3)
            selected = sid in self.hl.selected_soldiers
            pygame.draw.rect(screen, Theme.PANEL_ALT, rect, border_radius=4)
            if selected:
                pygame.draw.rect(screen, Theme.QUERY, rect, 2, border_radius=4)
            sprites.soldier(screen, (x + 14, y + 13), s.kind.value, 1.0)
            screen.blit(font(13, True).render(sid, True, Theme.CHALK), (x + 30, y + 4))
            screen.blit(font(13).render(SOLDIER_NAMES[s.kind], True, Theme.CHALK_DIM), (x + 64, y + 4))
            chip = font(11, True).render(STATE_NAMES[s.state], True, Theme.PANEL)
            crect = chip.get_rect(topleft=(x + 172, y + 6))
            pygame.draw.rect(screen, STATE_COLORS[s.state], crect.inflate(10, 4), border_radius=7)
            screen.blit(chip, crect)
            where = "helicóptero" if s.state is SoldierState.AIRBORNE else s.vertex
            screen.blit(font(13).render(where or "", True, Theme.CHALK), (x + 280, y + 4))
            self.soldier_rows.append((rect, sid))
            y += row_h
        if not ids:
            draw_text(screen, "Aún no tienes tropas. Recluta con las tarjetas de arriba.", (x, y), 13, Theme.CHALK_DIM, width=w)

    def _sidebar_plan(self, screen, x, y, w) -> None:
        sim = self.sim
        t, plan, p = sim.tree, sim.plan, sim.params
        lines: list[tuple[str, tuple[int, int, int], bool]] = [
            ("Árbol de expansión mínima T_E (Kruskal)", Theme.MST, True),
            (f"Peso = tiempo a pie, {len(t.vertices)} vértices, {len(t.edges)} aristas, peso total {t.total_weight:g}", Theme.TEXT, False),
            ("Desempate: (tiempo, id menor, id mayor, id de arista).", Theme.MUTED, False),
            (f"Aceptadas en orden: {', '.join(e.id for e in t.edges)}", Theme.TEXT, False),
            (f"Descartadas por ciclo: {', '.join(e.id for e in t.rejected) or 'ninguna'}", Theme.TEXT, False),
            ("", Theme.TEXT, False),
            (f"Selección de torres, K = {p.max_towers}, D₀ = {p.d0:g}", Theme.TOWER, True),
            ("S(p) = C(p) / (1 + D_T(B,p) / D₀)", Theme.MUTED, False),
        ]
        for s in plan.steps:
            lines.append(
                (f"{s.order}. {s.candidate}: S = {s.score:.2f}, C = {s.new_coverage:.1f}, D_T = {s.access_time:.1f}, 2.º {s.runner_up or '—'}", Theme.TEXT, False)
            )
        lines += [
            (f"Cobertura de la propuesta: {plan.covered_length:.1f} / {plan.total_length:.1f} ({plan.coverage_ratio:.0%})", Theme.TEXT, False),
            (f"Parada: {stop_reason_es(plan)}", Theme.MUTED, False),
            (f"Excluidos (fuera de T_E): {', '.join(plan.excluded) or 'ninguno'}", Theme.MUTED, False),
            (
                f"Torres en uso{' (editadas por el usuario)' if sim.towers_edited else ''}: {', '.join(sim.towers) or 'ninguna'}; "
                f"cobertura {sim.covered_length:.1f} / {plan.total_length:.1f} ({sim.coverage_ratio:.0%})",
                Theme.SIGNAL if sim.towers_edited else Theme.TEXT,
                sim.towers_edited,
            ),
            ("", Theme.TEXT, False),
            ("Ruta inicial del convoy (solo tiempos)", Theme.ROUTE, True),
        ]
        route = sim.initial_route
        if route:
            lines.append((f"{' → '.join(route.vertices)}, costo {route.cost:.1f} s", Theme.TEXT, False))
        if sim.convoy.decisions:
            last = sim.convoy.decisions[-1]
            lines += [
                ("", Theme.TEXT, False),
                ("Última decisión del convoy (w = t + α·P)", Theme.ROUTE, True),
                (f"En {last.at}: {last.corridor.id} → {last.next_vertex}; ruta {' → '.join(last.planned_path)} ({last.chosen.cost:.1f})", Theme.TEXT, False),
            ]
            for o in last.options[:4]:
                lines.append((f"   opción {o.corridor.id} → {o.neighbour}: {o.cost:.1f}", Theme.MUTED, False))
        for text, color, bold in lines:
            y += draw_text(screen, text, (x, y), 13, color, bold=bold, width=w) if text else 8

    def _sidebar_stats(self, screen, x, y, w) -> None:
        sim = self.sim
        ind = sim.indicators()
        b = sim.budget
        rows = [
            (f"Tiempo: {sim.time:.1f} s de {sim.params.time_limit:g} s", Theme.TEXT, True),
            (f"Resultado: {ind['outcome'] or '—'}", Theme.OK if sim.outcome and sim.outcome is not Outcome.DEFEAT else Theme.TEXT, True),
            (f"Presupuesto: disponible {b.available}, reservado {b.reserved}, gastado {b.spent}, recompensas {b.earned}", Theme.WARN, False),
            (f"Convoy: {ind['enemies_alive']}/{ind['enemies_total']} máquinas vivas, {ind['convoy_hp']:.0f} HP", Theme.CONVOY, False),
        ]
        for text, color, bold in rows:
            y += draw_text(screen, text, (x, y), 13, color, bold=bold, width=w) + 2
        for e in sim.convoy.enemies:
            draw = sprites.ENEMY_SPRITES[e.kind.value]
            draw(screen, (x + 8, y + 8), 0.8, 0.0)
            pygame.draw.rect(screen, Theme.PANEL_ALT, (x + 140, y + 4, 130, 9))
            pygame.draw.rect(screen, Theme.CONVOY if e.alive else Theme.MUTED, (x + 140, y + 4, int(130 * e.hp / e.spec.max_hp), 9))
            status = f"{e.hp:.0f}/{e.spec.max_hp:.0f} HP" if e.alive else f"destruido t = {e.killed_at:.1f}"
            draw_text(screen, f"{e.id} {ENEMY_NAMES[e.kind]}", (x + 22, y), 12)
            draw_text(screen, status, (x + 278, y), 11, Theme.MUTED)
            y += 17
        y += 8
        states = ", ".join(f"{STATE_NAMES[SoldierState(k)]}: {v}" for k, v in ind["soldier_states"].items() if v)
        y += draw_text(screen, f"Soldados: {ind['soldiers']} ({states or '—'}), ataques: {ind['attacks']}", (x, y), 13, width=w) + 4
        bridges = ", ".join(
            f"{e.id} {BRIDGE_STATE_NAMES[e.bridge.state]} {e.bridge.resistance}/{e.bridge.max_resistance}" for e in sim.elevated.bridges()
        )
        y += draw_text(screen, f"Puentes: {bridges or 'ninguno'}", (x, y), 13, width=w) + 4
        helis = ", ".join(
            f"{h.id} {'en operación' if h.operation else 'libre'} ({h.uses_left} usos)" for h in sim.transport.helicopters.values()
        )
        y += draw_text(screen, f"Helicópteros: {helis or 'ninguno'}", (x, y), 13, width=w) + 4
        y += draw_text(screen, f"Cobertura de las torres: {sim.coverage_ratio:.0%}", (x, y), 13, width=w) + 10
        draw_text(screen, "Cómo leer el mapa", (x, y), 14, Theme.CHALK, bold=True)
        y += 26
        legend = [
            (lambda c: sprites.base(screen, c, 0.8), "base de la resistencia"),
            (lambda c: sprites.tower(screen, c, 0.8), "torre elegida"),
            (lambda c: sprites.tower(screen, c, 0.7, active=False), "candidato sin torre"),
            (lambda c: sprites.helipad(screen, c, 0.8), "helipuerto"),
            (lambda c: pygame.draw.line(screen, Theme.MST, (c[0] - 9, c[1]), (c[0] + 9, c[1]), 3), "arista del MST"),
            (lambda c: pygame.draw.line(screen, Theme.TUNNEL_CORE, (c[0] - 9, c[1]), (c[0] + 9, c[1]), 6), "túnel del laberinto"),
            (lambda c: sprites.tank(screen, c, 0.8), "convoy de máquinas"),
            (lambda c: pygame.draw.circle(screen, Theme.MINT, c, 8, 2), "destino válido"),
        ]
        for i, (paint, name) in enumerate(legend):
            cx, cy = x + (i % 2) * 186, y + (i // 2) * 24
            paint((cx + 10, cy + 8))
            draw_text(screen, name, (cx + 26, cy), 12, Theme.CHALK_DIM)

    def _draw_result(self, screen) -> None:
        sim = self.sim
        defeat = sim.outcome is Outcome.DEFEAT
        color = Theme.OXIDE if defeat else Theme.MINT
        rect = pygame.Rect(0, 0, 540, 140)
        rect.center = self.camera.viewport.center
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        surf.fill((*Theme.PANEL, 245))
        screen.blit(surf, rect)
        pygame.draw.line(screen, color, rect.topleft, rect.topright, 4)
        if defeat:
            sprites.tank(screen, (rect.x + 50, rect.y + 46), 2.2)
        else:
            sprites.icon(screen, "trophy", (rect.x + 50, rect.y + 50), Theme.MINT, 2.6)
        verdict = sim.outcome.value[0].upper() + sim.outcome.value[1:]
        label = font(38, True).render(verdict, True, color)
        screen.blit(label, (rect.x + 96, rect.y + 18))
        ind = sim.indicators()
        destroyed = ind["enemies_total"] - ind["enemies_alive"]
        detail = f"En {sim.time:.1f} s cayeron {destroyed} de {ind['enemies_total']} máquinas; recompensas: {sim.budget.earned}."
        screen.blit(font(15).render(detail, True, Theme.CHALK_DIM), (rect.x + 98, rect.y + 72))

    def _draw_errors(self, screen) -> None:
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((*Theme.PANEL, 200))
        screen.blit(overlay, (0, 0))
        rect = pygame.Rect(140, 90, WIDTH - 280, HEIGHT - 180)
        pygame.draw.rect(screen, Theme.PLAN, rect)
        pygame.draw.line(screen, Theme.OXIDE, rect.topleft, rect.topright, 4)
        y = rect.y + 16
        sprites.icon(screen, "warning", (rect.x + 34, y + 13), Theme.BAD, 1.4)
        y += draw_text(screen, f"No se cargó el escenario: {len(self.errors)} problema(s) por corregir en el JSON", (rect.x + 56, y), 20, Theme.BAD, bold=True)
        y += 8
        for err in self.errors:
            if y > rect.bottom - 50:
                draw_text(screen, "…", (rect.x + 20, y), 14)
                break
            y += draw_text(screen, f"• {err}", (rect.x + 20, y), 14, width=rect.width - 40)
        draw_text(screen, "Corrige el archivo y vuelve a cargarlo. Haz clic o pulsa una tecla para cerrar.", (rect.x + 20, rect.bottom - 30), 13, Theme.MUTED)


def main() -> None:
    App().run()
