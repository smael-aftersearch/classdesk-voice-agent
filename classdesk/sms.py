"""SMS sending. Locally mocked; swap in Twilio Programmable Messaging live.

TODO (live): implement TwilioSmsSender using TWILIO_ACCOUNT_SID /
TWILIO_AUTH_TOKEN / TWILIO_FROM_NUMBER from the environment. Never hardcode
credentials in this public repository.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


@dataclass
class SentMessage:
    to: str
    body: str


@dataclass
class MockSmsSender:
    """Records messages instead of sending them. Used in simulation/tests."""
    sent: list[SentMessage] = field(default_factory=list)

    def send(self, to: str, body: str) -> SentMessage:
        msg = SentMessage(to=to, body=body)
        self.sent.append(msg)
        print(f"[mock SMS -> {to}] {body}")
        return msg


def payment_link(reservation_code: str) -> str:
    base = os.environ.get("CLASSDESK_PAYMENT_BASE_URL", "https://pay.example.com/checkout")
    return f"{base}?reservation={reservation_code}"
