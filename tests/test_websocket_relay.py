"""WebSocket transport + server-layer relay tests (no network needed)."""
import json
import struct
import unittest

from classdesk import websocket as ws
from classdesk.catalog import seed_catalog
from classdesk.config import Config
from classdesk.conversation import Conversation
from classdesk.reservations import ReservationStore
from classdesk.server import relay_events
from classdesk.twilio_relay import RelaySession, voice_twiml


def client_frame(text: str, opcode: int = ws.OP_TEXT, fin: bool = True,
                 mask: bytes = b"\x01\x02\x03\x04") -> bytes:
    """Build a masked client->server frame like Twilio sends."""
    payload = text.encode()
    header = bytearray([(0x80 if fin else 0) | opcode])
    if len(payload) < 126:
        header.append(0x80 | len(payload))
    elif len(payload) <= 0xFFFF:
        header.append(0x80 | 126)
        header += struct.pack(">H", len(payload))
    else:
        header.append(0x80 | 127)
        header += struct.pack(">Q", len(payload))
    masked = bytes(b ^ mask[i % 4] for i, b in enumerate(payload))
    return bytes(header) + mask + masked


class WebSocketFramingTests(unittest.TestCase):
    def test_accept_key_rfc6455_example(self):
        # RFC 6455 section 1.3 worked example.
        self.assertEqual(ws.accept_key("dGhlIHNhbXBsZSBub25jZQ=="),
                         "s3pPLMBiTxaQ9kYGzzhZRbK+xOo=")

    def test_decode_masked_client_frame(self):
        frames, rest = ws.decode_frames(client_frame('{"type":"setup"}'))
        self.assertEqual(rest, b"")
        self.assertEqual(len(frames), 1)
        self.assertEqual(frames[0].opcode, ws.OP_TEXT)
        self.assertEqual(frames[0].payload, b'{"type":"setup"}')

    def test_decode_partial_then_complete(self):
        raw = client_frame("hello relay")
        frames, rest = ws.decode_frames(raw[:5])
        self.assertEqual(frames, [])
        frames, rest = ws.decode_frames(rest + raw[5:])
        self.assertEqual(frames[0].payload, b"hello relay")
        self.assertEqual(rest, b"")

    def test_decode_extended_lengths(self):
        for size in (200, 70_000):  # 16-bit and 64-bit length paths
            frames, rest = ws.decode_frames(client_frame("x" * size))
            self.assertEqual(len(frames[0].payload), size)
            self.assertEqual(rest, b"")

    def test_encode_server_frame_roundtrip(self):
        frames, _ = ws.decode_frames(ws.encode_text('{"type":"text"}'))
        self.assertEqual(frames[0].payload, b'{"type":"text"}')

    def test_fragmented_message_reassembly(self):
        assembler = ws.MessageAssembler()
        part1, _ = ws.decode_frames(client_frame('{"type":"pro', fin=False))
        part2, _ = ws.decode_frames(
            client_frame('mpt"}', opcode=ws.OP_CONTINUATION))
        self.assertEqual(assembler.feed(part1[0]), [])
        self.assertEqual(assembler.feed(part2[0]),
                         [("message", '{"type":"prompt"}')])


class RelayServerLayerTests(unittest.TestCase):
    def setUp(self):
        catalog = seed_catalog()
        self.session = RelaySession(Conversation(catalog, ReservationStore(catalog)))
        self.assembler = ws.MessageAssembler()

    def send(self, raw: bytes):
        frames, rest = ws.decode_frames(raw)
        self.assertEqual(rest, b"")
        outgoing, should_close = relay_events(self.assembler, self.session, frames)
        decoded = []
        for data in outgoing:
            got, _ = ws.decode_frames(data)
            decoded.extend(got)
        return decoded, should_close

    def test_setup_then_prompt_frames(self):
        out, close = self.send(client_frame(json.dumps(
            {"type": "setup", "callSid": "CA123", "from": "+14165550134"})))
        self.assertEqual(out, [])  # greeting comes from TwiML welcomeGreeting
        self.assertFalse(close)
        self.assertEqual(self.session.call_sid, "CA123")

        out, close = self.send(client_frame(json.dumps(
            {"type": "prompt",
             "voicePrompt": "robotics for my 9 year old", "last": True})))
        self.assertEqual(len(out), 1)
        frame = json.loads(out[0].payload)
        self.assertEqual(frame["type"], "text")
        self.assertIn("Robotics Builders", frame["token"])
        self.assertIn("$260.00 CAD", frame["token"])  # exact catalog price

    def test_ping_gets_pong_and_close_closes(self):
        out, close = self.send(client_frame("hb", opcode=ws.OP_PING))
        self.assertEqual(out[0].opcode, ws.OP_PONG)
        self.assertEqual(out[0].payload, b"hb")
        self.assertFalse(close)

        out, close = self.send(client_frame("", opcode=ws.OP_CLOSE))
        self.assertEqual(out[0].opcode, ws.OP_CLOSE)
        self.assertTrue(close)

    def test_handoff_sends_end_frame(self):
        self.send(client_frame(json.dumps({"type": "setup", "callSid": "CA9"})))
        self.send(client_frame(json.dumps(
            {"type": "prompt", "voicePrompt": "Hi"})))
        out, _ = self.send(client_frame(json.dumps(
            {"type": "prompt", "voicePrompt": "I want a discount please"})))
        types = [json.loads(f.payload)["type"] for f in out]
        self.assertEqual(types, ["text", "end"])


class ConfigTests(unittest.TestCase):
    def test_config_from_env(self):
        cfg = Config.from_env({
            "PORT": "10000",
            "CLASSDESK_PUBLIC_WSS_URL": "wss://classdesk.example.com/relay",
            "CLASSDESK_PAYMENT_BASE_URL": "https://pay.example.com/x",
            "TWILIO_ACCOUNT_SID": "AC-test",
            "TWILIO_AUTH_TOKEN": "secret-test",
            "TWILIO_FROM_NUMBER": "+14165550100",
        })
        self.assertEqual(cfg.port, 10000)
        self.assertEqual(cfg.public_wss_url, "wss://classdesk.example.com/relay")
        self.assertTrue(cfg.twilio_configured)

    def test_config_defaults_no_twilio(self):
        cfg = Config.from_env({})
        self.assertEqual(cfg.port, 8080)
        self.assertFalse(cfg.twilio_configured)

    def test_twiml_uses_configured_wss_url(self):
        twiml = voice_twiml("wss://classdesk.example.com/relay")
        self.assertIn('url="wss://classdesk.example.com/relay"', twiml)
        self.assertIn("ConversationRelay", twiml)


if __name__ == "__main__":
    unittest.main()
