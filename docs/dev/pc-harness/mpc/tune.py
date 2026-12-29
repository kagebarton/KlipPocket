#!/usr/bin/env python3
"""Find the MPC values of a newly fitted hotend from the PC (mpc-autotune-plan.md).

  tune.py log --room C   heat and record, about 1 h 45 min, much of it cooling. HOMES AND MOVES THE HEAD.
  tune.py rank [FOLDER]  fit and pick on this PC, a few minutes. Needs the harness venv (setup.sh).

Run it with the hotend empty, from cold, with someone near the printer. Each step reads what the one before
left in <repo>/.local/mpc/tune/<date-time>/. Heating and the safety cutoffs are heat.py's.
"""

import argparse
import contextlib
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import TextIO

import heat

ROOT = Path(__file__).resolve().parents[4] / ".local" / "mpc" / "tune"
LIMITS = {"extruder": 240.0, "heater_bed": 75.0}
# MPC_CALIBRATE runs the heater flat out to its target and coasts past it: only a ceiling applies.
CALIBRATE_CEILING = 245.0
# Its values drive the recorded runs with R this much lower, or they overshoot enough to trip the abort.
SLOWED_R = 0.6
RESTART_BELOW_C = 50.0
RESTART_TIMEOUT_S = 120.0
QUESTIONS = (
    "sensor_type is set for the new hotend (configured: {sensor_type})",
    "heater_power is set for the new heater (configured: {heater_power:g} W)",
    "max_temp is right for the new hotend (configured: {max_temp:g} C)",
    "the probe offset has been redone",
    "Z has been redone",
    "the bed mesh has been redone, cold",
)


def mpc_set(values: dict) -> str:
    """The MPC_SET line for C, R, A, the three fan losses, and D, M, K."""
    fan = ",".join(f"{v:g}" for v in values["fan"])
    return (
        "MPC_SET HEATER=extruder BLOCK_HEAT_CAPACITY={C:g} SENSOR_RESPONSIVENESS={R:g} AMBIENT_TRANSFER={A:g}"
        " FAN_AMBIENT_TRANSFER={fan} DEAD_TIME={D:g} SIDE_HEAT_CAPACITY={M:g} SIDE_TRANSFER={K:g}"
    ).format(**{**values, "fan": fan})


def log_preflight(moonraker: heat.Moonraker, room: float) -> dict:
    settings = heat.check_idle(moonraker)
    if settings.get("control") != "mpc":
        raise heat.HeatError("[extruder] control is not mpc, which MPC_CALIBRATE needs")
    if moonraker.query("configfile=save_config_pending")["configfile"]["save_config_pending"]:
        raise heat.HeatError("a SAVE_CONFIG is pending and this run's restart would drop it: save or restart first")
    heat.check_mesh(moonraker)
    heat.check_cold(moonraker, room)
    return settings


def confirmed(settings: dict) -> bool:
    """Ask for each thing that has to be done by hand first. Only a yes to all of them counts."""
    for question in QUESTIONS:
        try:
            answer = input(question.format(**settings) + "? [yes/no] ")
        except EOFError:
            return False
        if answer.strip().lower() not in ("y", "yes"):
            return False
    return True


def calibrate(session: heat.Session) -> dict:
    """MPC_CALIBRATE at 200 C over the bed centre, and what it would have saved: C, R, A and the fan losses."""
    session.run("M107", "start")
    heat.park(session)
    with session.ceiling_only("extruder", CALIBRATE_CEILING):
        session.run("MPC_CALIBRATE HEATER=extruder TARGET=200", "calibrate")
    query = "configfile=save_config_pending_items"
    pending = session.moonraker.query(query)["configfile"]["save_config_pending_items"]
    try:
        saved = pending["extruder"]
        return {
            "C": float(saved["block_heat_capacity"]),
            "R": float(saved["sensor_responsiveness"]),
            "A": float(saved["ambient_transfer"]),
            "fan": [float(v) for v in saved["fan_ambient_transfer"].split(",")],
        }
    except (KeyError, TypeError, ValueError) as err:
        raise heat.HeatError(f"MPC_CALIBRATE left no values: {pending}") from err


def restart_klipper(session: heat.Session) -> None:
    """So that the unsaved calibration can't be saved by accident later."""
    session.cool(RESTART_BELOW_C, "cool")
    session.say("send RESTART")
    try:
        session.moonraker.gcode("RESTART", heat.QUERY_TIMEOUT_S)
    except heat.HeatError as err:
        session.say(f"RESTART: {err}")  # the answer can be lost as Klipper goes down
    end = time.monotonic() + RESTART_TIMEOUT_S
    last = "nothing pending was never seen"
    while True:
        try:
            status = session.moonraker.query("webhooks&configfile=save_config_pending")
            last = f"Klipper is {status['webhooks']['state']}, pending {status['configfile']['save_config_pending']}"
            if status["webhooks"]["state"] == "ready" and not status["configfile"]["save_config_pending"]:
                break
        except heat.HeatError as err:
            last = str(err)  # expected while Klipper is down
        if time.monotonic() > end:
            raise heat.HeatError(f"Klipper did not come back from RESTART with nothing pending: {last}")
        time.sleep(heat.PERIOD_S)
    session.arm_idle_timeout()  # the restart put the configured one back


def from_cold(session: heat.Session, room: float, open_log: Callable[[str], TextIO], name: str) -> None:
    """Wait for the hotend to be cold, then start a new file: each fitted run is one, from t = 0."""
    session.cool(room + heat.ROOM_TOLERANCE_K, "cool")
    session.new_log(open_log(name))


def record(session: heat.Session, settings: dict, room: float, open_log: Callable[[str], TextIO]) -> dict:
    """The runs of `log`. Returns what `rank` reads: log.json."""
    calibrated = calibrate(session)
    session.say(f"MPC_CALIBRATE: {calibrated}")
    restart_klipper(session)
    live = {**calibrated, "R": calibrated["R"] * SLOWED_R, "D": 0.0, "M": 0.0, "K": 0.0}
    session.run(mpc_set(live), "set")

    from_cold(session, room, open_log, "g3b.csv")
    # No fan-off threshold: it would be today's hotend's. The reminder to watch the fan stands in.
    holds = heat.fan_holds(session, settings, room, min_loss=0.0)

    from_cold(session, room, open_log, "g2.csv")
    petg = heat.petg_start(session)
    session.say(f"PETG start on the slowed values: waited {petg.wait:.1f} s, peak {petg.over:+.1f} K (not judged)")

    return {
        "room": room,
        "heater_power": float(settings["heater_power"]),
        "sensor_type": settings["sensor_type"],
        "calibrated": calibrated,
        "fan_losses": [holds.losses[phase] for phase, _ in heat.FAN_HOLDS],
        "soak": petg.sent - petg.soaked + 0.5,  # rank.py's scenario heads for 120 from 0.5 s
        "approach": petg.arrived - petg.sent,
        "runs": [
            {"file": "g3b.csv", "room": room, "t_end": holds.fan_off_end,
             "schedule": [[holds.heated, 240.0]], "setting": live},
            {"file": "g2.csv", "room": room, "t_end": petg.off,
             "schedule": [[petg.soaked, 120.0], [petg.sent, 240.0]], "setting": live},
        ],
    }


def cmd_log(args: argparse.Namespace) -> int:
    moonraker = heat.Moonraker(args.host, args.port)
    try:
        settings = log_preflight(moonraker, args.room)
    except heat.HeatError as err:
        print(f"not started: {err}")
        return 1
    if not confirmed(settings):
        print("not started: do that first")
        return 1

    folder = args.root / time.strftime("%Y%m%d-%H%M%S")
    folder.mkdir(parents=True)
    with contextlib.ExitStack() as files:  # open until the heaters are off, which is logged too

        def open_log(name: str) -> TextIO:
            return files.enter_context((folder / name).open("w"))

        session = heat.Session(moonraker, open_log("cal.csv"), LIMITS)
        session.say(f"tune log, room {args.room:.1f} C, in {folder}")

        def body() -> None:
            result = record(session, settings, args.room, open_log)
            (folder / "log.json").write_text(json.dumps(result, indent=2) + "\n")

        code = heat.guarded(session, body)
    if code == 0:
        print("the slowed values stay live until Klipper restarts")
        print(f"next: tune.py rank {folder}")
    return code


def run_folder(args: argparse.Namespace, needs: str) -> Path | None:
    """The folder asked for, or the newest one that has what the step before writes."""
    folder = args.folder or max((found.parent for found in args.root.glob(f"*/{needs}")), default=None)
    if folder is None or not (folder / needs).is_file():
        print(f"no {needs} in {folder or args.root}: run the step before first")
        return None
    return folder


def cmd_rank(args: argparse.Namespace) -> int:
    folder = run_folder(args, "log.json")
    if folder is None:
        return 1
    import picking  # numpy and the kit: the harness venv's, and only this command needs them

    try:
        picking.rank_folder(folder)
    except picking.PickError as err:
        print(f"no picks: {err}")
        return 1
    print(f"next: tune.py try {folder}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    # What each command takes, shared by those that read a run folder or talk to the printer.
    folders = argparse.ArgumentParser(add_help=False)
    folders.add_argument("--root", type=Path, default=ROOT, help="where the run folders are")
    printer = argparse.ArgumentParser(add_help=False)
    printer.add_argument("--host", default="192.168.1.3", help="the phone (default %(default)s)")
    printer.add_argument("--port", type=int, default=7125)

    log = commands.add_parser("log", help="heat and record", parents=[folders, printer])
    log.add_argument("--room", type=float, required=True, help="room temperature from a thermometer")
    log.set_defaults(run=cmd_log)

    rank = commands.add_parser("rank", help="fit and pick, on this PC", parents=[folders])
    rank.add_argument("folder", type=Path, nargs="?", help="default: the newest")
    rank.set_defaults(run=cmd_rank)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
