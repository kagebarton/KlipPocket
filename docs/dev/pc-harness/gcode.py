"""Send G-code to a running klippy over its API socket and print what it says.

Usage: gcode.py <socket> <seconds> [gcode ...]
With no G-code it only listens, which is how a knob or button test is logged.
"""
import json
import socket
import sys
import time


def main() -> None:
    path, duration, scripts = sys.argv[1], float(sys.argv[2]), sys.argv[3:]
    sock = socket.socket(socket.AF_UNIX)
    sock.connect(path)

    def send(msg: dict) -> None:
        sock.sendall(json.dumps(msg).encode() + b"\x03")

    send({"id": 1, "method": "gcode/subscribe_output", "params": {"response_template": {}}})
    for line in scripts:
        send({"id": 2, "method": "gcode/script", "params": {"script": line}})
    sock.settimeout(0.2)
    buf = b""
    start = time.time()
    while time.time() - start < duration:
        try:
            buf += sock.recv(65536)
        except socket.timeout:
            continue
        while b"\x03" in buf:
            raw, buf = buf.split(b"\x03", 1)
            msg = json.loads(raw)
            if "params" in msg:
                print(f"{time.time() - start:7.3f} {msg['params']['response']}", flush=True)
            elif "error" in msg:
                print("ERR", msg["error"], flush=True)


main()
