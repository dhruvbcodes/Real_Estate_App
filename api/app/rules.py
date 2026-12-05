"""Rules read from data/rules.json. Only verified rules can supply a number."""
from __future__ import annotations

import hashlib
import json
import threading
from dataclasses import dataclass
from pathlib import Path

from app.context import DataError


@dataclass(frozen=True)
class Rule:
    id: str
    label: str
    building_types: tuple[str, ...]
    applicability: str
    value: float | None
    unit: str | None
    document: str
    source_url: str
    clause: str
    effective_date: str | None
    verified: bool
    notes: str


class UnverifiedRule(Exception):
    pass


class RuleBook:
    def __init__(self, rules, version: str):
        self._rules = {r.id: r for r in rules}
        self.version = version

    def get(self, rule_id: str) -> Rule:
        return self._rules[rule_id]

    def all(self) -> tuple[Rule, ...]:
        return tuple(self._rules.values())

    def verified(self, rule_id: str) -> bool:
        r = self._rules[rule_id]
        return r.verified and r.value is not None

    def value(self, rule_id: str) -> float:
        if not self.verified(rule_id):
            raise UnverifiedRule(rule_id)
        return self._rules[rule_id].value


def _read(path: Path) -> RuleBook:
    try:
        payload = path.read_bytes()
        rules = [Rule(**{**r, "building_types": tuple(r["building_types"])}) for r in json.loads(payload)]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise DataError(f"Rules could not be read: {type(error).__name__}") from error
    if not rules:
        raise DataError("Rules are empty.")
    return RuleBook(rules, hashlib.sha256(payload).hexdigest()[:16])


_cache: dict[Path, RuleBook] = {}
_lock = threading.Lock()


def load_rules(path: Path) -> RuleBook:
    key = Path(path).resolve()
    found = _cache.get(key)
    if found is None:
        with _lock:
            found = _cache.get(key)
            if found is None:
                found = _cache[key] = _read(key)
    return found
