#!/usr/bin/env python3
"""Replay logged DWIN knob detents through encoder-rate ladders (dwin-ui-plan.md, "Encoder rate").

Reads the RATEDBG lines (detent time and direction) that the kit's temporary logging writes, splits them into
spins at gaps over 0.25 s or a change of direction, and prints the units each ladder would have moved per spin.
Usage: rate_replay.py <klippy.log or trimmed test-data log>
"""

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "app/src/main/klipper_dwin_display"))
from dwin_display import menu  # noqa: E402

LADDERS: dict[str, tuple[float, tuple[tuple[int, int], ...]]] = {
    "old 4/8/11 in 0.1 s": (0.1, ((11, 1000), (8, 200), (4, 10))),
    "G 3/4/6/9/12 in 0.15 s": (0.15, ((12, 1000), (9, 200), (6, 50), (4, 10), (3, 5))),
}
SPIN_GAP = 0.25
LINE = re.compile(r"RATEDBG t=([\d.]+) dir=(-?\d+)")


def spins(text: str) -> list[list[tuple[float, int]]]:
    result: list[list[tuple[float, int]]] = []
    for t, d in ((float(t), int(d)) for t, d in LINE.findall(text)):
        if not result or t - result[-1][-1][0] > SPIN_GAP or d != result[-1][-1][1]:
            result.append([])
        result[-1].append((t, d))
    return result


def replay(spin: list[tuple[float, int]], window: float, steps: tuple[tuple[int, int], ...]) -> tuple[int, int]:
    menu.RATE_WINDOW, menu.RATE_STEPS = window, steps
    rate = menu.Rate()
    multipliers = [rate.multiplier(d, t) for t, d in spin]
    return sum(multipliers), max(multipliers)


def main() -> None:
    names = list(LADDERS)
    print("| Spin | Detents | Per second | " + " | ".join(f"{n}: units (largest)" for n in names) + " |")
    print("|---" * (3 + len(names)) + "|")
    for i, spin in enumerate(spins(Path(sys.argv[1]).read_text()), 1):
        span = spin[-1][0] - spin[0][0]
        per_second = f"{(len(spin) - 1) / span:.0f}" if span else "-"
        cells = [f"{u} (x{m})" for u, m in (replay(spin, *LADDERS[n]) for n in names)]
        print(f"| {i} | {len(spin)} | {per_second} | " + " | ".join(cells) + " |")


if __name__ == "__main__":
    main()
