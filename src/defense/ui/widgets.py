"""Small hand-made Pygame widgets: theme, cached fonts, text wrapping, buttons.

Visual direction: a cyanotype engineering plan. Prussian-blue paper, the human
network drawn in chalk, the machine maze as recessed tunnels underneath, signal
amber for what the resistance owns and oxide red for the machines.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

import pygame


class Theme:
    # ground
    PLAN = (18, 63, 102)  # Prussian blue paper of the map
    PANEL = (12, 44, 74)  # deeper blue for chrome
    PANEL_ALT = (17, 55, 90)
    RULE = (43, 95, 136)  # panel separators and survey grid
    GRID_TEXT = (88, 136, 172)

    # ink
    CHALK = (238, 243, 240)
    CHALK_DIM = (159, 184, 201)
    SIGNAL = (245, 197, 66)  # resistance: towers, budget, bridges
    OXIDE = (232, 87, 58)  # machines, convoy, danger
    MINT = (127, 224, 194)  # MST and confirmations

    # aliases used across the UI
    BG = PANEL
    BORDER = RULE
    TEXT = CHALK
    MUTED = CHALK_DIM
    ACCENT = CHALK
    OK = MINT
    WARN = SIGNAL
    BAD = OXIDE

    # map
    TUNNEL = (9, 37, 63)
    TUNNEL_CORE = (30, 84, 125)
    TUNNEL_WATCHED = (24, 70, 100)
    ROAD = CHALK
    ROAD_MOTO = CHALK_DIM
    MST = MINT
    BRIDGE_OK = SIGNAL
    BRIDGE_DOWN = OXIDE
    BRIDGE_REBUILD = (240, 150, 60)
    CANDIDATE = CHALK_DIM
    TOWER = SIGNAL
    BASE = CHALK
    HELIPAD = CHALK
    CONVOY = OXIDE
    ROUTE = OXIDE
    QUERY = (120, 214, 255)
    SOLDIER = {"infantry": (166, 227, 122), "sniper": (201, 184, 255), "artillery": (255, 159, 67)}


FONT_FAMILY = "bahnschrift,segoeui,arial,dejavusans"

# Bahnschrift has no glyph for these characters; draw a close equivalent instead.
_GLYPH_FALLBACK = str.maketrans({"→": "›", "₀": "0"})


class SafeFont:
    """pygame Font wrapper that swaps glyphs missing from the UI typeface."""

    def __init__(self, inner: pygame.font.Font) -> None:
        self._inner = inner

    def render(self, text: str, antialias: bool, color) -> pygame.Surface:
        return self._inner.render(text.translate(_GLYPH_FALLBACK), antialias, color)

    def size(self, text: str) -> tuple[int, int]:
        return self._inner.size(text.translate(_GLYPH_FALLBACK))

    def get_linesize(self) -> int:
        return self._inner.get_linesize()


_FONTS: dict[tuple[int, bool], SafeFont] = {}


def font(size: int = 14, bold: bool = False) -> SafeFont:
    key = (size, bold)
    if key not in _FONTS:
        _FONTS[key] = SafeFont(pygame.font.SysFont(FONT_FAMILY, size, bold=bold))
    return _FONTS[key]


def wrap(text: str, fnt: SafeFont, width: int) -> list[str]:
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
    line_gap: int = 3,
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
    """Flat drafting-style control. ``variant``: "solid" (default) or "tab"."""

    rect: pygame.Rect
    label: str
    on_click: Callable[[], None]
    enabled: Callable[[], bool] = lambda: True
    active: Callable[[], bool] = lambda: False
    tooltip: str = ""
    size: int = 14
    variant: str = "solid"
    # custom painter(surface, rect, hovered, active, enabled) for cards and icon buttons
    painter: Callable[..., None] | None = None

    def draw(self, surface: pygame.Surface, mouse: tuple[int, int]) -> None:
        enabled = self.enabled()
        hovered = enabled and self.rect.collidepoint(mouse)
        active = self.active()
        if self.painter is not None:
            self.painter(surface, self.rect, hovered, active, enabled)
            return
        fnt = font(self.size)

        if self.variant == "tab":
            color = Theme.CHALK if active else (Theme.CHALK_DIM if enabled else Theme.RULE)
            label = fnt.render(self.label, True, color)
            surface.blit(label, label.get_rect(midleft=(self.rect.x + 2, self.rect.centery)))
            if active:
                pygame.draw.line(surface, Theme.SIGNAL, self.rect.bottomleft, (self.rect.x + label.get_width() + 4, self.rect.bottom), 3)
            elif hovered:
                pygame.draw.line(surface, Theme.RULE, self.rect.bottomleft, (self.rect.x + label.get_width() + 4, self.rect.bottom), 1)
            return

        if active:
            bg, fg, edge = Theme.CHALK, Theme.PANEL, Theme.CHALK
        elif hovered:
            bg, fg, edge = Theme.PANEL_ALT, Theme.CHALK, Theme.CHALK_DIM
        else:
            bg, fg, edge = Theme.PANEL, Theme.CHALK if enabled else Theme.RULE, Theme.RULE
        pygame.draw.rect(surface, bg, self.rect, border_radius=2)
        pygame.draw.rect(surface, edge, self.rect, 1, border_radius=2)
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
