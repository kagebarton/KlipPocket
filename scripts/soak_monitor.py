#!/usr/bin/env python3
"""Log the MCU link health through Moonraker for a whole print, to judge a long soak run.

Every few seconds it writes one line: print state, progress, srtt, rttvar, rto, bytes_retransmit,
bytes_invalid, mcu_awake, mcu_task_avg and the run's highest srtt and rto. New console errors ("!!",
"error", "Timer too close", "Lost communication") and a klippy state other than ready are appended to
the line. It stops with "# END state=..." once a print that it saw running has ended.

    python3 scripts/soak_monitor.py http://192.168.1.3:7125 soak.log          # start before the print
    python3 scripts/soak_monitor.py http://192.168.1.3:7125 soak.log -i 5     # sample every 5 s

Only the standard library; works against Klipper or Kalico. The per-second "Stats" lines in klippy.log
hold the same counters in finer detail: on the phone they are in
files/instance/<id>/public/logs/klippy.log (adb, root). First used for the Aquila phone run
(docs/dev/aquila-plan.md §8, "Phone bring-up").
"""
import argparse
import json
import time
import urllib.request

ERROR_MARKS = ("!!", "rror", "Timer too close", "Lost communication")
END_STATES = ("complete", "error", "cancelled", "standby")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("url", help="Moonraker base URL, e.g. http://192.168.1.3:7125")
    ap.add_argument("out", help="log file (appended to)")
    ap.add_argument("-i", "--interval", type=float, default=10, help="seconds between samples (default 10)")
    args = ap.parse_args()
    base = args.url.rstrip("/")

    def get(path):
        with urllib.request.urlopen(base + path, timeout=8) as r:
            return json.load(r)["result"]

    seen = 0.0
    maxs = {"srtt": 0.0, "rto": 0.0}
    started = False
    with open(args.out, "a", buffering=1) as f:
        f.write("# time state progress srtt rttvar rto retransmit invalid mcu_awake task_avg | errors\n")
        while True:
            t = time.strftime("%H:%M:%S")
            try:
                s = get("/printer/objects/query?mcu&print_stats&virtual_sdcard=progress&webhooks")["status"]
                st = s["mcu"]["last_stats"]
                ps = s["print_stats"]["state"]
                for k in maxs:
                    maxs[k] = max(maxs[k], st.get(k, 0))
                line = (f"{t} {ps} {s['virtual_sdcard']['progress']:.4f} srtt={st['srtt']:.4f} "
                        f"rttvar={st['rttvar']:.4f} rto={st['rto']:.3f} rtx={st['bytes_retransmit']} "
                        f"inv={st['bytes_invalid']} awake={st['mcu_awake']:.3f} task={st['mcu_task_avg']:.6f} "
                        f"max_srtt={maxs['srtt']:.4f} max_rto={maxs['rto']:.3f}")
                errs = []
                for e in get("/server/gcode_store?count=50")["gcode_store"]:
                    if e["time"] > seen:
                        seen = e["time"]
                        m = e["message"]
                        if any(mark in m for mark in ERROR_MARKS):
                            errs.append(m.replace("\n", " / ")[:300])
                if errs:
                    line += " | " + " || ".join(errs)
                if s["webhooks"]["state"] != "ready":
                    line += f" | KLIPPY {s['webhooks']['state']}: {s['webhooks'].get('state_message', '')[:200]}"
                f.write(line + "\n")
                if ps == "printing":
                    started = True
                if started and ps in END_STATES:
                    f.write(f"# END state={ps}\n")
                    return
            except Exception as ex:  # keep logging through a Moonraker or Wi-Fi drop
                f.write(f"{t} POLL-FAIL {ex!r}\n")
            time.sleep(args.interval)


if __name__ == "__main__":
    main()
