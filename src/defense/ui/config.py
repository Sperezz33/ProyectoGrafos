"""Layout sizes, Spanish labels, colours, modes and key bindings shared by the UI modules."""

from __future__ import annotations

from enum import StrEnum

import pygame

from defense.core.models import PositionKind, SoldierKind
from defense.simulation.entities import SoldierState
from defense.ui.widgets import Theme

WIDTH, HEIGHT = 1360, 820
HUD_H = 64
SIDEBAR_W = 400
LOG_H = 150
FPS = 60
SPEEDS = (1, 2, 4, 8)
TOAST_SECONDS = 3.5

STATE_NAMES = {
    SoldierState.IDLE: "en espera",
    SoldierState.STATIONED: "en torre",
    SoldierState.TRANSIT: "en camino",
    SoldierState.BLOCKED: "detenido",
    SoldierState.AIRBORNE: "en vuelo",
    SoldierState.REBUILDING: "reconstruyendo",
}
STATE_COLORS = {
    SoldierState.IDLE: Theme.CHALK_DIM,
    SoldierState.STATIONED: Theme.SIGNAL,
    SoldierState.TRANSIT: Theme.QUERY,
    SoldierState.BLOCKED: Theme.OXIDE,
    SoldierState.AIRBORNE: Theme.QUERY,
    SoldierState.REBUILDING: Theme.BRIDGE_REBUILD,
}
KIND_NAMES = {
    PositionKind.BASE: "base",
    PositionKind.TOWER_CANDIDATE: "candidato a torre",
    PositionKind.TRANSIT: "tránsito",
    PositionKind.HELIPAD: "helipuerto",
}
CATEGORY_COLORS = {
    "planificación": Theme.MST,
    "convoy": Theme.ROUTE,
    "combate": (255, 140, 110),
    "transporte": Theme.QUERY,
    "puente": Theme.BRIDGE_OK,
    "presupuesto": Theme.WARN,
    "fin": Theme.OK,
}
BUY_KEYS = {pygame.K_q: SoldierKind.INFANTRY, pygame.K_w: SoldierKind.SNIPER, pygame.K_e: SoldierKind.ARTILLERY}
BUY_LABELS = {SoldierKind.INFANTRY: "Q", SoldierKind.SNIPER: "W", SoldierKind.ARTILLERY: "E"}


class Mode(StrEnum):
    INSPECT = "Inspeccionar"
    FOOT = "A pie"
    MOTO = "En moto"
    FLIGHT = "Vuelo"
    REBUILD = "Reconstruir"
    ROUTE = "Consultar ruta"
    TOWERS = "Editar torres"


MODE_ICONS = {
    Mode.INSPECT: "inspect",
    Mode.FOOT: "foot",
    Mode.MOTO: "moto",
    Mode.FLIGHT: "heli",
    Mode.REBUILD: "rebuild",
    Mode.ROUTE: "route",
    Mode.TOWERS: "tower",
}
MODE_KEYS = {pygame.K_1: Mode.INSPECT, pygame.K_2: Mode.FOOT, pygame.K_3: Mode.MOTO, pygame.K_4: Mode.REBUILD, pygame.K_5: Mode.ROUTE, pygame.K_6: Mode.TOWERS}
MODE_KEY_LABELS = {Mode.INSPECT: "1", Mode.FOOT: "2", Mode.MOTO: "3", Mode.REBUILD: "4", Mode.ROUTE: "5", Mode.TOWERS: "6"}


class Tab(StrEnum):
    OPS = "Operaciones"
    PLAN = "Planificación"
    STATS = "Indicadores"
