"""Reactive convoy navigation: one decision per intersection.

At vertex ``at`` the convoy:
1. runs Dijkstra *from the exit* with the current weights w(e). Because GM is
   undirected this yields, in one pass, the best remaining cost from every
   vertex to the exit and its next hop towards it;
2. evaluates every corridor leaving ``at``:  w(at, n) + dist(n, exit);
3. picks the cheapest. If that first move goes back to the immediately
   previous vertex and another first move can still reach the exit, the
   cheapest such alternative is used instead; otherwise backtracking is allowed.

Ties between first moves: cost, then neighbour id, then corridor id.
The convoy then travels the whole chosen corridor without turning around.

Complexity per decision: O((V + E) log V) for Dijkstra + O(deg(at)).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from defense.algorithms.shortest_path import Path, ShortestPaths, dijkstra, shortest_path
from defense.core.maze import MazeGraph
from defense.core.models import Corridor

EPS = 1e-9


@dataclass(frozen=True, slots=True)
class MoveOption:
    corridor: Corridor
    neighbour: str
    cost: float  # w(at, n) + dist(n, exit)


@dataclass(frozen=True, slots=True)
class NavigationDecision:
    at: str
    previous: str | None
    chosen: MoveOption
    best: MoveOption  # unconstrained optimum (may be the backtrack)
    options: tuple[MoveOption, ...]  # every reachable first move, best first
    planned_path: tuple[str, ...]  # at -> ... -> exit following the chosen move
    backtrack_avoided: bool  # best went back, an alternative was taken
    forced_backtrack: bool  # best went back and there was no alternative

    @property
    def corridor(self) -> Corridor:
        return self.chosen.corridor

    @property
    def next_vertex(self) -> str:
        return self.chosen.neighbour


def _option_key(option: MoveOption) -> tuple[float, str, str]:
    return round(option.cost / EPS) * EPS, option.neighbour, option.corridor.id


def decide_next_corridor(
    maze: MazeGraph,
    at: str,
    previous: str | None,
    weights: Mapping[str, float],
) -> NavigationDecision:
    if at == maze.exit:
        raise ValueError("the convoy is already at the exit")

    to_exit = dijkstra(maze, maze.exit, lambda c: weights[c.id])
    options = sorted(
        (
            MoveOption(corridor, n, weights[corridor.id] + to_exit.distance[n])
            for corridor, n in maze.incident(at)
            if n in to_exit.distance
        ),
        key=_option_key,
    )
    if not options:
        raise ValueError(f"vertex '{at}' cannot reach the exit")

    best = options[0]
    chosen = best
    avoided = forced = False
    if previous is not None and best.neighbour == previous:
        alternatives = [o for o in options if o.neighbour != previous]
        if alternatives:
            chosen, avoided = alternatives[0], True
        else:
            forced = True

    return NavigationDecision(
        at=at,
        previous=previous,
        chosen=chosen,
        best=best,
        options=tuple(options),
        planned_path=(at, *_path_to_exit(to_exit, chosen.neighbour)),
        backtrack_avoided=avoided,
        forced_backtrack=forced,
    )


def _path_to_exit(to_exit: ShortestPaths, start: str) -> tuple[str, ...]:
    path = to_exit.path_from(start)
    return path.vertices if path else (start,)


def initial_route(maze: MazeGraph, weights: Mapping[str, float] | None = None) -> Path | None:
    """Minimum-cost entrance -> exit path (t(e) when no weights are given)."""
    weight = (lambda c: weights[c.id]) if weights is not None else (lambda c: c.travel_time)
    return shortest_path(maze, maze.entrance, maze.exit, weight)
