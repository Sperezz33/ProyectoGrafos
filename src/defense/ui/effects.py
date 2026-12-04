"""Short-lived visual effects derived from what the simulation reports.

The simulation never knows about effects: each frame :meth:`Effects.sync`
reads the new attack records and log entries and turns them into tracers,
explosions, floating rewards and bridge debris. Effects live in real time
(seconds of wall clock), so they finish even while the simulation is paused.
"""

from __future__ import annotations

import math
import random
from dataclasses import dataclass, field

import pygame

from defense.simulation.engine import Simulation
from defense.ui import assets
from defense.ui.camera import Camera
from defense.ui.widgets import Theme, font


@dataclass
class _Effect:
    kind: str
    start: float
    duration: float
    a: tuple[float, float]
    b: tuple[float, float] = (0.0, 0.0)
    color: tuple[int, int, int] = Theme.CHALK
    text: str = ""
    width: int = 2
    sparks: list[tuple[float, float]] = field(default_factory=list)


class Effects:
    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.items: list[_Effect] = []
        self.seen_attacks = 0
        self.seen_entries = 0
        self.rng = random.Random(7)

    def sync(self, sim: Simulation, camera: Camera, now: float) -> None:
        convoy = camera.to_screen(*sim.convoy.position(sim.time))
        rewards: list[int] = []
        for attack in sim.attacks[self.seen_attacks :]:
            tower = sim.elevated.vertex(attack.tower_id)
            origin = camera.to_screen(tower.x, tower.y - 0.0)
            origin = (origin[0], origin[1] - 12)  # from the tower cabin
            kind = sim.soldiers[attack.soldier_id].kind.value
            jitter = (convoy[0] + self.rng.uniform(-6, 6), convoy[1] + self.rng.uniform(-6, 6))
            self.items.append(
                _Effect("tracer", now, 0.35, origin, jitter, Theme.SOLDIER[kind], width=4 if kind == "artillery" else 2)
            )
            if kind == "artillery":
                self.items.append(_Effect("blast", now, 0.45, convoy, color=Theme.SIGNAL))
            for hit in attack.hits:
                if hit.killed:
                    enemy = next(e for e in sim.convoy.enemies if e.id == hit.enemy_id)
                    spot = (convoy[0] + self.rng.uniform(-14, 14), convoy[1] + self.rng.uniform(-10, 10))
                    sparks = [(self.rng.uniform(0, 2 * math.pi), self.rng.uniform(18, 34)) for _ in range(10)]
                    self.items.append(_Effect("explosion", now, 0.7, spot, color=Theme.OXIDE, sparks=sparks))
                    rewards.append(enemy.spec.reward)
        # few kills: one label each, stacked; many at once: a single total
        if len(rewards) > 3:
            rewards = [sum(rewards)]
        for i, reward in enumerate(rewards):
            label_at = (convoy[0] + 22, convoy[1] - 18 * i)
            self.items.append(_Effect("float", now, 1.3, label_at, color=Theme.SIGNAL, text=f"+{reward}"))
        self.seen_attacks = len(sim.attacks)

        for entry in sim.entries[self.seen_entries :]:
            words = entry.message.split()
            if entry.category == "puente" and len(words) > 2 and sim.elevated.has_edge(words[2]):
                edge = sim.elevated.edge(words[2])
                a, b = sim.elevated.vertex(edge.u), sim.elevated.vertex(edge.v)
                mid = camera.to_screen((a.x + b.x) / 2, (a.y + b.y) / 2)
                if "colapsó" in entry.message:
                    sparks = [(self.rng.uniform(0, 2 * math.pi), self.rng.uniform(12, 28)) for _ in range(14)]
                    self.items.append(_Effect("debris", now, 1.0, mid, color=Theme.BRIDGE_DOWN, sparks=sparks))
                    self.items.append(_Effect("float", now, 1.6, mid, color=Theme.OXIDE, text="¡Puente caído!"))
                elif "reconstruido" in entry.message:
                    self.items.append(_Effect("ring", now, 0.9, mid, color=Theme.MINT))
                    self.items.append(_Effect("float", now, 1.4, mid, color=Theme.MINT, text="Puente listo"))
        self.seen_entries = len(sim.entries)

    def draw(self, surface: pygame.Surface, now: float, clip: pygame.Rect) -> None:
        surface.set_clip(clip)
        alive = []
        for fx in self.items:
            t = (now - fx.start) / fx.duration
            if t >= 1:
                continue
            alive.append(fx)
            getattr(self, f"_draw_{fx.kind}")(surface, fx, max(0.0, t))
        self.items = alive
        surface.set_clip(None)

    # ------------------------------------------------------------ painters
    @staticmethod
    def _draw_tracer(surface, fx: _Effect, t: float) -> None:
        # a bright head travels from tower to target, leaving a fading trail
        head = min(1.0, t * 2.2)
        tail = max(0.0, head - 0.35)
        ax, ay = fx.a
        bx, by = fx.b
        p0 = (ax + (bx - ax) * tail, ay + (by - ay) * tail)
        p1 = (ax + (bx - ax) * head, ay + (by - ay) * head)
        pygame.draw.line(surface, fx.color, p0, p1, fx.width)
        if fx.width >= 4 and head < 1.0:  # artillery: a rocket flies along the trail
            angle = math.atan2(by - ay, bx - ax)
            if assets.blit(surface, "units/rocket", p1, 16, angle + math.pi / 2):  # the image points up
                return
        pygame.draw.circle(surface, Theme.CHALK, p1, fx.width)

    @staticmethod
    def _draw_blast(surface, fx: _Effect, t: float) -> None:
        if t < 0.3:
            return
        k = (t - 0.3) / 0.7
        pygame.draw.circle(surface, fx.color, fx.a, int(6 + 26 * k), max(1, int(4 * (1 - k))))

    @staticmethod
    def _draw_explosion(surface, fx: _Effect, t: float) -> None:
        assets.blit(surface, "units/smoke", (fx.a[0], fx.a[1] - 10 * t), int(18 + 26 * t), alpha=int(200 * (1 - t)))
        if t < 0.55:
            assets.blit(surface, "units/fire", fx.a, int(14 + 16 * t), alpha=int(255 * (1 - t / 0.55)))
        r = int(4 + 18 * t)
        core = (255, int(200 - 120 * t), int(90 - 60 * t))
        if t < 0.6:
            pygame.draw.circle(surface, core, fx.a, max(2, int(12 * (1 - t))))
        pygame.draw.circle(surface, fx.color, fx.a, r, max(1, int(3 * (1 - t))))
        for angle, dist in fx.sparks:
            d = dist * t
            p = (fx.a[0] + math.cos(angle) * d, fx.a[1] + math.sin(angle) * d)
            pygame.draw.circle(surface, Theme.SIGNAL, p, max(1, int(3 * (1 - t))))

    @staticmethod
    def _draw_debris(surface, fx: _Effect, t: float) -> None:
        for angle, dist in fx.sparks:
            d = dist * t
            p = (fx.a[0] + math.cos(angle) * d, fx.a[1] + math.sin(angle) * d + 30 * t * t)
            pygame.draw.rect(surface, fx.color, (p[0], p[1], 3, 3))

    @staticmethod
    def _draw_ring(surface, fx: _Effect, t: float) -> None:
        pygame.draw.circle(surface, fx.color, fx.a, int(6 + 24 * t), max(1, int(3 * (1 - t))))

    @staticmethod
    def _draw_float(surface, fx: _Effect, t: float) -> None:
        label = font(16, True).render(fx.text, True, fx.color)
        shade = font(16, True).render(fx.text, True, Theme.PANEL)
        x, y = fx.a[0], fx.a[1] - 16 - 30 * t
        label.set_alpha(int(255 * (1 - t * t)))
        shade.set_alpha(int(200 * (1 - t * t)))
        rect = label.get_rect(center=(x, y))
        surface.blit(shade, rect.move(1, 1))
        surface.blit(label, rect)
