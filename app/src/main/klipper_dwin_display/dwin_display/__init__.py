# Host side of the DWIN (Ender-3 V2 class) screen on the Voxelab Aquila.
#
# Needs the firmware built by scripts/build_aquila_dwin_firmware.sh, which adds
# the dwin_* commands that pass bytes through to USART3 (PB10/PB11).
# Plan: docs/dev/dwin-ui-plan.md.
import logging
import time

from . import info, menu, screens, state, tram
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
        # monotonic time of the last wake. _level_sent is the backlight level the
        # screen was last given.
        self._dark = False
        self._awake_at = None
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
            self.printer, self._on_failed, self._on_tram, self._on_tune)
        self._beeper = None
        self._beep_end = 0.0
        self._setup_knob(config)
        self._failures = 0
        self.printer.register_event_handler("klippy:ready", self._on_ready)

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
            buttons.register_rotary_encoder(
                pins[0], pins[1],
                lambda eventtime: self._on_turn(eventtime, 1),
                lambda eventtime: self._on_turn(eventtime, -1),
                config.getint("encoder_steps_per_detent", 4),
            )
        if click_pin:
            buttons.register_button_push(click_pin, self._on_click)
        beeper_pin = config.get("beeper_pin", None)
        if beeper_pin:
            # The default max_duration stays: a stuck buzzer shuts down
            # instead of sounding for ever.
            self._beeper = self.printer.lookup_object("pins").setup_pin(
                "digital_out", beeper_pin
            )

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

    def _accepts_input(self):
        # Nothing to act on before a page is up; no action can work in
        # shutdown, and the status line must keep its FIRMWARE_RESTART text.
        return (
            self._greeted and not self._stopped and self._snap is not None
            and not self.printer.is_shutdown()
        )

    def _on_turn(self, eventtime, direction):
        # The receive time, not now: the encoder rate counts detents by it.
        self._on_input(lambda snap: self._ui.turn(direction, eventtime))

    def _on_click(self, _eventtime):
        self._on_input(self._ui.click, lambda: not self._ui.on_info)

    def _on_input(self, act, beeps=None):
        """Apply `act(snap)` to the UI, run its effect, and draw the result.
        `beeps()` says whether the input beeps; it is asked under the mutex.

        Under the mutex, so the UI does not change under a draw, and on a
        snapshot read now: the drawn one can be a tick old.
        """
        with self._mutex:
            if not self._accepts_input():
                return
            now = self.reactor.monotonic()
            was_dark = self._dark
            self._wake(now)
            # An exception in a reactor callback would shut klippy down.
            try:
                if beeps and beeps():
                    self._beep()
                snap = state.read(self.printer, now)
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

    def _on_failed(self, message, effect):
        """A script failed: take back what the menu counted, and say why on the
        status line. Jobs come only from input, which waits for the first
        snapshot, so there is one."""
        self._ui.refused(effect)
        self._ui.notify(message, self._snap)

    def _on_tram(self, results, message):
        """The wizard's probing ended: show Kalico's results, or the failure."""
        def show():
            failure = message
            if failure is None:
                try:
                    self._ui.tram_done(tram.evaluate(results, self._tolerance))
                except ValueError as e:
                    failure = str(e)
            if failure is not None:
                self._ui.tram_failed(failure)
        self._on_report(show)

    def _on_tune(self, rows, message):
        """An autotune ended: show its new values, or the failure."""
        self._on_report(
            lambda: self._ui.tune_failed(message) if message else self._ui.tune_done(rows)
        )

    def _on_report(self, show):
        """Run `show()` on the UI for a wizard's report, and draw the result."""
        with self._mutex:
            # Not _accepts_input: after a shutdown this is how a wizard
            # learns it failed.
            if not self._greeted or self._stopped:
                return
            now = self.reactor.monotonic()
            self._wake(now)
            try:
                show()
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
        snap = state.read(self.printer, eventtime)
        if self._limits is None:
            self._limits = state.limits(self.printer, eventtime)
        base = screens.base_page(snap)
        if base != self._ui.base:
            # What was open, or queued, must not outlive the print starting
            # or ending: a G28 or a move one click away mid-print.
            self._ui.reset(base)
            self._actions.clear()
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
        view = screens.view(page, snap, self._ui, lines)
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
