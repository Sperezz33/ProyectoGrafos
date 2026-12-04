"""Greedy tower placement driven by corridor coverage and access cost on T_E.

A corridor is watched by candidate p when the horizontal distance from p to the
corridor midpoint is <= R_V(p). On each iteration the planner scores every
remaining candidate inside T_E:

    S(p) = C(p) / (1 + D_T(B, p) / D_0)

where C(p) is the total length of watched corridors not yet covered. It picks
the highest positive score, marks its corridors as covered and repeats until K
towers are chosen or no candidate adds new coverage.

Ties (|S1 - S2| <= EPS): smaller D_T(B, p), then lexicographic id.

Complexity (C candidates, M corridors, K towers):
    coverage precomputation O(C * M), each iteration O(C * M) in the worst case
    (summing uncovered lengths)  =>  O(K * C * M) total, O(C * M) memory.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from defense.algorithms.mst import SpanningTree
from defense.core.elevated import ElevatedGraph
from defense.core.maze import MazeGraph
from defense.core.models import euclidean

EPS = 1e-9


@dataclass(frozen=True, slots=True)
class SelectionStep:
    """One greedy iteration, kept so the UI can explain why a tower was chosen."""

    order: int
    candidate: str
    score: float
    new_coverage: float  # C(p) at the moment it was chosen
    access_time: float  # D_T(B, p)
    newly_covered: tuple[str, ...]
    runner_up: str | None  # best alternative in this iteration, if any


@dataclass(slots=True)
class TowerPlan:
    towers: list[str]
    steps: list[SelectionStep]
    watched_by: dict[str, set[str]]  # candidate id -> corridor ids within R_V
    covered: set[str]
    covered_length: float
    total_length: float
    excluded: list[str] = field(default_factory=list)  # candidates outside T_E
    stop_reason: str = ""

    @property
    def coverage_ratio(self) -> float:
        return self.covered_length / self.total_length if self.total_length else 0.0


def watched_corridors(elevated: ElevatedGraph, maze: MazeGraph) -> dict[str, set[str]]:
    """Corridor ids whose midpoint lies within each candidate's watch radius."""
    midpoints = {c.id: maze.midpoint(c) for c in maze.edges()}
    result: dict[str, set[str]] = {}
    for p in elevated.candidates():
        result[p.id] = {
            cid for cid, (mx, my) in midpoints.items() if euclidean(p.x, p.y, mx, my) <= p.watch_radius + EPS
        }
    return result


def coverage_of(
    towers: list[str], watched: dict[str, set[str]], lengths: dict[str, float]
) -> tuple[set[str], float]:
    """Corridors watched by any of ``towers`` and their total length. O(T * M)."""
    covered: set[str] = set()
    for tid in towers:
        covered |= watched.get(tid, set())
    return covered, sum(lengths[c] for c in covered)


def score(new_coverage: float, access_time: float, d0: float) -> float:
    """S(p) = C(p) / (1 + D_T(B,p) / D_0)."""
    return new_coverage / (1.0 + access_time / d0)


def select_towers(
    elevated: ElevatedGraph,
    maze: MazeGraph,
    tree: SpanningTree,
    max_towers: int,
    d0: float,
) -> TowerPlan:
    if max_towers <= 0:
        raise ValueError("max_towers must be positive")
    if d0 <= 0:
        raise ValueError("d0 must be positive")

    lengths = {c.id: c.length for c in maze.edges()}
    watched = watched_corridors(elevated, maze)
    eligible = sorted(cid for cid in watched if tree.contains(cid))
    excluded = sorted(cid for cid in watched if not tree.contains(cid))

    plan = TowerPlan(
        towers=[],
        steps=[],
        watched_by=watched,
        covered=set(),
        covered_length=0.0,
        total_length=sum(lengths.values()),
        excluded=excluded,
    )
    remaining = list(eligible)

    while len(plan.towers) < max_towers:
        ranked = []
        for cid in remaining:
            gain_ids = watched[cid] - plan.covered
            gain = sum(lengths[c] for c in gain_ids)
            ranked.append((score(gain, tree.distance[cid], d0), cid, gain, gain_ids))
        ranked.sort(key=lambda r: _rank_key(r[0], tree.distance[r[1]], r[1]))

        if not ranked or ranked[0][0] <= EPS:
            plan.stop_reason = "no candidate adds new coverage"
            break
        best_score, best, gain, gain_ids = ranked[0]
        runner_up = ranked[1][1] if len(ranked) > 1 and ranked[1][0] > EPS else None

        plan.towers.append(best)
        plan.covered |= gain_ids
        plan.covered_length += gain
        plan.steps.append(
            SelectionStep(
                order=len(plan.towers),
                candidate=best,
                score=best_score,
                new_coverage=gain,
                access_time=tree.distance[best],
                newly_covered=tuple(sorted(gain_ids)),
                runner_up=runner_up,
            )
        )
        remaining.remove(best)
    else:
        plan.stop_reason = f"reached K = {max_towers}"
    return plan


def _rank_key(s: float, access: float, cid: str) -> tuple[float, float, str]:
    """Sort key: highest score first; near-equal scores fall back to D_T, then id.

    Scores are snapped to a 1e-9 grid so that values differing only by
    floating-point noise compare as equal and the declared tie-break applies.
    """
    return -round(s / EPS) * EPS, access, cid
