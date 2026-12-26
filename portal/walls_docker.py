#!/usr/local/bin/python3 -IS
"""What Hermes takes for Docker, in its container (portal/walls.py). It decides nothing: it passes on what Hermes wants, and what comes back."""
import json
import os
import socket
import struct
import sys
import threading

args = sys.argv[1:]
door = socket.socket(socket.AF_UNIX)
door.connect("/doors/in/computer.sock")
said = json.dumps(args).encode()
door.sendall(struct.pack("!I", len(said)) + said)


def feed():
    try:
        while data := os.read(0, 65536):
            door.sendall(data)
        door.shutdown(socket.SHUT_WR)
    except OSError:
        pass


if args[:1] == ["exec"] and "-i" in args[1:4]:
    threading.Thread(target=feed, daemon=True).start()
back = door.makefile("rb")
code = 125
while len(head := back.read(5)) == 5:
    kind, size = struct.unpack("!BI", head)
    data = back.read(size)
    if kind == 3:
        code = int(data)
        break
    while data:
        data = data[os.write(kind, data):]
os._exit(code if 0 <= code < 256 else 1)
