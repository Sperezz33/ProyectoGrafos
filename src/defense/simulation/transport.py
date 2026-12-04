"""Ground moves (foot / motorcycle), dynamic bridges and helicopter operations.

Every command validates *all* its preconditions before touching the state, so a
rejected command leaves the simulation unchanged.

Ground moves
    One soldier on foot, one or two on a motorcycle. The group follows a
    Dijkstra route on GE (weight = time of the chosen mode, only edges where
    the mode is allowed and bridges are usable). Before entering each edge
    the group checks it is still usable; otherwise it re-plans from the
    vertex it is on. With no route it stays BLOCKED on that vertex and
    retries whenever a bridge is rebuilt. Tower capacity is reserved when the
    move is accepted and becomes occupancy on arrival.

Bridges
    Each motorcycle that *finishes* crossing a bridge lowers its resistance
    by one. At zero the bridge is destroyed: crossings already started may
    finish, new ones may not. With ``rebuild_crew == 0`` reconstruction starts
    automatically; otherwise the user sends exactly N available soldiers
    standing on one of its endpoints, who stay busy for ``rebuild_time``.

Helicopters
    Pickup at the base or a helipad, up to four soldiers, destination a tower.
    Cost is reserved at authorisation and spent when the whole operation
    (deliveries, surplus distribution, return) ends; it consumes one use.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from defense.algorithms.shortest_path import shortest_path
from defense.core.models import (
    MAX_HELICOPTER_PASSENGERS,
    MAX_MOTO_PASSENGERS,
    BridgeState,
    ElevatedEdge,
    HelicopterSpec,
    PositionKind,
    TransportMode,
)
from defense.simulation.entities import CommandResult, SoldierState
from defense.simulation.events import EventKind

if TYPE_CHECKING:
    from defense.simulation.engine import Simulation

MODE_NAMES = {TransportMode.FOOT: "a pie", TransportMode.MOTO: "en moto"}


# ======================================================================== data
@dataclass(slots=True)
class GroundMove:
    id: str
    soldier_ids: list[str]
    mode: TransportMode
    destination: str
    vertex: str  # last vertex reached
    route: list[ElevatedEdge]  # remaining planned edges
    edge: ElevatedEdge | None = None  # edge being crossed
    next_vertex: str | None = None
    depart: float = 0.0
    arrive: float = 0.0
    blocked: bool = False
    reserved_tower: str | None = None


@dataclass(slots=True)
class Helicopter:
    spec: HelicopterSpec
    location: str  # vertex where it is (or that it last left)
    uses_left: int
    operation: FlightOperation | None = None

    @property
    def id(self) -> str:
        return self.spec.id


@dataclass(slots=True)
class FlightOperation:
    id: str
    heli_id: str
    passengers: list[str]  # still on board (or waiting to board)
    pickup: str
    destination: str
    cost: int
    stage: str = "positioning"  # positioning | delivering | to_base | to_home
    boarded: bool = False
    reservations: dict[str, int] = field(default_factory=dict)
    visited: set[str] = field(default_factory=set)
    origin_xy: tuple[float, float] = (0.0, 0.0)
    target: str = ""
    depart: float = 0.0
    arrive: float = 0.0
    delivered: dict[str, list[str]] = field(default_factory=dict)


# ===================================================================== manager
class TransportManager:
    def __init__(self, sim: Simulation) -> None:
        self.sim = sim
        self.moves: dict[str, GroundMove] = {}
        self.helicopters: dict[str, Helicopter] = {
            h.id: Helicopter(h, h.home, h.max_uses) for h in sim.scenario.helicopters
        }
        self.rebuild_crews: dict[str, list[str]] = {}
        self._move_seq = 0
        self._flight_seq = 0

    # ------------------------------------------------------------- helpers
    def _soldiers_ready(self, soldier_ids: list[str]) -> CommandResult | str:
        """Check ids exist, are unique, available and together; returns their vertex."""
        if not soldier_ids:
            return CommandResult.fail("Selecciona al menos un soldado.")
        if len(set(soldier_ids)) != len(soldier_ids):
            return CommandResult.fail("Hay soldados repetidos en la orden.")
        vertices = set()
        for sid in soldier_ids:
            soldier = self.sim.soldiers.get(sid)
            if soldier is None:
                return CommandResult.fail(f"El soldado {sid} no existe.")
            if not soldier.available:
                return CommandResult.fail(f"El soldado {sid} no está disponible (está en otra tarea).")
            vertices.add(soldier.vertex)
        if len(vertices) != 1:
            return CommandResult.fail("Los soldados deben estar en la misma posición.")
        return vertices.pop()

    def _leave_post(self, soldier_ids: list[str]) -> None:
        for sid in soldier_ids:
            soldier = self.sim.soldiers[sid]
            tower = self.sim.towers.get(soldier.vertex or "")
            if soldier.state is SoldierState.STATIONED and tower and sid in tower.occupants:
                tower.occupants.remove(sid)

    def _settle(self, soldier_ids: list[str], vertex: str, use_reservation: bool) -> list[str]:
        """Place soldiers on ``vertex``; in a tower they become stationed.

        Returns the ids that could not enter the tower (no free slot).
        """
        tower = self.sim.towers.get(vertex)
        left_out = []
        for sid in soldier_ids:
            soldier = self.sim.soldiers[sid]
            soldier.vertex = vertex
            soldier.task = None
            if tower is not None and (use_reservation or tower.free > 0):
                if use_reservation:
                    tower.reserved -= 1
                tower.occupants.append(sid)
                soldier.state = SoldierState.STATIONED
                soldier.ready_at = self.sim.time
                soldier.stationed_at = self.sim.time  # may attack from the next combat update
            else:
                soldier.state = SoldierState.IDLE
                soldier.stationed_at = None
                if tower is not None:
                    left_out.append(sid)
        return left_out

    def _route(self, origin: str, destination: str, mode: TransportMode):
        return shortest_path(
            self.sim.elevated,
            origin,
            destination,
            weight=lambda e: e.time_for(mode),
            edge_ok=lambda e: e.is_available(mode),
        )

    # ======================================================= ground transport
    def order_ground_move(self, soldier_ids: list[str], destination: str, mode: TransportMode) -> CommandResult:
        sim = self.sim
        if not sim.accepts_orders:
            return CommandResult.fail("La simulación terminó.")
        limit = 1 if mode is TransportMode.FOOT else MAX_MOTO_PASSENGERS
        if not 1 <= len(soldier_ids) <= limit:
            return CommandResult.fail(f"{MODE_NAMES[mode].capitalize()} se trasladan entre 1 y {limit} soldados.")
        origin = self._soldiers_ready(soldier_ids)
        if isinstance(origin, CommandResult):
            return origin
        if not sim.elevated.has_vertex(destination):
            return CommandResult.fail(f"La posición {destination} no existe.")
        if destination == origin:
            return CommandResult.fail("El origen y el destino son la misma posición.")
        tower = sim.towers.get(destination)
        if tower is not None and tower.free < len(soldier_ids):
            return CommandResult.fail(
                f"La torre {destination} no tiene capacidad: {len(tower.occupants)} ocupantes "
                f"+ {tower.reserved} reservas de {tower.capacity}."
            )
        path = self._route(origin, destination, mode)
        if path is None:
            return CommandResult.fail(f"No hay ruta {MODE_NAMES[mode]} de {origin} a {destination}.")

        # ---- every check passed: mutate state
        self._move_seq += 1
        move = GroundMove(f"G{self._move_seq}", list(soldier_ids), mode, destination, origin, list(path.edges))
        self._leave_post(soldier_ids)
        if tower is not None:
            tower.reserved += len(soldier_ids)
            move.reserved_tower = destination
        for sid in soldier_ids:
            sim.soldiers[sid].state = SoldierState.TRANSIT
            sim.soldiers[sid].task = move.id
        self.moves[move.id] = move
        sim.log(
            "transporte",
            f"{move.id}: {', '.join(soldier_ids)} {MODE_NAMES[mode]} de {origin} a {destination} "
            f"por {' → '.join(path.vertices)} (tiempo estimado {path.cost:.1f} s).",
        )
        self._advance(move)
        return CommandResult(True, f"Traslado {move.id} aceptado.", move.id)

    def _advance(self, move: GroundMove) -> None:
        """Start the next edge of the move, re-planning if the planned one is unusable."""
        sim = self.sim
        if move.vertex == move.destination:
            self._finish_move(move)
            return
        # Re-plan from this vertex as soon as *any* remaining edge became unusable
        # (e.g. a bridge further ahead collapsed), not only when reaching it.
        lost = next((e for e in move.route if not e.is_available(move.mode)), None)
        if not move.route or lost is not None:
            blocked_edge = lost.id if lost is not None else None
            path = self._route(move.vertex, move.destination, move.mode)
            if path is None:
                if not move.blocked:
                    sim.log(
                        "transporte",
                        f"{move.id} detenido en {move.vertex}: no hay ruta {MODE_NAMES[move.mode]} "
                        f"hacia {move.destination}. Reintentará cuando cambie la conectividad.",
                    )
                move.blocked = True
                for sid in move.soldier_ids:
                    sim.soldiers[sid].state = SoldierState.BLOCKED
                    sim.soldiers[sid].vertex = move.vertex
                return
            reason = f"el tramo {blocked_edge} no está disponible" if blocked_edge else "la conectividad cambió"
            sim.log("transporte", f"{move.id} recalcula desde {move.vertex} porque {reason}: {' → '.join(path.vertices)}.")
            move.route = list(path.edges)
            move.blocked = False

        edge = move.route[0]
        move.edge = edge
        move.next_vertex = sim.elevated.other_end(edge, move.vertex)
        move.depart = sim.time
        move.arrive = sim.time + edge.time_for(move.mode)
        for sid in move.soldier_ids:
            sim.soldiers[sid].state = SoldierState.TRANSIT
            sim.soldiers[sid].vertex = move.vertex
        sim.events.push(move.arrive, EventKind.GROUND_ARRIVE, move.id)

    def on_ground_arrive(self, move_id: str) -> None:
        move = self.moves[move_id]
        edge = move.edge
        assert edge is not None and move.next_vertex is not None
        if edge.is_bridge and move.mode is TransportMode.MOTO:
            self._wear_bridge(edge)
        move.vertex = move.next_vertex
        move.route.pop(0)
        move.edge = None
        move.next_vertex = None
        for sid in move.soldier_ids:
            self.sim.soldiers[sid].vertex = move.vertex
        self._advance(move)

    def _finish_move(self, move: GroundMove) -> None:
        self._settle(move.soldier_ids, move.destination, use_reservation=move.reserved_tower is not None)
        where = "la torre" if move.reserved_tower else "la posición"
        self.sim.log("transporte", f"{move.id} llegó a {where} {move.destination}: {', '.join(move.soldier_ids)}.")
        del self.moves[move.id]

    def retry_blocked(self) -> None:
        for move in sorted(self.moves.values(), key=lambda m: m.id):
            if move.blocked:
                move.route = []  # force a fresh plan with the new connectivity
                self._advance(move)

    # ================================================================ bridges
    def _wear_bridge(self, edge: ElevatedEdge) -> None:
        bridge = edge.bridge
        assert bridge is not None
        if bridge.resistance > 0:
            bridge.resistance -= 1
        self.sim.log("puente", f"Una moto terminó de cruzar {edge.id}: resistencia {bridge.resistance}/{bridge.max_resistance}.")
        if bridge.resistance == 0 and bridge.state is BridgeState.ENABLED:
            bridge.state = BridgeState.DESTROYED
            self.sim.log("puente", f"El puente {edge.id} colapsó y deja de participar en las búsquedas.")
            if bridge.rebuild_crew == 0:
                self._schedule_rebuild(edge, [])

    def start_rebuild(self, edge_id: str, soldier_ids: list[str]) -> CommandResult:
        sim = self.sim
        if not sim.accepts_orders:
            return CommandResult.fail("La simulación terminó.")
        if not sim.elevated.has_edge(edge_id) or not sim.elevated.edge(edge_id).is_bridge:
            return CommandResult.fail(f"{edge_id} no es un puente.")
        edge = sim.elevated.edge(edge_id)
        bridge = edge.bridge
        if bridge.state is not BridgeState.DESTROYED:
            state = "en reconstrucción" if bridge.state is BridgeState.REBUILDING else "habilitado"
            return CommandResult.fail(f"El puente {edge_id} no está destruido ({state}).")
        if bridge.rebuild_crew == 0:
            return CommandResult.fail(f"El puente {edge_id} se reconstruye solo.")
        if len(soldier_ids) != bridge.rebuild_crew:
            return CommandResult.fail(f"La reconstrucción de {edge_id} requiere exactamente {bridge.rebuild_crew} soldados.")
        where = self._soldiers_ready(soldier_ids)
        if isinstance(where, CommandResult):
            return where
        if where not in (edge.u, edge.v):
            return CommandResult.fail(f"Los soldados deben estar en un extremo del puente ({edge.u} o {edge.v}).")

        self._leave_post(soldier_ids)
        for sid in soldier_ids:
            sim.soldiers[sid].state = SoldierState.REBUILDING
            sim.soldiers[sid].task = edge_id
        self._schedule_rebuild(edge, list(soldier_ids))
        return CommandResult(True, f"Reconstrucción de {edge_id} iniciada.", edge_id)

    def _schedule_rebuild(self, edge: ElevatedEdge, crew: list[str]) -> None:
        bridge = edge.bridge
        bridge.state = BridgeState.REBUILDING
        self.rebuild_crews[edge.id] = crew
        done = self.sim.time + bridge.rebuild_time
        who = f" con {', '.join(crew)}" if crew else ""
        self.sim.log("puente", f"Reconstrucción de {edge.id}{who}: terminará en t = {done:.1f} s.")
        self.sim.events.push(done, EventKind.BRIDGE_REBUILT, edge.id)

    def on_bridge_rebuilt(self, edge_id: str) -> None:
        edge = self.sim.elevated.edge(edge_id)
        bridge = edge.bridge
        bridge.resistance = bridge.max_resistance
        bridge.state = BridgeState.ENABLED
        crew = self.rebuild_crews.pop(edge_id, [])
        if crew:
            self._settle(crew, self.sim.soldiers[crew[0]].vertex, use_reservation=False)
        self.sim.log("puente", f"El puente {edge_id} fue reconstruido (resistencia {bridge.max_resistance}) y vuelve a estar habilitado.")
        self.retry_blocked()

    # ============================================================ helicopters
    def order_flight(
        self, heli_id: str, soldier_ids: list[str], destination: str, pickup: str | None = None
    ) -> CommandResult:
        sim = self.sim
        if not sim.accepts_orders:
            return CommandResult.fail("La simulación terminó.")
        heli = self.helicopters.get(heli_id)
        if heli is None:
            return CommandResult.fail(f"El helicóptero {heli_id} no existe.")
        if heli.operation is not None:
            return CommandResult.fail(f"El helicóptero {heli_id} está en una operación.")
        if heli.uses_left <= 0:
            return CommandResult.fail(f"El helicóptero {heli_id} agotó sus usos.")
        if not sim.budget.can_afford(heli.spec.cost):
            return CommandResult.fail(f"Presupuesto insuficiente: el vuelo cuesta {heli.spec.cost}, disponible {sim.budget.available}.")
        if not 1 <= len(soldier_ids) <= MAX_HELICOPTER_PASSENGERS:
            return CommandResult.fail(f"Un helicóptero lleva entre 1 y {MAX_HELICOPTER_PASSENGERS} soldados.")
        pickup = pickup or heli.location
        if not sim.elevated.has_vertex(pickup) or sim.elevated.vertex(pickup).kind not in (
            PositionKind.BASE,
            PositionKind.HELIPAD,
        ):
            return CommandResult.fail("La recogida debe ser en la base o en un helipuerto.")
        where = self._soldiers_ready(soldier_ids)
        if isinstance(where, CommandResult):
            return where
        if where != pickup:
            return CommandResult.fail(f"Los soldados deben estar en el punto de recogida {pickup}.")
        if destination not in sim.towers:
            return CommandResult.fail(f"{destination} no es una torre habilitada.")

        # ---- every check passed: mutate state
        self._flight_seq += 1
        op = FlightOperation(f"V{self._flight_seq}", heli_id, sorted(soldier_ids), pickup, destination, heli.spec.cost)
        sim.budget.reserve(heli.spec.cost)
        heli.uses_left -= 1
        heli.operation = op
        self._leave_post(soldier_ids)
        for sid in soldier_ids:
            sim.soldiers[sid].state = SoldierState.AIRBORNE
            sim.soldiers[sid].task = op.id
        tower = sim.towers[destination]
        seats = min(len(soldier_ids), max(0, tower.free))
        if seats:
            tower.reserved += seats
            op.reservations[destination] = seats
        sim.log(
            "transporte",
            f"{op.id}: {heli_id} autorizado ({heli.spec.cost} reservados, usos restantes {heli.uses_left}) "
            f"para llevar {', '.join(op.passengers)} de {pickup} a {destination} ({seats} cupos reservados).",
        )
        if heli.location != pickup:
            self._fly(heli, pickup, "positioning")
        else:
            op.boarded = True
            self._fly(heli, destination, "delivering")
        return CommandResult(True, f"Vuelo {op.id} autorizado.", op.id)

    def _fly(self, heli: Helicopter, target: str, stage: str) -> None:
        op = heli.operation
        assert op is not None
        here = self.heli_position(heli.id)
        op.origin_xy = here
        op.stage = stage
        op.target = target
        dest = self.sim.elevated.vertex(target)
        distance = ((dest.x - here[0]) ** 2 + (dest.y - here[1]) ** 2) ** 0.5
        op.depart = self.sim.time
        op.arrive = self.sim.time + distance / heli.spec.speed
        self.sim.events.push(op.arrive, EventKind.HELI_ARRIVE, heli.id)

    def on_heli_arrive(self, heli_id: str) -> None:
        sim = self.sim
        heli = self.helicopters[heli_id]
        op = heli.operation
        assert op is not None
        heli.location = op.target

        if op.stage == "positioning":
            op.boarded = True
            sim.log("transporte", f"{op.id}: {heli_id} recogió a {', '.join(op.passengers)} en {op.pickup}.")
            self._fly(heli, op.destination, "delivering")
            return

        if op.stage == "delivering":
            tower = sim.towers[heli.location]
            own = op.reservations.pop(tower.id, 0)
            tower.reserved -= own
            seats = max(0, min(len(op.passengers), tower.free))
            landing, op.passengers = op.passengers[:seats], op.passengers[seats:]
            op.visited.add(tower.id)
            if landing:
                self._settle(landing, tower.id, use_reservation=False)
                op.delivered[tower.id] = landing
                sim.log("transporte", f"{op.id}: desembarcan {', '.join(landing)} en la torre {tower.id}.")
            if op.passengers:
                nxt = self._next_surplus_tower(heli, op)
                if nxt is not None:
                    seats = min(len(op.passengers), nxt.free)
                    nxt.reserved += seats
                    op.reservations[nxt.id] = seats
                    sim.log(
                        "transporte",
                        f"{op.id}: {len(op.passengers)} excedentes; siguiente torre con cupo más cercana: {nxt.id}.",
                    )
                    self._fly(heli, nxt.id, "delivering")
                else:
                    sim.log("transporte", f"{op.id}: ninguna torre tiene cupo; {', '.join(op.passengers)} regresan a la base.")
                    self._fly(heli, sim.elevated.base_id, "to_base")
                return
            self._go_home(heli)
            return

        if op.stage == "to_base":
            self._settle(op.passengers, heli.location, use_reservation=False)
            sim.log("transporte", f"{op.id}: {', '.join(op.passengers)} quedan en la base.")
            op.passengers = []
            self._go_home(heli)
            return

        # to_home
        self._complete(heli)

    def _next_surplus_tower(self, heli: Helicopter, op: FlightOperation):
        here = self.sim.elevated.vertex(heli.location)
        options = [t for t in self.sim.towers.values() if t.id not in op.visited and t.free > 0]
        if not options:
            return None
        return min(
            options,
            key=lambda t: (((t.position.x - here.x) ** 2 + (t.position.y - here.y) ** 2) ** 0.5, t.id),
        )

    def _go_home(self, heli: Helicopter) -> None:
        if heli.location == heli.spec.home:
            self._complete(heli)
        else:
            self._fly(heli, heli.spec.home, "to_home")

    def _complete(self, heli: Helicopter) -> None:
        op = heli.operation
        self.sim.budget.commit(op.cost)
        heli.operation = None
        heli.location = heli.spec.home
        self.sim.log("transporte", f"{op.id}: operación terminada; {heli.id} en {heli.location}, se cobraron {op.cost}.")

    # ============================================================== geometry
    def heli_position(self, heli_id: str) -> tuple[float, float]:
        heli = self.helicopters[heli_id]
        op = heli.operation
        if op is None or self.sim.time >= op.arrive or not op.target:
            v = self.sim.elevated.vertex(heli.location)
            return v.x, v.y
        dest = self.sim.elevated.vertex(op.target)
        span = op.arrive - op.depart
        f = 1.0 if span <= 0 else max(0.0, min(1.0, (self.sim.time - op.depart) / span))
        ox, oy = op.origin_xy
        return ox + (dest.x - ox) * f, oy + (dest.y - oy) * f

    def ground_position(self, move: GroundMove) -> tuple[float, float]:
        v = self.sim.elevated.vertex(move.vertex)
        if move.edge is None or move.next_vertex is None:
            return v.x, v.y
        w = self.sim.elevated.vertex(move.next_vertex)
        span = move.arrive - move.depart
        f = 1.0 if span <= 0 else max(0.0, min(1.0, (self.sim.time - move.depart) / span))
        return v.x + (w.x - v.x) * f, v.y + (w.y - v.y) * f
