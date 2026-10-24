"""Tiny OSC 1.0 encoder and UDP sender. Supports i, f, s, T, F args, which is all Ardour needs."""

from __future__ import annotations

import socket
import struct
from typing import Any


def _pad(b: bytes) -> bytes:
    return b + b"\x00" * (4 - len(b) % 4)


def encode(path: str, args: list[Any]) -> bytes:
    tags = ","
    data = b""
    for a in args:
        if a is True:
            tags += "T"
        elif a is False:
            tags += "F"
        elif isinstance(a, int):
            tags += "i"
            data += struct.pack(">i", a)
        elif isinstance(a, float):
            tags += "f"
            data += struct.pack(">f", a)
        elif isinstance(a, str):
            tags += "s"
            data += _pad(a.encode())
        else:
            raise TypeError(f"unsupported OSC arg {a!r}")
    return _pad(path.encode()) + _pad(tags.encode()) + data


class OscSender:
    def __init__(self, host: str = "127.0.0.1", port: int = 3819):
        self.addr = (host, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

    def send(self, path: str, args: list[Any] | None = None) -> None:
        self.sock.sendto(encode(path, list(args or [])), self.addr)

    def close(self) -> None:
        self.sock.close()
