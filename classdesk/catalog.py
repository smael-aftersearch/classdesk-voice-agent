"""Class catalog: the single source of truth for price and capacity.

Guardrail rule #1 of ClassDesk: the voice agent may only state a price,
schedule, or seat count that it read from this catalog. Nothing is invented
by the conversation layer.
"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ClassSession:
    id: str
    name: str
    category: str  # art | robotics | coding | music | sport
    age_min: int
    age_max: int
    schedule: str
    location: str
    tuition_cents: int
    currency: str
    capacity: int

    @property
    def tuition_display(self) -> str:
        return f"${self.tuition_cents / 100:,.2f} {self.currency}"

    def fits_age(self, age: int) -> bool:
        return self.age_min <= age <= self.age_max


class Catalog:
    def __init__(self, classes: list[ClassSession]):
        self._by_id = {c.id: c for c in classes}

    def get(self, class_id: str) -> ClassSession | None:
        return self._by_id.get(class_id)

    def all(self) -> list[ClassSession]:
        return list(self._by_id.values())

    def search(self, age: int | None = None, category: str | None = None) -> list[ClassSession]:
        out = []
        for c in self._by_id.values():
            if age is not None and not c.fits_age(age):
                continue
            if category is not None and c.category != category:
                continue
            out.append(c)
        return out


def seed_catalog() -> Catalog:
    """Demo catalog. All data is fictional sample data."""
    return Catalog([
        ClassSession("art-101", "Art Explorers", "art", 6, 8,
                     "Saturdays 10:00-11:00 AM", "Riverside Community Centre, Room 2",
                     18000, "CAD", capacity=12),
        ClassSession("art-201", "Young Illustrators", "art", 9, 12,
                     "Sundays 1:00-2:30 PM", "Riverside Community Centre, Room 2",
                     21000, "CAD", capacity=10),
        ClassSession("rob-101", "Robotics Builders", "robotics", 8, 11,
                     "Saturdays 12:00-1:30 PM", "Innovation Hub, Lab A",
                     26000, "CAD", capacity=2),
        ClassSession("cod-101", "Scratch Coding Club", "coding", 7, 10,
                     "Wednesdays 5:00-6:00 PM", "Innovation Hub, Lab B",
                     19500, "CAD", capacity=14),
        ClassSession("cod-201", "Python Game Makers", "coding", 11, 14,
                     "Fridays 5:30-7:00 PM", "Innovation Hub, Lab B",
                     24000, "CAD", capacity=12),
        ClassSession("mus-101", "Piano Foundations", "music", 6, 10,
                     "Tuesdays 4:30-5:15 PM", "Harmony Studio, Room 1",
                     32000, "CAD", capacity=6),
        ClassSession("spt-101", "Junior Soccer Skills", "sport", 5, 7,
                     "Saturdays 9:00-10:00 AM", "Maple Park Field 3",
                     15000, "CAD", capacity=16),
        ClassSession("spt-201", "Youth Basketball", "sport", 10, 13,
                     "Thursdays 6:00-7:30 PM", "Northgate Gym",
                     17000, "CAD", capacity=15),
    ])
