#!/usr/bin/env python3
"""Run one of the session's heat tests over Wi-Fi, through Moonraker.

  heat.py check150   step 11: hotend to 150 C for 5 min (indoors)
  heat.py g1 --room C  G1: cold start to 240 C, hold 5 min, work out the heat loss
  heat.py g2         G2/G3: the PETG start. HOMES AND MOVES THE HEAD.
  heat.py g3b --room C  G3b: heat loss with the part fan off, half and full, about 25 min,
                     hotend empty. HOMES AND MOVES THE HEAD.
  heat.py link       CHECK-LINK: hold 50 C for 3 min, nothing moves. Kill it to see the heater drop.

Temperature and power go to <repo>/.local/mpc/logs/<test>-<time>.csv twice a second.
Heaters are turned off when the run ends, on any error, on Ctrl-C, Ctrl-Z or Ctrl-\\, on a reading 5 K over target, and on a
target dropped from outside the run. If a heater-off cannot get through (queued behind a move),
it sends an emergency stop instead. It does not exit until Klipper confirms the heaters are off.
The part fan is stopped after them.

If Wi-Fi or this PC goes away, nothing here can reach the printer. So for the run Klipper's idle
timeout is 60 s, and the script keeps it from expiring: it turns the heaters off about a minute
after the last command finishes. The configured value goes back at the end; a killed or cut-off run
leaves 60 s in force until Klipper restarts or the next run ends. Do not let the PC sleep.
"""

import argparse
import contextlib
import http.client
import json
import os
import signal
import statistics
import sys
import threading
import time
import urllib.request
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import TextIO

PERIOD_S = 0.5
OVER_K = 5.0
HOLD_S = 300.0
LOSS_WINDOW_S = 180.0  # the settled end of the hold
SOAK_S = 90.0  # start_petg.seq: M105;90
TAIL_S = 50.0  # start_petg.seq: M105;50
COOL_S = 300.0  # g3b: the cool-down to watch the hotend fan through
LINK_S = 180.0  # link: the hold that must survive
# The PETG start's pass limits: from M104 S240 to M109 returning, and over 240. Not the wait at the wiper,
# which grows when homing gets quicker although the print starts no later.
TOTAL_LIMIT_S = 72.0
OVER_LIMIT_K = 2.0
IDLE_TIMEOUT_S = 60.0  # how long the heaters stay on without the PC
KEEPALIVE_S = 20.0  # between dwells that keep that timeout from expiring
# Klipper counts motion, not status queries or heat waits, as activity: a dwell is the smallest motion.
DWELL = "G4 P1"
# g3b, W/K: halfway between G1 with the hotend fan running (0.0622) and without it (0.043)
HOTEND_FAN_MIN_LOSS = 0.053
COMMAND_TIMEOUT_S = 1200.0  # the longest wait is the bed reaching 75 C in a cold garage
QUERY_TIMEOUT_S = 5.0
OFF_TRIES = 6
OFF_RETRY_S = 3.0
ROOM_TOLERANCE_K = 5.0  # how far from --room a cold hotend may read
# Bed centre at Z1, where Marlin's tune measured the full-fan value.
PARK = ("G28", "G90", "G1 Z10 F240", "G1 X117.5 Y117.5 F5000", "G1 Z1 F240")
FAN_HOLDS = (("fan-off", "M107"), ("fan-half", "M106 S128"), ("fan-full", "M106 S255"))

HEATERS = ("extruder", "heater_bed")
SETTERS = {"M104": "extruder", "M109": "extruder", "M140": "heater_bed", "M190": "heater_bed"}
# Per test: the highest target each heater may have. A higher one, from anywhere, aborts.
LIMITS = {
    "check150": {"extruder": 150.0, "heater_bed": 0.0},
    "g1": {"extruder": 240.0, "heater_bed": 0.0},
    "g2": {"extruder": 240.0, "heater_bed": 75.0},
    "g3b": {"extruder": 240.0, "heater_bed": 0.0},
    "link": {"extruder": 50.0, "heater_bed": 0.0},
}
MPC_KEYS = (
    "sensor_type", "control", "heater_power", "block_heat_capacity", "sensor_responsiveness",
    "ambient_transfer", "dead_time", "side_heat_capacity", "side_transfer",
)


class HeatError(Exception):
    pass


@dataclass
class Reading:
    temp: float
    target: float
    power: float


@dataclass
class FanHolds:
    losses: dict[str, float]  # W/K by phase: fan-off, fan-half, fan-full
    heated: float  # when M109 S240 was sent
    fan_off_end: float  # the last sample of the fan-off hold


@dataclass
class PetgStart:
    soaked: float  # when M104 S120 was sent
    sent: float  # M104 S240
    arrived: float  # the head at the wiper
    released: float  # M109 returned
    over: float  # the peak over 240, K
    off: float  # when M104 S0 was sent

    @property
    def wait(self) -> float:
        return self.released - self.arrived

    @property
    def total(self) -> float:
        return self.released - self.sent


def is_shut_down(status: dict) -> bool:
    return status.get("webhooks", {}).get("state") == "shutdown"


class Moonraker:
    def __init__(self, host: str, port: int) -> None:
        self.base = f"http://{host}:{port}"
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def _request(self, path: str, body: dict | None, timeout: float) -> object:
        data = None if body is None else json.dumps(body).encode()
        request = urllib.request.Request(self.base + path, data, {"Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return json.load(response)["result"]
        except urllib.error.HTTPError as err:
            try:
                detail = err.read().decode(errors="replace")[:300]
            except (OSError, http.client.HTTPException) as cut:
                detail = f"(body lost: {cut!r})"
            raise HeatError(f"Moonraker {err.code}: {detail}") from err
        except (OSError, http.client.HTTPException, ValueError, KeyError) as err:
            raise HeatError(f"no answer from Moonraker: {err!r}") from err

    def query(self, objects: str) -> dict:
        return self._request(f"/printer/objects/query?{objects}", None, QUERY_TIMEOUT_S)["status"]

    def status(self) -> dict:
        fields = "=temperature,target,power&".join(HEATERS) + "=temperature,target,power"
        return self.query(f"webhooks&print_stats&{fields}")

    def gcode(self, script: str, timeout: float) -> None:
        self._request("/printer/gcode/script", {"script": script}, timeout)

    def configured_idle_timeout(self) -> float:
        """printer.cfg's, not the live one, which a killed run leaves at 60 s."""
        return self.query("configfile=settings")["configfile"]["settings"]["idle_timeout"]["timeout"]

    def emergency_stop(self) -> None:
        self._request("/printer/emergency_stop", {}, QUERY_TIMEOUT_S)

    def heaters_are_off(self) -> bool:
        status = self.status()
        if is_shut_down(status):
            return True
        # A heater missing from the answer is not confirmed off.
        return all(status.get(name, {}).get("target") == 0 for name in HEATERS)


class Session:
    def __init__(self, moonraker: Moonraker, log: TextIO, limits: dict[str, float]) -> None:
        self.moonraker = moonraker
        self.limits = limits
        self.ceilings: dict[str, float] = {}  # heaters a running command drives by itself
        self.targets: dict[str, float] = {}
        self.armed: set[str] = set()
        self.floors: dict[str, float] = {}  # targets set by the finished commands
        self.active = time.monotonic()  # when Klipper last saw motion from this run
        self.answered = threading.Event()  # clear while a command is on its way
        self.answered.set()
        self.new_log(log)

    def new_log(self, log: TextIO) -> None:
        """Write to this file from here on, with the time from 0 again."""
        self.log = log
        self.start = time.monotonic()
        self.samples: list[tuple[float, str, Reading]] = []  # time, phase, hotend
        log.write("t_s,phase,hotend_c,hotend_target,hotend_duty,bed_c,bed_target,bed_duty\n")

    @contextlib.contextmanager
    def ceiling_only(self, heater: str, ceiling: float) -> Iterator[None]:
        """For a command that drives the heater itself: abort only over `ceiling`, reading or target."""
        self.ceilings[heater] = ceiling
        try:
            yield
        finally:
            del self.ceilings[heater]

    def now(self) -> float:
        return time.monotonic() - self.start

    def say(self, text: str) -> None:
        """Log and print. Never raises, as the heater-off reports through it; one of the two may fail."""
        with contextlib.suppress(OSError, ValueError):  # disk full, closed, unencodable
            self.log.write(f"# {self.now():.2f} {text}\n")
            self.log.flush()
        with contextlib.suppress(OSError, ValueError):  # the terminal is gone
            print(f"{self.now():8.1f} s  {text}", flush=True)

    def sample(self, phase: str) -> Reading:
        status = self.moonraker.status()
        if status["webhooks"]["state"] != "ready":
            raise HeatError(f"Klipper is {status['webhooks']['state']}")
        if status["print_stats"]["state"] in ("printing", "paused"):
            raise HeatError("a print started")
        t = self.now()
        readings = {}
        for name in HEATERS:
            heater = status[name]
            readings[name] = Reading(heater["temperature"], heater["target"], heater["power"])
        row = ",".join(f"{r.temp:.3f},{r.target:.0f},{r.power:.4f}" for r in readings.values())
        self.log.write(f"{t:.2f},{phase},{row}\n")
        self.log.flush()
        for name, reading in readings.items():
            self._guard(name, reading)
        self.samples.append((t, phase, readings["extruder"]))
        return readings["extruder"]

    def _guard(self, name: str, reading: Reading) -> None:
        if name in self.ceilings:
            if max(reading.temp, reading.target) > self.ceilings[name]:
                raise HeatError(f"{name} at {reading.temp:.1f} C is over the {self.ceilings[name]:.0f} C ceiling")
            return
        # Hard ceiling, whatever the target says. A test that never heats this heater has none.
        ceiling = self.limits[name]
        if ceiling and reading.temp > ceiling + OVER_K:
            raise HeatError(f"{name} {reading.temp:.1f} C is over {ceiling:.0f} + {OVER_K:.0f} K")
        if reading.target != self.targets.get(name):
            self.targets[name] = reading.target
            self.armed.discard(name)
        floor = self.floors.get(name, 0.0)
        if reading.target < floor:
            # Mainsail's cooldown, the idle timeout, or either of them while the PC slept.
            raise HeatError(f"{name} target is {reading.target:.0f}, below the {floor:.0f} this run set")
        if reading.target == 0:
            return
        if reading.target > self.limits[name]:
            raise HeatError(f"{name} target {reading.target:.0f} is above this test's {self.limits[name]:.0f}")
        # A target lowered under a hot heater is not an overshoot: the limit applies once
        # the reading has come down to the target.
        if reading.temp <= reading.target + 1.0:
            self.armed.add(name)
        if name in self.armed and reading.temp > reading.target + OVER_K:
            raise HeatError(f"{name} {reading.temp:.1f} C is over {reading.target:.0f} + {OVER_K:.0f} K")

    def dwell(self, *before: str) -> None:
        """Send the commands, then a dwell: restarts (or first arms) the idle timeout."""
        self.moonraker.gcode("\n".join((*before, DWELL)), QUERY_TIMEOUT_S)
        self.active = time.monotonic()

    def arm_idle_timeout(self) -> None:
        self.dwell(f"SET_IDLE_TIMEOUT TIMEOUT={IDLE_TIMEOUT_S:g}")

    def run(self, script: str, phase: str) -> float:
        """Send one command, sample until Klipper answers, and return when it did."""
        self.say(f"send {script}")
        word, _, argument = script.partition(" ")
        heater = SETTERS.get(word)
        if heater:
            target = float(argument.removeprefix("S"))
            # A command that lowers a target must not trip on its own change.
            self.floors[heater] = min(self.floors.get(heater, 0.0), target)
        result: dict = {}

        def send() -> None:
            try:
                # One script, so that a heat wait longer than the idle timeout can't end in it firing.
                self.moonraker.gcode(f"{script}\n{DWELL}", COMMAND_TIMEOUT_S)
            except HeatError as err:
                result["error"] = err
            finally:
                result["done"] = self.now()
                self.answered.set()

        thread = threading.Thread(target=send, daemon=True)
        self.answered.clear()
        thread.start()
        while thread.is_alive():
            due = time.monotonic() + PERIOD_S
            self.sample(phase)
            thread.join(max(0.0, due - time.monotonic()))
        if "error" in result:
            raise result["error"]
        self.active = time.monotonic()
        if heater:
            self.floors[heater] = target
        self.say(f"done {script}")
        return result["done"]

    def _watch(self, phase: str, done: Callable[[Reading], bool]) -> None:
        while True:
            due = time.monotonic() + PERIOD_S
            if due - self.active >= KEEPALIVE_S:
                self.dwell()
            if done(self.sample(phase)):
                return
            time.sleep(max(0.0, due - time.monotonic()))

    def hold(self, seconds: float, phase: str) -> None:
        self.say(f"{phase}: {seconds:.0f} s")
        end = time.monotonic() + seconds
        self._watch(phase, lambda _: time.monotonic() >= end)

    def cool(self, temp: float, phase: str) -> None:
        """Sample until the hotend is down to `temp`."""
        self.say(f"{phase}: waiting for the hotend to cool to {temp:.0f} C")
        self._watch(phase, lambda reading: reading.temp <= temp)

    def cool_to_room(self, room: float, phase: str) -> None:
        """Sample until the hotend reads within ROOM_TOLERANCE_K of `room`, from either side: just after a
        RESTART it reads 0.0, which is not a cold hotend."""
        self.say(f"{phase}: waiting for the hotend to be within {ROOM_TOLERANCE_K:.0f} K of {room:.1f} C")
        self._watch(phase, lambda reading: abs(reading.temp - room) <= ROOM_TOLERANCE_K)

    def peak(self, since: float) -> float:
        return max(r.temp for t, _, r in self.samples if t >= since)

    def temps(self, phase: str) -> list[float]:
        return [r.temp for _, p, r in self.samples if p == phase]

    def settled(self, phase: str = "hold") -> list[Reading]:
        rows = [(t, r) for t, p, r in self.samples if p == phase]
        return [r for t, r in rows if t >= rows[-1][0] - LOSS_WINDOW_S]


def try_heaters_off(session: Session) -> bool:
    """One round of switching off. True only when the heaters are certainly off and stay off."""
    moonraker = session.moonraker
    # HEATER_INTERRUPT skips Klipper's command queue and ends a running M109/M190,
    # which would otherwise hold TURN_OFF_HEATERS back.
    for script in ("HEATER_INTERRUPT", "TURN_OFF_HEATERS"):
        try:
            moonraker.gcode(script, QUERY_TIMEOUT_S)
        except HeatError as err:
            session.say(f"{script}: {err}")
    # A command still on its way could reach Klipper after TURN_OFF_HEATERS and heat again.
    # Not Thread.is_alive(): Python 3.11 reports a running thread as stopped after a Ctrl-C in join().
    if not session.answered.wait(OFF_RETRY_S):
        # A shut down Klipper cannot heat, whatever is still on its way. Its answer may never come.
        try:
            if is_shut_down(moonraker.status()):
                session.say("heaters off, confirmed")
                return True
        except Exception as err:  # the emergency stop below has to go out regardless
            session.say(f"state query: {err!r}")
        session.say("a command is still unanswered: EMERGENCY STOP (restart Klipper afterwards)")
    elif moonraker.heaters_are_off():
        session.say("heaters off, confirmed")
        return True
    else:
        session.say("heaters still on: EMERGENCY STOP (restart Klipper afterwards)")
    moonraker.emergency_stop()
    return False


def heaters_off(session: Session) -> None:
    """Return only once the heaters are confirmed off. The stop signals are ignored by now."""
    tries = 0
    while True:
        try:
            if try_heaters_off(session):
                return
        except Exception as err:  # everything, on purpose: the next try has to happen
            session.say(f"heater-off: {err!r}")
        tries += 1
        if tries % OFF_TRIES == 0:
            session.say(
                "HEATERS NOT CONFIRMED OFF: switch the printer off at the mains"
                f" (still trying; once it is off: kill -9 {os.getpid()})"
            )
        time.sleep(OFF_RETRY_S)


def send_after_off(session: Session, script: str, done: str, failed: str) -> None:
    """For after the heaters are off. A shut down Klipper needs nothing sent: its fans are stopped
    and its restart restores the config."""
    for _ in range(OFF_TRIES):
        try:
            if not is_shut_down(session.moonraker.status()):
                session.moonraker.gcode(script, QUERY_TIMEOUT_S)
            session.say(done)
            return
        except HeatError as err:
            session.say(f"{script}: {err}")
            time.sleep(OFF_RETRY_S)
    session.say(failed)


def part_fan_off(session: Session) -> None:
    send_after_off(session, "M107", "part fan off", "PART FAN NOT CONFIRMED OFF: turn it off in Mainsail")


def restore_idle_timeout(session: Session, seconds: float) -> None:
    send_after_off(
        session, f"SET_IDLE_TIMEOUT TIMEOUT={seconds:g}", f"idle timeout back to {seconds:g} s",
        "IDLE TIMEOUT NOT RESTORED: restart Klipper",
    )


def check_idle(moonraker: Moonraker) -> dict:
    """The [extruder] settings of a printer that is ready, not printing and not heating."""
    status = moonraker.status()
    if status["webhooks"]["state"] != "ready":
        raise HeatError(f"Klipper is {status['webhooks']['state']}")
    if status["print_stats"]["state"] in ("printing", "paused"):
        raise HeatError("a print is running")
    if any(status[name]["target"] != 0 for name in HEATERS):
        raise HeatError("a heater already has a target")
    return moonraker.query("configfile=settings")["configfile"]["settings"]["extruder"]


def check_cold(moonraker: Moonraker, room: float) -> None:
    hotend = moonraker.status()["extruder"]["temperature"]
    if abs(hotend - room) > ROOM_TOLERANCE_K:
        raise HeatError(
            f"not a cold start (hotend {hotend:.1f} C, room {room:.1f} C):"
            f" wait until within {ROOM_TOLERANCE_K:.0f} K"
        )


def check_mesh(moonraker: Moonraker) -> None:
    if "default" not in moonraker.query("bed_mesh=profiles")["bed_mesh"]["profiles"]:
        raise HeatError("no saved bed mesh 'default' (do G0 first)")


def preflight(moonraker: Moonraker, test: str, room: float | None) -> tuple[dict, float]:
    """Refuse to start on a printer in the wrong state. Returns the hotend settings and room temperature."""
    settings = check_idle(moonraker)
    if settings.get("sensor_type") != "Marlin beta 3950" or settings.get("control") != "mpc":
        raise HeatError("build 2's [extruder] lines are not on the printer")
    if test in ("g1", "g3b"):
        if room is None:
            raise HeatError(f"{test} works out the loss from the room temperature: pass --room")
        check_cold(moonraker, room)
    if test == "g2":
        check_mesh(moonraker)
    return settings, moonraker.status()["extruder"]["temperature"] if room is None else room


def check150(session: Session, settings: dict, room: float) -> None:
    session.run("M107", "start")
    start = session.now()
    session.run("M109 S150", "heat")
    session.hold(HOLD_S, "hold")
    temps = [r.temp for r in session.settled()]
    session.say(f"peak {session.peak(start):.1f} C; last {LOSS_WINDOW_S:.0f} s: {min(temps):.1f} to {max(temps):.1f} C")


def heat_loss(session: Session, phase: str, settings: dict, room: float) -> float:
    """The loss to the room over the settled end of a hold, in W/K."""
    rows = session.settled(phase)
    temp = statistics.fmean(r.temp for r in rows)
    duty = statistics.fmean(r.power for r in rows)
    loss = float(settings["heater_power"]) * duty / (temp - room)
    session.say(f"reading {temp:.2f} C, duty {duty:.4f}, room {room:.1f} C: loss {loss:.4f} W/K")
    return loss


def g1(session: Session, settings: dict, room: float) -> None:
    session.run("M107", "start")
    start = session.now()
    released = session.run("M109 S240", "heat")
    session.hold(HOLD_S, "hold")
    model = float(settings["ambient_transfer"])
    session.say(f"cold start: M109 returned after {released - start:.1f} s, peak {session.peak(start) - 240:+.1f} K")
    loss = heat_loss(session, "hold", settings, room)
    off = (loss / model - 1) * 100
    if abs(off) <= 5:
        session.say(f"{off:+.1f}% from the configured {model}: go on to G2")
    else:
        session.say(
            f"{off:+.1f}% from the configured {model}: set ambient_transfer and the first"
            f" fan_ambient_transfer value to {loss:.4f}, and recheck on the PC (rank.py --one) before G2"
        )


def petg_start(session: Session) -> PetgStart:
    """Marlin's start_petg.seq in Kalico's commands, up to the release at the wiper and the tail after it.
    G29 L0/F10/A is the saved mesh; the fade is in [bed_mesh]. HOMES AND MOVES THE HEAD."""
    for script in ("M107", "M140 S75"):
        session.run(script, "preheat")
    soaked = session.now()
    for script in ("M104 S120", "TEMPERATURE_WAIT SENSOR=extruder MINIMUM=119 MAXIMUM=121", "M190 S75"):
        session.run(script, "preheat")
    session.hold(SOAK_S, "soak")
    sent = session.now()
    for script in (
        "M104 S240",
        "G28",
        "BED_MESH_PROFILE LOAD=default",
        "G90",
        "G1 X177 Y245 F5000",
        "G1 Z3 F240",
    ):
        session.run(script, "approach")
    arrived = session.run("M400", "approach")  # the clock starts when the head is at the wiper
    released = session.run("M109 S240", "wait")
    session.hold(TAIL_S, "tail")
    over = session.peak(sent) - 240
    off = session.now()
    for script in ("M104 S0", "M140 S0", "G1 Z10 F240", "BED_MESH_CLEAR"):
        session.run(script, "end")
    return PetgStart(soaked, sent, arrived, released, over, off)


def g2(session: Session, settings: dict, room: float) -> None:
    start = petg_start(session)
    verdict = "PASS" if start.total <= TOTAL_LIMIT_S and start.over <= OVER_LIMIT_K else "FAIL"
    session.say(
        f"M104 to release {start.total:.1f} s (at most {TOTAL_LIMIT_S:.1f}),"
        f" peak {start.over:+.1f} K (at most +{OVER_LIMIT_K:g})"
    )
    session.say(f"wait at the wiper {start.wait:.1f} s (information only): {verdict}")


def park(session: Session) -> None:
    for script in PARK:
        session.run(script, "approach")


def fan_holds(session: Session, settings: dict, room: float, min_loss: float) -> FanHolds:
    """From cold: heat to 240 and work out the loss over a hold at each part-fan value. Ends with the
    heater and part fan off and the head lifted. A fan-off loss under min_loss W/K aborts."""
    session.run("M107", "start")
    park(session)
    heated = session.now()
    session.run("M109 S240", "heat")
    session.say("WATCH THE HOTEND FAN until this run ends: if it stops at any point, the run is void")
    losses = {}
    for phase, fan in FAN_HOLDS:
        session.run(fan, phase)
        session.hold(HOLD_S, phase)
        if phase == "fan-off":
            fan_off_end = session.samples[-1][0]
        temps = session.temps(phase)
        session.say(f"{phase}: lowest {min(temps):.1f} C, highest {max(temps):.1f} C")
        losses[phase] = heat_loss(session, phase, settings, room)
        if phase == "fan-off" and losses[phase] < min_loss:
            raise HeatError(
                f"loss {losses[phase]:.4f} W/K with the part fan off is under {min_loss}:"
                " is the hotend fan running?"
            )
    for script in ("M104 S0", "M107", "G1 Z10 F240"):
        session.run(script, "end")
    return FanHolds(losses, heated, fan_off_end)


def g3b(session: Session, settings: dict, room: float) -> None:
    losses = fan_holds(session, settings, room, HOTEND_FAN_MIN_LOSS).losses
    session.say("heater and part fan are off: WATCH THE HOTEND FAN until this run ends")
    session.hold(COOL_S, "cool")

    # Only now: a hotend fan that stopped during any hold or the cool-down voids the numbers.
    session.say("if the hotend fan stopped at any point, the run is void: change nothing in printer.cfg")
    # Kalico draws straight lines between evenly spaced values: fan off first, full last.
    values = settings["fan_ambient_transfer"]
    first, full = values[0], values[-1]
    off = (losses["fan-full"] / full - 1) * 100
    if abs(off) <= 5:
        session.say(f"full fan: {off:+.1f}% from the configured {full}: keep it")
    else:
        session.say(
            f"full fan: {off:+.1f}% from the configured {full}: set the second fan_ambient_transfer"
            f" value to {losses['fan-full']:.4f} in printer.cfg (with Ken's OK)"
        )
        full = losses["fan-full"]
    line = first + (full - first) * 128 / 255
    off = (losses["fan-half"] / line - 1) * 100
    if abs(off) <= 5:
        session.say(f"half fan: {off:+.1f}% from the line at {line:.4f}: two values are enough")
    else:
        session.say(
            f"half fan: {off:+.1f}% from the line at {line:.4f}: fan_ambient_transfer needs three values,"
            f" {first}, {losses['fan-half']:.4f}, {full:.4f}"
        )


def link(session: Session, settings: dict, room: float) -> None:
    session.say(f"to cut the link: kill -9 {os.getpid()}")
    session.run("M109 S50", "heat")
    session.hold(LINK_S, "hold")
    session.say("the heater stayed on: CHECK-LINK's first half passed")


TESTS = {"check150": check150, "g1": g1, "g2": g2, "g3b": g3b, "link": link}


def guarded(session: Session, body: Callable[[], None]) -> int:
    """Run body on a short idle timeout with the stop keys trapped. However it ends, the heaters and
    the part fan are off afterwards and the timeout is back."""
    # Ctrl-Z and Ctrl-\\ too: a suspended or killed run would leave the heaters on.
    stops = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP, signal.SIGQUIT, signal.SIGTSTP)

    def ignore_stops() -> None:
        for number in stops:
            signal.signal(number, signal.SIG_IGN)

    def interrupt(signum: int, frame: object) -> None:
        ignore_stops()  # a second one must not cut the heater-off short
        raise KeyboardInterrupt

    previous = {number: signal.signal(number, interrupt) for number in stops}
    idle_timeout = None
    try:
        idle_timeout = session.moonraker.configured_idle_timeout()
        session.arm_idle_timeout()
        body()
        return 0
    except HeatError as err:
        session.say(f"ABORT: {err}")
    except KeyboardInterrupt:
        session.say("ABORT: interrupted")
    finally:
        ignore_stops()  # nothing may cut the heater-off short
        heaters_off(session)
        part_fan_off(session)
        if idle_timeout is not None:
            restore_idle_timeout(session, idle_timeout)
        for number, handler in previous.items():
            signal.signal(number, handler)
    return 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("test", choices=TESTS)
    parser.add_argument("--host", default="192.168.1.3", help="the phone (default %(default)s)")
    parser.add_argument("--port", type=int, default=7125)
    parser.add_argument("--room", type=float, help="g1 and g3b, required: room temperature from a thermometer")
    parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parents[4] / ".local" / "mpc" / "logs")
    args = parser.parse_args(argv)

    moonraker = Moonraker(args.host, args.port)
    try:
        settings, room = preflight(moonraker, args.test, args.room)
    except HeatError as err:
        print(f"not started: {err}")
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    path = args.out / f"{args.test}-{time.strftime('%Y%m%d-%H%M%S')}.csv"
    with path.open("w") as log:
        session = Session(moonraker, log, LIMITS[args.test])
        session.say(f"{args.test}, room {room:.1f} C, log {path}")
        session.say("extruder " + ", ".join(f"{key}={settings.get(key)}" for key in MPC_KEYS))
        return guarded(session, lambda: TESTS[args.test](session, settings, room))


if __name__ == "__main__":
    sys.exit(main())
