"""Separation of duties: some pairs of entitlements must never sit with the same person."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from itertools import combinations

from .models import SodRule


@dataclass(frozen=True)
class Violation:
    rule_id: str
    description: str
    entitlements: tuple[str, ...]

    def __str__(self) -> str:
        return f"{self.rule_id}: {self.description} ({' + '.join(self.entitlements)})"


def check(entitlements: Iterable[str], rules: Iterable[SodRule]) -> list[Violation]:
    held = set(entitlements)
    violations = []
    for rule in rules:
        present = tuple(c for c in rule.conflicts if c in held)
        if len(present) >= 2:
            for pair in combinations(present, 2):
                violations.append(Violation(rule.rule_id, rule.description, pair))
    return violations
