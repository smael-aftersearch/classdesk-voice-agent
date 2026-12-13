"""HTTP + WebSocket server (stdlib only, no dependencies).

Endpoints:
  GET  /health          -> {"status": "ok"}
  GET  /classes         -> catalog with live seat counts (JSON)
  POST /simulate        -> {"session_id": "...", "text": "..."} text-mode call
  POST /twilio/voice    -> TwiML that connects the call to Conversation Relay
  GET  /relay           -> WebSocket endpoint Twilio Conversation Relay
                           connects to (JSON setup/prompt/dtmf frames in,
                           text/end frames out, via RelaySession)

Config comes from the environment (see classdesk/config.py): PORT, HOST,
CLASSDESK_PUBLIC_WSS_URL, CLASSDESK_PAYMENT_BASE_URL, TWILIO_*.

Run:  python3 -m classdesk.server [port]     (port arg overrides $PORT)
"""
from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import websocket as ws
from .catalog import seed_catalog
from .config import Config
from .conversation import Conversation
from .reservations import ReservationStore
from .twilio_relay import RelaySession, voice_twiml

CONFIG = Config.from_env()
CATALOG = seed_catalog()
STORE = ReservationStore(CATALOG)
SESSIONS: dict[str, Conversation] = {}


def relay_events(assembler: ws.MessageAssembler, session: RelaySession,
                 frames: list[ws.Frame]) -> tuple[list[bytes], bool]:
    """Pure server-layer logic: decoded frames -> bytes to send back.

    Returns (outgoing_frame_bytes, should_close). Kept network-free so the
    full Conversation Relay flow is unit-testable without sockets.
    """
    outgoing: list[bytes] = []
    should_close = False
    for frame in frames:
        for kind, payload in assembler.feed(frame):
            if kind == "ping":
                outgoing.append(ws.encode_frame(payload, ws.OP_PONG))
            elif kind == "close":
                outgoing.append(ws.encode_frame(b"", ws.OP_CLOSE))
                should_close = True
            elif kind == "message":
                for reply in session.handle_message(payload):
                    outgoing.append(ws.encode_text(reply))
    return outgoing, should_close


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep demo output clean
        pass

    def _send(self, code: int, body: str, content_type: str = "application/json"):
        data = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    # -- WebSocket /relay -------------------------------------------------
    def _handle_relay(self):
        key = self.headers.get("Sec-WebSocket-Key", "")
        if self.headers.get("Upgrade", "").lower() != "websocket" or not key:
            self._send(426, json.dumps(
                {"error": "WebSocket upgrade required (Twilio Conversation Relay)"}))
            return
        self.send_response(101, "Switching Protocols")
        self.send_header("Upgrade", "websocket")
        self.send_header("Connection", "Upgrade")
        self.send_header("Sec-WebSocket-Accept", ws.accept_key(key))
        self.end_headers()
        self.close_connection = True

        # One call = one conversation, sharing catalog + reservation store.
        session = RelaySession(Conversation(CATALOG, STORE))
        assembler = ws.MessageAssembler()
        buffer = b""
        try:
            while True:
                chunk = self.connection.recv(65536)
                if not chunk:
                    break
                buffer += chunk
                frames, buffer = ws.decode_frames(buffer)
                outgoing, should_close = relay_events(assembler, session, frames)
                for data in outgoing:
                    self.connection.sendall(data)
                if should_close:
                    break
        except (ConnectionError, OSError):
            pass  # caller hung up / network drop: nothing to clean up

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/relay":
            self._handle_relay()
        elif path == "/health":
            self._send(200, json.dumps({"status": "ok"}))
        elif path == "/classes":
            rows = [{
                "id": c.id, "name": c.name, "category": c.category,
                "ages": [c.age_min, c.age_max], "schedule": c.schedule,
                "location": c.location, "tuition": c.tuition_display,
                "capacity": c.capacity,
                "seats_available": STORE.seats_available(c.id),
            } for c in CATALOG.all()]
            self._send(200, json.dumps(rows, indent=2))
        else:
            self._send(404, json.dumps({"error": "not found"}))

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        if self.path == "/twilio/voice":
            self._send(200, voice_twiml(CONFIG.public_wss_url), "text/xml")
            return
        if self.path == "/simulate":
            try:
                payload = json.loads(raw or b"{}")
            except ValueError:
                self._send(400, json.dumps({"error": "invalid JSON"}))
                return
            session_id = str(payload.get("session_id", "default"))
            conv = SESSIONS.setdefault(session_id, Conversation(CATALOG, STORE))
            reply = conv.handle(str(payload.get("text", "")))
            self._send(200, json.dumps({
                "reply": reply.text, "state": reply.state.name,
                "done": reply.done, "handoff": reply.handoff,
                "reservation_code": reply.reservation_code,
            }))
            return
        self._send(404, json.dumps({"error": "not found"}))


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else CONFIG.port
    server = ThreadingHTTPServer((CONFIG.host, port), Handler)
    print(f"ClassDesk listening on http://{CONFIG.host}:{port} "
          f"(relay: ws://{CONFIG.host}:{port}/relay, "
          f"public WSS: {CONFIG.public_wss_url}, "
          f"Twilio configured: {CONFIG.twilio_configured})", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
