"""Environment-based configuration.

Every value comes from the environment; nothing secret is hardcoded and
secret values are never logged or returned by any endpoint.

  PORT                        listen port (hosts like Render/Fly/Railway set it)
  HOST                        bind address (default 0.0.0.0 for containers)
  CLASSDESK_PUBLIC_WSS_URL    public wss:// URL Twilio connects back to,
                              e.g. wss://<your-host>/relay
  CLASSDESK_PAYMENT_BASE_URL  checkout base URL used in the SMS payment link
  TWILIO_ACCOUNT_SID          Twilio credentials (placeholders until the
  TWILIO_AUTH_TOKEN           account is verified; read from env only)
  TWILIO_FROM_NUMBER          Twilio voice/SMS number, e.g. +1...
"""
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Config:
    port: int = 8080
    host: str = "0.0.0.0"
    public_wss_url: str = "wss://example.com/relay"
    payment_base_url: str = "https://pay.example.com/checkout"
    twilio_account_sid: str | None = None
    twilio_auth_token: str | None = None
    twilio_from_number: str | None = None

    @property
    def twilio_configured(self) -> bool:
        """True when all Twilio values are present (values never exposed)."""
        return bool(self.twilio_account_sid and self.twilio_auth_token
                    and self.twilio_from_number)

    @classmethod
    def from_env(cls, env: dict | None = None) -> "Config":
        env = os.environ if env is None else env
        try:
            port = int(env.get("PORT", "8080"))
        except ValueError:
            port = 8080
        return cls(
            port=port,
            host=env.get("HOST", "0.0.0.0"),
            public_wss_url=env.get("CLASSDESK_PUBLIC_WSS_URL",
                                   "wss://example.com/relay"),
            payment_base_url=env.get("CLASSDESK_PAYMENT_BASE_URL",
                                     "https://pay.example.com/checkout"),
            twilio_account_sid=env.get("TWILIO_ACCOUNT_SID") or None,
            twilio_auth_token=env.get("TWILIO_AUTH_TOKEN") or None,
            twilio_from_number=env.get("TWILIO_FROM_NUMBER") or None,
        )
