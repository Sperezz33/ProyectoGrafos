"""Drawing of the HUD, sidebar tabs, log, toasts, overlays and the welcome screen."""

from __future__ import annotations

import math
import time

import pygame

from defense.simulation.engine import (
    BRIDGE_STATE_NAMES,
    ENEMY_NAMES,
    SOLDIER_NAMES,
    Outcome,
    Phase,
    stop_reason_es,
)
from defense.simulation.entities import SoldierState
from defense.ui import sprites
from defense.ui.widgets import Theme, draw_text, font, wrap
from defense.ui.config import (
    CATEGORY_COLORS,
    HEIGHT,
    HUD_H,
    MODE_ICONS,
    Mode,
    SIDEBAR_W,
    STATE_COLORS,
    STATE_NAMES,
    TOAST_SECONDS,
    Tab,
    WIDTH,
)


class PanelsMixin:
    """Part of :class:`defense.ui.app.App`: every panel around the map (read-only views of the state)."""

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
