"""Pygame application: scenario loading, planning inspection, orders and live simulation.

The UI only reads the simulation state and calls its public commands; every
rule lives in ``defense.simulation`` / ``defense.algorithms``.
"""

from __future__ import annotations

from enum import StrEnum

import pygame

from defense.algorithms.shortest_path import shortest_path
from defense.core.models import PositionKind, SoldierKind, TransportMode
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
from defense.ui.camera import Camera
from defense.ui.renderer import Highlights, MapRenderer, ViewOptions
from defense.ui.widgets import Button, Theme, draw_text, font, wrap

WIDTH, HEIGHT = 1360, 820
TOP = 50
SIDEBAR_W = 410
LOG_H = 170
FPS = 60
SPEEDS = (1, 2, 4, 8)
OPS_BUY_Y = TOP + 92
OPS_ORDERS_Y = OPS_BUY_Y + 58

STATE_NAMES = {
    SoldierState.IDLE: "en espera",
    SoldierState.STATIONED: "en torre",
    SoldierState.TRANSIT: "en tránsito",
    SoldierState.BLOCKED: "detenido",
    SoldierState.AIRBORNE: "aéreo",
    SoldierState.REBUILDING: "reconstruyendo",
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
    "combate": Theme.BAD,
    "transporte": Theme.ACCENT,
    "puente": Theme.BRIDGE_OK,
    "presupuesto": Theme.WARN,
    "fin": Theme.OK,
}


class Mode(StrEnum):
    INSPECT = "Inspeccionar"
    FOOT = "Trasladar a pie"
    MOTO = "Trasladar en moto"
    FLIGHT = "Vuelo"
    REBUILD = "Reconstruir puente"
    ROUTE = "Consultar ruta"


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
        self.map_rect = pygame.Rect(0, TOP, WIDTH - SIDEBAR_W, HEIGHT - TOP - LOG_H)
        self.log_rect = pygame.Rect(0, HEIGHT - LOG_H, WIDTH - SIDEBAR_W, LOG_H)
        self.side_rect = pygame.Rect(WIDTH - SIDEBAR_W, TOP, SIDEBAR_W, HEIGHT - TOP)
        self.camera = Camera(self.map_rect)
        self.renderer = MapRenderer(self.camera)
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
        self.info_title = ""
        self.info_lines: list[str] = []
        self.inspected: tuple[str, str] | None = None
        self.errors: list[str] = []
        self.log_scroll = 0
        self.soldier_scroll = 0
        self.buttons: list[Button] = []
        self.soldier_rows: list[tuple[pygame.Rect, str]] = []
        self.running = True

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
        self.paused = True
        self.mode = Mode.INSPECT
        self.hl = Highlights()
        self.info_title, self.info_lines, self.inspected = "", [], None
        self.log_scroll = self.soldier_scroll = 0
        warn = f" Advertencias: {'; '.join(scenario.warnings)}" if scenario.warnings else ""
        self._say(f"Escenario '{scenario.name}' válido. Revisa el plan, compra soldados y pulsa Iniciar.{warn}", Theme.OK)
        self.tab = Tab.PLAN

    def toggle_run(self) -> None:
        sim = self.sim
        if sim is None or sim.phase is Phase.FINISHED:
            return
        if sim.phase is Phase.PLANNING:
            sim.start()
            self.paused = False
            self._say("Enfrentamiento iniciado: las torres ya no pueden cambiar.", Theme.OK)
            return
        self.paused = not self.paused

    def single_step(self) -> None:
        sim = self.sim
        if sim is None or sim.phase is Phase.FINISHED:
            return
        if sim.phase is Phase.PLANNING:
            sim.start()
        self.paused = True
        sim.step()

    def buy(self, kind: SoldierKind) -> None:
        result = self.sim.buy_soldier(kind)
        self._say(result.message, Theme.OK if result.ok else Theme.BAD)

    def set_mode(self, mode: Mode, heli: str | None = None) -> None:
        self.mode = mode
        self.flight_heli = heli
        self.route_origin = None
        self.hl.query_vertices, self.hl.query_edges = [], set()
        hints = {
            Mode.INSPECT: "Haz clic en una posición, arista o corredor para ver sus datos.",
            Mode.FOOT: "Selecciona 1 soldado y haz clic en la posición de destino.",
            Mode.MOTO: "Selecciona 1 o 2 soldados en la misma posición y haz clic en el destino.",
            Mode.FLIGHT: f"Selecciona hasta 4 soldados en el punto de recogida y haz clic en la torre destino ({heli}).",
            Mode.REBUILD: "Selecciona la cuadrilla en un extremo del puente y haz clic en el puente destruido.",
            Mode.ROUTE: "Haz clic en el origen y luego en el destino para consultar las rutas.",
        }
        self._say(hints[mode], Theme.MUTED)

    def toggle_soldier(self, sid: str) -> None:
        sel = self.hl.selected_soldiers
        sel.symmetric_difference_update({sid})

    # ========================================================= map clicks
    def map_click(self, pos: tuple[int, int]) -> None:
        sim = self.sim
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
            self._say(f"Origen {vertex}. Ahora elige el destino.", Theme.MUTED)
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
        self._say("Ruta calculada (resaltada en cian; se muestra la ruta a pie).", Theme.QUERY)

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
        lines = [f"Tipo: {KIND_NAMES[p.kind]} · ({p.x:g}, {p.y:g})"]
        if sim.tree.contains(vid):
            lines.append(f"D_T(B,{vid}) = {sim.tree.distance[vid]:.1f} s por {' → '.join(sim.tree.path_from_root(vid))}")
        else:
            lines.append("Fuera de la componente de la base: no seleccionable.")
        if p.is_candidate:
            lines.append(f"Altura z = {p.height:g} · radio de vigilancia R_V = {p.watch_radius:g}")
            watched = sorted(sim.plan.watched_by.get(vid, ()))
            lines.append(f"Vigila: {', '.join(watched) or 'ningún corredor'}")
            step = next((s for s in sim.plan.steps if s.candidate == vid), None)
            if step:
                lines.append(
                    f"Elegida en la iteración {step.order}: S = {step.score:.2f} "
                    f"(C = {step.new_coverage:.1f}, D_T = {step.access_time:.1f}); segundo mejor: {step.runner_up or '—'}."
                )
                lines.append(f"Corredores nuevos cubiertos: {', '.join(step.newly_covered)}")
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
        lines = [f"{e.u} — {e.v} · a pie: {foot} · moto: {moto}"]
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
            f"{c.u} — {c.v} · longitud {c.length:g} · velocidad {c.speed:g} · t(e) = {c.travel_time:.2f} s",
            f"D(inicio, medio, fin) = {d.rates[0]:.1f}, {d.rates[1]:.1f}, {d.rates[2]:.1f} daño/s",
            f"P(e) = {d.potential:.1f} · w(e) = t + α·P = {d.weight:.2f}",
            f"Vigilado por: {', '.join(watchers) or 'ninguna torre'}",
        ]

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
            if event.key == pygame.K_SPACE:
                self.toggle_run()
            elif event.key == pygame.K_RIGHT:
                self.single_step()
            elif event.key == pygame.K_r and self.sim:
                self.restart()
            elif event.key == pygame.K_ESCAPE and self.sim:
                self.hl.selected_soldiers.clear()
                self.set_mode(Mode.INSPECT)
            return
        if event.type == pygame.MOUSEWHEEL:
            mouse = pygame.mouse.get_pos()
            if self.log_rect.collidepoint(mouse):
                self.log_scroll = max(0, self.log_scroll + event.y)
            elif self.side_rect.collidepoint(mouse):
                self.soldier_scroll = max(0, self.soldier_scroll - event.y)
            return
        if event.type == pygame.MOUSEMOTION and self.sim and self.map_rect.collidepoint(event.pos):
            self.hl.hovered_vertex = self.renderer.vertex_at(self.sim, event.pos)
            self.hl.hovered_edge = None if self.hl.hovered_vertex else self.renderer.edge_at(self.sim, event.pos)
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
        if self.sim and self.map_rect.collidepoint(event.pos):
            if event.button == 3:
                self.hl.selected_soldiers.clear()
                self.set_mode(Mode.INSPECT)
            elif event.button == 1:
                self.map_click(event.pos)

    # ============================================================== layout
    def _layout(self) -> None:
        """Rebuild the button list for the current state (cheap, done every frame)."""
        b: list[Button] = []
        sim = self.sim
        x = 10
        b.append(Button(pygame.Rect(x, 9, 150, 32), "Cargar escenario", self.load))
        x += 160
        if sim:
            label = "Iniciar" if sim.phase is Phase.PLANNING else ("Reanudar" if self.paused else "Pausar")
            b.append(Button(pygame.Rect(x, 9, 90, 32), label, self.toggle_run, enabled=lambda: sim.phase is not Phase.FINISHED))
            x += 98
            b.append(Button(pygame.Rect(x, 9, 70, 32), "Paso", self.single_step, enabled=lambda: sim.phase is not Phase.FINISHED))
            x += 78
            b.append(Button(pygame.Rect(x, 9, 86, 32), "Reiniciar", self.restart))
            x += 96
            if sim.phase is Phase.FINISHED:
                center = self.map_rect.center
                b.append(Button(pygame.Rect(center[0] - 90, center[1] + 66, 180, 36), "Reiniciar escenario", self.restart))
            for s in SPEEDS:
                b.append(
                    Button(pygame.Rect(x, 9, 38, 32), f"x{s}", lambda s=s: setattr(self, "speed", s), active=lambda s=s: self.speed == s)
                )
                x += 42
            x += 12
            for attr, name in (("mst", "MST"), ("coverage", "Cobertura"), ("danger", "Peligro"), ("convoy_route", "Ruta convoy")):
                w = font(14).size(name)[0] + 20
                b.append(
                    Button(
                        pygame.Rect(x, 9, w, 32),
                        name,
                        lambda a=attr: setattr(self.view, a, not getattr(self.view, a)),
                        active=lambda a=attr: getattr(self.view, a),
                    )
                )
                x += w + 4

            # sidebar tabs
            tx = self.side_rect.x + 10
            for tab in Tab:
                b.append(Button(pygame.Rect(tx, TOP + 8, 126, 30), tab.value, lambda t=tab: setattr(self, "tab", t), active=lambda t=tab: self.tab is t))
                tx += 130
            if self.tab is Tab.OPS:
                b.extend(self._ops_buttons())
        self.buttons = b

    def _ops_buttons(self) -> list[Button]:
        sim = self.sim
        x0, y = self.side_rect.x + 10, OPS_BUY_Y
        out = []
        for i, kind in enumerate(SoldierKind):
            cost = sim.scenario.units[kind].cost
            out.append(
                Button(
                    pygame.Rect(x0 + i * 130, y, 126, 30),
                    f"{SOLDIER_NAMES[kind].capitalize()} ({cost})",
                    lambda k=kind: self.buy(k),
                    enabled=lambda c=cost: sim.accepts_orders and sim.budget.can_afford(c),
                    size=13,
                )
            )
        y = OPS_ORDERS_Y
        modes = [Mode.INSPECT, Mode.FOOT, Mode.MOTO, Mode.REBUILD, Mode.ROUTE]
        for i, mode in enumerate(modes):
            col, row = i % 3, i // 3
            out.append(
                Button(
                    pygame.Rect(x0 + col * 130, y + row * 34, 126, 30),
                    mode.value,
                    lambda m=mode: self.set_mode(m),
                    active=lambda m=mode: self.mode is m,
                    size=13,
                )
            )
        y += 2 * 34
        for i, heli in enumerate(sim.transport.helicopters.values()):
            col, row = i % 3, i // 3
            out.append(
                Button(
                    pygame.Rect(x0 + col * 130, y + row * 34, 126, 30),
                    f"{heli.id} ({heli.uses_left} usos)",
                    lambda h=heli.id: self.set_mode(Mode.FLIGHT, h),
                    enabled=lambda h=heli: h.operation is None and h.uses_left > 0 and sim.accepts_orders,
                    active=lambda h=heli.id: self.mode is Mode.FLIGHT and self.flight_heli == h,
                    size=13,
                )
            )
        return out

    # ================================================================ draw
    def _draw(self) -> None:
        screen = self.screen
        screen.fill(Theme.BG)
        mouse = pygame.mouse.get_pos()
        pygame.draw.rect(screen, Theme.PANEL, (0, 0, WIDTH, TOP))
        pygame.draw.rect(screen, Theme.PANEL, self.side_rect)
        pygame.draw.line(screen, Theme.BORDER, (0, TOP), (WIDTH, TOP))
        pygame.draw.line(screen, Theme.BORDER, self.side_rect.topleft, self.side_rect.bottomleft)

        sim = self.sim
        if sim is None:
            draw_text(screen, "La derrota del dictador General P. Tardo", (self.map_rect.x + 40, self.map_rect.y + 60), 28, bold=True)
            draw_text(
                screen,
                "Pulsa «Cargar escenario» y selecciona un archivo JSON. El sistema lo valida, calcula el árbol "
                "de expansión mínima y propone la distribución de torres.",
                (self.map_rect.x + 40, self.map_rect.y + 110),
                16,
                Theme.MUTED,
                width=self.map_rect.width - 80,
            )
        else:
            self.renderer.draw(screen, sim, self.view, self.hl)
            self._draw_status(screen)
            self._draw_info(screen)
            self._draw_log(screen)
            self._draw_sidebar(screen)
            if sim.phase is Phase.FINISHED:
                self._draw_result(screen)

        for button in self.buttons:
            button.draw(screen, mouse)
        if self.errors:
            self._draw_errors(screen)

    def _draw_status(self, screen) -> None:
        sim = self.sim
        phase = {Phase.PLANNING: "planificación", Phase.RUNNING: "en curso" + (" (pausa)" if self.paused else ""), Phase.FINISHED: "terminado"}[sim.phase]
        head = f"{self.scenario_name} · t = {sim.time:6.1f} / {sim.params.time_limit:g} s · {phase}"
        draw_text(screen, head, (self.map_rect.x + 12, self.map_rect.y + 8), 14, Theme.TEXT, bold=True)
        text, color = self.message
        draw_text(screen, text, (self.map_rect.x + 12, self.map_rect.y + 30), 13, color, width=self.map_rect.width - 24)
        mode = self.mode.value + (f" ({self.flight_heli})" if self.mode is Mode.FLIGHT else "")
        draw_text(screen, f"Modo: {mode}", (self.map_rect.right - 220, self.map_rect.bottom - 24), 13, Theme.ACCENT)

    def _draw_info(self, screen) -> None:
        self._refresh_info()
        if not self.info_title:
            return
        width = 430
        fnt = font(13)

        lines = [l for line in self.info_lines for l in wrap(line, fnt, width - 20)]
        height = 34 + len(lines) * (fnt.get_linesize() + 2)
        rect = pygame.Rect(self.map_rect.right - width - 12, self.map_rect.y + 56, width, height)
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        surf.fill((20, 24, 31, 235))
        screen.blit(surf, rect)
        pygame.draw.rect(screen, Theme.BORDER, rect, 1, border_radius=4)
        draw_text(screen, self.info_title, (rect.x + 10, rect.y + 8), 14, Theme.ACCENT, bold=True)
        y = rect.y + 32
        for line in lines:
            draw_text(screen, line, (rect.x + 10, y), 13)
            y += fnt.get_linesize() + 2

    def _draw_log(self, screen) -> None:
        sim = self.sim
        pygame.draw.rect(screen, Theme.PANEL, self.log_rect)
        pygame.draw.line(screen, Theme.BORDER, self.log_rect.topleft, self.log_rect.topright)
        draw_text(screen, "Bitácora (qué ocurrió y por qué) — rueda del ratón para desplazar", (self.log_rect.x + 10, self.log_rect.y + 6), 12, Theme.MUTED)
        fnt = font(13)
        line_h = fnt.get_linesize() + 1

        rows: list[tuple[str, tuple[int, int, int]]] = []
        for entry in sim.entries:
            color = CATEGORY_COLORS.get(entry.category, Theme.TEXT)
            text = f"{entry.time:6.1f} s  [{entry.category}] {entry.message}"
            for i, line in enumerate(wrap(text, fnt, self.log_rect.width - 24)):
                rows.append((line if i == 0 else "             " + line, color))
        capacity = (self.log_rect.height - 30) // line_h
        self.log_scroll = min(self.log_scroll, max(0, len(rows) - capacity))
        end = len(rows) - self.log_scroll
        visible = rows[max(0, end - capacity) : end]
        y = self.log_rect.y + 26
        for line, color in visible:
            screen.blit(fnt.render(line, True, color), (self.log_rect.x + 10, y))
            y += line_h

    def _draw_sidebar(self, screen) -> None:
        x, y = self.side_rect.x + 12, TOP + 48
        w = SIDEBAR_W - 24
        self.soldier_rows = []
        if self.tab is Tab.OPS:
            self._sidebar_ops(screen, x, y, w)
        elif self.tab is Tab.PLAN:
            self._sidebar_plan(screen, x, y, w)
        else:
            self._sidebar_stats(screen, x, y, w)

    def _sidebar_ops(self, screen, x, y, w) -> None:
        sim = self.sim
        b = sim.budget
        draw_text(screen, f"Presupuesto: {b.available} disponible · {b.reserved} reservado", (x, y), 14, Theme.WARN, bold=True)
        draw_text(screen, "Comprar soldado (aparece en la base)", (x, OPS_BUY_Y - 20), 12, Theme.MUTED)
        draw_text(screen, "Órdenes (selecciona soldados abajo y haz clic en el mapa)", (x, OPS_ORDERS_Y - 20), 12, Theme.MUTED)
        y = OPS_ORDERS_Y + 2 * 34 + 34 * ((len(sim.transport.helicopters) + 2) // 3) + 8
        sel = sorted(self.hl.selected_soldiers)
        draw_text(screen, f"Soldados ({len(sim.soldiers)}) — seleccionados: {', '.join(sel) or 'ninguno'}", (x, y), 13, Theme.TEXT, bold=True, width=w)
        y += 22
        row_h = 24
        ids = sorted(sim.soldiers)
        capacity = max(1, (self.side_rect.bottom - y - 10) // row_h)
        self.soldier_scroll = min(self.soldier_scroll, max(0, len(ids) - capacity))
        for sid in ids[self.soldier_scroll : self.soldier_scroll + capacity]:
            s = sim.soldiers[sid]
            rect = pygame.Rect(x, y, w, row_h - 2)
            selected = sid in self.hl.selected_soldiers
            pygame.draw.rect(screen, Theme.ACCENT if selected else Theme.PANEL_ALT, rect, border_radius=4)
            pygame.draw.circle(screen, Theme.SOLDIER[s.kind.value], (x + 12, y + 11), 5)
            fg = (10, 14, 20) if selected else Theme.TEXT
            where = s.vertex if s.state is not SoldierState.AIRBORNE else "helicóptero"
            text = f"{sid}  {SOLDIER_NAMES[s.kind]:<13} {STATE_NAMES[s.state]} · {where}"
            if s.task:
                text += f" · {s.task}"
            draw_text(screen, text, (x + 24, y + 3), 13, fg)
            self.soldier_rows.append((rect, sid))
            y += row_h
        if not ids:
            draw_text(screen, "Aún no hay soldados. Compra alguno con los botones de arriba.", (x, y), 13, Theme.MUTED, width=w)

    def _sidebar_plan(self, screen, x, y, w) -> None:
        sim = self.sim
        t, plan, p = sim.tree, sim.plan, sim.params
        lines: list[tuple[str, tuple[int, int, int], bool]] = [
            ("Árbol de expansión mínima T_E (Kruskal)", Theme.MST, True),
            (f"Peso = tiempo a pie · {len(t.vertices)} vértices · {len(t.edges)} aristas · peso total {t.total_weight:g}", Theme.TEXT, False),
            ("Desempate: (tiempo, id menor, id mayor, id de arista).", Theme.MUTED, False),
            (f"Aceptadas en orden: {', '.join(e.id for e in t.edges)}", Theme.TEXT, False),
            (f"Descartadas por ciclo: {', '.join(e.id for e in t.rejected) or 'ninguna'}", Theme.TEXT, False),
            ("", Theme.TEXT, False),
            (f"Selección de torres · K = {p.max_towers} · D₀ = {p.d0:g}", Theme.TOWER, True),
            ("S(p) = C(p) / (1 + D_T(B,p) / D₀)", Theme.MUTED, False),
        ]
        for s in plan.steps:
            lines.append(
                (f"{s.order}. {s.candidate}: S = {s.score:.2f} · C = {s.new_coverage:.1f} · D_T = {s.access_time:.1f} · 2.º {s.runner_up or '—'}", Theme.TEXT, False)
            )
        lines += [
            (f"Cobertura total: {plan.covered_length:.1f} / {plan.total_length:.1f} ({plan.coverage_ratio:.0%})", Theme.TEXT, False),
            (f"Parada: {stop_reason_es(plan)}", Theme.MUTED, False),
            (f"Excluidos (fuera de T_E): {', '.join(plan.excluded) or 'ninguno'}", Theme.MUTED, False),
            ("", Theme.TEXT, False),
            ("Ruta inicial del convoy (solo tiempos)", Theme.ROUTE, True),
        ]
        route = sim.initial_route
        if route:
            lines.append((f"{' → '.join(route.vertices)} · costo {route.cost:.1f} s", Theme.TEXT, False))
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
            (f"Presupuesto: disponible {b.available} · reservado {b.reserved} · gastado {b.spent} · recompensas {b.earned}", Theme.WARN, False),
            (f"Convoy: {ind['enemies_alive']}/{ind['enemies_total']} máquinas vivas · {ind['convoy_hp']:.0f} HP", Theme.CONVOY, False),
        ]
        for text, color, bold in rows:
            y += draw_text(screen, text, (x, y), 13, color, bold=bold, width=w) + 2
        for e in sim.convoy.enemies:
            pygame.draw.rect(screen, (60, 25, 25), (x + 130, y + 4, 140, 9))
            pygame.draw.rect(screen, Theme.CONVOY if e.alive else Theme.MUTED, (x + 130, y + 4, int(140 * e.hp / e.spec.max_hp), 9))
            status = f"{e.hp:.0f}/{e.spec.max_hp:.0f} HP" if e.alive else f"destruido t = {e.killed_at:.1f}"
            draw_text(screen, f"{e.id} {ENEMY_NAMES[e.kind]}", (x, y), 12)
            draw_text(screen, status, (x + 278, y), 11, Theme.MUTED)
            y += 16
        y += 8
        states = ", ".join(f"{STATE_NAMES[SoldierState(k)]}: {v}" for k, v in ind["soldier_states"].items() if v)
        y += draw_text(screen, f"Soldados: {ind['soldiers']} ({states or '—'}) · ataques: {ind['attacks']}", (x, y), 13, width=w) + 4
        bridges = ", ".join(
            f"{e.id} {BRIDGE_STATE_NAMES[e.bridge.state]} {e.bridge.resistance}/{e.bridge.max_resistance}" for e in sim.elevated.bridges()
        )
        y += draw_text(screen, f"Puentes: {bridges or 'ninguno'}", (x, y), 13, width=w) + 4
        helis = ", ".join(
            f"{h.id} {'en operación' if h.operation else 'libre'} ({h.uses_left} usos)" for h in sim.transport.helicopters.values()
        )
        y += draw_text(screen, f"Helicópteros: {helis or 'ninguno'}", (x, y), 13, width=w) + 4
        y += draw_text(screen, f"Cobertura del plan: {sim.plan.coverage_ratio:.0%}", (x, y), 13, width=w) + 4
        y += 6
        draw_text(screen, "Leyenda", (x, y), 13, Theme.MUTED, bold=True)
        legend = [
            (Theme.BASE, "base"), (Theme.TOWER, "torre elegida"), (Theme.CANDIDATE, "candidato"), (Theme.HELIPAD, "helipuerto"),
            (Theme.MST, "arista del MST"), (Theme.BRIDGE_OK, "puente"), (Theme.MAZE_COVERED, "corredor vigilado"), (Theme.ROUTE, "ruta del convoy"),
        ]
        for i, (color, name) in enumerate(legend):
            cx, cy = x + (i % 2) * 190, y + 20 + (i // 2) * 18
            pygame.draw.rect(screen, color, (cx, cy + 3, 12, 10))
            draw_text(screen, name, (cx + 18, cy), 12)

    def _draw_result(self, screen) -> None:
        sim = self.sim
        color = Theme.BAD if sim.outcome is Outcome.DEFEAT else Theme.OK
        rect = pygame.Rect(0, 0, 460, 110)
        rect.center = (self.map_rect.centerx, self.map_rect.centery)
        surf = pygame.Surface(rect.size, pygame.SRCALPHA)
        surf.fill((15, 18, 24, 235))
        screen.blit(surf, rect)
        pygame.draw.rect(screen, color, rect, 2, border_radius=6)
        title = sim.outcome.value.upper()
        label = font(26, True).render(title, True, color)
        screen.blit(label, label.get_rect(center=(rect.centerx, rect.y + 34)))
        ind = sim.indicators()
        detail = f"t = {sim.time:.1f} s · máquinas destruidas {ind['enemies_total'] - ind['enemies_alive']}/{ind['enemies_total']} · recompensas {sim.budget.earned}"
        sub = font(13).render(detail, True, Theme.TEXT)
        screen.blit(sub, sub.get_rect(center=(rect.centerx, rect.y + 74)))

    def _draw_errors(self, screen) -> None:
        overlay = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        overlay.fill((0, 0, 0, 170))
        screen.blit(overlay, (0, 0))
        rect = pygame.Rect(140, 90, WIDTH - 280, HEIGHT - 180)
        pygame.draw.rect(screen, Theme.PANEL, rect, border_radius=6)
        pygame.draw.rect(screen, Theme.BAD, rect, 2, border_radius=6)
        y = rect.y + 16
        y += draw_text(screen, f"El escenario no es válido ({len(self.errors)} errores)", (rect.x + 20, y), 20, Theme.BAD, bold=True)
        y += 8
        for err in self.errors:
            if y > rect.bottom - 50:
                draw_text(screen, "…", (rect.x + 20, y), 14)
                break
            y += draw_text(screen, f"• {err}", (rect.x + 20, y), 14, width=rect.width - 40)
        draw_text(screen, "Haz clic o pulsa una tecla para cerrar.", (rect.x + 20, rect.bottom - 30), 13, Theme.MUTED)


def main() -> None:
    App().run()
