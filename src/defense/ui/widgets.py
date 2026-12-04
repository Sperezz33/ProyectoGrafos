"""Small hand-made Pygame widgets: theme, cached fonts, text wrapping, buttons."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pygame


class Theme:
    BG = (17, 20, 26)
    PANEL = (26, 30, 38)
    PANEL_ALT = (32, 37, 47)
    BORDER = (52, 59, 73)
    TEXT = (225, 229, 236)
    MUTED = (140, 149, 165)
    ACCENT = (86, 156, 255)
    OK = (92, 200, 130)
    WARN = (240, 180, 70)
    BAD = (235, 90, 90)

    # map
    MAZE_EDGE = (62, 84, 112)
    MAZE_COVERED = (70, 130, 170)
    MAZE_VERTEX = (110, 140, 175)
    ROAD = (150, 120, 85)
    ROAD_MOTO = (110, 95, 75)
    MST = (110, 220, 120)
    BRIDGE_OK = (235, 205, 90)
    BRIDGE_DOWN = (235, 80, 80)
    BRIDGE_REBUILD = (240, 150, 60)
    CANDIDATE = (180, 160, 120)
    TOWER = (250, 210, 110)
    BASE = (120, 200, 255)
    HELIPAD = (200, 150, 255)
    CONVOY = (240, 70, 70)
    ROUTE = (255, 120, 90)
    QUERY = (80, 230, 230)
    SOLDIER = {"infantry": (120, 220, 120), "sniper": (120, 190, 255), "artillery": (255, 170, 80)}


_FONTS: dict[tuple[int, bool], pygame.font.Font] = {}


def font(size: int = 14, bold: bool = False) -> pygame.font.Font:
    key = (size, bold)
    if key not in _FONTS:
        _FONTS[key] = pygame.font.SysFont("segoeui,arial,dejavusans", size, bold=bold)
    return _FONTS[key]


def wrap(text: str, fnt: pygame.font.Font, width: int) -> list[str]:
    lines: list[str] = []
    for paragraph in text.split("\n"):
        words = paragraph.split(" ")
        current = ""
        for word in words:
            trial = f"{current} {word}".strip()
            if fnt.size(trial)[0] <= width or not current:
                current = trial
            else:
                lines.append(current)
                current = word
        lines.append(current)
    return lines


def draw_text(
    surface: pygame.Surface,
    text: str,
    pos: tuple[int, int],
    size: int = 14,
    color=Theme.TEXT,
    bold: bool = False,
    width: int | None = None,
    line_gap: int = 2,
) -> int:
    """Draw (optionally wrapped) text; returns the height used."""
    fnt = font(size, bold)
    lines = wrap(text, fnt, width) if width else [text]
    x, y = pos
    for line in lines:
        surface.blit(fnt.render(line, True, color), (x, y))
        y += fnt.get_linesize() + line_gap
    return y - pos[1]


@dataclass
class Button:
    rect: pygame.Rect
    label: str
    on_click: Callable[[], None]
    enabled: Callable[[], bool] = lambda: True
    active: Callable[[], bool] = lambda: False
    tooltip: str = ""
    size: int = 14

    def draw(self, surface: pygame.Surface, mouse: tuple[int, int]) -> None:
        enabled = self.enabled()
        hovered = enabled and self.rect.collidepoint(mouse)
        if self.active():
            bg, fg = Theme.ACCENT, (10, 14, 20)
        elif hovered:
            bg, fg = (58, 66, 82), Theme.TEXT
        else:
            bg, fg = Theme.PANEL_ALT, Theme.TEXT if enabled else Theme.MUTED
        pygame.draw.rect(surface, bg, self.rect, border_radius=5)
        pygame.draw.rect(surface, Theme.BORDER, self.rect, 1, border_radius=5)
        fnt = font(self.size)
        label = fnt.render(self.label, True, fg)
        surface.blit(label, label.get_rect(center=self.rect.center))

    def handle(self, event: pygame.event.Event) -> bool:
        if (
            event.type == pygame.MOUSEBUTTONDOWN
            and event.button == 1
            and self.rect.collidepoint(event.pos)
            and self.enabled()
        ):
            self.on_click()
            return True
        return False
