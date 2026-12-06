"""Coverage math. Pure functions: no database, easy to test.

Coverage = sum(w_i * credit(m_i)) / sum(w_i) * 100, where w_i is a topic's
estimated hours and m_i its mastery level.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from .models import Mastery

CREDIT: dict[Mastery, float] = {
    Mastery.NOT_STARTED: 0.0,
    Mastery.INTRODUCED: 0.30,
    Mastery.PRACTICED: 0.65,
    Mastery.APPLIED: 1.0,
}


@dataclass(frozen=True)
class TopicState:
    weight: float
    mastery: Mastery


@dataclass(frozen=True)
class Coverage:
    pct: float
    hours_covered: float
    hours_total: float


def compute(topics: Iterable[TopicState]) -> Coverage:
    total = 0.0
    covered = 0.0
    for t in topics:
        if t.weight <= 0:
            raise ValueError("topic weight must be positive")
        total += t.weight
        covered += t.weight * CREDIT[t.mastery]
    if total == 0:
        return Coverage(pct=0.0, hours_covered=0.0, hours_total=0.0)
    return Coverage(pct=round(covered / total * 100, 2), hours_covered=round(covered, 2), hours_total=round(total, 2))


def delta(before: Coverage, after: Coverage) -> float:
    """Percentage-point change, e.g. +2.4."""
    return round(after.pct - before.pct, 2)
