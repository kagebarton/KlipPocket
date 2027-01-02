"""heat.py against a fake Moonraker on this PC: python3 -m unittest test_heat (from this folder).

The fake keeps the Klipper behaviours the script depends on: commands queue behind each other,
HEATER_INTERRUPT skips the queue and ends a heat wait, a move cannot be interrupted, and the idle
timeout counts from the last motion, drops the heaters only between commands, and first arms on motion.
"""

import io
import json
import os
import signal
import tempfile
import threading
import time
import unittest
import urllib.error
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import heat

heat.PERIOD_S = 0.02
heat.HOLD_S = 0.6
heat.LOSS_WINDOW_S = 0.3
heat.SOAK_S = 0.1
heat.TAIL_S = 0.1
heat.COOL_S = 0.1
heat.QUERY_TIMEOUT_S = 0.3
heat.OFF_RETRY_S = 0.05

RATE_K_PER_S = 600.0
ROOM = 20.0


class Printer:
    def __init__(self) -> None:
        self.queue = threading.Lock()
        self.temp = {"extruder": ROOM, "heater_bed": ROOM}
        self.target = {"extruder": 0.0, "heater_bed": 0.0}
        self.state = "ready"
        self.print_state = "standby"
        self.profiles = {"default": {}}
        self.sensor = "Marlin beta 3950"
        self.interrupts = 0
        self.sent: list[str] = []
        self.fan = 0  # M106's S value
        self.losses = {0: 0.0654, 128: 0.0837, 255: 0.1018}  # W/K at each part-fan value
        self.updated = time.monotonic()
        self.lock = threading.Lock()
        self.slow_moves = 0.05
        self.on_command = lambda script: None
        self.on_arrival = lambda script: None  # before the command reaches Klipper's queue
        self.estopped = False
        self.down = 0  # requests still to be refused
        self.hidden: set[str] = set()  # heaters whose target is left out of the status
        self.idle_timeout = 600.0
        self.moved: float | None = None  # the last motion; None until the first, as the timer isn't set
        self.idled = 0  # times the idle timeout fired
        self.heat_wait_s = 0.0  # extra time a heat wait takes
        self.pending: dict = {}  # what SAVE_CONFIG would write

    def step(self) -> None:
        with self.lock:
            now = time.monotonic()
            change = (now - self.updated) * RATE_K_PER_S
            self.updated = now
            for name, temp in self.temp.items():
                goal = self.target[name] or ROOM
                self.temp[name] = temp + max(-change, min(change, goal - temp))
            if self.moved is not None and not self.queue.locked() and now - self.moved > self.idle_timeout:
                self.moved = None
                self.idled += 1
                self.target = dict.fromkeys(self.target, 0.0)

    def reading(self, name: str) -> float:
        return self.temp[name]

    def configfile(self) -> dict:
        extruder = {
            "sensor_type": self.sensor, "control": "mpc", "max_temp": 300.0,
            "heater_power": 53.0, "ambient_transfer": 0.0654,
            "fan_ambient_transfer": [0.0654, 0.1018],
        }
        return {
            "settings": {"extruder": extruder, "idle_timeout": {"timeout": 600.0}},
            "save_config_pending": bool(self.pending),
            "save_config_pending_items": self.pending,
        }

    def run(self, script: str) -> None:
        """One request: its lines run without anything else getting in between."""
        lines = script.split("\n")
        if lines == ["HEATER_INTERRUPT"]:
            self.sent.append(script)
            self.interrupts += 1
            return
        self.on_arrival(lines[0])
        with self.queue:
            for line in lines:
                self.sent.append(line)
                if self.state != "ready":
                    raise RuntimeError(f"Klipper is {self.state}")
                self.on_command(line)
                self.execute(line)

    def execute(self, line: str) -> None:
        word, *args = line.split()
        value = float(args[0][1:]) if args and args[0].startswith("S") and args[0][1:].isdigit() else 0.0
        name = "heater_bed" if word in ("M140", "M190") else "extruder"
        if word in ("M104", "M109", "M140", "M190"):
            self.target[name] = value
        if word in ("M106", "M107"):
            self.fan = int(value)
        if word == "TURN_OFF_HEATERS":
            self.target = dict.fromkeys(self.target, 0.0)
        if word == "SET_IDLE_TIMEOUT":
            self.idle_timeout = float(args[0].split("=")[1])
        if word in ("M109", "M190", "TEMPERATURE_WAIT"):
            # TEMPERATURE_WAIT SENSOR=extruder MINIMUM=119 MAXIMUM=121
            goal = float(args[1].split("=")[1]) + 1 if word == "TEMPERATURE_WAIT" else self.target[name]
            seen = self.interrupts
            end = time.monotonic() + self.heat_wait_s
            while True:
                self.step()
                if abs(self.temp[name] - goal) <= 1.0 and time.monotonic() >= end:
                    break
                if seen != self.interrupts or self.state != "ready":
                    raise RuntimeError("Command interrupted")
                time.sleep(0.01)
        if word in ("G28", "M400"):
            time.sleep(self.slow_moves)
        if word in ("G1", "G4", "G28", "M400", "M106", "M107"):
            self.moved = time.monotonic()


class Handler(BaseHTTPRequestHandler):
    printer: Printer

    def log_message(self, *args: object) -> None:
        pass

    def reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass  # the script gave up on a queued command, as it should

    def refused(self) -> bool:
        if not self.printer.down:
            return False
        self.printer.down -= 1
        self.reply(503, {"error": {"message": "unreachable"}})
        return True

    def do_GET(self) -> None:
        if self.refused():
            return
        printer = self.printer
        printer.step()
        # Every object, whatever was asked for.
        status = {
            "webhooks": {"state": printer.state},
            "print_stats": {"state": printer.print_state},
            "configfile": printer.configfile(),
            "bed_mesh": {"profiles": printer.profiles},
        }
        for name in printer.temp:
            target = printer.target[name]
            # The duty that holds 240 C in a 20 C room against this loss.
            power = printer.losses[printer.fan] * 220 / 53 if target else 0.0
            status[name] = {"temperature": printer.reading(name), "target": target, "power": power}
            if name in printer.hidden:
                del status[name]["target"]
        self.reply(200, {"result": {"status": status}})

    def do_POST(self) -> None:
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if self.refused():
            return
        if self.path == "/printer/emergency_stop":
            self.printer.estopped = True
            self.printer.state = "shutdown"
            self.printer.fan = 0  # [fan] shutdown_speed is 0
            self.printer.target = dict.fromkeys(self.printer.target, 0.0)  # a shutdown cuts the heaters
            return self.reply(200, {"result": "ok"})
        try:
            self.printer.run(body["script"])
        except RuntimeError as err:
            return self.reply(400, {"error": {"message": str(err)}})
        self.reply(200, {"result": "ok"})


class FakeMoonraker(unittest.TestCase):
    """A fake printer behind a local Moonraker, and a folder for the logs."""

    printer_class = Printer

    def setUp(self) -> None:
        self.printer = self.printer_class()
        handler = type("Bound", (Handler,), {"printer": self.printer})
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.dir = tempfile.TemporaryDirectory()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.dir.cleanup()

    def assert_off(self) -> None:
        self.assertEqual(self.printer.target, {"extruder": 0.0, "heater_bed": 0.0})
        self.assertEqual(self.printer.fan, 0)


class HeatTest(FakeMoonraker):
    def run_heat(self, test: str, *extra: str) -> tuple[int, str]:
        argv = [test, "--host", "127.0.0.1", "--port", str(self.server.server_port), "--out", self.dir.name, *extra]
        output = io.StringIO()
        with redirect_stdout(output):
            code = heat.main(argv)
        return code, output.getvalue()

    def moonraker(self) -> heat.Moonraker:
        return heat.Moonraker("127.0.0.1", self.server.server_port)

    def press_during(self, command: str, number: signal.Signals) -> None:
        def press(script: str) -> None:
            if script == command:
                threading.Timer(0.05, os.kill, (os.getpid(), number)).start()

        self.printer.on_command = press

    def test_check150_runs_and_ends_with_heaters_off(self) -> None:
        code, output = self.run_heat("check150")
        self.assertEqual(code, 0, output)
        self.assertIn("heaters off, confirmed", output)
        self.assert_off()
        self.assertEqual(len(list(Path(self.dir.name).glob("check150-*.csv"))), 1)

    def test_g1_works_out_the_loss(self) -> None:
        code, output = self.run_heat("g1", "--room", "20")
        self.assertEqual(code, 0, output)
        self.assertIn("loss 0.0654 W/K", output)
        self.assertIn("go on to G2", output)

    def test_g2_sends_the_start_sequence_and_passes(self) -> None:
        code, output = self.run_heat("g2")
        self.assertEqual(code, 0, output)
        self.assertIn("PASS", output)
        sent = self.printer.sent
        self.assertLess(sent.index("G28"), sent.index("BED_MESH_PROFILE LOAD=default"))
        self.assertLess(sent.index("M400"), sent.index("M109 S240"))
        self.assert_off()

    def test_g2_fails_a_start_over_the_limit_from_m104(self) -> None:
        with mock.patch.object(heat, "TOTAL_LIMIT_S", 0.01):
            code, output = self.run_heat("g2")
        self.assertEqual(code, 0, output)
        self.assertIn("FAIL", output)

    def test_g3b_holds_three_fan_levels_low_over_the_bed_centre(self) -> None:
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 0, output)
        for loss in ("loss 0.0654", "loss 0.0837", "loss 0.1018"):
            self.assertIn(loss, output)
        self.assertIn("keep it", output)
        self.assertIn("two values are enough", output)
        wanted = [
            "G28", "G1 X117.5 Y117.5 F5000", "G1 Z1 F240", "M109 S240",
            "M106 S128", "M106 S255", "M104 S0", "M107", "G1 Z10 F240",
        ]
        sent = iter(self.printer.sent)
        self.assertTrue(all(script in sent for script in wanted), self.printer.sent)
        self.assertIn(",cool,", next(Path(self.dir.name).glob("g3b-*.csv")).read_text())
        self.assert_off()

    def test_g3b_gives_its_verdicts_after_the_cool_down_with_the_fan_condition(self) -> None:
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 0, output)
        position = 0
        for text in (
            "WATCH THE HOTEND FAN", "if it stops at any point, the run is void",
            "fan-off: ", "fan-half: ", "fan-full: ", "cool: ",
            "if the hotend fan stopped at any point, the run is void", "full fan: ", "half fan: ",
        ):
            self.assertIn(text, output[position:])
            position = output.index(text, position) + len(text)
        # No verdict may show up before the condition it depends on.
        for verdict in ("full fan: ", "half fan: "):
            self.assertEqual(output.count(verdict), 1, output)

    def test_g3b_asks_for_the_measured_full_fan_value(self) -> None:
        self.printer.losses = {0: 0.0654, 128: 0.0928, 255: 0.12}
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 0, output)
        self.assertIn("set the second fan_ambient_transfer value to 0.1200", output)
        # The line to judge half fan by is the one through the new value.
        self.assertIn("two values are enough", output)

    def test_g3b_asks_for_three_values_when_half_is_off_the_line(self) -> None:
        self.printer.losses = {0: 0.0654, 128: 0.095, 255: 0.1018}
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 0, output)
        self.assertIn("needs three values, 0.0654, 0.0950, 0.1018", output)

    def test_g3b_aborts_without_the_hotend_fan(self) -> None:
        self.printer.losses = {0: 0.043, 128: 0.06, 255: 0.08}
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 1, output)
        self.assertIn("is the hotend fan running?", output)
        self.assertNotIn("M106 S128", self.printer.sent)
        self.assert_off()

    def test_stop_key_with_the_part_fan_on_stops_it_after_the_heaters(self) -> None:
        self.press_during("M106 S255", signal.SIGINT)
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 1, output)
        self.assertIn("ABORT: interrupted", output)
        sent = self.printer.sent
        after = sent[sent.index("TURN_OFF_HEATERS"):]
        self.assertEqual(after, ["TURN_OFF_HEATERS", "M107", "SET_IDLE_TIMEOUT TIMEOUT=600"], sent)
        self.assert_off()

    def test_overshoot_with_the_part_fan_on_stops_it(self) -> None:
        def climb(script: str) -> None:
            if script == "M106 S128":
                self.printer.step = lambda: None
                self.printer.temp["extruder"] = 250.0

        self.printer.on_command = climb
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 1, output)
        self.assertIn("over 240 + 5", output)
        self.assert_off()

    def test_a_lost_connection_still_ends_with_the_part_fan_off(self) -> None:
        def drop(script: str) -> None:
            if script == "M106 S255":
                self.printer.down = 30

        self.printer.on_command = drop
        code, output = self.run_heat("g3b", "--room", "20")
        self.assertEqual(code, 1, output)
        self.assertIn("part fan off", output)
        self.assert_off()

    def test_a_part_fan_that_will_not_stop_is_reported(self) -> None:
        moonraker = self.moonraker()
        session = heat.Session(moonraker, io.StringIO(), heat.LIMITS["g3b"])
        with mock.patch.object(moonraker, "gcode", side_effect=heat.HeatError("refused")):
            with redirect_stdout(io.StringIO()) as output:
                heat.part_fan_off(session)
        self.assertIn("PART FAN NOT CONFIRMED OFF", output.getvalue())

    def test_overshoot_during_a_heat_wait_interrupts_it(self) -> None:
        def stuck(script: str) -> None:
            if script == "M109 S150":
                def overshoot() -> None:
                    time.sleep(0.02)  # below target: armed
                    self.printer.temp["extruder"] = 190.0
                    self.printer.step = lambda: None  # M109 never releases
                self.printer.temp["extruder"] = 100.0
                self.printer.step = lambda: None
                threading.Thread(target=overshoot, daemon=True).start()

        self.printer.on_command = stuck
        code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertIn("over 150 + 5", output)
        self.assertIn("heaters off, confirmed", output)
        self.assertFalse(self.printer.estopped)
        self.assert_off()

    def test_abort_during_a_move_uses_the_emergency_stop(self) -> None:
        self.printer.slow_moves = 3.0

        def hot(script: str) -> None:
            if script == "G28":
                def overshoot() -> None:
                    time.sleep(0.6)
                    self.printer.step = lambda: None
                    self.printer.temp["extruder"] = 250.0
                threading.Thread(target=overshoot, daemon=True).start()

        self.printer.on_command = hot
        code, output = self.run_heat("g2")
        self.assertEqual(code, 1, output)
        self.assertIn("EMERGENCY STOP", output)
        self.assertTrue(self.printer.estopped)

    def test_stop_keys_turn_heaters_off(self) -> None:
        for number in (signal.SIGINT, signal.SIGQUIT, signal.SIGTSTP):
            with self.subTest(number.name):
                # If heat.py leaves the signal alone, fail here; do not suspend or kill the test run.
                previous = signal.signal(number, lambda *args: None)
                self.addCleanup(signal.signal, number, previous)
                self.press_during("M109 S150", number)
                code, output = self.run_heat("check150")
                self.assertEqual(code, 1, output)
                self.assertIn("ABORT: interrupted", output)
                self.assert_off()

    def test_a_second_ctrl_c_cannot_cut_the_heater_off(self) -> None:
        say = heat.Session.say

        def press_again(session: heat.Session, text: str) -> None:
            say(session, text)
            if text == "ABORT: interrupted":
                signal.raise_signal(signal.SIGINT)

        self.press_during("M109 S150", signal.SIGINT)
        with mock.patch.object(heat.Session, "say", press_again):
            code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertIn("heaters off, confirmed", output)
        self.assert_off()

    def test_a_command_still_on_its_way_is_not_confirmed_off(self) -> None:
        def late(script: str) -> None:
            if script == "M109 S150":
                os.kill(os.getpid(), signal.SIGINT)
                time.sleep(1.0)  # TURN_OFF_HEATERS overtakes it

        self.printer.on_arrival = late
        code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertIn("still unanswered: EMERGENCY STOP", output)
        self.assertGreater(output.index("heaters off, confirmed"), output.rindex("still unanswered"))
        self.assertTrue(self.printer.estopped)
        self.assert_off()

    def test_a_shutdown_is_off_even_if_the_answer_never_comes(self) -> None:
        release = threading.Event()
        self.addCleanup(release.set)

        def lost(script: str) -> None:
            if script == "M109 S150":
                os.kill(os.getpid(), signal.SIGINT)
                release.wait(5)  # far longer than the heater-off should take

        self.printer.on_arrival = lost
        code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertEqual(output.count("EMERGENCY STOP"), 1, output)
        self.assertGreater(output.index("heaters off, confirmed"), output.index("EMERGENCY STOP"))
        self.assert_off()

    def test_a_cooldown_from_elsewhere_aborts(self) -> None:
        hold = heat.Session.hold

        def cooled(session: heat.Session, seconds: float, phase: str) -> None:
            self.printer.target["extruder"] = 0.0
            hold(session, seconds, phase)

        with mock.patch.object(heat.Session, "hold", cooled):
            code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertIn("extruder target is 0, below the 150 this run set", output)
        self.assert_off()

    def test_the_runs_own_cooldown_is_not_a_drop(self) -> None:
        def slow_answer(script: str) -> None:
            if script == "M104 S0":
                self.printer.target["extruder"] = 0.0
                time.sleep(0.1)  # sampled while the command is still unanswered

        self.printer.on_command = slow_answer
        code, output = self.run_heat("g2")
        self.assertEqual(code, 0, output)

    def test_a_target_from_elsewhere_aborts(self) -> None:
        def meddle(script: str) -> None:
            if script == "M109 S150":
                threading.Timer(0.4, self.printer.target.__setitem__, ("heater_bed", 60.0)).start()

        self.printer.on_command = meddle
        code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertIn("above this test's 0", output)
        self.assert_off()

    def test_a_lost_connection_is_retried_past_the_mains_warning(self) -> None:
        def drop(script: str) -> None:
            if script == "M109 S150":
                self.printer.down = 30  # more than OFF_TRIES rounds of requests

        self.printer.on_command = drop
        code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        warning = output.index("switch the printer off at the mains")
        self.assertGreater(output.index("heaters off, confirmed"), warning)
        self.assert_off()

    def test_a_dead_log_does_not_stop_the_heater_off(self) -> None:
        class FullDisk(io.StringIO):
            full = False

            def write(self, text: str) -> int:
                if self.full:
                    raise OSError(28, "No space left on device")
                return super().write(text)

        log = FullDisk()
        session = heat.Session(self.moonraker(), log, heat.LIMITS["check150"])
        log.full = True
        self.printer.target["extruder"] = 150.0
        with redirect_stdout(io.StringIO()) as output:
            heat.heaters_off(session)
        self.assertIn("heaters off, confirmed", output.getvalue())
        self.assert_off()

    def test_an_unexpected_error_does_not_end_the_heater_off(self) -> None:
        moonraker = self.moonraker()
        session = heat.Session(moonraker, io.StringIO(), heat.LIMITS["check150"])
        answers = [TypeError("odd answer"), True]
        with mock.patch.object(moonraker, "heaters_are_off", side_effect=answers):
            with redirect_stdout(io.StringIO()) as output:
                heat.heaters_off(session)
        self.assertIn("odd answer", output.getvalue())
        self.assertIn("heaters off, confirmed", output.getvalue())

    def test_an_unreadable_error_body_is_still_a_heat_error(self) -> None:
        moonraker = self.moonraker()
        body = mock.Mock()
        body.read.side_effect = ConnectionResetError("reset")
        error = urllib.error.HTTPError(moonraker.base, 500, "error", {}, body)
        with mock.patch.object(moonraker.opener, "open", side_effect=error):
            with self.assertRaisesRegex(heat.HeatError, "Moonraker 500: .body lost"):
                moonraker.status()

    def test_a_missing_target_is_not_confirmed_off(self) -> None:
        self.assertTrue(self.moonraker().heaters_are_off())
        self.printer.hidden = {"extruder"}
        self.assertFalse(self.moonraker().heaters_are_off())

    def test_a_hot_heater_over_the_ceiling_aborts_during_a_cool_down(self) -> None:
        def climb(script: str) -> None:
            if script.startswith("TEMPERATURE_WAIT"):
                self.printer.step = lambda: None
                self.printer.temp["extruder"] = 260.0

        self.printer.on_command = climb
        code, output = self.run_heat("g2")
        self.assertEqual(code, 1, output)
        self.assertIn("over 240 + 5", output)
        self.assert_off()

    def test_the_idle_timeout_is_short_for_the_run_only(self) -> None:
        seen = []
        self.printer.on_command = lambda script: seen.append(self.printer.idle_timeout) if "M109" in script else None
        code, output = self.run_heat("check150")
        self.assertEqual(code, 0, output)
        self.assertEqual(seen, [60.0])
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_an_abort_puts_the_idle_timeout_back(self) -> None:
        self.press_during("M109 S150", signal.SIGINT)
        code, output = self.run_heat("check150")
        self.assertEqual(code, 1, output)
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_the_configured_idle_timeout_goes_back_after_a_killed_run(self) -> None:
        self.printer.idle_timeout = 60.0  # what the killed run left live
        code, output = self.run_heat("check150")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.printer.idle_timeout, 600.0)

    def test_dwells_keep_a_long_hold_and_a_long_heat_wait_heated(self) -> None:
        self.printer.heat_wait_s = 0.6
        with mock.patch.multiple(heat, IDLE_TIMEOUT_S=0.3, KEEPALIVE_S=0.1):
            code, output = self.run_heat("check150")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.printer.idled, 0)

    def test_a_link_check_holds_50_c_and_moves_nothing(self) -> None:
        with mock.patch.multiple(heat, IDLE_TIMEOUT_S=0.3, KEEPALIVE_S=0.1, LINK_S=0.8):
            code, output = self.run_heat("link")
        self.assertEqual(code, 0, output)
        self.assertEqual(self.printer.idled, 0)
        self.assertFalse({line.split()[0] for line in self.printer.sent} & {"G1", "G28"})

    def test_a_pc_that_goes_away_leaves_the_heaters_to_the_idle_timeout(self) -> None:
        # A heat target and no motion at all: the timer has to be armed by the script itself.
        session = heat.Session(self.moonraker(), io.StringIO(), heat.LIMITS["check150"])
        with mock.patch.object(heat, "IDLE_TIMEOUT_S", 0.2), redirect_stdout(io.StringIO()):
            session.arm_idle_timeout()
            session.run("M104 S150", "heat")
            time.sleep(0.4)  # nothing more from this PC
            self.printer.step()
        self.assertEqual(self.printer.target["extruder"], 0.0)

    def test_refusals_leave_the_printer_alone(self) -> None:
        g1 = ("g1", "--room", "20")
        cases = {
            "a print is running": (g1, lambda: setattr(self.printer, "print_state", "printing")),
            "already has a target": (g1, lambda: self.printer.target.__setitem__("extruder", 200.0)),
            "[extruder] lines": (g1, lambda: setattr(self.printer, "sensor", "Generic 3950")),
            "pass --room": (("g1",), lambda: None),
            "not a cold start": (g1, lambda: self.printer.temp.__setitem__("extruder", 27.0)),
            "no saved bed mesh": (("g2",), lambda: setattr(self.printer, "profiles", {})),
            "g3b works out the loss": (("g3b",), lambda: None),
            "wait until within": (("g3b", "--room", "12"), lambda: None),
        }
        for reason, (argv, arrange) in cases.items():
            with self.subTest(reason):
                self.setUp()
                arrange()
                self.printer.updated = time.monotonic() + 60  # hold the temperatures still
                code, output = self.run_heat(*argv)
                self.assertEqual(code, 1)
                self.assertIn(reason, output)
                self.assertEqual(self.printer.sent, [])
                self.tearDown()
        self.setUp()


if __name__ == "__main__":
    unittest.main()
