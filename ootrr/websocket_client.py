"""A small WebSocket client (RFC 6455) on the standard library, for the Archipelago server (`ootrr/ap_client.py`).

Text messages, ws:// and wss://, the permessage-deflate extension (RFC 7692: Archipelago's server warns clients
without it). Enough for Archipelago's JSON protocol without adding a dependency to the desktop app.
"""

from __future__ import annotations

import base64
import hashlib
import os
import socket
import ssl
import struct
import threading
import zlib
from urllib.parse import urlsplit

GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
OP_CONT, OP_TEXT, OP_BINARY, OP_CLOSE, OP_PING, OP_PONG = 0x0, 0x1, 0x2, 0x8, 0x9, 0xA
MAX_MESSAGE = 64 * 1024 * 1024  # a data package of every game is a few MiB
DEFLATE = "permessage-deflate"
TAIL = b"\x00\x00\xff\xff"  # end of a sync flush, left out of a compressed message


class WebSocketError(OSError):
    pass


def accept_key(key: str) -> str:
    return base64.b64encode(hashlib.sha1((key + GUID).encode("ascii")).digest()).decode("ascii")


def encode_frame(opcode: int, payload: bytes, mask: bytes | None, rsv1: bool = False) -> bytes:
    """One final frame; `mask` (4 bytes) for a client's frame, None for a server's; `rsv1`: compressed message."""
    head = bytes([0x80 | (0x40 if rsv1 else 0) | opcode])
    n = len(payload)
    bit = 0x80 if mask else 0
    if n < 126:
        head += bytes([bit | n])
    elif n < 1 << 16:
        head += bytes([bit | 126]) + struct.pack(">H", n)
    else:
        head += bytes([bit | 127]) + struct.pack(">Q", n)
    if not mask:
        return head + payload
    return head + mask + bytes(b ^ mask[i & 3] for i, b in enumerate(payload))


class _Reader:
    def __init__(self, sock) -> None:
        self.sock = sock
        self.buf = b""

    def exactly(self, n: int) -> bytes:
        while len(self.buf) < n:
            chunk = self.sock.recv(max(65536, n - len(self.buf)))
            if not chunk:
                raise WebSocketError("connection closed")
            self.buf += chunk
        out, self.buf = self.buf[:n], self.buf[n:]
        return out

    def frame(self) -> tuple[bool, bool, int, bytes]:
        """(final, rsv1, opcode, payload)"""
        b0, b1 = self.exactly(2)
        n = b1 & 0x7F
        if n == 126:
            n = struct.unpack(">H", self.exactly(2))[0]
        elif n == 127:
            n = struct.unpack(">Q", self.exactly(8))[0]
        if n > MAX_MESSAGE:
            raise WebSocketError(f"frame of {n} bytes")
        mask = self.exactly(4) if b1 & 0x80 else None
        payload = self.exactly(n)
        if mask:
            payload = bytes(b ^ mask[i & 3] for i, b in enumerate(payload))
        return bool(b0 & 0x80), bool(b0 & 0x40), b0 & 0x0F, payload


class WebSocket:
    """`send(text)` from any thread; `recv()` from one thread: the next text message, None once closed."""

    def __init__(self, url: str, timeout: float = 10.0) -> None:
        parts = urlsplit(url)
        if parts.scheme not in ("ws", "wss"):
            raise ValueError(f"not a ws:// or wss:// address: {url}")
        host = parts.hostname or "localhost"
        port = parts.port or (443 if parts.scheme == "wss" else 80)
        sock = socket.create_connection((host, port), timeout=timeout)
        try:
            if parts.scheme == "wss":
                sock = ssl.create_default_context().wrap_socket(sock, server_hostname=host)
            key = base64.b64encode(os.urandom(16)).decode("ascii")
            path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            hostport = host if parts.port is None else f"{host}:{port}"
            sock.sendall((f"GET {path} HTTP/1.1\r\nHost: {hostport}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                          f"Sec-WebSocket-Key: {key}\r\nSec-WebSocket-Version: 13\r\n"
                          f"Sec-WebSocket-Extensions: {DEFLATE}\r\nUser-Agent: OoTRR\r\n\r\n")
                         .encode("ascii"))
            reader = _Reader(sock)
            while b"\r\n\r\n" not in reader.buf:
                chunk = sock.recv(4096)
                if not chunk:
                    raise WebSocketError("connection closed during the handshake")
                reader.buf += chunk
                if len(reader.buf) > 65536:
                    raise WebSocketError("handshake answer too long")
            head, reader.buf = reader.buf.split(b"\r\n\r\n", 1)
            lines = head.decode("latin-1").split("\r\n")
            if len(lines[0].split()) < 2 or lines[0].split()[1] != "101":
                raise WebSocketError(f"the server refused the WebSocket: {lines[0]}")
            headers = {k.strip().lower(): v.strip() for k, _, v in (line.partition(":") for line in lines[1:])}
            if headers.get("sec-websocket-accept") != accept_key(key):
                raise WebSocketError("bad Sec-WebSocket-Accept")
            params = [p.strip().lower() for p in headers.get("sec-websocket-extensions", "").split(";")]
            if params[0] not in ("", DEFLATE):
                raise WebSocketError(f"unknown WebSocket extension: {params[0]}")
            sock.settimeout(None)
        except BaseException:
            sock.close()
            raise
        self.sock = sock
        self.reader = reader
        self.lock = threading.Lock()
        self.closed = False
        self.deflate = params[0] == DEFLATE
        self.inflater = zlib.decompressobj(-15)
        self.inflate_reset = "server_no_context_takeover" in params

    def _send(self, opcode: int, payload: bytes, rsv1: bool = False) -> None:
        with self.lock:
            self.sock.sendall(encode_frame(opcode, payload, os.urandom(4), rsv1))

    def send(self, text: str) -> None:
        data = text.encode("utf-8")
        if not self.deflate:
            self._send(OP_TEXT, data)
            return
        # a new compressor per message: no client context takeover, always allowed
        comp = zlib.compressobj(9, zlib.DEFLATED, -15)
        data = comp.compress(data) + comp.flush(zlib.Z_SYNC_FLUSH)
        self._send(OP_TEXT, data[:-4] if data.endswith(TAIL) else data, rsv1=True)

    def recv(self) -> str | None:
        parts: list[bytes] = []
        opcode, compressed = None, False
        while True:
            try:
                fin, rsv1, op, payload = self.reader.frame()
            except (OSError, ValueError):
                self.closed = True
                return None
            if op == OP_PING:
                self._send(OP_PONG, payload)
                continue
            if op == OP_PONG:
                continue
            if op == OP_CLOSE:
                self.closed = True
                try:
                    self._send(OP_CLOSE, payload[:2])
                except OSError:
                    pass
                return None
            if op != OP_CONT:
                opcode, parts, compressed = op, [], rsv1
            parts.append(payload)
            if sum(map(len, parts)) > MAX_MESSAGE:
                raise WebSocketError("message too long")
            if fin:
                data = b"".join(parts)
                if compressed:
                    if not self.deflate:
                        raise WebSocketError("compressed message without the extension")
                    if self.inflate_reset:
                        self.inflater = zlib.decompressobj(-15)
                    data = self.inflater.decompress(data + TAIL, MAX_MESSAGE)
                if opcode == OP_TEXT:
                    return data.decode("utf-8")
                # binary: not used by Archipelago, ignored

    def close(self) -> None:
        if not self.closed:
            self.closed = True
            try:
                self._send(OP_CLOSE, struct.pack(">H", 1000))
            except OSError:
                pass
        try:
            self.sock.close()
        except OSError:
            pass


def connect(address: str, timeout: float = 10.0) -> WebSocket:
    """`address`: ws://..., wss://... or host:port (wss first, then ws, as Archipelago's clients do)."""
    if "://" in address:
        return WebSocket(address, timeout)
    try:
        return WebSocket(f"wss://{address}", timeout)
    except (OSError, ssl.SSLError):
        return WebSocket(f"ws://{address}", timeout)
