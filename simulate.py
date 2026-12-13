#!/usr/bin/env python3
"""Local text-mode simulation of a ClassDesk phone call. No Twilio needed.

Usage:
  python3 simulate.py          # interactive: type as the parent
  python3 simulate.py --demo   # scripted happy-path demo (for the video)
"""
import sys

from classdesk.catalog import seed_catalog
from classdesk.conversation import Conversation
from classdesk.reservations import ReservationStore

DEMO_SCRIPT = [
    "Hi",
    "I'm looking for a robotics class for my 9 year old",
    "option 1",
    "yes",
    "My name is Sarah Lee",
    "416 555 0134",
]


def run_demo() -> None:
    catalog = seed_catalog()
    conv = Conversation(catalog, ReservationStore(catalog))
    print("=== ClassDesk demo call (text simulation) ===")
    for line in DEMO_SCRIPT:
        print(f"\nPARENT: {line}")
        reply = conv.handle(line)
        print(f"AGENT:  {reply.text}")
    print("\n=== End of demo ===")


def run_interactive() -> None:
    catalog = seed_catalog()
    conv = Conversation(catalog, ReservationStore(catalog))
    print("ClassDesk simulation. Type as the parent. Ctrl-C to quit.")
    print("AGENT:  " + conv.handle("").text)
    while True:
        try:
            line = input("PARENT: ")
        except (EOFError, KeyboardInterrupt):
            print()
            return
        reply = conv.handle(line)
        print("AGENT:  " + reply.text)
        if reply.done:
            return


if __name__ == "__main__":
    if "--demo" in sys.argv:
        run_demo()
    else:
        run_interactive()
