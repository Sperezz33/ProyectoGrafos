"""Image assets (Kenney, CC0) with caching, tinting, rotation and a safe fallback.

Every lookup returns ``None`` when a file is missing or cannot be loaded, so the
caller can draw its procedural sprite instead: the game never depends on the
images being present.

An image key is a tuple of layer names drawn on top of each other (e.g. a tank
hull plus its turret). Layers share the same 128 x 128 tile, so composing them
before cropping keeps their alignment. The result is cropped to the visible
pixels, tinted, scaled so its longest side equals ``size`` and rotated.
Everything is cached; rotation is quantised to 10 degree steps.
"""

from __future__ import annotations

import math
from pathlib import Path

import pygame

ROOT = Path(__file__).resolve().parent / "assets"
ANGLE_STEP = 10

_raw: dict[str, pygame.Surface | None] = {}
_composed: dict[tuple, pygame.Surface | None] = {}
_scaled: dict[tuple, pygame.Surface | None] = {}


def _load(name: str) -> pygame.Surface | None:
    if name not in _raw:
        path = ROOT / f"{name}.png"
        try:
            surface = pygame.image.load(str(path))
            _raw[name] = surface.convert_alpha() if pygame.display.get_surface() else surface
        except (pygame.error, FileNotFoundError):
            _raw[name] = None
    return _raw[name]


def _compose(layers: tuple[str, ...], tint: tuple[int, int, int] | None, crop: bool = True) -> pygame.Surface | None:
    key = (layers, tint, crop)
    if key not in _composed:
        images = [_load(name) for name in layers]
        if not images or any(img is None for img in images):
            _composed[key] = None
        else:
            canvas = pygame.Surface(images[0].get_size(), pygame.SRCALPHA)
            for img in images:
                canvas.blit(img, img.get_rect(center=canvas.get_rect().center))
            if crop:
                canvas = canvas.subsurface(canvas.get_bounding_rect()).copy()
            if tint is not None:
                canvas.fill((*tint, 255), special_flags=pygame.BLEND_RGBA_MULT)
            _composed[key] = canvas
    return _composed[key]


def image(
    layers: str | tuple[str, ...],
    size: int,
    angle: float = 0.0,
    tint: tuple[int, int, int] | None = None,
    crop: bool = True,
) -> pygame.Surface | None:
    """Scaled (longest side = ``size`` px) and rotated image; ``angle`` in screen radians.

    ``crop=False`` keeps the whole tile, so separate images drawn on the same
    point stay aligned (e.g. a helicopter body and its rotor).
    """
    if isinstance(layers, str):
        layers = (layers,)
    degrees = round(-math.degrees(angle) / ANGLE_STEP) * ANGLE_STEP % 360
    key = (layers, max(1, int(size)), degrees, tint, crop)
    if key not in _scaled:
        base = _compose(layers, tint, crop)
        if base is None:
            _scaled[key] = None
        else:
            w, h = base.get_size()
            k = key[1] / max(w, h)
            out = pygame.transform.smoothscale(base, (max(1, round(w * k)), max(1, round(h * k))))
            _scaled[key] = pygame.transform.rotate(out, degrees) if degrees else out
    return _scaled[key]


def blit(
    surface: pygame.Surface,
    layers: str | tuple[str, ...],
    center: tuple[float, float],
    size: int,
    angle: float = 0.0,
    tint: tuple[int, int, int] | None = None,
    alpha: int | None = None,
    crop: bool = True,
) -> bool:
    """Draw the image centred on ``center``; False when it is not available."""
    img = image(layers, size, angle, tint, crop)
    if img is None:
        return False
    if alpha is not None:
        img = img.copy()
        img.set_alpha(alpha)
    surface.blit(img, img.get_rect(center=(round(center[0]), round(center[1]))))
    return True
