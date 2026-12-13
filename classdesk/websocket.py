"""Minimal RFC 6455 WebSocket framing, standard library only.

Twilio Conversation Relay speaks JSON text frames over a WebSocket.
That is a small, well-specified subset of RFC 6455, so instead of adding
the `websockets` dependency this module implements exactly what the
relay needs:

  - opening handshake accept key (Sec-WebSocket-Accept),
  - decoding masked client frames (incl. 16/64-bit lengths, fragmentation),
  - encoding unmasked server text / pong / close frames.

The framing functions are pure and unit-tested without any network.
"""
from __future__ import annotations

import base64
import hashlib
import struct
from dataclasses import dataclass

_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"

OP_CONTINUATION = 0x0
OP_TEXT = 0x1
OP_BINARY = 0x2
OP_CLOSE = 0x8
OP_PING = 0x9
OP_PONG = 0xA


def accept_key(sec_websocket_key: str) -> str:
    """Value for the Sec-WebSocket-Accept handshake response header."""
    digest = hashlib.sha1((sec_websocket_key.strip() + _GUID).encode("ascii")).digest()
    return base64.b64encode(digest).decode("ascii")


@dataclass
class Frame:
    opcode: int
    payload: bytes
    fin: bool = True


def encode_frame(payload: bytes, opcode: int = OP_TEXT) -> bytes:
    """Encode one server->client frame (never masked, per RFC 6455)."""
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(length)
    elif length <= 0xFFFF:
        header.append(126)
        header += struct.pack(">H", length)
    else:
        header.append(127)
        header += struct.pack(">Q", length)
    return bytes(header) + payload


def encode_text(text: str) -> bytes:
    return encode_frame(text.encode("utf-8"), OP_TEXT)


def decode_frames(buffer: bytes) -> tuple[list[Frame], bytes]:
    """Decode every complete frame in ``buffer``.

    Returns (frames, remaining_bytes). Incomplete trailing data is kept in
    ``remaining_bytes`` so callers can append the next socket read.
    Client frames are masked per RFC 6455; unmasked frames are also
    accepted (useful for local test clients).
    """
    frames: list[Frame] = []
    buf = buffer
    while True:
        if len(buf) < 2:
            break
        b0, b1 = buf[0], buf[1]
        fin = bool(b0 & 0x80)
        opcode = b0 & 0x0F
        masked = bool(b1 & 0x80)
        length = b1 & 0x7F
        offset = 2
        if length == 126:
            if len(buf) < offset + 2:
                break
            length = struct.unpack(">H", buf[offset:offset + 2])[0]
            offset += 2
        elif length == 127:
            if len(buf) < offset + 8:
                break
            length = struct.unpack(">Q", buf[offset:offset + 8])[0]
            offset += 8
        mask = b""
        if masked:
            if len(buf) < offset + 4:
                break
            mask = buf[offset:offset + 4]
            offset += 4
        if len(buf) < offset + length:
            break
        payload = bytearray(buf[offset:offset + length])
        if masked:
            for i in range(length):
                payload[i] ^= mask[i % 4]
        frames.append(Frame(opcode=opcode, payload=bytes(payload), fin=fin))
        buf = buf[offset + length:]
    return frames, buf


class MessageAssembler:
    """Reassembles fragmented messages; passes control frames through.

    feed(frame) returns a list of events:
      ("message", text)  complete (possibly fragmented) text message
      ("ping", payload)  caller should reply with a pong
      ("close", payload) caller should close the connection
    """

    def __init__(self) -> None:
        self._fragments: bytearray | None = None

    def feed(self, frame: Frame) -> list[tuple[str, object]]:
        if frame.opcode == OP_PING:
            return [("ping", frame.payload)]
        if frame.opcode == OP_CLOSE:
            return [("close", frame.payload)]
        if frame.opcode == OP_PONG:
            return []
        if frame.opcode in (OP_TEXT, OP_BINARY):
            if frame.fin:
                return [("message", frame.payload.decode("utf-8", "replace"))]
            self._fragments = bytearray(frame.payload)
            return []
        if frame.opcode == OP_CONTINUATION and self._fragments is not None:
            self._fragments += frame.payload
            if frame.fin:
                text = bytes(self._fragments).decode("utf-8", "replace")
                self._fragments = None
                return [("message", text)]
        return []
