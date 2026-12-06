"""Unit tests for the dwin_display Klipper extra (DWIN screen on the Aquila).

The package lives in app/src/main/klipper_dwin_display/dwin_display/ and a
build copies it into klippy/extras/ for both engines. It is loaded here as a
package, since its modules import each other relatively.

Run from the repository root:
    python3 -m unittest discover -s app/src/test/python -v
"""
import importlib.util
import logging
import os
import sys
import unittest
from unittest import mock

PACKAGE = os.path.join(
    os.path.dirname(__file__), '..', '..', 'main', 'klipper_dwin_display', 'dwin_display')


def load_package():
    spec = importlib.util.spec_from_file_location(
        'dwin_display', os.path.join(PACKAGE, '__init__.py'),
        submodule_search_locations=[PACKAGE])
    module = importlib.util.module_from_spec(spec)
    sys.modules['dwin_display'] = module
    spec.loader.exec_module(module)
    return module


dwin_display = load_package()
from dwin_display import link, screen, screens, ui  # noqa: E402

TAIL = bytes.fromhex('cc33c33c')


def split_frames(data):
    """Split a byte stream into frames without their tail."""
    frames = data.split(TAIL)
    assert frames[-1] == b'', 'stream does not end on a frame tail'
    return frames[:-1]


class CommandError(Exception):
    pass


class FakeReactor:
    NEVER = float('inf')

    def __init__(self):
        self.now = 0.0
        self.on_pause = None
        self.timers = []

    def monotonic(self):
        return self.now

    def pause(self, waketime):
        self.now = max(self.now, waketime)
        if self.on_pause:
            self.on_pause()

    def register_timer(self, callback, waketime):
        self.timers.append((callback, waketime))


class FakePrinter:
    command_error = CommandError

    def __init__(self):
        self.reactor = FakeReactor()
        self.handlers = {}
        self.objects = {}

    def get_reactor(self):
        return self.reactor

    def register_event_handler(self, event, callback):
        self.handlers[event] = callback

    def lookup_object(self, name):
        return self.objects[name]


class FakeCommand:
    def __init__(self, handler):
        self.handler = handler

    def send(self, params):
        return self.handler(params)


class FakeMcu:
    """The MCU side of the passthrough: a ring that drains while time passes."""

    CAPACITY = 511
    DRAIN_PER_SEC = 11500

    def __init__(self, reactor):
        self.reactor = reactor
        self.config_cmds = []
        self.responses = {}
        self.config_callbacks = []
        self.used = 0.0
        self.stamp = 0.0
        self.overflow = False
        self.writes = []        # (time, bytes) accepted by the ring
        self.dropped = []
        self.queries = 0
        self.screen_bytes = b''

    def create_oid(self):
        return 0

    def add_config_cmd(self, cmd):
        self.config_cmds.append(cmd)

    def register_response(self, callback, name, oid):
        self.responses[name] = callback

    def register_config_callback(self, callback):
        self.config_callbacks.append(callback)

    def alloc_command_queue(self):
        return object()

    def lookup_command(self, fmt, cq):
        return FakeCommand(self._write)

    def lookup_query_command(self, fmt, resp_fmt, oid, cq):
        return FakeCommand(self._query)

    def configure(self):
        for callback in self.config_callbacks:
            callback()

    def _drain(self):
        elapsed = self.reactor.now - self.stamp
        self.stamp = self.reactor.now
        self.used = max(0.0, self.used - elapsed * self.DRAIN_PER_SEC)

    def free(self):
        self._drain()
        return int(self.CAPACITY - self.used)

    def _write(self, params):
        data = params[1]
        assert len(data) <= link.CHUNK
        if len(data) > self.free():
            self.overflow = True
            self.dropped.append(data)
            return
        self.used += len(data)
        self.writes.append((self.reactor.now, data))
        self.screen_bytes += data

    def _query(self, params):
        self.queries += 1
        state = {'free': self.free(), 'overflow': int(self.overflow)}
        self.overflow = False
        return state

    def receive(self, data):
        self.responses['dwin_received']({'data': data})


def make_link(baud=115200):
    printer = FakePrinter()
    mcu = FakeMcu(printer.reactor)
    lnk = link.Link(printer, mcu, baud)
    mcu.configure()
    return printer, mcu, lnk


class FrameTests(unittest.TestCase):
    """The first six are the frames of the phone run (aquila-plan.md 6.6)."""

    def frames(self, draw):
        s = screen.Screen()
        draw(s)
        return s.take()

    def test_handshake(self):
        self.assertEqual(self.frames(lambda s: s.handshake()), bytes.fromhex('aa00cc33c33c'))

    def test_direction_is_portrait(self):
        self.assertEqual(
            self.frames(lambda s: s.set_portrait()), bytes.fromhex('aa345aa501cc33c33c'))

    def test_clear(self):
        self.assertEqual(self.frames(lambda s: s.clear(0)), bytes.fromhex('aa010000cc33c33c'))

    def test_string_with_background(self):
        data = self.frames(
            lambda s: s.string(3, 0xFFFF, 0, 40, 300, 'KlipPocket', show_bg=True))
        self.assertEqual(
            data, bytes.fromhex('aa1143ffff0000') + bytes.fromhex('0028012c')
            + b'KlipPocket' + TAIL)

    def test_icon_without_background(self):
        self.assertEqual(
            self.frames(lambda s: s.icon(0, 71, 52)), bytes.fromhex('aa23004700342900cc33c33c'))

    def test_update(self):
        self.assertEqual(self.frames(lambda s: s.update()), bytes.fromhex('aa3dcc33c33c'))

    def test_string_without_background_clears_the_flag(self):
        data = self.frames(lambda s: s.string(1, 0xFFFF, 0x0841, 14, 4, 'Hi'))
        self.assertEqual(data[:3], bytes.fromhex('aa1101'))

    def test_icon_with_background_sets_ibd_not_bfi(self):
        data = self.frames(lambda s: s.icon(2, 17, 110, with_background=True))
        self.assertEqual(data, bytes.fromhex('aa230011006e8902') + TAIL)

    def test_rectangle_and_box(self):
        rect = self.frames(lambda s: s.rectangle(1, 0xA804, 0, 0, 271, 29))
        self.assertEqual(rect, bytes.fromhex('aa0501a80400000000010f001d') + TAIL)
        # A box is origin and size; the far corner is inclusive.
        box = self.frames(lambda s: s.box(0, 0xFFFF, 17, 110, 110, 100))
        self.assertEqual(box, bytes.fromhex('aa0500ffff0011006e007e00d1') + TAIL)

    def test_text_past_the_right_edge_is_cut(self):
        # 72 px left at x = 200: nine 8x16 glyphs, three 20x40 ones.
        data = self.frames(lambda s: s.string(1, 0, 0, 200, 0, 'abcdefghijkl'))
        self.assertEqual(data[11:-4], b'abcdefghi')
        data = self.frames(lambda s: s.string(6, 0, 0, 200, 0, 'abcdefghijkl'))
        self.assertEqual(data[11:-4], b'abc')

    def test_non_ascii_text_does_not_raise(self):
        data = self.frames(lambda s: s.string(1, 0, 0, 0, 0, 'café'))
        self.assertIn(b'caf?', data)

    def test_take_empties_the_buffer(self):
        s = screen.Screen()
        s.update()
        s.take()
        self.assertEqual(s.take(), b'')


class LinkTests(unittest.TestCase):
    def test_config_registers_the_passthrough(self):
        printer, mcu, lnk = make_link(baud=57600)
        self.assertEqual(mcu.config_cmds, ['config_dwin oid=0 baud=57600'])
        self.assertIn('dwin_received', mcu.responses)

    def test_small_frames_share_one_write(self):
        _, mcu, lnk = make_link()
        s = screen.Screen()
        s.clear(0)
        s.update()
        s.update()
        data = s.take()
        self.assertTrue(lnk.flush(data))
        self.assertEqual([w for _, w in mcu.writes], [data])

    def test_writes_are_full_chunks_in_order_and_split_frames(self):
        _, mcu, lnk = make_link()
        data = bytes(range(256)) * 4
        self.assertTrue(lnk.flush(data))
        sizes = [len(w) for _, w in mcu.writes]
        self.assertTrue(all(n == link.CHUNK for n in sizes[:-1]))
        self.assertEqual(mcu.screen_bytes, data)

    def test_never_spends_more_than_the_ring_has(self):
        # Far more than the ring holds, so the drain has to be waited for.
        _, mcu, lnk = make_link()
        data = bytes(i % 251 for i in range(5000))
        self.assertTrue(lnk.flush(data))
        self.assertEqual(mcu.dropped, [])
        self.assertEqual(mcu.screen_bytes, data)

    def test_one_query_per_refill(self):
        printer, mcu, lnk = make_link()
        # A ring of 100 that is empty again at every query (no drain between).
        mcu.CAPACITY = 100
        mcu.DRAIN_PER_SEC = 0
        real_query = mcu._query

        def query(params):
            mcu.used = 0
            return real_query(params)

        lnk.query_cmd.handler = query
        self.assertTrue(lnk.flush(bytes(300)))
        # 6 full chunks + 12 bytes: 100 holds two chunks, so queries come before
        # the 1st, 3rd, 5th and 7th chunk, plus the closing one.
        self.assertEqual(mcu.queries, 5)

    def test_credit_carries_over_between_flushes(self):
        _, mcu, lnk = make_link()
        lnk.flush(bytes(10))
        queries = mcu.queries
        lnk.flush(bytes(10))
        # No refill needed for the second flush, only its closing query.
        self.assertEqual(mcu.queries, queries + 1)

    def test_waits_for_the_ring_to_drain(self):
        printer, mcu, lnk = make_link()
        mcu.used = mcu.CAPACITY  # full
        self.assertTrue(lnk.flush(bytes(20)))
        self.assertGreater(printer.reactor.now, 0)
        self.assertEqual(mcu.screen_bytes, bytes(20))

    def test_gives_up_if_the_ring_stays_full(self):
        printer, mcu, lnk = make_link()
        mcu.DRAIN_PER_SEC = 0
        mcu.used = mcu.CAPACITY
        with self.assertRaises(CommandError):
            lnk.flush(bytes(20))
        self.assertGreaterEqual(printer.reactor.now, link.WRITE_TIMEOUT)

    def test_overflow_is_reported_and_logged(self):
        _, mcu, lnk = make_link()
        lnk.flush(bytes(1))
        mcu.overflow = True  # the MCU dropped something earlier in this flush
        with self.assertLogs(level=logging.WARNING):
            self.assertFalse(lnk.flush(bytes(1)))
        # The flag was consumed by the query; the next flush is clean.
        self.assertTrue(lnk.flush(bytes(1)))


class ReplyTests(unittest.TestCase):
    OK = bytes.fromhex('aa004f4b')
    HANDSHAKE = bytes.fromhex('aa00') + TAIL

    def request(self, *chunks):
        """Send a handshake; the screen answers with chunks once it is sent."""
        printer, mcu, lnk = make_link()
        printer.reactor.on_pause = lambda: [mcu.receive(c) for c in chunks]
        return lnk.request(self.HANDSHAKE, 0x00)

    def test_reply_in_one_piece(self):
        self.assertTrue(self.request(self.OK + TAIL))

    def test_tail_split_across_messages(self):
        self.assertTrue(self.request(self.OK + TAIL[:2], TAIL[2:]))

    def test_one_byte_per_message(self):
        self.assertTrue(self.request(*(bytes([b]) for b in self.OK + TAIL)))

    def test_reply_arriving_during_the_send(self):
        # The flush's own query can be slower than the screen.
        printer, mcu, lnk = make_link()
        real_query = lnk.query_cmd.handler

        def query(params):
            mcu.receive(self.OK + TAIL)
            return real_query(params)

        lnk.query_cmd.handler = query
        self.assertTrue(lnk.request(self.HANDSHAKE, 0x00))

    def test_noise_before_the_reply(self):
        self.assertTrue(self.request(b'\x00\xff' + self.OK + TAIL))

    def test_other_commands_replies_do_not_count(self):
        self.assertFalse(self.request(bytes.fromhex('aa344f4b') + TAIL))

    def test_ok_after_another_reply(self):
        self.assertTrue(self.request(bytes.fromhex('aa344f4b') + TAIL + self.OK + TAIL))

    def test_bytes_from_before_the_request_are_dropped(self):
        # A stale OK, whole or split across the request, never counts.
        printer, mcu, lnk = make_link()
        mcu.receive(self.OK + TAIL + self.OK)
        printer.reactor.on_pause = lambda: mcu.receive(TAIL)
        self.assertFalse(lnk.request(self.HANDSHAKE, 0x00))

    def test_times_out(self):
        printer, _, lnk = make_link()
        self.assertFalse(lnk.request(self.HANDSHAKE, 0x00))
        self.assertGreaterEqual(printer.reactor.now, link.REPLY_TIMEOUT)


class MainMenuTests(unittest.TestCase):
    def draw(self, selected=0):
        s = screen.Screen()
        screens.main_menu(s, selected)
        return s.take()

    def test_is_a_clean_stream_from_clear_to_update(self):
        frames = split_frames(self.draw())
        self.assertTrue(all(f[0] == 0xAA for f in frames))
        self.assertEqual(frames[0], bytes.fromhex('aa010841'))
        self.assertEqual(frames[-1], bytes.fromhex('aa3d'))

    def test_title_names_the_machine(self):
        self.assertIn(b'Aquila', self.draw())

    def test_four_captions(self):
        data = self.draw()
        for caption in (b'Print', b'Prepare', b'Control', b'Level'):
            self.assertIn(caption, data)

    def test_only_the_selected_button_is_lit_and_framed(self):
        for selected, (_, icon, x, y) in enumerate(screens.BUTTONS):
            frames = split_frames(self.draw(selected))
            lit = [f for f in frames if f[:2] == b'\xaa\x23' and f[6] == 0x89]
            self.assertEqual(sorted(f[7] for f in lit),
                             sorted(b[1] + (i == selected) for i, b in enumerate(screens.BUTTONS)))
            frames_drawn = [f for f in frames if f[:3] == b'\xaa\x05\x00']
            self.assertEqual(len(frames_drawn), 1)
            self.assertEqual(int.from_bytes(frames_drawn[0][5:7], 'big'), x)
            self.assertEqual(int.from_bytes(frames_drawn[0][7:9], 'big'), y)

    def test_everything_is_on_the_screen(self):
        for frame in split_frames(self.draw()):
            cmd = frame[1]
            if cmd == 0x05:
                x1, y1, x2, y2 = (int.from_bytes(frame[i:i + 2], 'big') for i in (5, 7, 9, 11))
                # ProUI's bars run to x = 272, one past the edge; the screen clips.
                self.assertLessEqual(x2, screen.WIDTH)
                self.assertLessEqual(y2, screen.HEIGHT - 1)
                self.assertLessEqual(x1, x2)
                self.assertLessEqual(y1, y2)
            elif cmd == 0x23:
                self.assertLess(int.from_bytes(frame[2:4], 'big'), screen.WIDTH)
                self.assertLess(int.from_bytes(frame[4:6], 'big'), screen.HEIGHT)

    def test_status_line_text_is_centered_and_blanked_first(self):
        s = screen.Screen()
        ui.status_line(s, 'Not available yet')
        frames = split_frames(s.take())
        self.assertEqual(frames[0][1], 0x05)
        text = frames[1]
        self.assertEqual(text[1], 0x11)
        x = int.from_bytes(text[7:9], 'big')
        self.assertEqual(x, (272 - 17 * 8) // 2 - 1)

    def test_long_status_text_starts_at_the_left_edge_and_is_cut(self):
        s = screen.Screen()
        ui.status_line(s, 'x' * 40)
        text = split_frames(s.take())[1]
        self.assertEqual(int.from_bytes(text[7:9], 'big'), 0)
        self.assertEqual(text[11:], b'x' * (screen.WIDTH // 8))

    def test_long_caption_stays_on_the_screen(self):
        s = screen.Screen()
        ui.icon_button(s, ui.ICON_PRINT, 0, 0, 20, 100, 'Much too long', False)
        text = split_frames(s.take())[-1]
        self.assertEqual(int.from_bytes(text[7:9], 'big'), 0)

    def test_a_full_draw_fits_the_budget(self):
        # The plan budgets "a few KB" for a menu redraw; keep this one well under.
        self.assertLess(len(self.draw()), 1500)


class DisplayTests(unittest.TestCase):
    """Startup order against a fake screen on the passthrough."""

    def setUp(self):
        self.printer = FakePrinter()
        self.mcu = FakeMcu(self.printer.reactor)
        self.printer.objects['mcu'] = self.mcu

        class Config:
            def get_printer(inner):
                return self.printer

            def get(inner, name, default):
                return default

            def getint(inner, name, default, minval=None):
                return default

        self.display = dwin_display.load_config(Config())
        self.mcu.configure()

    def start(self, reply):
        self.assertIn('klippy:ready', self.printer.handlers)
        self.printer.handlers['klippy:ready']()
        callback, waketime = self.printer.reactor.timers[0]
        self.assertAlmostEqual(waketime, dwin_display.STARTUP_DELAY)
        if reply:
            self.printer.reactor.on_pause = lambda: self.mcu.receive(
                bytes.fromhex('aa004f4b') + TAIL)
        return callback(waketime)

    def test_a_drawing_bug_is_logged_not_raised(self):
        # Anything escaping the timer would make the reactor shut klippy down.
        def broken(s):
            raise OverflowError("can't convert negative int to unsigned")

        with mock.patch.object(screens, 'main_menu', broken), \
                self.assertLogs(level=logging.ERROR):
            self.assertEqual(self.start(reply=True), FakeReactor.NEVER)

    def test_handshake_then_portrait_then_menu(self):
        self.start(reply=True)
        frames = split_frames(self.mcu.screen_bytes)
        self.assertEqual(frames[0], b'\xaa\x00')
        self.assertEqual(frames[1], bytes.fromhex('aa345aa501'))
        self.assertEqual(frames[2][:2], b'\xaa\x01')
        self.assertEqual(frames[-1], b'\xaa\x3d')

    def test_no_reply_stops_after_the_handshake(self):
        with self.assertLogs(level=logging.WARNING):
            self.start(reply=False)
        self.assertEqual(split_frames(self.mcu.screen_bytes), [b'\xaa\x00'])

    def test_timer_does_not_repeat(self):
        self.assertEqual(self.start(reply=True), FakeReactor.NEVER)

    def test_dropped_write_redraws_the_screen(self):
        # The ring reports an overflow at the menu's closing query (the third:
        # the handshake takes two).
        real_query = self.display.link.query_cmd.handler
        calls = []

        def query(params):
            state = real_query(params)
            calls.append(state)
            if len(calls) == 3:
                state['overflow'] = 1
            return state

        self.display.link.query_cmd.handler = query
        with self.assertLogs(level=logging.WARNING):
            self.start(reply=True)
        # The redraw closes any frame the drop cut short, then repeats the
        # whole draw, portrait included.
        resend = bytes.fromhex('aa3d') + TAIL + TAIL + bytes.fromhex('aa345aa501') + TAIL
        self.assertIn(resend, self.mcu.screen_bytes)
        menus = [f for f in split_frames(self.mcu.screen_bytes) if f == bytes.fromhex('aa010841')]
        self.assertEqual(len(menus), 2)


if __name__ == '__main__':
    unittest.main()
