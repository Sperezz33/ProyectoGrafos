"""Simulation engine: logical clock, command entry points and end conditions.

The engine is pure Python (no Pygame) so it can be driven by tests or by the UI.

Clock
    ``step()`` advances the logical clock by ``tick`` seconds, independent of
    the drawing frame rate. Inside one step:
      1. timed events due up to the new time are processed in (time, order):
         ground arrivals, helicopter legs, convoy decisions, bridge rebuilds;
      2. one combat update at the new time;
      3. end conditions, in the order required by the statement:
         attacks already happened -> all enemies destroyed (victory by
         elimination) -> a living machine at the exit (defeat) -> time limit
         (victory by resistance).

Phases
    PLANNING: MST and tower proposal computed; soldiers can be bought and
    orders issued (they start moving at t = 0). RUNNING: clock advances.
    FINISHED: no more updates or orders.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from defense.algorithms.convoy_navigation import NavigationDecision, decide_next_corridor, initial_route
from defense.algorithms.danger import CorridorDanger, Threat, danger_map, weights_of
from defense.algorithms.mst import SpanningTree, minimum_spanning_tree
from defense.algorithms.shortest_path import Path
from defense.algorithms.tower_selection import TowerPlan, coverage_of, select_towers
from defense.core.models import BridgeState, EnemyKind, SoldierKind, TransportMode, segment_distance
from defense.scenario.loader import Scenario
from defense.simulation.combat import Attack, resolve_combat
from defense.simulation.convoy import Convoy
from defense.simulation.entities import Budget, CommandResult, Soldier, SoldierState, Tower
from defense.simulation.events import EPS, EventKind, EventQueue
from defense.simulation.transport import TransportManager

# User-facing (Spanish) names; identifiers in code stay in English.
SOLDIER_NAMES = {SoldierKind.INFANTRY: "infantería", SoldierKind.SNIPER: "francotirador", SoldierKind.ARTILLERY: "artillero"}
ENEMY_NAMES = {EnemyKind.TANK: "tanque", EnemyKind.TRUCK: "camión", EnemyKind.ROBOT: "soldado robot"}
BRIDGE_STATE_NAMES = {BridgeState.ENABLED: "habilitado", BridgeState.DESTROYED: "destruido", BridgeState.REBUILDING: "en reconstrucción"}


def stop_reason_es(plan: TowerPlan) -> str:
    if plan.stop_reason.startswith("reached K"):
        return f"se alcanzó K = {len(plan.towers)}"
    return "ningún candidato aporta cobertura nueva"


class Phase(StrEnum):
    PLANNING = "planning"
    RUNNING = "running"
    FINISHED = "finished"


class Outcome(StrEnum):
    VICTORY_ELIMINATION = "victoria por eliminación"
    DEFEAT = "derrota"
    VICTORY_RESISTANCE = "victoria por resistencia"


@dataclass(frozen=True, slots=True)
class LogEntry:
    time: float
    category: str
    message: str


class Simulation:
    def __init__(self, scenario: Scenario) -> None:
        self.scenario = scenario
        self.params = scenario.parameters
        self.elevated = scenario.elevated
        self.maze = scenario.maze

        self.time = 0.0
        self.phase = Phase.PLANNING
        self.outcome: Outcome | None = None
        self.events = EventQueue()
        self.entries: list[LogEntry] = []
        self.attacks: list[Attack] = []
        self.budget = Budget(self.params.budget)
        self.soldiers: dict[str, Soldier] = {}
        self._soldier_seq = 0

        # Planning: T_E and the greedy tower proposal.
        self.tree: SpanningTree = minimum_spanning_tree(self.elevated)
        self.plan: TowerPlan = select_towers(
            self.elevated, self.maze, self.tree, self.params.max_towers, self.params.d0
        )
        # The greedy result is a *proposal*: during PLANNING the user may add or
        # remove candidates of T_E (at most K). Once the battle starts it is fixed.
        self.towers: dict[str, Tower] = {tid: Tower(self.elevated.vertex(tid)) for tid in self.plan.towers}
        self._lengths = {c.id: c.length for c in self.maze.edges()}
        self.covered: set[str] = set()
        self.covered_length = 0.0
        self._refresh_coverage()
        self.initial_route: Path | None = initial_route(self.maze)
        self.convoy = Convoy.build(self.maze, scenario.convoy.counts, scenario.enemies)
        self.transport = TransportManager(self)
        self.last_danger: dict[str, CorridorDanger] = danger_map(self.maze, [], self.params.alpha)

        self.log(
            "planificación",
            f"MST con {len(self.tree.edges)} aristas (peso {self.tree.total_weight:.1f}); "
            f"torres propuestas: {', '.join(self.plan.towers) or 'ninguna'} "
            f"(cobertura {self.plan.coverage_ratio:.0%}; parada: {stop_reason_es(self.plan)}).",
        )

    # ================================================================= log
    def log(self, category: str, message: str) -> None:
        self.entries.append(LogEntry(round(self.time, 6), category, message))

    @property
    def accepts_orders(self) -> bool:
        return self.phase is not Phase.FINISHED

    # ============================================================ commands
    def buy_soldier(self, kind: SoldierKind) -> CommandResult:
        if not self.accepts_orders:
            return CommandResult.fail("La simulación terminó.")
        spec = self.scenario.units[kind]
        if not self.budget.can_afford(spec.cost):
            return CommandResult.fail(f"Presupuesto insuficiente: {SOLDIER_NAMES[kind]} cuesta {spec.cost}, disponible {self.budget.available}.")
        self.budget.spend(spec.cost)
        self._soldier_seq += 1
        sid = f"S{self._soldier_seq:02d}"
        self.soldiers[sid] = Soldier(sid, spec, self.elevated.base_id)
        self.log("presupuesto", f"Compra de {sid} ({SOLDIER_NAMES[kind]}) por {spec.cost}; disponible {self.budget.available}.")
        return CommandResult(True, f"{sid} comprado.", sid)

    # ------------------------------------------------------ tower editing
    @property
    def coverage_ratio(self) -> float:
        """Coverage of the towers currently selected (proposal or user edit)."""
        return self.covered_length / self.plan.total_length if self.plan.total_length else 0.0

    @property
    def towers_edited(self) -> bool:
        return sorted(self.towers) != sorted(self.plan.towers)

    def _refresh_coverage(self) -> None:
        self.covered, self.covered_length = coverage_of(list(self.towers), self.plan.watched_by, self._lengths)

    def toggle_tower(self, candidate: str) -> CommandResult:
        """Add or remove a tower before the battle. Validates everything before changing state."""
        if self.phase is not Phase.PLANNING:
            return CommandResult.fail("Las torres no se pueden construir ni reubicar después del inicio.")
        if not self.elevated.has_vertex(candidate) or not self.elevated.vertex(candidate).is_candidate:
            return CommandResult.fail(f"{candidate} no es un candidato a torre.")
        if not self.tree.contains(candidate):
            return CommandResult.fail(f"{candidate} está fuera de la componente de la base (T_E): no se puede seleccionar.")

        tower = self.towers.get(candidate)
        if tower is not None:
            if tower.occupants or tower.reserved:
                return CommandResult.fail(
                    f"La torre {candidate} tiene {len(tower.occupants)} soldado(s) y {tower.reserved} en camino: muévelos antes de quitarla."
                )
            before = self.covered_length
            del self.towers[candidate]
            self._refresh_coverage()
            self.log(
                "planificación",
                f"Torre {candidate} quitada por el usuario; cobertura {before:.1f} → {self.covered_length:.1f} "
                f"({self.coverage_ratio:.0%}).",
            )
            return CommandResult(True, f"Torre {candidate} quitada.", candidate)

        if len(self.towers) >= self.params.max_towers:
            return CommandResult.fail(f"Ya hay K = {self.params.max_towers} torres: quita una antes de agregar {candidate}.")
        before = self.covered_length
        self.towers[candidate] = Tower(self.elevated.vertex(candidate))
        self._refresh_coverage()
        self.log(
            "planificación",
            f"Torre {candidate} agregada por el usuario; cobertura {before:.1f} → {self.covered_length:.1f} "
            f"({self.coverage_ratio:.0%}).",
        )
        return CommandResult(True, f"Torre {candidate} agregada.", candidate)

    def restore_proposal(self) -> CommandResult:
        """Go back to the greedy proposal, if no soldier is tied to a tower that would disappear."""
        if self.phase is not Phase.PLANNING:
            return CommandResult.fail("Las torres no se pueden cambiar después del inicio.")
        if not self.towers_edited:
            return CommandResult.fail("Las torres ya son las de la propuesta.")
        busy = [t.id for tid, t in self.towers.items() if tid not in self.plan.towers and (t.occupants or t.reserved)]
        if busy:
            return CommandResult.fail(f"Hay soldados en o hacia {', '.join(busy)}: muévelos antes de restaurar la propuesta.")
        for tid in [t for t in self.towers if t not in self.plan.towers]:
            del self.towers[tid]
        for tid in self.plan.towers:
            self.towers.setdefault(tid, Tower(self.elevated.vertex(tid)))
        self._refresh_coverage()
        self.log("planificación", f"Se restauró la propuesta: {', '.join(self.plan.towers)} (cobertura {self.coverage_ratio:.0%}).")
        return CommandResult(True, "Propuesta de torres restaurada.")

    def order_ground_move(self, soldier_ids: list[str], destination: str, mode: TransportMode) -> CommandResult:
        return self.transport.order_ground_move(soldier_ids, destination, mode)

    def order_flight(self, heli_id: str, soldier_ids: list[str], destination: str, pickup: str | None = None) -> CommandResult:
        return self.transport.order_flight(heli_id, soldier_ids, destination, pickup)

    def start_rebuild(self, bridge_id: str, soldier_ids: list[str]) -> CommandResult:
        return self.transport.start_rebuild(bridge_id, soldier_ids)

    # =============================================================== clock
    def start(self) -> None:
        if self.phase is not Phase.PLANNING:
            return
        self.phase = Phase.RUNNING
        self.log("simulación", f"Inicio del enfrentamiento: las torres quedan fijas ({', '.join(self.towers) or 'ninguna'}).")
        self._convoy_decide()

    def step(self, dt: float | None = None) -> None:
        if self.phase is not Phase.RUNNING:
            return
        dt = self.params.tick if dt is None else dt
        target = min(self.time + dt, self.params.time_limit)

        for event in self.events.pop_due(target):
            self.time = max(self.time, event.time)
            self._handle(event)
            if self.convoy.reached_exit:
                # A living machine at the exit ends the step at that instant:
                # only attacks at this same time may still prevent the defeat.
                target = self.time
                for same_time in self.events.pop_due(target):
                    self._handle(same_time)
                break
        self.time = round(target, 9)

        self._combat()
        self._check_end()

    def run_until(self, until: float, max_steps: int = 1_000_000) -> None:
        for _ in range(max_steps):
            if self.phase is not Phase.RUNNING or self.time >= until - EPS:
                return
            self.step()

    def run_to_end(self) -> Outcome | None:
        self.start()
        self.run_until(self.params.time_limit + 1)
        return self.outcome

    def _handle(self, event) -> None:
        match event.kind:
            case EventKind.GROUND_ARRIVE:
                self.transport.on_ground_arrive(event.subject)
            case EventKind.HELI_ARRIVE:
                self.transport.on_heli_arrive(event.subject)
            case EventKind.BRIDGE_REBUILT:
                self.transport.on_bridge_rebuilt(event.subject)
            case EventKind.CONVOY_ARRIVE:
                vertex = self.convoy.arrive()
                if self.convoy.reached_exit:
                    self.log("convoy", f"El convoy alcanzó la salida {vertex}.")
                elif not self.convoy.destroyed:
                    self._convoy_decide()

    # ============================================================== convoy
    def corridors_in_reach(self, position_id: str, kind: SoldierKind) -> list[str]:
        """Corridors some point of which a soldier of ``kind`` would reach from that position.

        Uses R_ef = R_base * (1 + beta * z) of the position. Only an aid for the
        player (combat itself checks the convoy position): O(M) for M corridors.
        """
        p = self.elevated.vertex(position_id)
        reach = self.scenario.units[kind].effective_range(p.height, self.params.beta)
        result = []
        for c in self.maze.edges():
            a, b = self.maze.vertex(c.u), self.maze.vertex(c.v)
            if segment_distance(p.x, p.y, a.x, a.y, b.x, b.y) <= reach + EPS:
                result.append(c.id)
        return result

    def threats(self) -> list[Threat]:
        """Stationed soldiers as seen by the convoy (soldiers in transit never count)."""
        result = []
        for tower in self.towers.values():
            for sid in tower.occupants:
                s = self.soldiers[sid]
                reach = s.spec.effective_range(tower.position.height, self.params.beta)
                result.append(Threat(sid, tower.position.x, tower.position.y, reach, s.spec.damage_rate))
        return result

    def _convoy_decide(self) -> NavigationDecision:
        self.last_danger = danger_map(self.maze, self.threats(), self.params.alpha)
        decision = decide_next_corridor(self.maze, self.convoy.vertex, self.convoy.previous, weights_of(self.last_danger))
        arrival = self.convoy.depart(decision, self.time)
        self.events.push(arrival, EventKind.CONVOY_ARRIVE, "convoy")
        danger = self.last_danger[decision.corridor.id]
        note = ""
        if decision.backtrack_avoided:
            note = f" La mejor ruta regresaba a {decision.previous}; se tomó la alternativa."
        elif decision.forced_backtrack:
            note = " No hay alternativa: se permite el retroceso."
        self.log(
            "convoy",
            f"En {decision.at} el convoy toma {decision.corridor.id} hacia {decision.next_vertex} "
            f"(w = {danger.weight:.1f}: t = {danger.travel_time:.1f}, P = {danger.potential:.1f}); "
            f"ruta {' → '.join(decision.planned_path)}, costo {decision.chosen.cost:.1f}.{note}",
        )
        return decision

    # ============================================================== combat
    def _combat(self) -> None:
        if self.convoy.destroyed:
            return
        shooters = [
            (self.soldiers[sid], tower.position) for tower in self.towers.values() for sid in tower.occupants
        ]
        attacks = resolve_combat(self.time, shooters, self.convoy.position(self.time), self.convoy.enemies, self.params.beta)
        self.attacks.extend(attacks)
        for attack in attacks:
            for hit in attack.hits:
                if hit.killed:
                    enemy = next(e for e in self.convoy.enemies if e.id == hit.enemy_id)
                    self.budget.earn(enemy.spec.reward)
                    self.log(
                        "combate",
                        f"{attack.soldier_id} ({attack.tower_id}) destruyó {enemy.id} ({ENEMY_NAMES[enemy.kind]}); "
                        f"recompensa {enemy.spec.reward}, disponible {self.budget.available}.",
                    )

    # ========================================================= end checks
    def _check_end(self) -> None:
        if self.convoy.destroyed:
            self._finish(Outcome.VICTORY_ELIMINATION)
        elif self.convoy.reached_exit:
            self._finish(Outcome.DEFEAT)
        elif self.time >= self.params.time_limit - EPS:
            self._finish(Outcome.VICTORY_RESISTANCE)

    def _finish(self, outcome: Outcome) -> None:
        self.phase = Phase.FINISHED
        self.outcome = outcome
        self.log("fin", f"Resultado: {outcome.value} en t = {self.time:.1f} s.")

    # ========================================================== queries
    def soldier_position(self, sid: str) -> tuple[float, float]:
        soldier = self.soldiers[sid]
        if soldier.state is SoldierState.AIRBORNE and soldier.task:
            op = next(
                (h.operation for h in self.transport.helicopters.values() if h.operation and h.operation.id == soldier.task),
                None,
            )
            if op is not None and op.boarded:
                return self.transport.heli_position(op.heli_id)
        if soldier.state in (SoldierState.TRANSIT,) and soldier.task in self.transport.moves:
            return self.transport.ground_position(self.transport.moves[soldier.task])
        v = self.elevated.vertex(soldier.vertex)
        return v.x, v.y

    def indicators(self) -> dict[str, object]:
        alive = self.convoy.alive()
        states = {s.value: 0 for s in SoldierState}
        for soldier in self.soldiers.values():
            states[soldier.state.value] += 1
        return {
            "time": self.time,
            "phase": self.phase.value,
            "outcome": self.outcome.value if self.outcome else None,
            "budget_available": self.budget.available,
            "budget_reserved": self.budget.reserved,
            "budget_spent": self.budget.spent,
            "rewards_earned": self.budget.earned,
            "enemies_alive": len(alive),
            "enemies_total": len(self.convoy.enemies),
            "convoy_hp": sum(e.hp for e in alive),
            "soldiers": len(self.soldiers),
            "soldier_states": states,
            "attacks": len(self.attacks),
            "coverage": self.coverage_ratio,
            "bridges": {e.id: e.bridge.state.value for e in self.elevated.bridges()},
        }
