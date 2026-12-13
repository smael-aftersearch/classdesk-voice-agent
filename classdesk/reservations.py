"""Temporary seat reservations with expiry and overbooking prevention.

A reservation holds a seat for a short window (default 15 minutes) while the
parent completes payment from the SMS link. Expired holds release the seat
automatically. The capacity check and the insert happen under one lock, so
two callers racing for the last seat can never both succeed.
"""
from __future__ import annotations

import secrets
import threading
import time
from dataclasses import dataclass, field

from .catalog import Catalog


class UnknownClass(Exception):
    pass


class ClassFull(Exception):
    pass


@dataclass
class Reservation:
    code: str
    class_id: str
    parent_name: str
    phone: str
    created_at: float
    expires_at: float
    status: str = "held"  # held | confirmed | expired | cancelled

    def is_active(self, now: float) -> bool:
        return self.status == "confirmed" or (self.status == "held" and now < self.expires_at)


@dataclass
class ReservationStore:
    catalog: Catalog
    hold_seconds: float = 15 * 60
    clock: callable = time.time
    _items: dict[str, Reservation] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def _purge_expired(self, now: float) -> None:
        for r in self._items.values():
            if r.status == "held" and now >= r.expires_at:
                r.status = "expired"

    def seats_taken(self, class_id: str) -> int:
        now = self.clock()
        with self._lock:
            self._purge_expired(now)
            return sum(1 for r in self._items.values()
                       if r.class_id == class_id and r.is_active(now))

    def seats_available(self, class_id: str) -> int:
        cls = self.catalog.get(class_id)
        if cls is None:
            raise UnknownClass(class_id)
        return max(0, cls.capacity - self.seats_taken(class_id))

    def reserve(self, class_id: str, parent_name: str, phone: str) -> Reservation:
        cls = self.catalog.get(class_id)
        if cls is None:
            raise UnknownClass(class_id)
        now = self.clock()
        with self._lock:
            self._purge_expired(now)
            taken = sum(1 for r in self._items.values()
                        if r.class_id == class_id and r.is_active(now))
            if taken >= cls.capacity:
                raise ClassFull(class_id)
            code = "CD-" + secrets.token_hex(3).upper()
            while code in self._items:
                code = "CD-" + secrets.token_hex(3).upper()
            r = Reservation(code=code, class_id=class_id, parent_name=parent_name,
                            phone=phone, created_at=now, expires_at=now + self.hold_seconds)
            self._items[code] = r
            return r

    def get(self, code: str) -> Reservation | None:
        now = self.clock()
        with self._lock:
            self._purge_expired(now)
            return self._items.get(code)

    def confirm(self, code: str) -> Reservation | None:
        """Mark a held reservation paid/confirmed (called by payment webhook)."""
        now = self.clock()
        with self._lock:
            self._purge_expired(now)
            r = self._items.get(code)
            if r is None or r.status != "held":
                return None
            r.status = "confirmed"
            return r
