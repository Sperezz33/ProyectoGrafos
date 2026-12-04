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

import time

import pygame

from defense.core.models import SoldierKind
from defense.scenario import ScenarioError, load_scenario
from defense.simulation.engine import SOLDIER_NAMES, Outcome, Phase, Simulation
from defense.ui import sprites
from defense.ui.camera import Camera
from defense.ui.effects import Effects
from defense.ui.renderer import Highlights, MapRenderer, ViewOptions
from defense.ui.widgets import Button, Theme, draw_text, font
from defense.ui.config import (
    BUY_KEYS,
    BUY_LABELS,
    FPS,
    HEIGHT,
    HUD_H,
    LOG_H,
    MODE_ICONS,
    MODE_KEYS,
    MODE_KEY_LABELS,
    Mode,
    SIDEBAR_W,
    SPEEDS,
    Tab,
    WIDTH,
)
from defense.ui.inspector import InspectorMixin
from defense.ui.panels import PanelsMixin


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


class App(InspectorMixin, PanelsMixin):
    def __init__(self) -> None:
        pygame.init()
        pygame.display.set_caption("La derrota del dictador General P. Tardo")
        # Everything is drawn on a fixed 1360 x 820 canvas; the window can be
        # smaller (1366 x 768 laptops, projectors) or resized, and the canvas is
        # scaled into it keeping its proportions. Mouse positions are mapped back.
        self.window = pygame.display.set_mode(self._initial_window_size(), pygame.RESIZABLE)
        self.screen = pygame.Surface((WIDTH, HEIGHT))
        self.view_rect = pygame.Rect(0, 0, WIDTH, HEIGHT)  # where the canvas lands in the window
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

    # ============================================================ window
    @staticmethod
    def _initial_window_size() -> tuple[int, int]:
        """Full size when it fits; otherwise the largest proportional size that does."""
        try:
            desk_w, desk_h = pygame.display.get_desktop_sizes()[0]
        except (pygame.error, IndexError):
            return WIDTH, HEIGHT
        room_w, room_h = desk_w - 16, desk_h - 80  # window borders, title bar and taskbar
        scale = min(1.0, room_w / WIDTH, room_h / HEIGHT)
        return max(640, int(WIDTH * scale)), max(386, int(HEIGHT * scale))

    def _present(self) -> None:
        """Copy the canvas to the window, scaled and centred if the sizes differ."""
        self.window = pygame.display.get_surface()
        win_w, win_h = self.window.get_size()
        if (win_w, win_h) == (WIDTH, HEIGHT):
            self.view_rect = pygame.Rect(0, 0, WIDTH, HEIGHT)
            self.window.blit(self.screen, (0, 0))
            return
        scale = min(win_w / WIDTH, win_h / HEIGHT)
        size = (max(1, int(WIDTH * scale)), max(1, int(HEIGHT * scale)))
        self.view_rect = pygame.Rect((0, 0), size)
        self.view_rect.center = (win_w // 2, win_h // 2)
        self.window.fill(Theme.PANEL)
        self.window.blit(pygame.transform.smoothscale(self.screen, size), self.view_rect)

    def _to_canvas(self, pos: tuple[int, int]) -> tuple[int, int]:
        """Window pixel -> canvas pixel."""
        r = self.view_rect
        return (int((pos[0] - r.x) * WIDTH / r.width), int((pos[1] - r.y) * HEIGHT / r.height))

    def _mouse(self) -> tuple[int, int]:
        return self._to_canvas(pygame.mouse.get_pos())

    # ================================================================ loop
    def run(self) -> None:
        while self.running:
            real_dt = self.clock.tick(FPS) / 1000.0
            self._layout()
            for event in pygame.event.get():
                if hasattr(event, "pos"):
                    event = pygame.event.Event(event.type, {**event.dict, "pos": self._to_canvas(event.pos)})
                self._handle(event)
            self._advance(real_dt)
            self._draw()
            self._present()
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
        self._say(f"Escenario '{scenario.name}' listo. Recluta soldados, envíalos a las torres y pulsa el botón amarillo o Espacio.{warn}", Theme.OK)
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

    # ======================================================== valid targets
    # ========================================================= map clicks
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
            mouse = self._mouse()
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
        mouse = self._mouse()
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


def main() -> None:
    App().run()
