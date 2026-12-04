"""World <-> screen transform shared by both graphs (same coordinate system)."""

from __future__ import annotations

import pygame


class Camera:
    def __init__(self, viewport: pygame.Rect, padding: int = 40) -> None:
        self.viewport = viewport
        self.padding = padding
        self.scale = 1.0
        self.min_x = self.min_y = 0.0
        self.offset_x = self.offset_y = 0.0

    def fit(self, points: list[tuple[float, float]]) -> None:
        """Uniform scale so every point fits; world y grows upwards on screen."""
        xs = [p[0] for p in points] or [0.0]
        ys = [p[1] for p in points] or [0.0]
        self.min_x, max_x = min(xs), max(xs)
        self.min_y, max_y = min(ys), max(ys)
        w = max(max_x - self.min_x, 1e-6)
        h = max(max_y - self.min_y, 1e-6)
        avail_w = self.viewport.width - 2 * self.padding
        avail_h = self.viewport.height - 2 * self.padding
        self.scale = min(avail_w / w, avail_h / h)
        self.offset_x = self.viewport.x + self.padding + (avail_w - w * self.scale) / 2
        self.offset_y = self.viewport.y + self.padding + (avail_h - h * self.scale) / 2
        self._height = h

    def to_screen(self, x: float, y: float) -> tuple[int, int]:
        sx = self.offset_x + (x - self.min_x) * self.scale
        sy = self.offset_y + (self._height - (y - self.min_y)) * self.scale
        return round(sx), round(sy)

    def length(self, world: float) -> int:
        return max(1, round(world * self.scale))
