"""CHECK-150 driver: cold start to 150 C, hold 5 min, 160 for 2 min, back to 150 for 2 min, heaters off.

Usage: check150.py <klippy socket> <out.csv>
Talks to a running klippy over its API socket. Heaters go off on any exit: end of the run, Ctrl-C, an
error, klippy shutting down, or a reading above target + 5 K. Hotend only; the bed is never touched.
"""
import json
import socket
import sys
import time

ABORT_OVER_K = 5.0
STEPS = [  # (target C, seconds to hold once within 1 K of it)
    (150.0, 300.0),
    (160.0, 120.0),
    (150.0, 120.0),
]
if len(sys.argv) > 3:  # a second run from a hot start: steps from index N on
    STEPS = STEPS[int(sys.argv[3]):]
REACH_TIMEOUT_S = 600.0
POLL_S = 0.5


class Klippy:
    def __init__(self, path: str) -> None:
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.connect(path)
        self.sock.settimeout(5.0)
        self.buf = b""
        self.next_id = 1

    def call(self, method: str, params: dict) -> dict:
        ident = self.next_id
        self.next_id += 1
        self.sock.sendall(json.dumps({"id": ident, "method": method, "params": params}).encode() + b"\x03")
        while True:
            while b"\x03" not in self.buf:
                self.buf += self.sock.recv(65536)
            raw, self.buf = self.buf.split(b"\x03", 1)
            msg = json.loads(raw)
            if msg.get("id") == ident:
                if "error" in msg:
                    raise RuntimeError(msg["error"])
                return msg["result"]

    def gcode(self, script: str) -> None:
        self.call("gcode/script", {"script": script})

    def hotend(self) -> tuple[float, float, float]:
        result = self.call("objects/query", {"objects": {"extruder": ["temperature", "target", "power"]}})
        state = result["status"]["extruder"]
        return state["temperature"], state["target"], state["power"]


def run(klippy: Klippy, out) -> None:
    t0 = time.time()
    peak = {}
    near: set[float] = set()

    def sample(target: float) -> float:
        temp, _, power = klippy.hotend()
        out.write(f"{time.time() - t0:.2f},{target},{temp:.3f},{power:.4f}\n")
        out.flush()
        peak[target] = max(peak.get(target, -1e9), temp)
        # Coming down from a higher step the reading is above the new target until it has cooled to it:
        # the limit applies only once the reading has been within 1 K of the target.
        if temp <= target + 1.0:
            near.add(target)
        if target in near and temp > target + ABORT_OVER_K:
            raise RuntimeError(f"{temp:.1f} C is over target {target:.0f} + {ABORT_OVER_K:.0f} K")
        return temp

    for target, hold in STEPS:
        print(f"{time.time() - t0:7.1f} s  M104 S{target:.0f}", flush=True)
        klippy.gcode(f"M104 S{target:.0f}")
        reach_by = time.time() + REACH_TIMEOUT_S
        while abs(sample(target) - target) > 1.0:
            if time.time() > reach_by:
                raise RuntimeError(f"did not reach {target:.0f} C in {REACH_TIMEOUT_S:.0f} s")
            time.sleep(POLL_S)
        print(f"{time.time() - t0:7.1f} s  reached {target:.0f}, holding {hold:.0f} s", flush=True)
        end = time.time() + hold
        while time.time() < end:
            sample(target)
            time.sleep(POLL_S)
        print(f"{time.time() - t0:7.1f} s  peak so far {peak[target]:.2f} C", flush=True)


def main() -> None:
    klippy = Klippy(sys.argv[1])
    try:
        with open(sys.argv[2], "w") as out:
            out.write("t_s,target_c,temp_c,power\n")
            run(klippy, out)
        print("done", flush=True)
    finally:
        try:
            klippy.gcode("M104 S0")
            print("heater off sent", flush=True)
        except (OSError, RuntimeError) as err:
            print(f"HEATER OFF NOT CONFIRMED ({err}): switch the printer off at the mains", flush=True)


main()
