"""Twilio Conversation Relay adapter.

Conversation Relay connects a live phone call to your server over a
WebSocket. Twilio handles speech-to-text and text-to-speech; your server
receives JSON messages and replies with text tokens to speak.

Incoming message types handled here: setup, prompt, dtmf, interrupt, error.
Outgoing: {"type": "text", "token": ..., "last": true} to speak, and
{"type": "end", "handoffData": ...} to end/transfer the call.

Transport: server.py serves the WebSocket endpoint at GET /relay using the
stdlib-only RFC 6455 implementation in classdesk/websocket.py — no
third-party dependency. Each connection gets its own RelaySession.

Remaining live steps (Smael's accounts, see README "Deploy + connect Twilio"):
  1. Finish Twilio account phone verification, claim a voice number.
  2. Deploy behind public HTTPS/WSS and set CLASSDESK_PUBLIC_WSS_URL.
  3. Point the number's Voice webhook at POST /twilio/voice.
  Never commit real credentials to this public repository.
"""
from __future__ import annotations

import json
from xml.sax.saxutils import escape

from .config import Config
from .conversation import Conversation

WELCOME = ("Hi, thanks for calling ClassDesk! I can help you find a class "
           "and hold a seat. How old is your child, and what activity "
           "are they interested in?")


def voice_twiml(wss_url: str | None = None) -> str:
    """TwiML returned to Twilio when a call comes in."""
    if wss_url is None:
        wss_url = Config.from_env().public_wss_url
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        "<Response><Connect>"
        f'<ConversationRelay url="{escape(wss_url)}" '
        f'welcomeGreeting="{escape(WELCOME)}" />'
        "</Connect></Response>"
    )


class RelaySession:
    """One phone call. Feed it raw JSON frames, get JSON frames back."""

    def __init__(self, conversation: Conversation):
        self.conversation = conversation
        self.call_sid: str | None = None
        self.from_number: str | None = None

    def handle_message(self, raw: str) -> list[str]:
        try:
            msg = json.loads(raw)
        except (ValueError, TypeError):
            return []
        kind = msg.get("type")

        if kind == "setup":
            self.call_sid = msg.get("callSid")
            self.from_number = msg.get("from")
            return []  # welcome greeting is spoken by Twilio from TwiML

        if kind == "prompt":
            text = msg.get("voicePrompt", "")
            reply = self.conversation.handle(text)
            frames = [json.dumps({"type": "text", "token": reply.text, "last": True})]
            if reply.handoff:
                frames.append(json.dumps({
                    "type": "end",
                    "handoffData": json.dumps({"reason": "human_handoff",
                                               "callSid": self.call_sid}),
                }))
            elif reply.done:
                frames.append(json.dumps({
                    "type": "end",
                    "handoffData": json.dumps({"reason": "completed",
                                               "reservation": reply.reservation_code}),
                }))
            return frames

        if kind == "dtmf":
            digit = str(msg.get("digit", ""))
            reply = self.conversation.handle(digit)
            return [json.dumps({"type": "text", "token": reply.text, "last": True})]

        if kind in ("interrupt", "error"):
            # Caller barged in, or Twilio reported an error: stay silent and
            # let the next prompt drive the conversation.
            return []

        return []
