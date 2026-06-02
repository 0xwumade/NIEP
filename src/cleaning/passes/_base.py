# src/cleaning/passes/_base.py
"""Shared PassResult dataclass used by all cleaning passes."""
from __future__ import annotations
from dataclasses import dataclass, field


@dataclass
class PassResult:
    pass_name:      str
    records_in:     int = 0
    records_changed: int = 0
    records_dropped: int = 0
    changes:        list[str] = field(default_factory=list)  # human-readable change log

    @property
    def records_out(self) -> int:
        return self.records_in - self.records_dropped

    def log_change(self, msg: str) -> None:
        self.changes.append(msg)
        self.records_changed += 1
