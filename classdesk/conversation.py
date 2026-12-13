"""Conversation state machine for the voice flow.

States: GREET -> ASK_DETAILS -> OFFER -> CONFIRM -> ASK_NAME -> ASK_PHONE
        -> DONE, with HANDOFF reachable from anywhere.

The same machine drives the local text simulation and the Twilio
Conversation Relay handler, so what you demo locally is what callers get.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum, auto

from . import guardrails
from .catalog import Catalog, ClassSession
from .reservations import ClassFull, ReservationStore
from .sms import MockSmsSender, payment_link


class State(Enum):
    GREET = auto()
    ASK_DETAILS = auto()
    OFFER = auto()
    CONFIRM = auto()
    ASK_NAME = auto()
    ASK_PHONE = auto()
    DONE = auto()
    HANDOFF = auto()


@dataclass
class Reply:
    text: str
    state: State
    done: bool = False
    handoff: bool = False
    reservation_code: str | None = None


@dataclass
class Conversation:
    catalog: Catalog
    store: ReservationStore
    sms: MockSmsSender = field(default_factory=MockSmsSender)
    state: State = State.GREET
    age: int | None = None
    category: str | None = None
    offered: list[ClassSession] = field(default_factory=list)
    chosen: ClassSession | None = None
    parent_name: str | None = None
    misses: int = 0

    # -- helpers ---------------------------------------------------------
    def _handoff(self, reason: str) -> Reply:
        self.state = State.HANDOFF
        return Reply(
            text=("I want to make sure you get the right help, so I'll connect "
                  f"you with a member of our team. {reason}"),
            state=self.state, done=True, handoff=True)

    def _offer(self) -> Reply:
        matches = [c for c in self.catalog.search(age=self.age, category=self.category)
                   if self.store.seats_available(c.id) > 0]
        if not matches:
            self.state = State.ASK_DETAILS
            return Reply(
                text=("I don't see any classes with open seats matching that right now. "
                      "Would you like to try a different age or activity, "
                      "or should I connect you with our team?"),
                state=self.state)
        self.offered = matches[:3]
        self.state = State.OFFER
        lines = [f"Option {i + 1}: " + guardrails.class_sentence(
            c, self.store.seats_available(c.id)) for i, c in enumerate(self.offered)]
        return Reply(
            text="Here's what I found. " + " ".join(lines) +
                 " Which option would you like, or say 'human' to talk to our team?",
            state=self.state)

    # -- main entry ------------------------------------------------------
    def handle(self, user_text: str) -> Reply:
        text = (user_text or "").strip()

        if self.state in (State.DONE, State.HANDOFF):
            return Reply(text="Thanks for calling ClassDesk. Goodbye!",
                         state=self.state, done=True,
                         handoff=self.state == State.HANDOFF)

        if guardrails.wants_human(text):
            return self._handoff("One moment please.")

        topic = guardrails.out_of_scope_topic(text)
        if topic and self.state != State.GREET:
            return self._handoff(
                "That question is outside what I can answer from our class catalog.")

        handler = {
            State.GREET: self._on_greet,
            State.ASK_DETAILS: self._on_details,
            State.OFFER: self._on_offer,
            State.CONFIRM: self._on_confirm,
            State.ASK_NAME: self._on_name,
            State.ASK_PHONE: self._on_phone,
        }[self.state]
        return handler(text)

    # -- state handlers --------------------------------------------------
    def _on_greet(self, text: str) -> Reply:
        self.state = State.ASK_DETAILS
        # The first utterance may already contain age/category.
        self.age = guardrails.detect_age(text)
        self.category = guardrails.detect_category(text)
        if self.age is not None or self.category is not None:
            return self._offer()
        return Reply(
            text=("Hi, thanks for calling ClassDesk! I can help you find a class "
                  "and hold a seat. How old is your child, and what activity "
                  "are they interested in?"),
            state=self.state)

    def _on_details(self, text: str) -> Reply:
        age = guardrails.detect_age(text)
        category = guardrails.detect_category(text)
        if age is not None:
            self.age = age
        if category is not None:
            self.category = category
        if self.age is None and self.category is None:
            self.misses += 1
            if self.misses >= 2:
                return self._handoff("I'm having trouble understanding.")
            return Reply(text=("Sorry, I didn't catch that. Could you tell me your "
                               "child's age, or an activity like art, robotics, "
                               "coding, music, or sport?"),
                         state=self.state)
        self.misses = 0
        return self._offer()

    def _on_offer(self, text: str) -> Reply:
        t = text.lower()
        chosen = None
        m = re.search(r"\b(?:option\s*)?([1-3])\b", t)
        if m and int(m.group(1)) <= len(self.offered):
            chosen = self.offered[int(m.group(1)) - 1]
        else:
            for c in self.offered:
                if c.name.lower() in t or c.category in t:
                    chosen = c
                    break
        if chosen is None:
            # Maybe they changed their mind about age/category.
            age = guardrails.detect_age(text)
            category = guardrails.detect_category(text)
            if age is not None or category is not None:
                if age is not None:
                    self.age = age
                if category is not None:
                    self.category = category
                return self._offer()
            self.misses += 1
            if self.misses >= 2:
                return self._handoff("I'm having trouble understanding.")
            return Reply(text="Please say option 1, 2, or 3, or the class name.",
                         state=self.state)
        self.misses = 0
        self.chosen = chosen
        self.state = State.CONFIRM
        return Reply(
            text=(guardrails.class_sentence(chosen, self.store.seats_available(chosen.id)) +
                  " Shall I hold a seat in this class for you?"),
            state=self.state)

    def _on_confirm(self, text: str) -> Reply:
        t = text.lower()
        if re.search(r"\b(yes|yeah|yep|sure|ok|okay|please do|go ahead)\b", t):
            self.state = State.ASK_NAME
            return Reply(text="Great. May I have your name for the reservation?",
                         state=self.state)
        if re.search(r"\b(no|nope|not|different|other)\b", t):
            self.chosen = None
            return self._offer()
        return Reply(text="Please say yes to hold the seat, or no to see other options.",
                     state=self.state)

    def _on_name(self, text: str) -> Reply:
        name = re.sub(r"^(my name is|i am|i'm|this is)\s+", "", text, flags=re.I).strip()
        if len(name) < 2:
            return Reply(text="Sorry, could you repeat your name?", state=self.state)
        self.parent_name = name.title()
        self.state = State.ASK_PHONE
        return Reply(
            text=(f"Thanks, {self.parent_name}. What mobile number should I text "
                  "the payment link to?"),
            state=self.state)

    def _on_phone(self, text: str) -> Reply:
        digits = re.sub(r"\D", "", text)
        if len(digits) < 7:
            return Reply(text="That number looks too short. Please say the full "
                              "mobile number, including area code.", state=self.state)
        assert self.chosen is not None and self.parent_name is not None
        try:
            reservation = self.store.reserve(self.chosen.id, self.parent_name, digits)
        except ClassFull:
            self.chosen = None
            offer = self._offer()
            offer.text = ("I'm sorry, that class just filled up. " + offer.text)
            return offer
        link = payment_link(reservation.code)
        minutes = int(self.store.hold_seconds // 60)
        self.sms.send(digits,
                      f"ClassDesk: seat held in {self.chosen.name} "
                      f"({self.chosen.tuition_display}). Pay within {minutes} minutes "
                      f"to confirm: {link} Reservation {reservation.code}")
        self.state = State.DONE
        return Reply(
            text=(f"Done! I've held a seat in {self.chosen.name} for you, "
                  f"{self.parent_name}. Your reservation code is {reservation.code}. "
                  f"I've texted a payment link to your mobile. Please complete "
                  f"payment within {minutes} minutes or the seat will be released. "
                  "Thanks for calling ClassDesk!"),
            state=self.state, done=True, reservation_code=reservation.code)
