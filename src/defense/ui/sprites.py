"""Sprites for the map and the panels.

Towers, machines, map soldiers and UI icons use the Kenney images in
``ui/assets`` (CC0) when they are available; every function falls back to a
figure drawn with Pygame primitives, so the game works without the files.
The base, helipads, helicopters, motorcycles and the side-view soldiers of the
recruit cards are always procedural.

All functions take the target surface, a centre point in screen pixels and a
``scale`` factor, so the same figure is used on the map (small) and on the
sidebar cards (large).
"""

from __future__ import annotations

import math

import pygame

from defense.ui import assets
from defense.ui.widgets import Theme

Point = tuple[float, float]

ENEMY_TINT = (255, 150, 125)  # beige Kenney hull -> oxide, the machines' colour
TROOPER_IMAGES = {  # Kenney top-down soldier; the weapon tells the specialty apart
    "infantry": "units/trooper_infantry",
    "sniper": "units/trooper_sniper",
    "artillery": "units/trooper_artillery",
}
FACING_UP = math.pi / 2  # rotation offset for images drawn pointing up (moto, helicopter)
ICON_IMAGES = {
    "inspect": "icons/inspect",
    "rebuild": "icons/rebuild",
    "play": "icons/play",
    "pause": "icons/pause",
    "step": "icons/step",
    "restart": "icons/restart",
    "load": "icons/load",
    "undo": "icons/undo",
    "trophy": "icons/trophy",
    "warning": "icons/warning",
}


def _rot(points: list[Point], center: Point, angle: float, scale: float) -> list[Point]:
    """Rotate/scale points given relative to (0, 0) and move them to ``center``."""
    ca, sa = math.cos(angle), math.sin(angle)
    cx, cy = center
    return [(cx + (x * ca - y * sa) * scale, cy + (x * sa + y * ca) * scale) for x, y in points]


def _p(center: Point, x: float, y: float, s: float) -> tuple[int, int]:
    return round(center[0] + x * s), round(center[1] + y * s)


# ======================================================================= map
def tower(surf, c: Point, s: float = 1.0, active: bool = True) -> None:
    """Watchtower: Kenney turret on its base; a dim empty pad for a candidate."""
    if active and assets.image(("units/tower_base", "units/turret"), round(28 * s)) is not None:
        # amber ring = owned by the resistance; the Kenney turret keeps its own colours
        pygame.draw.circle(surf, Theme.PANEL, (round(c[0]), round(c[1])), round(17 * s))
        pygame.draw.circle(surf, Theme.SIGNAL, (round(c[0]), round(c[1])), round(17 * s), max(2, round(2 * s)))
        assets.blit(surf, ("units/tower_base", "units/turret"), c, round(28 * s))
        return
    if not active and assets.blit(surf, "units/candidate_base", c, round(24 * s), alpha=170):
        return
    ink = Theme.SIGNAL if active else Theme.CHALK_DIM
    w = max(1, round(2 * s))
    pygame.draw.line(surf, ink, _p(c, -7, 11, s), _p(c, -4, -2, s), w)
    pygame.draw.line(surf, ink, _p(c, 7, 11, s), _p(c, 4, -2, s), w)
    pygame.draw.line(surf, ink, _p(c, -6, 6, s), _p(c, 6, 6, s), max(1, round(s)))
    platform = pygame.Rect(0, 0, round(18 * s), round(4 * s))
    platform.center = _p(c, 0, -2, s)
    cabin = pygame.Rect(0, 0, round(12 * s), round(7 * s))
    cabin.midbottom = platform.midtop
    roof = [_p(c, -9, -9 - 2, s), _p(c, 9, -9 - 2, s), _p(c, 0, -17, s)]
    if active:
        pygame.draw.rect(surf, ink, platform)
        pygame.draw.rect(surf, ink, cabin)
        pygame.draw.rect(surf, Theme.PANEL, cabin.inflate(-round(6 * s), -round(4 * s)))
        pygame.draw.polygon(surf, ink, roof)
    else:
        pygame.draw.rect(surf, Theme.PLAN, platform)
        pygame.draw.rect(surf, ink, platform, 1)
        pygame.draw.rect(surf, Theme.PLAN, cabin)
        pygame.draw.rect(surf, ink, cabin, 1)
        pygame.draw.polygon(surf, ink, roof, 1)


def base(surf, c: Point, s: float = 1.0) -> None:
    """Command post: Kenney tent seen from above, with the resistance flag."""
    if assets.blit(surf, "units/base_tent", c, round(24 * s)):
        pygame.draw.line(surf, Theme.CHALK, _p(c, 10, -6, s), _p(c, 10, -22, s), max(1, round(2 * s)))
        pygame.draw.polygon(surf, Theme.MINT, [_p(c, 11, -22, s), _p(c, 22, -18, s), _p(c, 11, -14, s)])
        return
    body = pygame.Rect(0, 0, round(24 * s), round(13 * s))
    body.midbottom = _p(c, 0, 8, s)
    pygame.draw.rect(surf, Theme.CHALK, body, border_radius=round(5 * s))
    pygame.draw.rect(surf, Theme.PANEL, body.inflate(-round(4 * s), -round(4 * s)), border_radius=round(3 * s))
    slit = pygame.Rect(0, 0, round(12 * s), round(3 * s))
    slit.center = _p(c, 0, 1, s)
    pygame.draw.rect(surf, Theme.SIGNAL, slit)
    pygame.draw.line(surf, Theme.CHALK, _p(c, 8, -5, s), _p(c, 8, -20, s), max(1, round(2 * s)))
    pygame.draw.polygon(surf, Theme.MINT, [_p(c, 9, -20, s), _p(c, 20, -16, s), _p(c, 9, -12, s)])


def helipad(surf, c: Point, s: float = 1.0) -> None:
    r = round(11 * s)
    pygame.draw.circle(surf, Theme.PANEL, c, r)
    pygame.draw.circle(surf, Theme.CHALK, c, r, max(1, round(2 * s)))
    w = max(1, round(2 * s))
    pygame.draw.line(surf, Theme.CHALK, _p(c, -4, -5, s), _p(c, -4, 5, s), w)
    pygame.draw.line(surf, Theme.CHALK, _p(c, 4, -5, s), _p(c, 4, 5, s), w)
    pygame.draw.line(surf, Theme.CHALK, _p(c, -4, 0, s), _p(c, 4, 0, s), w)


def helicopter(surf, c: Point, s: float = 1.0, rotor: float = 0.0, heading: float = 0.0) -> None:
    if assets.image("units/heli_body", 8) is not None:
        # the image is dark: a pale disc keeps it readable on the blue map,
        # and light blades spin on top of it
        center = (round(c[0]), round(c[1]))
        disc = pygame.Surface((round(36 * s), round(36 * s)), pygame.SRCALPHA)
        pygame.draw.circle(disc, (*Theme.CHALK, 90), disc.get_rect().center, round(17 * s))
        surf.blit(disc, disc.get_rect(center=center))
        assets.blit(surf, "units/heli_body", c, round(64 * s), heading + FACING_UP, crop=False)
        for k in (0, math.pi / 2):
            blade = _rot([(-15, 0), (15, 0)], c, rotor + k, s)
            pygame.draw.line(surf, Theme.CHALK, blade[0], blade[1], max(1, round(2 * s)))
        pygame.draw.circle(surf, Theme.PANEL, center, max(1, round(2 * s)))
        return
    body = _rot([(-8, -4), (6, -4), (10, 0), (6, 4), (-8, 4)], c, heading, s)
    tail = _rot([(-8, 0), (-18, 0)], c, heading, s)
    fin = _rot([(-18, -4), (-18, 4)], c, heading, s)
    pygame.draw.line(surf, Theme.CHALK, tail[0], tail[1], max(1, round(2 * s)))
    pygame.draw.line(surf, Theme.CHALK, fin[0], fin[1], max(1, round(2 * s)))
    pygame.draw.polygon(surf, Theme.CHALK, body)
    glass = _rot([(3, -3), (8, 0), (3, 3)], c, heading, s)
    pygame.draw.polygon(surf, Theme.QUERY, glass)
    for k in (0, math.pi / 2):
        blade = _rot([(-13, 0), (13, 0)], c, rotor + k, s)
        pygame.draw.line(surf, Theme.CHALK_DIM, blade[0], blade[1], max(1, round(2 * s)))
    pygame.draw.circle(surf, Theme.PANEL, c, max(1, round(2 * s)))


def soldier(surf, c: Point, kind: str, s: float = 1.0, selected: bool = False) -> None:
    """Soldier for cards and lists: specialty-coloured disc with the soldier image on it."""
    if assets.image(TROOPER_IMAGES[kind], 8) is not None:
        color = Theme.SOLDIER[kind]
        center = (round(c[0]), round(c[1]))
        if selected:
            pygame.draw.circle(surf, Theme.QUERY, center, round(12 * s), max(1, round(2 * s)))
        pygame.draw.circle(surf, color, center, round(9 * s))
        pygame.draw.circle(surf, Theme.PANEL, center, round(9 * s), max(1, round(s)))
        assets.blit(surf, TROOPER_IMAGES[kind], c, round(17 * s))
        return
    color = Theme.SOLDIER[kind]
    if selected:
        pygame.draw.circle(surf, Theme.QUERY, _p(c, 0, -1, s), round(10 * s), max(1, round(2 * s)))
    w = max(1, round(2 * s))
    # outline for contrast on the blue paper
    pygame.draw.circle(surf, Theme.PANEL, _p(c, 0, -6, s), round(4 * s))
    pygame.draw.line(surf, Theme.PANEL, _p(c, 0, -3, s), _p(c, 0, 4, s), w + 2)
    pygame.draw.circle(surf, color, _p(c, 0, -6, s), round(3 * s))
    pygame.draw.line(surf, color, _p(c, 0, -3, s), _p(c, 0, 3, s), w)
    pygame.draw.line(surf, color, _p(c, 0, 3, s), _p(c, -3, 8, s), w)
    pygame.draw.line(surf, color, _p(c, 0, 3, s), _p(c, 3, 8, s), w)
    if kind == "infantry":
        pygame.draw.line(surf, Theme.CHALK, _p(c, -2, -1, s), _p(c, 6, -4, s), w)
    elif kind == "sniper":
        pygame.draw.line(surf, Theme.CHALK, _p(c, -3, 0, s), _p(c, 10, -4, s), w)
        pygame.draw.circle(surf, Theme.CHALK, _p(c, 4, -3, s), max(1, round(1.5 * s)))
    else:  # artillery: shoulder cannon
        tube = _rot([(-4, -2), (8, -2), (8, 2), (-4, 2)], _p(c, 1, -4, s), -0.35, s)
        pygame.draw.polygon(surf, Theme.CHALK, tube)


def trooper(surf, c: Point, kind: str, s: float = 1.0, selected: bool = False, heading: float = -math.pi / 2) -> None:
    """Top-down soldier for the map, ringed with its specialty colour."""
    name = TROOPER_IMAGES[kind]
    color = Theme.SOLDIER[kind]
    if selected:
        pygame.draw.circle(surf, Theme.QUERY, (round(c[0]), round(c[1])), round(11 * s), max(1, round(2 * s)))
    pygame.draw.circle(surf, Theme.PANEL, (round(c[0]), round(c[1])), round(8 * s))
    pygame.draw.circle(surf, color, (round(c[0]), round(c[1])), round(8 * s), max(1, round(2 * s)))
    if not assets.blit(surf, name, c, round(16 * s), heading):
        soldier(surf, c, kind, s * 0.8)


def motorcycle(surf, c: Point, s: float = 1.0, heading: float = 0.0) -> None:
    if assets.blit(surf, "units/moto", c, round(22 * s), heading + FACING_UP):
        return
    wheels = _rot([(-6, 3), (6, 3)], c, heading, s)
    for w in wheels:
        pygame.draw.circle(surf, Theme.PANEL, w, round(4 * s))
        pygame.draw.circle(surf, Theme.CHALK, w, round(3 * s), max(1, round(s)))
    frame = _rot([(-6, 3), (-1, -2), (5, -2), (6, 3)], c, heading, s)
    pygame.draw.lines(surf, Theme.SIGNAL, False, frame, max(1, round(2 * s)))


# ================================================================ machines
def tank(surf, c: Point, s: float = 1.0, heading: float = 0.0) -> None:
    if assets.blit(surf, ("units/hull", "units/tank_turret"), c, round(24 * s), heading, ENEMY_TINT):
        return
    hull = _rot([(-8, -5), (8, -5), (10, 0), (8, 5), (-8, 5)], c, heading, s)
    pygame.draw.polygon(surf, Theme.OXIDE, hull)
    pygame.draw.polygon(surf, Theme.PANEL, hull, max(1, round(s)))
    barrel = _rot([(0, 0), (14, 0)], c, heading, s)
    pygame.draw.line(surf, Theme.PANEL, barrel[0], barrel[1], max(2, round(3 * s)))
    pygame.draw.circle(surf, (255, 140, 110), (round(c[0]), round(c[1])), round(4 * s))


def truck(surf, c: Point, s: float = 1.0, heading: float = 0.0) -> None:
    if assets.blit(surf, "units/hull", c, round(19 * s), heading, (255, 185, 150)):
        return
    box = _rot([(-9, -4), (2, -4), (2, 4), (-9, 4)], c, heading, s)
    cab = _rot([(3, -4), (8, -4), (10, -1), (10, 4), (3, 4)], c, heading, s)
    pygame.draw.polygon(surf, Theme.OXIDE, box)
    pygame.draw.polygon(surf, (255, 140, 110), cab)
    pygame.draw.polygon(surf, Theme.PANEL, box, max(1, round(s)))


def robot(surf, c: Point, s: float = 1.0, heading: float = 0.0, phase: float = 0.0) -> None:
    if assets.blit(surf, "units/robot", c, round(16 * s), heading):
        return
    head = pygame.Rect(0, 0, round(9 * s), round(8 * s))
    head.center = _p(c, 0, -3, s)
    stride = math.sin(phase) * 2
    w = max(1, round(2 * s))
    pygame.draw.line(surf, Theme.OXIDE, _p(c, -2, 1, s), _p(c, -3 + stride, 7, s), w)
    pygame.draw.line(surf, Theme.OXIDE, _p(c, 2, 1, s), _p(c, 3 - stride, 7, s), w)
    pygame.draw.rect(surf, Theme.OXIDE, head, border_radius=round(2 * s))
    pygame.draw.line(surf, Theme.OXIDE, _p(c, 0, -7, s), _p(c, 0, -10, s), max(1, round(s)))
    pygame.draw.circle(surf, Theme.SIGNAL, _p(c, 0, -10, s), max(1, round(1.5 * s)))
    pygame.draw.rect(surf, Theme.SIGNAL, (*_p(c, -3, -4, s), max(2, round(6 * s)), max(1, round(2 * s))))


ENEMY_SPRITES = {"tank": tank, "truck": truck, "robot": robot}


# ===================================================================== icons
def icon(surf, name: str, c: Point, color, s: float = 1.0) -> None:
    """Toolbar / button icons, ~20 px at s = 1."""
    if name in ICON_IMAGES and assets.blit(surf, ICON_IMAGES[name], c, round(18 * s), tint=tuple(color[:3])):
        return
    w = max(1, round(2 * s))
    x, y = c
    if name == "inspect":
        pygame.draw.circle(surf, color, _p(c, -2, -2, s), round(6 * s), w)
        pygame.draw.line(surf, color, _p(c, 2, 2, s), _p(c, 8, 8, s), w + 1)
    elif name == "foot":
        soldier(surf, (x, y + 1 * s), "infantry", s * 1.1)
    elif name == "moto":
        motorcycle(surf, c, s * 1.2)
    elif name == "heli":
        helicopter(surf, c, s * 0.75, rotor=0.6)
    elif name == "rebuild":
        pygame.draw.line(surf, color, _p(c, -7, 7, s), _p(c, 3, -3, s), w + 1)
        pygame.draw.circle(surf, color, _p(c, 5, -5, s), round(5 * s), w)
        pygame.draw.rect(surf, Theme.PANEL, (*_p(c, 4, -12, s), round(4 * s), round(6 * s)))
    elif name == "route":
        pts = [_p(c, -8, 6, s), _p(c, -2, -2, s), _p(c, 3, 4, s), _p(c, 8, -6, s)]
        pygame.draw.lines(surf, color, False, pts, w)
        for p in (pts[0], pts[-1]):
            pygame.draw.circle(surf, color, p, round(3 * s))
    elif name == "tower":
        tower(surf, (x, y + 3 * s), s * 0.8)
    elif name == "undo":
        pygame.draw.arc(surf, color, pygame.Rect(*_p(c, -7, -6, s), round(14 * s), round(13 * s)), -2.4, 2.2, w)
        pygame.draw.polygon(surf, color, [_p(c, -9, -6, s), _p(c, -2, -6, s), _p(c, -6, 0, s)])
    elif name == "warning":
        pygame.draw.polygon(surf, color, [_p(c, 0, -9, s), _p(c, 9, 7, s), _p(c, -9, 7, s)], w)
        pygame.draw.line(surf, color, _p(c, 0, -3, s), _p(c, 0, 2, s), w)
        pygame.draw.circle(surf, color, _p(c, 0, 5, s), max(1, round(s)))
    elif name == "trophy":
        pygame.draw.polygon(surf, color, [_p(c, -7, -8, s), _p(c, 7, -8, s), _p(c, 4, 1, s), _p(c, -4, 1, s)])
        pygame.draw.line(surf, color, _p(c, 0, 1, s), _p(c, 0, 6, s), w)
        pygame.draw.line(surf, color, _p(c, -5, 7, s), _p(c, 5, 7, s), w + 1)
    elif name == "play":
        pygame.draw.polygon(surf, color, [_p(c, -5, -7, s), _p(c, 7, 0, s), _p(c, -5, 7, s)])
    elif name == "pause":
        pygame.draw.rect(surf, color, (*_p(c, -6, -7, s), round(4 * s), round(14 * s)))
        pygame.draw.rect(surf, color, (*_p(c, 2, -7, s), round(4 * s), round(14 * s)))
    elif name == "step":
        pygame.draw.polygon(surf, color, [_p(c, -6, -7, s), _p(c, 4, 0, s), _p(c, -6, 7, s)])
        pygame.draw.rect(surf, color, (*_p(c, 5, -7, s), round(3 * s), round(14 * s)))
    elif name == "restart":
        rect = pygame.Rect(0, 0, round(14 * s), round(14 * s))
        rect.center = (round(x), round(y))
        pygame.draw.arc(surf, color, rect, 0.6, 5.8, w)
        pygame.draw.polygon(surf, color, [_p(c, 3, -10, s), _p(c, 9, -5, s), _p(c, 2, -3, s)])
    elif name == "load":
        pygame.draw.rect(surf, color, (*_p(c, -8, -4, s), round(16 * s), round(11 * s)), w)
        pygame.draw.rect(surf, color, (*_p(c, -8, -7, s), round(7 * s), round(4 * s)))
    elif name == "coin":
        pygame.draw.circle(surf, color, c, round(8 * s))
        pygame.draw.circle(surf, Theme.PANEL, c, round(5 * s), w)
    elif name == "clock":
        pygame.draw.circle(surf, color, c, round(8 * s), w)
        pygame.draw.line(surf, color, c, _p(c, 0, -5, s), w)
        pygame.draw.line(surf, color, c, _p(c, 4, 2, s), w)
    elif name == "skull":
        pygame.draw.circle(surf, color, _p(c, 0, -2, s), round(7 * s))
        pygame.draw.rect(surf, color, (*_p(c, -4, 2, s), round(8 * s), round(5 * s)))
        pygame.draw.circle(surf, Theme.PANEL, _p(c, -3, -2, s), round(2 * s))
        pygame.draw.circle(surf, Theme.PANEL, _p(c, 3, -2, s), round(2 * s))
