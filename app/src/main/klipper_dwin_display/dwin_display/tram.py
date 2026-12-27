# The tramming wizard's numbers: where the nozzle goes for each screw, and
# what Kalico's SCREWS_TILT_CALCULATE says the knobs need.
#
# Plan: docs/dev/dwin-ui-plan.md, "Tramming wizard: step E design".
import collections
import fractions

# In the order of the [screws_tilt_adjust] entries (screw1 is the base).
CORNERS = ("Front Left", "Front Right", "Back Right", "Back Left")
CENTER = "Center"

# What a corner needs: nothing (it is the base, or within tolerance), or a
# turn that raises or lowers it.
BASE, OK, RAISE, LOWER = "base", "ok", "raise", "lower"

# `turn` is Kalico's "HH:MM" (whole turns and minutes of a clock face).
Corner = collections.namedtuple("Corner", "name verdict turn")


def nozzle_positions(screws, offsets):
    """The nozzle's (x, y) over each screw centre, then over the middle of
    them. [screws_tilt_adjust] holds where the probe goes, so the nozzle sits
    the probe's offset from that (the screw centres are what the plate shows)."""
    points = [(x + offsets[0], y + offsets[1]) for (x, y), _ in screws]
    middle = (sum(p[0] for p in points) / len(points), sum(p[1] for p in points) / len(points))
    return points + [middle]


def evaluate(results, tolerance):
    """The four Corners from `screws_tilt_adjust`'s status results.

    A screw whose probe height is higher than the base's has its corner too
    high, so it needs lowering. Within `tolerance` mm of the base is OK.
    """
    if len(results) != len(CORNERS):
        raise ValueError("No results from Kalico")
    rows = [results["screw%d" % (i + 1)] for i in range(len(CORNERS))]
    base_z = next(row["z"] for row in rows if row["is_base"])
    corners = []
    for name, row in zip(CORNERS, rows):
        delta = row["z"] - base_z
        if row["is_base"]:
            verdict = BASE
        elif abs(delta) <= tolerance:
            verdict = OK
        else:
            verdict = LOWER if delta > 0 else RAISE
        corners.append(Corner(name, verdict, row["adjust"]))
    return tuple(corners)


def fraction(turn):
    """Kalico's "HH:MM" as turns to the nearest eighth ("1 3/8 turn"), and at
    least one eighth: a screw that needs turning is never told none."""
    turns, minutes = map(int, turn.split(":"))
    whole, eighths = divmod(max(1, round((turns * 60 + minutes) * 8 / 60)), 8)
    parts = [str(whole)] if whole else []
    if eighths:
        parts.append(str(fractions.Fraction(eighths, 8)))
    return " ".join(parts) + " turn"


def leveled(corners):
    """Whether no corner needs a turn."""
    return all(c.verdict in (BASE, OK) for c in corners)
