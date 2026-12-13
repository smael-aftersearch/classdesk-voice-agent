"""Guardrails: what the voice agent is and is not allowed to say.

- Prices, schedules, and seat counts are formatted ONLY from catalog data.
- The agent never negotiates, discounts, or promises anything outside the
  catalog. Out-of-scope topics route to a human instead of improvising.
"""
from __future__ import annotations

import re

from .catalog import ClassSession

HUMAN_KEYWORDS = ("human", "agent", "real person", "representative", "complaint",
                  "manager", "supervisor", "talk to someone")

# Topics the agent must not improvise on: hand off to a human.
OUT_OF_SCOPE = ("discount", "cheaper", "negotiate", "refund", "scholarship",
                "financial aid", "medical", "allergy", "allergic", "disability",
                "lawsuit", "legal", "custody", "divorce", "tax receipt")

CATEGORY_KEYWORDS = {
    "art": ("art", "drawing", "painting", "illustrat"),
    "robotics": ("robot", "lego", "engineering"),
    "coding": ("coding", "code", "scratch", "python", "programming", "computer"),
    "music": ("music", "piano", "guitar", "violin"),
    "sport": ("soccer", "basketball", "sport", "swim", "hockey"),
}


def wants_human(text: str) -> bool:
    t = text.lower()
    return any(k in t for k in HUMAN_KEYWORDS)


def out_of_scope_topic(text: str) -> str | None:
    t = text.lower()
    for k in OUT_OF_SCOPE:
        if k in t:
            return k
    return None


def detect_category(text: str) -> str | None:
    t = text.lower()
    for category, keywords in CATEGORY_KEYWORDS.items():
        if any(k in t for k in keywords):
            return category
    return None


def detect_age(text: str) -> int | None:
    """Extract a plausible child age (3-18) from free text, else None."""
    for m in re.finditer(r"\b(\d{1,2})\b", text):
        age = int(m.group(1))
        if 3 <= age <= 18:
            return age
    words = {"three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
             "nine": 9, "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13,
             "fourteen": 14, "fifteen": 15, "sixteen": 16}
    t = text.lower()
    for w, age in words.items():
        if re.search(rf"\b{w}\b", t):
            return age
    return None


def class_sentence(cls: ClassSession, seats_available: int) -> str:
    """The ONLY way the agent describes a class. All facts come from data."""
    seats = "1 seat left" if seats_available == 1 else f"{seats_available} seats left"
    return (f"{cls.name}, for ages {cls.age_min} to {cls.age_max}, "
            f"{cls.schedule} at {cls.location}. "
            f"Tuition is {cls.tuition_display}. {seats}.")


def price_sentence(cls: ClassSession) -> str:
    return f"The tuition for {cls.name} is {cls.tuition_display}, exactly as listed."
