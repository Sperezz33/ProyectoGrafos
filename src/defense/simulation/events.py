"""Timed event queue driving the logical clock.

Binary min-heap keyed by ``(time, sequence)``: events due at the same instant
are processed in the order they were scheduled, which keeps runs reproducible.
push O(log n), pop O(log n), peek O(1).
"""

from __future__ import annotations

import heapq
from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum

EPS = 1e-9


class EventKind(StrEnum):
    GROUND_ARRIVE = "ground_arrive"  # a ground group reaches the next vertex
    HELI_ARRIVE = "heli_arrive"  # a helicopter finishes a leg
    CONVOY_ARRIVE = "convoy_arrive"  # the convoy reaches an intersection
    BRIDGE_REBUILT = "bridge_rebuilt"  # a bridge finishes its reconstruction


@dataclass(frozen=True, slots=True, order=True)
class Event:
    time: float
    sequence: int
    kind: EventKind = field(compare=False)
    subject: str = field(compare=False)  # id of the group / helicopter / bridge


class EventQueue:
    def __init__(self) -> None:
        self._heap: list[Event] = []
        self._sequence = 0

    def push(self, time: float, kind: EventKind, subject: str) -> Event:
        event = Event(time, self._sequence, kind, subject)
        self._sequence += 1
        heapq.heappush(self._heap, event)
        return event

    def peek_time(self) -> float | None:
        return self._heap[0].time if self._heap else None

    def pop_due(self, until: float) -> Iterator[Event]:
        """Yield events with ``time <= until`` in order; handlers may push new ones."""
        while self._heap and self._heap[0].time <= until + EPS:
            yield heapq.heappop(self._heap)

    def __len__(self) -> int:
        return len(self._heap)
