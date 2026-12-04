"""Draws both graphs, the planning overlays and every moving unit.

The map reads as a cyanotype plan: a survey grid labelled in world units (both
graphs share it), the machine maze as recessed tunnels and the human network
as chalk lines drawn on top.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import pygame

from defense.core.models import BridgeState, PositionKind, TransportMode
from defense.simulation.engine import Simulation
from defense.simulation.entities import SoldierState
from defense.ui.camera import Camera
from defense.ui.widgets import Theme, draw_text, font

GRID_STEP = 20  # world units between survey lines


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


def _offset(a, b, d):
    """Segment a-b shifted ``d`` pixels along its normal."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = math.hypot(dx, dy) or 1.0
    ox, oy = -dy / n * d, dx / n * d
    return (a[0] + ox, a[1] + oy), (b[0] + ox, b[1] + oy)


def _mix(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))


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

    def corridor_at(self, sim: Simulation, pos: tuple[int, int], tolerance: int = 8) -> str | None:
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
        surface.fill(Theme.PLAN, self.camera.viewport)
        self._grid(surface)
        self._maze(surface, sim, view)
        if view.coverage:
            self._watch_circles(surface, sim)
        self._elevated_edges(surface, sim, view, hl)
        self._elevated_vertices(surface, sim, view, hl)
        self._convoy(surface, sim)
        self._helicopters(surface, sim)
        self._soldiers(surface, sim, hl)
        surface.set_clip(None)

    def _grid(self, surface) -> None:
        """Survey grid in world units: both graphs share this coordinate system."""
        cam, vp = self.camera, self.camera.viewport
        x0, y_top = cam.to_world(vp.left, vp.top)
        x1, y_bottom = cam.to_world(vp.right, vp.bottom)
        fnt = font(11)
        gx = math.floor(x0 / GRID_STEP) * GRID_STEP
        while gx <= x1:
            sx, _ = cam.to_screen(gx, 0)
            pygame.draw.line(surface, Theme.RULE, (sx, vp.top), (sx, vp.bottom), 1)
            surface.blit(fnt.render(f"{gx:g}", True, Theme.GRID_TEXT), (sx + 3, vp.bottom - 16))
            gx += GRID_STEP
        gy = math.floor(y_bottom / GRID_STEP) * GRID_STEP
        while gy <= y_top:
            _, sy = cam.to_screen(0, gy)
            pygame.draw.line(surface, Theme.RULE, (vp.left, sy), (vp.right, sy), 1)
            surface.blit(fnt.render(f"{gy:g}", True, Theme.GRID_TEXT), (vp.left + 4, sy + 2))
            gy += GRID_STEP

    def _maze(self, surface, sim: Simulation, view: ViewOptions) -> None:
        cam = self.camera
        covered = sim.plan.covered
        ratios = {cid: d.weight / d.travel_time for cid, d in sim.last_danger.items()}
        max_ratio = max(ratios.values(), default=1.0)
        segments = []
        for c in sim.maze.edges():
            a, b = sim.maze.vertex(c.u), sim.maze.vertex(c.v)
            segments.append((c, cam.to_screen(a.x, a.y), cam.to_screen(b.x, b.y)))

        # tunnel walls first, so crossings merge into one recessed network
        for _, pa, pb in segments:
            pygame.draw.line(surface, Theme.TUNNEL, pa, pb, 18)
        for v in sim.maze.vertices():
            pygame.draw.circle(surface, Theme.TUNNEL, cam.to_screen(v.x, v.y), 9)
        for c, pa, pb in segments:
            if view.danger and max_ratio > 1:
                heat = (ratios[c.id] - 1) / (max_ratio - 1)
                pygame.draw.line(surface, _mix(Theme.TUNNEL_CORE, Theme.OXIDE, heat), pa, pb, 2 + int(5 * heat))
            elif view.coverage and c.id in covered:
                pygame.draw.line(surface, Theme.TUNNEL_WATCHED, pa, pb, 12)
                _dashed(surface, Theme.SIGNAL, pa, pb, 1, 5)
            else:
                pygame.draw.line(surface, Theme.TUNNEL_CORE, pa, pb, 2)

        if view.convoy_route and not sim.convoy.destroyed:
            if sim.convoy.decisions:
                path, dashed = sim.convoy.decisions[-1].planned_path, False
            else:
                path, dashed = (sim.initial_route.vertices if sim.initial_route else ()), True
            pts = [cam.to_screen(sim.maze.vertex(v).x, sim.maze.vertex(v).y) for v in path]
            for a, b in zip(pts, pts[1:]):
                if dashed:
                    _dashed(surface, Theme.ROUTE, a, b, 2, 7)
                else:
                    pygame.draw.line(surface, Theme.ROUTE, a, b, 2)

        for v in sim.maze.vertices():
            p = cam.to_screen(v.x, v.y)
            if v.id in (sim.maze.entrance, sim.maze.exit):
                color = Theme.MINT if v.id == sim.maze.entrance else Theme.OXIDE
                name = "Entrada" if v.id == sim.maze.entrance else "Salida"
                pygame.draw.circle(surface, Theme.PLAN, p, 9)
                pygame.draw.circle(surface, color, p, 9, 3)
                label = font(13, True).render(name, True, color)
                surface.blit(label, label.get_rect(midtop=(p[0], p[1] + 12)))
            else:
                pygame.draw.circle(surface, Theme.TUNNEL_CORE, p, 3)

    def _watch_circles(self, surface, sim: Simulation) -> None:
        overlay = pygame.Surface(surface.get_size(), pygame.SRCALPHA)
        for tid in sim.towers:
            p = sim.elevated.vertex(tid)
            center = self.camera.to_screen(p.x, p.y)
            r = self.camera.length(p.watch_radius)
            pygame.draw.circle(overlay, (*Theme.SIGNAL, 14), center, r)
            pygame.draw.circle(overlay, (*Theme.SIGNAL, 60), center, r, 1)
        surface.blit(overlay, (0, 0))

    def _elevated_edges(self, surface, sim: Simulation, view: ViewOptions, hl: Highlights) -> None:
        cam = self.camera
        mst = sim.tree.edge_ids() if view.mst else set()
        for e in sim.elevated.edges():
            a, b = sim.elevated.vertex(e.u), sim.elevated.vertex(e.v)
            pa, pb = cam.to_screen(a.x, a.y), cam.to_screen(b.x, b.y)
            if e.id in hl.query_edges:
                pygame.draw.line(surface, Theme.QUERY, pa, pb, 6)
            if e.is_bridge:
                self._bridge(surface, e, pa, pb, e.id in mst)
                continue
            color = Theme.MST if e.id in mst else Theme.ROAD
            if not e.allows(TransportMode.FOOT):
                _dashed(surface, Theme.ROAD_MOTO, pa, pb, 2, 6)
            else:
                pygame.draw.line(surface, color, pa, pb, 3 if e.id in mst else (2 if e.allows(TransportMode.MOTO) else 1))
            if e.id == hl.hovered_edge:
                pygame.draw.line(surface, Theme.QUERY, pa, pb, 1)

    def _bridge(self, surface, e, pa, pb, in_mst: bool) -> None:
        """Bridges are drawn as two parallel rails, coloured by state."""
        state = e.bridge.state
        color = {
            BridgeState.ENABLED: Theme.BRIDGE_OK,
            BridgeState.DESTROYED: Theme.BRIDGE_DOWN,
            BridgeState.REBUILDING: Theme.BRIDGE_REBUILD,
        }[state]
        for side in (-3, 3):
            a, b = _offset(pa, pb, side)
            if state is BridgeState.ENABLED:
                pygame.draw.line(surface, color, a, b, 2)
            else:
                _dashed(surface, color, a, b, 2, 6)
        if in_mst:
            pygame.draw.line(surface, Theme.MST, pa, pb, 1)
        mid = ((pa[0] + pb[0]) // 2, (pa[1] + pb[1]) // 2)
        text = f"{e.id}  {e.bridge.resistance}/{e.bridge.max_resistance}"
        label = font(12, True).render(text, True, color)
        box = label.get_rect(midleft=(mid[0] + 9, mid[1]))
        pygame.draw.rect(surface, Theme.PLAN, box.inflate(6, 2))
        surface.blit(label, box)

    def _elevated_vertices(self, surface, sim: Simulation, view: ViewOptions, hl: Highlights) -> None:
        cam = self.camera
        for p in sim.elevated.vertices():
            c = cam.to_screen(p.x, p.y)
            if p.id in hl.query_vertices:
                pygame.draw.circle(surface, Theme.QUERY, c, 15, 2)
            if p.kind is PositionKind.BASE:
                rect = pygame.Rect(0, 0, 18, 18)
                rect.center = c
                pygame.draw.rect(surface, Theme.BASE, rect)
                pygame.draw.rect(surface, Theme.PLAN, rect.inflate(-8, -8))
            elif p.kind is PositionKind.HELIPAD:
                pygame.draw.circle(surface, Theme.PLAN, c, 10)
                pygame.draw.circle(surface, Theme.HELIPAD, c, 10, 2)
                h = font(12, True).render("H", True, Theme.HELIPAD)
                surface.blit(h, h.get_rect(center=c))
            elif p.is_candidate:
                tower = sim.towers.get(p.id)
                pts = [(c[0], c[1] - 11), (c[0] + 11, c[1]), (c[0], c[1] + 11), (c[0] - 11, c[1])]
                if tower:
                    pygame.draw.polygon(surface, Theme.TOWER, pts)
                    self._occupancy(surface, tower, (c[0] - 12, c[1] + 15))
                else:
                    pygame.draw.polygon(surface, Theme.PLAN, pts)
                    pygame.draw.polygon(surface, Theme.CANDIDATE, pts, 2)
            else:
                pygame.draw.circle(surface, Theme.ROAD, c, 4)
            if p.id == hl.hovered_vertex:
                pygame.draw.circle(surface, Theme.QUERY, c, 16, 1)
            if view.labels:
                draw_text(surface, p.id, (c[0] + 13, c[1] - 20), 13, Theme.CHALK, bold=True)

    @staticmethod
    def _occupancy(surface, tower, origin) -> None:
        """One pip per slot: filled = occupant, outlined amber = reservation, dim = free."""
        x, y = origin
        for i in range(tower.capacity):
            rect = pygame.Rect(x + i * 9, y, 7, 7)
            if i < len(tower.occupants):
                pygame.draw.rect(surface, Theme.SIGNAL, rect)
            elif i < len(tower.occupants) + tower.reserved:
                pygame.draw.rect(surface, Theme.SIGNAL, rect, 1)
            else:
                pygame.draw.rect(surface, Theme.RULE, rect, 1)

    def _convoy(self, surface, sim: Simulation) -> None:
        alive = sim.convoy.alive()
        if not alive:
            return
        x, y = sim.convoy.position(sim.time)
        cx, cy = self.camera.to_screen(x, y)
        hexagon = [(cx + 14 * math.cos(math.pi / 3 * i), cy + 14 * math.sin(math.pi / 3 * i)) for i in range(6)]
        pygame.draw.polygon(surface, Theme.CONVOY, hexagon)
        pygame.draw.polygon(surface, Theme.PANEL, hexagon, 2)
        label = font(13, True).render(str(len(alive)), True, Theme.CHALK)
        surface.blit(label, label.get_rect(center=(cx, cy)))
        hp = sum(e.hp for e in alive)
        total = sum(e.spec.max_hp for e in sim.convoy.enemies)
        bar = pygame.Rect(cx - 20, cy - 24, 40, 4)
        pygame.draw.rect(surface, Theme.TUNNEL, bar)
        pygame.draw.rect(surface, Theme.CONVOY, (bar.x, bar.y, int(bar.width * hp / total), bar.height))

    def _helicopters(self, surface, sim: Simulation) -> None:
        for heli in sim.transport.helicopters.values():
            if heli.operation is None:
                continue
            c = self.camera.to_screen(*sim.transport.heli_position(heli.id))
            pygame.draw.circle(surface, Theme.PANEL, c, 9)
            pygame.draw.line(surface, Theme.CHALK, (c[0] - 11, c[1] - 6), (c[0] + 11, c[1] + 6), 2)
            pygame.draw.line(surface, Theme.CHALK, (c[0] - 11, c[1] + 6), (c[0] + 11, c[1] - 6), 2)
            pygame.draw.circle(surface, Theme.CHALK, c, 4)
            draw_text(surface, heli.id, (c[0] + 12, c[1] + 2), 12, Theme.CHALK)

    def _soldiers(self, surface, sim: Simulation, hl: Highlights) -> None:
        buckets: dict[tuple[int, int], int] = {}
        for sid in sorted(sim.soldiers):
            s = sim.soldiers[sid]
            base = self.camera.to_screen(*sim.soldier_position(sid))
            n = buckets.get(base, 0)
            buckets[base] = n + 1
            c = (base[0] - 10 + 8 * (n % 4), base[1] - 26 - 8 * (n // 4)) if s.state is SoldierState.STATIONED else (
                base[0] + int(math.cos(n * 2.1) * (7 + 2 * n)),
                base[1] + 15 + int(math.sin(n * 2.1) * 4),
            )
            if s.state is SoldierState.BLOCKED:
                pygame.draw.circle(surface, Theme.OXIDE, c, 7, 2)
            elif s.state is SoldierState.REBUILDING:
                pygame.draw.circle(surface, Theme.BRIDGE_REBUILD, c, 7, 2)
            pygame.draw.circle(surface, Theme.PANEL, c, 5)
            pygame.draw.circle(surface, Theme.SOLDIER[s.kind.value], c, 4)
            if sid in hl.selected_soldiers:
                pygame.draw.circle(surface, Theme.QUERY, c, 8, 2)
