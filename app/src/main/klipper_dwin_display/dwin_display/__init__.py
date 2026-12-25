# Host side of the DWIN (Ender-3 V2 class) screen on the Voxelab Aquila.
#
# Needs the firmware built by scripts/build_aquila_dwin_firmware.sh, which adds
# the dwin_* commands that pass bytes through to USART3 (PB10/PB11).
# Plan: docs/dev/dwin-ui-plan.md.
import logging
import time

from . import info, menu, screens, state
from .actions import Actions
from .link import Link
from .screen import TAIL, Screen

# ProUI waits this long after power-up before it talks to the screen.
STARTUP_DELAY = 0.75
# Status fields are refreshed this often (seconds).
TICK = 1.0
# Failures in a row (no handshake reply, or a drawing error) before the
# screen is given up on.
MAX_FAILURES = 5
# A click beeps this long, starting this far ahead of the MCU's clock (Klipper's
# PIN_MIN_TIME). ProUI clicks for 10 ms; an active buzzer is a guess, tuned on
# the PC.
BEEP_TIME = 0.02
BEEP_LEAD = 0.1
# In shutdown the knob's counts are read this often (seconds).
KNOB_POLL = 0.05
# A knob held down this long (seconds) is a hold, never a click.
HOLD_TIME = 0.5
# A release counts once the knob has stayed up this long (seconds): the switch
# bounces, and the firmware's two reads 2 ms apart let some of that through.
RELEASE_TIME = 0.03
# A knob timer run this much (seconds) after its time may be ahead of edges
# already received, and waits LATE_WAIT, once, for them: a reactor that stalled
# runs its overdue timers before the callbacks queued meanwhile.
LATE = 0.002
LATE_WAIT = 0.01


class Press:
    """The knob held down: the page on the screen as it went down, the time it
    becomes a hold, whether it is used up (it woke a dark screen, or was
    held), which leaves its release nothing to do, while the knob is up but
    not yet long enough to count, the time it will, and whether a late timer
    has waited since the last edge. Times are the edges' receive times."""

    def __init__(self, page, due):
        self.page = page
        self.due = due
        self.used = False
        self.up = None
        self.waited = False


class DwinDisplay:
    def __init__(self, config):
        self.printer = config.get_printer()
        self.reactor = self.printer.get_reactor()
        # Not mcu.get_printer_mcu: Klipper and Kalico import that module
        # differently, and this extra ships to both.
        mcu_name = config.get("mcu", "mcu")
        mcu = self.printer.lookup_object(
            "mcu" if mcu_name == "mcu" else "mcu " + mcu_name
        )
        baud = config.getint("baud", 115200, minval=9600)
        self.mcu = mcu
        self.link = Link(self.printer, mcu, baud)
        # ProUI's BED_TRAMMING_PROBE_TOLERANCE: a screw this close to the
        # base (mm) needs no turn.
        self._tolerance = config.getfloat("tramming_tolerance", 0.05, above=0.0)
        # Dark once the screen_timeout setting has passed since _awake_at, the
        # monotonic time of the last wake. _lit_at is when it last woke from
        # dark: a knob press received before then was made on a dark screen.
        # _level_sent is the backlight level the screen was last given.
        self._dark = False
        self._awake_at = None
        self._lit_at = 0.0
        self._level_sent = None
        self._greeted = False
        self._stopped = False
        # Held while anything is drawn: the knob and the timer both draw, and
        # a flush waits on the MCU.
        self._mutex = self.reactor.mutex()
        # What the screen shows: the page, the view its fields came from and
        # the snapshot behind that. No page means the next tick draws
        # everything.
        self._page = None
        self._view = None
        self._snap = None
        self._last_m73 = state.LastM73()
        # Read at the first tick; the menus clamp to them.
        self._limits = None
        self._ui = menu.Ui(self._build_menu)
        # The options are the screen settings' defaults; a value saved from
        # the screen replaces one at klippy:ready.
        for key, setting in menu.SETTINGS.items():
            if setting.lo is None:
                value = config.getboolean(key, setting.default)
            else:
                value = config.getint(
                    key, setting.default, minval=setting.lo, maxval=setting.hi)
            self._ui.settings[key] = value
        # Whether the notice that settings are not saved has been shown.
        self._told_unsaved = False
        self._actions = Actions(
            self.printer, self._on_notice, self._on_report, self._tolerance)
        self._beeper = None
        self._beep_end = 0.0
        # The knob after a shutdown: the timer that polls the firmware's
        # counts, the counts it last read, and the steps short of a detent.
        self._knob_timer = None
        self._knob_counts = None
        self._knob_steps = 0
        self._detent_steps = 4
        # The knob while it is down, the timer that makes it a hold and the one
        # that counts its release.
        self._press = None
        self._hold_timer = self._release_timer = None
        self._setup_knob(config)
        self._failures = 0
        self.printer.register_event_handler("klippy:ready", self._on_ready)
        self.printer.register_event_handler("klippy:shutdown", self._on_shutdown)

    def _setup_knob(self, config):
        """Register the knob and the beeper. All optional: without the knob
        pins the screen is status only."""
        encoder_pins = config.get("encoder_pins", None)
        click_pin = config.get("click_pin", None)
        if encoder_pins or click_pin:
            buttons = self.printer.load_object(config, "buttons")
        if encoder_pins:
            pins = [pin.strip() for pin in encoder_pins.split(",")]
            if len(pins) != 2:
                raise config.error("dwin_display: encoder_pins needs two pins")
            # EN2 first: see docs/dev/dwin-ui-plan.md, "Knob and beeper wiring".
            self._detent_steps = config.getint("encoder_steps_per_detent", 4)
            buttons.register_rotary_encoder(
                pins[0], pins[1],
                lambda eventtime: self._on_turn(eventtime, 1),
                lambda eventtime: self._on_turn(eventtime, -1),
                self._detent_steps,
            )
        if click_pin:
            buttons.register_buttons([click_pin], self._on_button)
        if encoder_pins and click_pin:
            self._setup_shutdown_knob(config, pins + [click_pin])
        beeper_pin = config.get("beeper_pin", None)
        if beeper_pin:
            # The default max_duration stays: a stuck buzzer shuts down
            # instead of sounding for ever.
            self._beeper = self.printer.lookup_object("pins").setup_pin(
                "digital_out", beeper_pin
            )

    def _setup_shutdown_knob(self, config, descriptions):
        ppins = self.printer.lookup_object("pins")
        # parse_pin, not lookup_pin: the buttons module has claimed them.
        pins = [ppins.parse_pin(d, can_invert=True, can_pullup=True) for d in descriptions]
        if any(pin["chip"] is not self.mcu for pin in pins):
            raise config.error("dwin_display: the knob must be on the screen's mcu")
        self.link.add_knob(pins)

    def _build_menu(self, name):
        sdcard = self.printer.lookup_object("virtual_sdcard")
        return screens.build_menu(
            name, self._limits, lambda: sdcard.get_file_list(check_subdirs=True)
        )

    def _on_ready(self):
        self._load_settings()
        self.reactor.register_timer(
            self._tick, self.reactor.monotonic() + STARTUP_DELAY
        )
        if self.link.reads_knob:
            # Stops at once unless the printer is shut down.
            self._knob_timer = self.reactor.register_timer(
                self._poll_knob, self.reactor.NOW)
        self._hold_timer = self.reactor.register_timer(self._on_hold, self.reactor.NEVER)
        self._release_timer = self.reactor.register_timer(
            self._on_release_time, self.reactor.NEVER)

    def _on_shutdown(self):
        if self._knob_timer is not None:
            self.reactor.update_timer(self._knob_timer, self.reactor.NOW)

    def _poll_knob(self, eventtime):
        """After a shutdown, hand the knob's turns and clicks to the menu. The
        buttons module cannot: its timer went with all the others."""
        if not self.printer.is_shutdown() or self._stopped:
            return self.reactor.NEVER
        try:
            counts = self.link.read_knob()
        except Exception:
            # The MCU is out of reach, and the screen is behind the same link.
            logging.exception("dwin_display: the knob cannot be read any more")
            return self.reactor.NEVER
        last, self._knob_counts = self._knob_counts, counts
        # The first reading only says where the counts stand.
        if last is not None:
            self._knob_moved(eventtime, counts[0] - last[0], counts[1] - last[1])
        return self.reactor.monotonic() + KNOB_POLL

    def _knob_moved(self, eventtime, steps, clicks):
        # The counts wrap: a signed 16-bit one and an 8-bit one.
        self._knob_steps += (steps + 0x8000 & 0xFFFF) - 0x8000
        detents = int(self._knob_steps / self._detent_steps)
        self._knob_steps -= detents * self._detent_steps
        for _ in range(abs(detents)):
            self._on_turn(eventtime, 1 if detents > 0 else -1, from_reader=True)
        for _ in range(clicks & 0xFF):
            # On the press, with no hold and no beep: the firmware counts
            # presses only, and the beeper is a timed pin.
            self._on_input(self._ui.click, from_reader=True)

    def _load_settings(self):
        """Take the values saved from the screen, where they are in range."""
        saved = self.printer.lookup_object("save_variables", None)
        if saved is None:
            return
        for key, setting in menu.SETTINGS.items():
            name = menu.VARIABLE_PREFIX + key
            if name not in saved.allVariables:
                continue
            value = saved.allVariables[name]
            # A checkbox set by hand may be 0 or 1.
            low, high = (0, 1) if setting.lo is None else (setting.lo, setting.hi)
            if isinstance(value, int) and low <= value <= high:
                self._ui.settings[key] = type(setting.default)(value)
            else:
                logging.warning(
                    "dwin_display: saved %s = %r is out of range, ignored", name, value)

    def _tick(self, eventtime):
        self._redraw(eventtime)
        return self.reactor.NEVER if self._stopped else eventtime + TICK

    def _redraw(self, eventtime):
        with self._mutex:
            self._draw(eventtime)

    def _draw(self, eventtime):
        """Bring the screen up to date, holding the mutex. Called by the timer
        and by the knob, so what the knob did is drawn at once."""
        # Input that waited on the mutex can arrive after the stop.
        if self._stopped:
            return
        # Any exception, not just command_error: one that reaches the
        # reactor shuts the printer down, and a screen is not worth a
        # failed print.
        try:
            if not self._greeted:
                self._greet(eventtime)
            self._refresh(Screen(), eventtime)
            self._failures = 0
        except Exception:
            self._failed()

    def _failed(self):
        """Count a failure, from inside an except block."""
        self._failures += 1
        # The screen may hold half a draw: start the next one from scratch.
        self._page = None
        if self._failures >= MAX_FAILURES:
            logging.exception(
                "dwin_display: failed %d times, screen stopped", self._failures
            )
            self._stopped = True
        else:
            logging.exception("dwin_display: failed, will try again")

    def _accepts_input(self, from_reader):
        # Nothing to act on before a page is up. In shutdown only the knob
        # reader's input: what the buttons module still delivers is from before.
        return (
            self._greeted and not self._stopped and self._snap is not None
            and self.printer.is_shutdown() == from_reader
        )

    def _on_turn(self, eventtime, direction, from_reader=False):
        # Dropped while the knob is down, so a twist cannot move Cancel to
        # Confirm. Asked before the mutex: the release may come while this waits.
        press = self._press
        if press is not None:
            if press.up is None or eventtime < press.up:
                return
            # The release counted before this turn; its timer has yet to run.
            self._forget_press()
            self._click(press)
        # The receive time, not now: the encoder rate counts detents by it.
        self._on_input(lambda snap: self._ui.turn(direction, eventtime), from_reader=from_reader)

    def _on_button(self, eventtime, down):
        # The receive time, not now: edges queued while klippy stalled are
        # handled late and close together.
        if down:
            self._on_press(eventtime)
        else:
            self._on_release(eventtime)

    def _on_press(self, eventtime):
        """The knob went down: nothing is clicked yet, but a dark screen is
        woken, and that is all this press does."""
        if not self._accepts_input(False):
            return
        last = self._press
        released = last if last is not None and last.up is not None else None
        if released is not None:
            if eventtime < released.up:
                # Down again before the release counted: a bounce, and the same
                # press, its hold too.
                released.up = None
                released.waited = False
                self.reactor.update_timer(self._release_timer, self.reactor.NEVER)
                if not released.used:
                    self.reactor.update_timer(self._hold_timer, released.due)
                return
            # The release counted before this down; its timer has yet to run.
            self._forget_press()
        # Before anything that can pause: turns are dropped from now, the next
        # edge needs this press, and the page is the one the user sees, not one
        # a wizard's report is about to draw.
        press = self._press = Press(
            self._page or screens.page_for(self._ui), eventtime + HOLD_TIME)
        # Also before it: the hold timer can run, and another draw can wake the
        # screen, while this waits. And a stall can bring the down here after
        # the screen woke.
        press.used = self._dark or eventtime < self._lit_at
        self.reactor.update_timer(self._hold_timer, press.due)
        if released is not None:
            self._click(released)
        with self._mutex:
            if not self._accepts_input(False):
                return
            now = self.reactor.monotonic()
            was_dark = self._dark
            self._wake(now)
            if was_dark:
                press.used = True
                try:
                    self._beep()
                except Exception:
                    self._failed()
                    return
                self._draw(now)

    def _on_hold(self, eventtime):
        """The hold timer: the knob is still down HOLD_TIME after its press."""
        press = self._press
        if press is not None and press.up is None and not press.used:
            if self._waits(press, press.due, eventtime):
                return eventtime + LATE_WAIT
            self._hold(press)
        # A press made while this one was being handled keeps its time.
        press = self._press
        if press is None or press.used or press.up is not None:
            return self.reactor.NEVER
        return press.due

    def _hold(self, press):
        press.used = True

        def open_quick(snap):
            if self._ui.hold():
                self._beep()

        self._on_input(open_quick)

    def _on_release(self, eventtime):
        """The knob came up: it counts if it stays up (_on_release_time)."""
        press = self._press
        if press is None:
            return
        press.up = eventtime + RELEASE_TIME
        press.waited = False
        self.reactor.update_timer(self._release_timer, press.up)
        # Held long enough, though klippy stalled and the hold timer has yet to
        # say so.
        if not press.used and eventtime >= press.due:
            self._hold(press)

    def _on_release_time(self, eventtime):
        """The release timer: the knob has stayed up."""
        press = self._press
        if press is not None and press.up is not None:
            if self._waits(press, press.up, eventtime):
                return eventtime + LATE_WAIT
            self._forget_press()
            self._click(press)
        # A release made while this one was being handled keeps its time.
        press = self._press
        return self.reactor.NEVER if press is None or press.up is None else press.up

    def _waits(self, press, due, eventtime):
        """Whether a knob timer due at `due` should wait for queued edges."""
        if press.waited or eventtime - due <= LATE:
            return False
        press.waited = True
        return True

    def _click(self, press):
        """A release that stayed up: a click, unless the press is used up or
        the page it was made on has gone (a wizard ended meanwhile, and its
        question must not be answered by a click meant for the page before)."""
        def meant():
            # Asked under the mutex, which the press's own wake may have held.
            return not press.used and screens.page_for(self._ui) == press.page

        self._on_input(
            lambda snap: self._ui.click(snap) if meant() else None,
            lambda: meant() and not self._ui.on_info)

    def _forget_press(self):
        """Drop the knob's press: its release does nothing, and turns count."""
        self._press = None
        self.reactor.update_timer(self._hold_timer, self.reactor.NEVER)
        self.reactor.update_timer(self._release_timer, self.reactor.NEVER)

    def _on_input(self, act, beeps=None, from_reader=False):
        """Apply `act(snap)` to the UI, run its effect, and draw the result.
        `beeps()` says whether the input beeps; it is asked under the mutex.
        `from_reader`: the input is the shutdown knob reader's.

        Under the mutex, so the UI does not change under a draw, and on a
        snapshot read now: the drawn one can be a tick old.
        """
        with self._mutex:
            if not self._accepts_input(from_reader):
                return
            now = self.reactor.monotonic()
            was_dark = self._dark
            self._wake(now)
            # An exception in a reactor callback would shut klippy down.
            try:
                if beeps and beeps():
                    self._beep()
                snap = state.read(self.printer, now, self._last_m73)
                # The input that wakes the screen does nothing else, as in
                # ProUI. A print started or ended since the last draw: the
                # input was meant for the old page, where a click can be G28
                # or a move. Dropped; the draw below resets the UI and the
                # queued jobs.
                if not was_dark and screens.base_page(snap) == self._ui.base:
                    effect = act(snap)
                    if effect:
                        self._run(effect, snap)
            except Exception:
                self._failed()
                return
            self._draw(now)

    def _run(self, effect, snap):
        if (effect.name == "save_setting"
                and self.printer.lookup_object("save_variables", None) is None):
            # The setting holds for this session. Said once.
            if not self._told_unsaved:
                self._told_unsaved = True
                self._ui.notify(menu.NOT_SAVED, snap)
            return
        self._actions.run(effect, self._ui.base)

    def _on_notice(self, message, effect):
        """Say on the status line why `effect`'s script failed, taking back what
        the menu counted, or what it did. Jobs come only from input, which waits
        for the first snapshot, so there is one."""
        self._ui.refused(effect)
        self._ui.notify(message, self._snap)

    def _on_report(self, kind, result, note, failure):
        """A wizard's job ended: show its result, or the failure, and draw it."""
        with self._mutex:
            # Not _accepts_input: a report is taken in shutdown too, where its
            # draw brings up the halted page.
            if not self._greeted or self._stopped:
                return
            now = self.reactor.monotonic()
            self._wake(now)
            try:
                if failure:
                    self._ui.wizard_failed(kind, failure)
                else:
                    self._ui.wizard_done(kind, result, note)
            except Exception:
                self._failed()
                return
            self._draw(now)

    def _beep(self):
        if self._beeper is None or not self._ui.settings["sound"]:
            return
        # On the MCU's clock, not the toolhead's: during a print the
        # toolhead's lookahead can be seconds ahead.
        start = max(
            self.mcu.estimated_print_time(self.reactor.monotonic()) + BEEP_LEAD,
            self._beep_end,
        )
        self._beep_end = start + BEEP_TIME
        self._beeper.set_digital(start, 1)
        self._beeper.set_digital(self._beep_end, 0)

    def _wake(self, now):
        """Light the screen if dark and restart the countdown to dark."""
        if self._dark:
            self._dark = False
            self._lit_at = now
            logging.info("dwin_display: screen awake")
        self._awake_at = now

    def _greet(self, eventtime):
        # The screen may still be booting: raised, so the next tick retries.
        screen = Screen()
        screen.handshake()
        if not self.link.request(screen.take(), 0x00):
            raise self.printer.command_error("dwin_display: no handshake reply from screen")
        logging.info("dwin_display: handshake ok")
        self._greeted = True
        self._wake(eventtime)

    def _refresh(self, screen, eventtime):
        """Bring the screen up to date: a whole page, or just what changed.

        If the MCU dropped a write, the whole page is sent again, led by a
        bare TAIL: the drop may have cut a frame short, and the screen would
        read the redraw's first frame as that frame's end. Not just the delta:
        until that TAIL, the screen read the next frames' bytes as the cut
        frame's parameters, which can draw anywhere.
        """
        t0 = time.monotonic()
        snap = state.read(self.printer, eventtime, self._last_m73)
        if self._limits is None:
            self._limits = state.limits(self.printer, eventtime)
        base = screens.base_page(snap)
        if base != self._ui.base:
            # What was open, or queued, must not outlive the print starting
            # or ending: a G28 or a move one click away mid-print.
            self._ui.reset(base)
            self._actions.clear()
            # Nor a press. After a shutdown its release never comes.
            self._forget_press()
            # A print starting or ending lights the screen.
            self._wake(eventtime)
        # Worked out here, not at the wake: the click that sets the timeout
        # wakes the screen before it changes the value.
        minutes = self._ui.settings["screen_timeout"]
        if not self._dark and minutes and eventtime >= self._awake_at + minutes * 60:
            self._dark = True
            logging.info("dwin_display: screen dark after %d min idle", minutes)
        level = 0 if self._dark else self._ui.settings["brightness"]
        page = screens.page_for(self._ui)
        lines = (info.lines(self.printer, self.mcu, eventtime)
                 if page == menu.INFO_PAGE else ())
        view = screens.view(page, snap, self._ui, lines, self.link.reads_knob)
        whole = page != self._page
        if whole:
            self._draw_whole(screen, page, view, level)
        else:
            screens.changes(screen, page, view, self._view)
            if screen.pending:
                screen.update()
            if level != self._level_sent:
                screen.brightness(level)
        data = screen.take()
        t1 = time.monotonic()
        if data:
            ok = self.link.flush(data)
            # Whole pages are rare and worth seeing; updates run every second.
            logging.log(
                logging.INFO if whole else logging.DEBUG,
                "dwin_display: %s%s: %d bytes, built in %.0f ms, sent in %.0f ms",
                page, "" if whole else " update", len(data),
                (t1 - t0) * 1000, (time.monotonic() - t1) * 1000,
            )
            if not ok:
                if not whole:
                    self._draw_whole(screen, page, view, level)
                    data = screen.take()
                if not self.link.flush(TAIL + data):
                    logging.error("dwin_display: %s still incomplete after a redraw", page)
                    self._page = None
                    return
        self._page, self._view, self._snap = page, view, snap
        self._level_sent = level

    @staticmethod
    def _draw_whole(screen, page, view, level):
        # Portrait and brightness go with every whole page, not just the
        # first: if the first one is lost, a later one still sets them.
        screen.set_portrait()
        screen.brightness(level)
        screens.draw_page(screen, page, view)


def load_config(config):
    return DwinDisplay(config)
