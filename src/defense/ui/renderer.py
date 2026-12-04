"""Draws both graphs, the planning overlays and every moving unit."""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pygame

from defense.core.models import BridgeState, PositionKind, TransportMode
from defense.simulation.engine import Simulation
from defense.simulation.entities import SoldierState
from defense.ui.camera import Camera
from defense.ui.widgets import Theme, draw_text, font


@dataclass
class ViewOptions:
    mst: bool = True
    coverage: bool = True
    danger: bool = False
    convoy_route: bool = True
    labels: bool = True


@dataclass
class Highlights:
    """Transient things the app wants emphasised on the map."""

    query_edges: set[str] = field(default_factory=set)
    query_vertices: list[str] = field(default_factory=list)
    selected_soldiers: set[str] = field(default_factory=set)
    hovered_vertex: str | None = None
    hovered_edge: str | None = None


def _segment_distance(p, a, b) -> float:
    (px, py), (ax, ay), (bx, by) = p, a, b
    dx, dy = bx - ax, by - ay
    if dx == dy == 0:
        return math.hypot(px - ax, py - ay)
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _dashed(surface, color, a, b, width=2, dash=8) -> None:
    length = math.dist(a, b)
    if length == 0:
        return
    steps = max(1, int(length // dash))
    for i in range(0, steps, 2):
        t0, t1 = i / steps, min(1.0, (i + 1) / steps)
        p0 = (a[0] + (b[0] - a[0]) * t0, a[1] + (b[1] - a[1]) * t0)
        p1 = (a[0] + (b[0] - a[0]) * t1, a[1] + (b[1] - a[1]) * t1)
        pygame.draw.line(surface, color, p0, p1, width)


class MapRenderer:
    def __init__(self, camera: Camera) -> None:
        self.camera = camera

    # ----------------------------------------------------------- hit tests
    def vertex_at(self, sim: Simulation, pos: tuple[int, int], radius: int = 13) -> str | None:
        best, best_d = None, radius
        for p in sim.elevated.vertices():
            d = math.dist(pos, self.camera.to_screen(p.x, p.y))
            if d <= best_d:
                best, best_d = p.id, d
        return best

    def edge_at(self, sim: Simulation, pos: tuple[int, int], tolerance: int = 6) -> str | None:
        best, best_d = None, tolerance
        for e in sim.elevated.edges():
            a, b = sim.elevated.vertex(e.u), sim.elevated.vertex(e.v)
            d = _segment_distance(pos, self.camera.to_screen(a.x, a.y), self.camera.to_screen(b.x, b.y))
            if d <= best_d:
                best, best_d = e.id, d
        return best

    def corridor_at(self, sim: Simulation, pos: tuple[int, int], tolerance: int = 6) -> str | None:
        best, best_d = None, tolerance
        for c in sim.maze.edges():
            a, b = sim.maze.vertex(c.u), sim.maze.vertex(c.v)
            d = _segment_distance(pos, self.camera.to_screen(a.x, a.y), self.camera.to_screen(b.x, b.y))
            if d <= best_d:
                best, best_d = c.id, d
        return best

    # ---------------------------------------------------------------- draw
    def draw(self, surface: pygame.Surface, sim: Simulation, view: ViewOptions, hl: Highlights) -> None:
        surface.set_clip(self.camera.viewport)
        self._maze(surface, sim, view)
        if view.coverage:
            self._watch_circles(surface, sim)
        self._elevated_edges(surface, sim, view, hl)
        self._elevated_vertices(surface, sim, view, hl)
        self._convoy(surface, sim)
        self._helicopters(surface, sim)
        self._soldiers(surface, sim, hl)
        surface.set_clip(None)

    def _maze(self, surface, sim: Simulation, view: ViewOptions) -> None:
        cam = self.camera
        covered = sim.plan.covered
        max_w = max((d.weight / d.travel_time for d in sim.last_danger.values()), default=1.0)
        for c in sim.maze.edges():
            a, b = sim.maze.vertex(c.u), sim.maze.vertex(c.v)
            color = Theme.MAZE_COVERED if (view.coverage and c.id in covered) else Theme.MAZE_EDGE
            if view.danger:
                ratio = sim.last_danger[c.id].weight / sim.last_danger[c.id].travel_time
                heat = 0.0 if max_w <= 1 else (ratio - 1) / (max_w - 1)
                color = (int(70 + 185 * heat), int(90 - 40 * heat), int(120 - 80 * heat))
            pygame.draw.line(surface, color, cam.to_screen(a.x, a.y), cam.to_screen(b.x, b.y), 7)

        if view.convoy_route and sim.convoy.decisions and not sim.convoy.destroyed:
            path = sim.convoy.decisions[-1].planned_path
            pts = [cam.to_screen(sim.maze.vertex(v).x, sim.maze.vertex(v).y) for v in path]
            if len(pts) > 1:
                pygame.draw.lines(surface, Theme.ROUTE, False, pts, 2)
        elif view.convoy_route and sim.initial_route and not sim.convoy.decisions:
            pts = [cam.to_screen(sim.maze.vertex(v).x, sim.maze.vertex(v).y) for v in sim.initial_route.vertices]
            for a, b in zip(pts, pts[1:]):
                _dashed(surface, Theme.ROUTE, a, b, 2)

        for v in sim.maze.vertices():
            p = cam.to_screen(v.x, v.y)
            if v.id == sim.maze.entrance:
                pygame.draw.circle(surface, Theme.OK, p, 9)
                draw_text(surface, "ENTRADA", (p[0] - 24, p[1] + 10), 11, Theme.OK, bold=True)
            elif v.id == sim.maze.exit:
                pygame.draw.circle(surface, Theme.BAD, p, 9)
                draw_text(surface, "SALIDA", (p[0] - 19, p[1] + 10), 11, Theme.BAD, bold=True)
            else:
                pygame.draw.circle(surface, Theme.MAZE_VERTEX, p, 4)

    def _watch_circles(self, surface, sim: Simulation) -> None:
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        for tid in sim.towers:
            p = sim.elevated.vertex(tid)
            center = self.camera.to_screen(p.x, p.y)
            r = self.camera.length(p.watch_radius)
            pygame.draw.circle(overlay, (250, 210, 110, 22), center, r)
            pygame.draw.circle(overlay, (250, 210, 110, 70), center, r, 1)
        surface.blit(overlay, (0, 0))

    def _elevated_edges(self, surface, sim: Simulation, view: ViewOptions, hl: Highlights) -> None:
        cam = self.camera
        mst = sim.tree.edge_ids()
        for e in sim.elevated.edges():
            a, b = sim.elevated.vertex(e.u), sim.elevated.vertex(e.v)
            pa, pb = cam.to_screen(a.x, a.y), cam.to_screen(b.x, b.y)
            if e.is_bridge:
                state = e.bridge.state
                color = {
                    BridgeState.ENABLED: Theme.BRIDGE_OK,
                    BridgeState.DESTROYED: Theme.BRIDGE_DOWN,
                    BridgeState.REBUILDING: Theme.BRIDGE_REBUILD,
                }[state]
                if state is BridgeState.ENABLED:
                    pygame.draw.line(surface, color, pa, pb, 5)
                else:
                    _dashed(surface, color, pa, pb, 4, 6)
                mid = ((pa[0] + pb[0]) // 2, (pa[1] + pb[1]) // 2)
                label = f"{e.id} {e.bridge.resistance}/{e.bridge.max_resistance}"
                draw_text(surface, label, (mid[0] + 6, mid[1] - 16), 11, color, bold=True)
            elif not e.allows(TransportMode.FOOT):
                _dashed(surface, Theme.ROAD_MOTO, pa, pb, 2)
            else:
                pygame.draw.line(surface, Theme.ROAD, pa, pb, 2 if e.allows(TransportMode.MOTO) else 1)
            if view.mst and e.id in mst:
                pygame.draw.line(surface, Theme.MST, pa, pb, 2)
            if e.id in hl.query_edges:
                pygame.draw.line(surface, Theme.QUERY, pa, pb, 4)
            if e.id == hl.hovered_edge:
                pygame.draw.line(surface, Theme.TEXT, pa, pb, 1)

    def _elevated_vertices(self, surface, sim: Simulation, view: ViewOptions, hl: Highlights) -> None:
        cam = self.camera
        for p in sim.elevated.vertices():
            c = cam.to_screen(p.x, p.y)
            if p.kind is PositionKind.BASE:
                rect = pygame.Rect(0, 0, 18, 18)
                rect.center = c
                pygame.draw.rect(surface, Theme.BASE, rect, border_radius=3)
            elif p.kind is PositionKind.HELIPAD:
                pygame.draw.circle(surface, Theme.HELIPAD, c, 9, 2)
                draw_text(surface, "H", (c[0] - 4, c[1] - 9), 12, Theme.HELIPAD, bold=True)
            elif p.is_candidate:
                tower = sim.towers.get(p.id)
                pts = [(c[0], c[1] - 10), (c[0] + 10, c[1]), (c[0], c[1] + 10), (c[0] - 10, c[1])]
                if tower:
                    pygame.draw.polygon(surface, Theme.TOWER, pts)
                    occ = f"{len(tower.occupants)}/{tower.capacity}" + (f" +{tower.reserved}r" if tower.reserved else "")
                    draw_text(surface, occ, (c[0] + 12, c[1] + 2), 11, Theme.TOWER)
                else:
                    pygame.draw.polygon(surface, Theme.CANDIDATE, pts, 2)
            else:
                pygame.draw.circle(surface, Theme.ROAD, c, 5)
            if p.id in hl.query_vertices:
                pygame.draw.circle(surface, Theme.QUERY, c, 14, 2)
            if p.id == hl.hovered_vertex:
                pygame.draw.circle(surface, Theme.TEXT, c, 15, 1)
            if view.labels:
                draw_text(surface, p.id, (c[0] + 11, c[1] - 18), 12, Theme.TEXT, bold=True)

    def _convoy(self, surface, sim: Simulation) -> None:
        alive = sim.convoy.alive()
        if not alive:
            return
        x, y = sim.convoy.position(sim.time)
        c = self.camera.to_screen(x, y)
        pygame.draw.circle(surface, Theme.CONVOY, c, 12)
        pygame.draw.circle(surface, (255, 220, 220), c, 12, 2)
        label = font(12, True).render(str(len(alive)), True, (255, 255, 255))
        surface.blit(label, label.get_rect(center=c))
        hp = sum(e.hp for e in alive)
        total = sum(e.spec.max_hp for e in sim.convoy.enemies)
        bar = pygame.Rect(c[0] - 18, c[1] - 22, 36, 4)
        pygame.draw.rect(surface, (60, 20, 20), bar)
        pygame.draw.rect(surface, Theme.CONVOY, (bar.x, bar.y, int(bar.width * hp / total), bar.height))

    def _helicopters(self, surface, sim: Simulation) -> None:
        for heli in sim.transport.helicopters.values():
            x, y = sim.transport.heli_position(heli.id)
            c = self.camera.to_screen(x, y)
            if heli.operation is None:
                continue
            pts = [(c[0], c[1] - 9), (c[0] + 8, c[1] + 7), (c[0] - 8, c[1] + 7)]
            pygame.draw.polygon(surface, Theme.HELIPAD, pts)
            draw_text(surface, heli.id, (c[0] + 9, c[1] - 4), 11, Theme.HELIPAD)

    def _soldiers(self, surface, sim: Simulation, hl: Highlights) -> None:
        buckets: dict[tuple[int, int], int] = {}
        for sid in sorted(sim.soldiers):
            s = sim.soldiers[sid]
            base = self.camera.to_screen(*sim.soldier_position(sid))
            n = buckets.get(base, 0)
            buckets[base] = n + 1
            angle = n * 2.1
            c = (base[0] + int(math.cos(angle) * (6 + 2 * n)), base[1] + 14 + int(math.sin(angle) * 4))
            color = Theme.SOLDIER[s.kind.value]
            if s.state is SoldierState.BLOCKED:
                pygame.draw.circle(surface, Theme.BAD, c, 7, 2)
            if s.state is SoldierState.REBUILDING:
                pygame.draw.circle(surface, Theme.BRIDGE_REBUILD, c, 7, 2)
            pygame.draw.circle(surface, color, c, 4)
            if sid in hl.selected_soldiers:
                pygame.draw.circle(surface, Theme.ACCENT, c, 7, 2)
