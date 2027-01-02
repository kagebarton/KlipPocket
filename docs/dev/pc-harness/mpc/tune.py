#!/usr/bin/env python3
"""Find the MPC values of a newly fitted hotend from the PC (mpc-autotune-plan.md).

  tune.py log --room C   heat and record, about 1 h 45 min, much of it cooling. HOMES AND MOVES THE HEAD.
  tune.py rank [FOLDER]  fit and pick on this PC, a few minutes. Needs the harness venv (setup.sh).
  tune.py try [FOLDER] --room C
                         a PETG start on each pick, and the winner's again from cold; prints the [extruder]
                         lines. --only N... runs some of the picks. HOMES AND MOVES THE HEAD.

Run it with the hotend empty, from cold, with someone near the printer. Each step reads what the one before
left in <repo>/.local/mpc/tune/<date-time>/, the newest unless FOLDER says otherwise. Heating and the safety
cutoffs are heat.py's.
"""

import argparse
import contextlib
import json
import statistics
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
RESTART_WARNING = "unsaved MPC values are still in Klipper: RESTART it, and do NOT run SAVE_CONFIG"


class TuneSession(heat.Session):
    """Knows whether it may have left a calibration pending or MPC_SET values live."""

    unsaved = False

    def run(self, script: str, phase: str) -> float:
        if script.startswith(("MPC_CALIBRATE", "MPC_SET")):
            self.unsaved = True  # before it is sent: one cut off here may still have taken effect
        return super().run(script, phase)


def warn_unsaved(session: TuneSession) -> None:
    if session.unsaved:
        session.say(RESTART_WARNING)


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
    query = "configfile=save_config_pending_items"
    pending = moonraker.query(query)["configfile"]["save_config_pending_items"]
    if "block_heat_capacity" in pending.get("extruder", {}):
        raise heat.HeatError(RESTART_WARNING)  # an earlier run's calibration: not to be saved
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


def calibrate(session: TuneSession) -> dict:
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


def restart_klipper(session: TuneSession) -> None:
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
    session.unsaved = False
    session.arm_idle_timeout()  # the restart put the configured one back


def from_cold(session: TuneSession, room: float, open_log: Callable[[str], TextIO], name: str) -> None:
    """Wait for the hotend to be cold, then start a new file: each fitted run is one, from t = 0."""
    session.cool_to_room(room, "cool")
    session.new_log(open_log(name))


def record(session: TuneSession, settings: dict, room: float, open_log: Callable[[str], TextIO]) -> dict:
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

        session = TuneSession(moonraker, open_log("cal.csv"), LIMITS)
        session.say(f"tune log, room {args.room:.1f} C, in {folder}")

        def body() -> None:
            result = record(session, settings, args.room, open_log)
            (folder / "log.json").write_text(json.dumps(result, indent=2) + "\n")

        try:
            code = heat.guarded(session, body)
        finally:
            warn_unsaved(session)
    if code == 0:
        print(f"next: tune.py rank {folder}")
    return code


def try_preflight(moonraker: heat.Moonraker, picks: dict) -> None:
    settings = heat.check_idle(moonraker)
    if settings.get("control") != "mpc":
        raise heat.HeatError("[extruder] control is not mpc")
    recorded = (picks["heater_power"], picks["sensor_type"])
    if (float(settings["heater_power"]), settings["sensor_type"]) != recorded:
        raise heat.HeatError(
            f"the picks are for heater_power {recorded[0]:g} and sensor_type {recorded[1]}, not the configured ones"
        )
    heat.check_mesh(moonraker)


def winner(trials: list[dict]) -> int | None:
    """Ruling 6: of the picks within 2 K in every start, the fastest; one that also made 72 s every time goes
    before one that didn't."""
    starts: dict[int, list[dict]] = {}
    for trial_ in trials:
        starts.setdefault(trial_["pick"], []).append(trial_)
    within = {
        number: tried for number, tried in starts.items()
        if all("failed" not in t and t["peak"] <= heat.OVER_LIMIT_K for t in tried)
    }
    quick = {
        number: tried for number, tried in within.items() if all(t["total"] <= heat.TOTAL_LIMIT_S for t in tried)
    }
    best = quick or within
    return min(best, key=lambda n: (statistics.fmean(t["total"] for t in best[n]), n), default=None)


def describe_trial(trial_: dict) -> str:
    name = f"pick {trial_['pick']}" + (", again from cold" if trial_["repeat"] else "")
    if "failed" in trial_:
        return f"{name}: failed: {trial_['failed']}"
    return (
        f"{name}: waited {trial_['wait']:.1f} s at the wiper, {trial_['total']:.1f} s from M104 to release,"
        f" peak {trial_['peak']:+.1f} K"
    )


def pick_values(picks: dict, number: int) -> dict:
    return {**picks["picks"][number - 1], "fan": picks["fan"]}


def try_picks(
    session: TuneSession, picks: dict, numbers: list[int], room: float, trials: list[dict],
    save: Callable[[], None], open_log: Callable[[str], TextIO],
) -> None:
    """A PETG start on each of `numbers`, then on the winner again from cold until one holds up."""

    def start(number: int, repeat: bool) -> None:
        name = f"try{number}{'-repeat' if repeat else ''}-{time.strftime('%H%M%S')}.csv"
        session.new_log(open_log(name))
        entry = {"pick": number, "repeat": repeat}
        try:
            session.run(mpc_set(pick_values(picks, number)), "set")
            petg = heat.petg_start(session)
        except heat.HeatError as err:
            trials.append({**entry, "failed": str(err)})
            save()
            raise
        trials.append({**entry, "wait": petg.wait, "total": petg.total, "peak": petg.over})
        save()
        session.say(describe_trial(trials[-1]))

    for number in numbers:
        start(number, repeat=False)
    while True:
        best = winner(trials)
        if best is None or any(t["repeat"] for t in trials if t["pick"] == best):
            break
        session.cool_to_room(room, "cool")
        start(best, repeat=True)
    if best is not None:
        session.run(mpc_set(pick_values(picks, best)), "set")  # leave it the one that is live


def report(picks: dict, trials: list[dict], finished: bool) -> None:
    print("\ntrials:")
    for trial_ in trials:
        print(f"  {describe_trial(trial_)}")
    if not finished:
        left = [n for n in range(1, len(picks["picks"]) + 1) if n not in {t["pick"] for t in trials}]
        if left:
            print(f"not yet tried: run try again with --only {' '.join(map(str, left))}")
        else:
            print("to go on, run try again with --only N: that pick starts over, the others' results are kept")
        return
    best = winner(trials)
    if best is None:
        print(f"no pick stayed within {heat.OVER_LIMIT_K:g} K: nothing to offer")
        return
    total = max(t["total"] for t in trials if t["pick"] == best)
    missed = "" if total <= heat.TOTAL_LIMIT_S else (
        f", which MISSES the {heat.TOTAL_LIMIT_S:g} s from M104 to release (up to {total:.1f} s)")
    values = pick_values(picks, best)
    print(f"pick {best}{missed}. Paste into printer.cfg:\n")
    print("[extruder]\ncontrol: mpc")
    for option, key in (
        ("block_heat_capacity", "C"), ("sensor_responsiveness", "R"), ("ambient_transfer", "A"),
        ("dead_time", "D"), ("side_heat_capacity", "M"), ("side_transfer", "K"),
    ):
        print(f"{option}: {values[key]:g}")
    print("cooling_fan: fan")
    print(f"fan_ambient_transfer: {', '.join(f'{v:g}' for v in values['fan'])}")
    print()  # keeps what follows out of what gets pasted


def cmd_try(args: argparse.Namespace) -> int:
    folder = run_folder(args, "picks.json")
    if folder is None:
        return 1
    picks = json.loads((folder / "picks.json").read_text())
    every = range(1, len(picks["picks"]) + 1)
    numbers = args.only or list(every)
    if not set(numbers) <= set(every):
        print(f"not started: the picks are numbered 1 to {len(every)}")
        return 1
    moonraker = heat.Moonraker(args.host, args.port)
    try:
        try_preflight(moonraker, picks)
    except heat.HeatError as err:
        print(f"not started: {err}")
        return 1

    record_path = folder / "try.json"
    earlier = json.loads(record_path.read_text()) if record_path.is_file() else []
    trials = [t for t in earlier if t["pick"] not in numbers]  # a pick tried again starts over

    def save() -> None:
        record_path.write_text(json.dumps(trials, indent=2) + "\n")

    with contextlib.ExitStack() as files:

        def open_log(name: str) -> TextIO:
            return files.enter_context((folder / name).open("w"))

        session = TuneSession(moonraker, open_log(f"try-{time.strftime('%H%M%S')}.csv"), LIMITS)
        session.say(f"tune try, picks {numbers}, in {folder}")
        try:
            code = heat.guarded(
                session, lambda: try_picks(session, picks, numbers, args.room, trials, save, open_log)
            )
            report(picks, trials, finished=code == 0)
        finally:
            warn_unsaved(session)  # last, under the report
    return code


def run_folder(args: argparse.Namespace, needs: str) -> Path | None:
    """The folder asked for, or the newest run's, if it has what the step before writes. Never an older run:
    after a failed step that would be another hotend's numbers."""
    folder = args.folder or max((run for run in args.root.glob("*") if run.is_dir()), default=None)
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
    print(f"next: tune.py try {folder} --room C")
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
    attempt = commands.add_parser("try", help="test the picks on the printer", parents=[folders, printer])
    attempt.add_argument("folder", type=Path, nargs="?", help="default: the newest")
    attempt.add_argument("--only", type=int, nargs="+", metavar="N", help="these picks, not all of them")
    attempt.add_argument("--room", type=float, required=True, help="room temperature now, for the cold repeat")
    attempt.set_defaults(run=cmd_try)
    args = parser.parse_args(argv)
    return args.run(args)


if __name__ == "__main__":
    sys.exit(main())
