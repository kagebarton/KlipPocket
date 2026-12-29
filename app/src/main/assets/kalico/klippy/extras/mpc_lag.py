# MPC heater dead time and side mass (docs/dev/mpc-lag-plan.md, section 3.1).
#
# Fork-owned: upstream Kalico never touches this file. ControlMPC owns one
# MpcLag and calls it from a few hooks in temperature_update. With dead_time = 0
# and side_heat_capacity = 0 every method returns the value stock MPC would use,
# so the control output is identical to stock. No Klipper imports, so it can be
# tested on its own (docs/dev/pc-harness/mpc/test_mpc_lag.py).
#
# Model, as in the Marlin build (kagebarton/MriscocProUI d7a9f48e6 and
# cbfc2074c):
#  - Dead time D: the model block is heated with the power from D seconds ago.
#    The power plan starts from the block temperature once the heat already on
#    its way has arrived.
#  - Side mass M, K: a second node. side_flow = (block - side) * K leaves the
#    block and heats the side mass, side += side_flow * dt / M. The plan adds
#    (planned_block - side) * K.

import math

DEAD_TIME_MAX = 8.0  # s, as Marlin's MPC_DEADTIME_MAX
PARAM_MAX = 1e6  # upper bound for the side mass and transfer (Marlin isValid)
# temperature_update clamps its step to 1 s (longer gaps count as 0.1 s), so no
# model step is longer than this.
MAX_UPDATE_DT = 1.0
# How much power history to keep: the longest D plus one longest model step.
HISTORY_SPAN = DEAD_TIME_MAX + MAX_UPDATE_DT


def check_params(
    dead_time, side_heat_capacity, side_transfer, block_heat_capacity
):
    """Return a message saying what is wrong with the values, or None.

    The side exchange is explicit Euler, so with M > 0 it must settle within one
    model step or the model diverges: K * dt * (1/C + 1/M) < 1, checked at the
    longest step. Marlin rejects bad values rather than clamping them
    (9df7e90b3), and so does this. block_heat_capacity may be None (not
    calibrated yet) or not positive, which skips the K check.
    """
    # Written so that NaN fails too.
    if not 0.0 <= dead_time <= DEAD_TIME_MAX:
        return "dead_time must be 0 to %.1f seconds" % DEAD_TIME_MAX
    if not 0.0 <= side_heat_capacity <= PARAM_MAX:
        return "side_heat_capacity must be 0 or more"
    if not 0.0 <= side_transfer <= PARAM_MAX:
        return "side_transfer must be 0 or more"
    if (
        side_heat_capacity > 0.0
        and block_heat_capacity is not None
        and block_heat_capacity > 0.0
    ):
        k_max = 1.0 / (
            MAX_UPDATE_DT
            * (1.0 / block_heat_capacity + 1.0 / side_heat_capacity)
        )
        if not side_transfer < k_max:
            return (
                "side_transfer must be under %.4f for block_heat_capacity=%.4g"
                " and side_heat_capacity=%.4g"
                % (k_max, block_heat_capacity, side_heat_capacity)
            )
    return None


class MpcLag:
    def __init__(
        self, dead_time=0.0, side_heat_capacity=0.0, side_transfer=0.0
    ):
        self.dead_time = dead_time
        self.side_heat_capacity = side_heat_capacity
        self.side_transfer = side_transfer
        self.temp_side = 0.0
        self.seeded = False
        # (time, watts): the power chosen at that time, held until the next one
        self.history = []

    def configure(self, dead_time, side_heat_capacity, side_transfer):
        self.dead_time = dead_time
        self.side_heat_capacity = side_heat_capacity
        self.side_transfer = side_transfer

    def parse_gcmd(self, gcmd, block_heat_capacity):
        """Read DEAD_TIME=, SIDE_HEAT_CAPACITY= and SIDE_TRANSFER= (MPC_SET).

        Returns the three values for configure(), or raises gcmd.error if one is
        out of range. Changes nothing itself, so MPC_SET can check everything
        before it applies anything. block_heat_capacity is the value the
        command leaves in force (the K limit depends on it).
        """
        dead_time = gcmd.get_float("DEAD_TIME", self.dead_time)
        side_heat_capacity = gcmd.get_float(
            "SIDE_HEAT_CAPACITY", self.side_heat_capacity
        )
        side_transfer = gcmd.get_float("SIDE_TRANSFER", self.side_transfer)
        msg = check_params(
            dead_time, side_heat_capacity, side_transfer, block_heat_capacity
        )
        if msg is not None:
            raise gcmd.error("Error on '%s': %s" % (gcmd._commandline, msg))
        return dead_time, side_heat_capacity, side_transfer

    # Power history

    def seed(self, power, sensor_temp):
        """First update: say the heater had `power` all along, so a control swap
        in the middle of a print doesn't plan as if no heat were on its way
        (Marlin fills its history with the current PWM). The side mass starts at
        the sensor temperature, as in Marlin."""
        self.history = [(-math.inf, power)]
        self.temp_side = sensor_temp
        self.seeded = True

    def reset(self):
        """Forget the history and the side mass, for a control that was set
        aside and is put back (its state is out of date). The next update seeds
        them again."""
        self.history = []
        self.seeded = False

    def record(self, now, power):
        """The power chosen at `now`, in watts. It acts until the next record."""
        h = self.history
        if h and now == h[-1][0]:
            h[-1] = (now, power)
        elif h and now < h[-1][0]:
            self.history = h = [(now, power)]
        else:
            h.append((now, power))
        # Drop what no window can reach, keeping the entry in effect at its start
        cut = now - HISTORY_SPAN
        n = 0
        while n + 1 < len(h) and h[n + 1][0] <= cut:
            n += 1
        if n:
            del h[:n]

    def _energy(self, start, end):
        """Joules over [start, end]. The first entry reaches back in time, the
        last one forward."""
        h = self.history
        total = 0.0
        for i, (t, watts) in enumerate(h):
            seg_start = start if i == 0 else max(t, start)
            seg_end = end if i + 1 == len(h) else min(h[i + 1][0], end)
            if seg_end > seg_start:
                total += watts * (seg_end - seg_start)
        return total

    def delayed_power(self, now, dt, last_power):
        """Power heating the model block over the step that ends at `now`: the
        mean of what was in effect from now - D - dt to now - D. Stock MPC uses
        last_power, and so does this with no dead time."""
        if self.dead_time <= 0.0 or not self.history or dt <= 0.0:
            return last_power
        end = now - self.dead_time
        return self._energy(end - dt, end) / dt

    def in_flight_energy(self, now):
        """Joules sent to the heater and not yet in the block: the power from
        now - D to now."""
        if self.dead_time <= 0.0 or not self.history:
            return 0.0
        return self._energy(now - self.dead_time, now)

    # Side mass

    def side_flow(self, block_temp):
        """Watts leaving the block into the side mass."""
        if self.side_heat_capacity <= 0.0:
            return 0.0
        return (block_temp - self.temp_side) * self.side_transfer

    def advance_side(self, flow, dt, block_temp):
        """Heat the side mass with the flow from the start of the step. With no
        side mass it follows the block."""
        if self.side_heat_capacity > 0.0:
            self.temp_side += flow * dt / self.side_heat_capacity
        else:
            self.temp_side = block_temp

    def side_temp(self, block_temp):
        """For the status: the side mass, or the block when there is none."""
        if self.side_heat_capacity > 0.0:
            return self.temp_side
        return block_temp

    # Power plan

    def planned_block(
        self, now, block_temp, ambient_loss, side_flow, block_heat_capacity
    ):
        """The block temperature once the heat already on its way has arrived,
        with the losses over D taken out. ambient_loss and side_flow are the
        watts leaving the block now. The in-flight heat leaves out the filament
        loss, as Marlin does."""
        if self.dead_time <= 0.0:
            return block_temp
        return (
            block_temp
            + (
                self.in_flight_energy(now)
                - (ambient_loss + side_flow) * self.dead_time
            )
            / block_heat_capacity
        )

    def plan_extra(self, planned_block_temp):
        """Watts to add to the plan to keep the side mass heating."""
        if self.side_heat_capacity <= 0.0:
            return 0.0
        return (planned_block_temp - self.temp_side) * self.side_transfer
