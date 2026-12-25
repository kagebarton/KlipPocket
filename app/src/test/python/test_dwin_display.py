"""Unit tests for the dwin_display Klipper extra (DWIN screen on the Aquila).

The package lives in app/src/main/klipper_dwin_display/dwin_display/ and a
build copies it into klippy/extras/ for both engines. It is loaded here as a
package, since its modules import each other relatively.

Run from the repository root:
    python3 -m unittest discover -s app/src/test/python -v
"""
import logging
import os
import tempfile
import types
import unittest
from unittest import mock

try:
    import greenlet
except ImportError:
    greenlet = None

from dwin_fakes import (
    CLOCKWISE, COUNTER_CLOCKWISE, KNOB, CommandError, ConfigError, FakeButtons, FakeConfig,
    FakeGcode, FakeMcu, FakeMutex, FakeObject, FakePins, FakePrinter, FakeProbe, FakeReactor, FakeScrews,
    FakeSdcard, FakeSocket, WouldBlock, dwin_display, idle_objects, load_klippy, screw_results,
)
from dwin_display import (
    actions, info, link, menu, mesh, screen, screens, state, tram, tune, ui,
)

TAIL = bytes.fromhex('cc33c33c')


def split_frames(data):
    """Split a byte stream into frames without their tail."""
    frames = data.split(TAIL)
    assert frames[-1] == b'', 'stream does not end on a frame tail'
    return frames[:-1]


def idle_snapshot(**changes):
    printer = FakePrinter()
    printer.objects.update(idle_objects())
    snap = state.read(printer, 0.0, state.LastM73())
    snap.update(changes)
    return snap


def print_snapshot(**changes):
    values = dict(printing=True, filename='benchy.gcode', percent=10,
                  elapsed_min=5, remaining_min=45)
    values.update(changes)
    return idle_snapshot(**values)


def make_view(page, snap, button=0, model=None):
    """The view of `page` as the UI shows it: base page with `button`
    selected, or whatever `model` has open."""
    if model is None:
        model = menu.Ui(fake_build())
        model.reset(page)
        model.button = button
    return screens.view(page, snap, model)


def strings(data):
    """The string frames of a stream as (x, y, text)."""
    return [(int.from_bytes(f[7:9], 'big'), int.from_bytes(f[9:11], 'big'), f[11:].decode())
            for f in split_frames(data) if f[1] == 0x11]


def icons(data):
    """The icon frames of a stream as (x, y, icon id)."""
    return [(int.from_bytes(f[2:4], 'big'), int.from_bytes(f[4:6], 'big'), f[7])
            for f in split_frames(data) if f[1] == 0x23]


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

    def test_writes_and_query_go_at_background_priority(self):
        _, mcu, lnk = make_link()
        self.assertTrue(lnk.flush(bytes(200)))
        # The refill and closing queries and all 5 writes: none may jump a
        # timed message.
        self.assertEqual(len(lnk.write_cmd.reqclocks), 5)
        self.assertEqual(len(lnk.query_cmd.reqclocks), mcu.queries)
        self.assertEqual(
            set(lnk.write_cmd.reqclocks + lnk.query_cmd.reqclocks),
            {link.BACKGROUND_PRIORITY_CLOCK})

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
        screens.draw_page(s, screens.MAIN, make_view(screens.MAIN, idle_snapshot(), selected))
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

    def test_only_the_selected_button_is_lit(self):
        for selected, (_, icon, x, y) in enumerate(screens.BUTTONS):
            frames = split_frames(self.draw(selected))
            lit = [f for f in frames if f[:2] == b'\xaa\x23' and f[6] == 0x89]
            self.assertEqual(sorted(f[7] for f in lit),
                             sorted(b[1] + (i == selected) for i, b in enumerate(screens.BUTTONS)))
            captions = {text: color for _, _, text, color, _, _ in string_frames(self.draw(selected))}
            self.assertEqual(
                [captions[b[0]] == ui.TEXT for b in screens.BUTTONS],
                [i == selected for i in range(len(screens.BUTTONS))])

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
        self.assertEqual(x, (272 - 17 * 8) // 2)

    def test_long_status_text_starts_at_the_left_edge_and_is_cut(self):
        s = screen.Screen()
        ui.status_line(s, 'x' * 40)
        text = split_frames(s.take())[1]
        self.assertEqual(int.from_bytes(text[7:9], 'big'), 0)
        self.assertEqual(text[11:], b'x' * (screen.WIDTH // 8))

    def test_long_caption_stays_on_the_screen(self):
        s = screen.Screen()
        ui.icon_button(s, ui.ICON_PRINT, 0, 0, 20, 'Much too long', False)
        text = split_frames(s.take())[-1]
        self.assertEqual(int.from_bytes(text[7:9], 'big'), 0)

    def test_a_full_draw_fits_the_budget(self):
        # The plan budgets "a few KB" for a menu redraw; keep this one well under.
        self.assertLess(len(self.draw()), 1500)


class StateTests(unittest.TestCase):
    def read(self, probe_z=2.85, shutdown=False, **status):
        printer = FakePrinter()
        printer.shutdown = shutdown
        printer.objects.update(idle_objects())
        printer.objects['probe'] = FakeProbe(probe_z)
        for name, changes in status.items():
            printer.objects[name].status.update(changes)
        return state.read(printer, 0.0, state.LastM73())

    def test_idle_printer(self):
        snap = self.read()
        self.assertFalse(snap['printing'])
        self.assertEqual((snap['hotend'], snap['hotend_target'], snap['bed'], snap['bed_target']),
                         (25, 0, 23, 0))
        self.assertEqual((snap['speed'], snap['flow'], snap['fan']), (100, 100, 0))
        self.assertEqual(snap['message'], '')

    def test_values_are_rounded_as_drawn(self):
        snap = self.read(
            extruder={'temperature': 209.6, 'target': 210.0},
            heater_bed={'temperature': 60.5, 'target': 59.5},
            fan={'speed': 0.5019},
            gcode_move={'speed_factor': 1.234, 'homing_origin': (0, 0, 0.1249, 0)})
        self.assertEqual((snap['hotend'], snap['hotend_target']), (210, 210))
        # Half a degree rounds up, as in ProUI, not to even.
        self.assertEqual((snap['bed'], snap['bed_target']), (61, 60))
        self.assertEqual((snap['fan'], snap['speed']), (50, 123))
        self.assertEqual(snap['z_offset'], -2.73)

    def test_tiny_negative_offset_is_not_minus_zero(self):
        snap = self.read(probe_z=0.0, gcode_move={'homing_origin': (0, 0, -0.001, 0)})
        self.assertEqual(str(snap['z_offset']), '0.0')

    def test_two_reads_of_a_still_printer_are_equal(self):
        # Sensor noise below a degree must not look like a change.
        a = self.read(extruder={'temperature': 24.6})
        b = self.read(extruder={'temperature': 24.7})
        self.assertEqual(a, b)

    def test_axes_show_only_when_homed(self):
        snap = self.read(toolhead={'homed_axes': 'xz'},
                         motion_report={'live_position': (10.004, 20.0, 0.3, 0.0)})
        self.assertEqual((snap['x'], snap['y'], snap['z']), (10.0, None, 0.3))

    def test_position_leaves_out_the_babystep(self):
        # Marlin's babystep is not in its displayed position. Klipper's is the
        # gcode offset, which the toolhead's position holds: 0.25 here is 0.20
        # plus a 0.05 babystep. Mesh compensation (the 0.01) stays.
        snap = self.read(
            toolhead={'homed_axes': 'xyz'},
            motion_report={'live_position': (51.0, 60.0, 0.26, 0.0)},
            gcode_move={'homing_origin': (1.0, 0.0, 0.05, 0.0)})
        self.assertEqual((snap['x'], snap['y'], snap['z']), (50.0, 60.0, 0.21))

    def test_a_zero_live_position_falls_back_to_the_toolhead(self):
        # Seen on the PC test: one reading of (0, 0, 0) as a move followed a
        # long idle, which drew X 0, Y 0 and Z minus the babystep.
        def read(live_position):
            return self.read(
                toolhead={'homed_axes': 'xyz', 'position': (114.709, 88.627, 10.44, 0.0)},
                motion_report={'live_position': live_position},
                gcode_move={'homing_origin': (0.0, 0.0, 0.05, 0.0)})
        real = read((114.709, 88.627, 10.44, 3.0))
        zero = read((0.0, 0.0, 0.0, 3.0))
        self.assertEqual((zero['x'], zero['y'], zero['z']), (real['x'], real['y'], real['z']))
        self.assertEqual((zero['x'], zero['y'], zero['z']), (114.71, 88.63, 10.39))

    def test_z_offset_is_marlins_probe_offset_moved_by_the_babystep(self):
        # Klipper's z_offset is 2.85 where Marlin's M851 Z is -2.85.
        self.assertEqual(self.read()['z_offset'], -2.85)
        babystepped = self.read(gcode_move={'homing_origin': (0.0, 0.0, 0.05, 0.0)})
        self.assertEqual(babystepped['z_offset'], -2.80)

    def test_printing_and_paused(self):
        self.assertTrue(self.read(print_stats={'state': 'printing'})['printing'])
        paused = self.read(print_stats={'state': 'paused'})
        self.assertTrue(paused['printing'] and paused['paused'])
        for finished in ('complete', 'cancelled', 'error', 'standby'):
            self.assertFalse(self.read(print_stats={'state': finished})['printing'])

    def test_remaining_time_from_elapsed_and_progress(self):
        # Print Time counts the 5 minutes of heat-up; the estimate does not,
        # since heat-up makes no progress.
        snap = self.read(print_stats={'print_duration': 600.0, 'total_duration': 900.0},
                         display_status={'progress': 0.25})
        self.assertEqual((snap['percent'], snap['elapsed_min'], snap['remaining_min']),
                         (25, 15, 30))

    def test_last_m73_holds_until_the_next_one_or_the_print_ends(self):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        display = printer.objects['display_status']
        stats = printer.objects['print_stats'].status
        last_m73 = state.LastM73()

        def percent(print_state, m73, reported):
            stats['state'] = print_state
            display.progress = m73
            display.status['progress'] = reported
            return state.read(printer, 0.0, last_m73)['percent']

        # Before the print's first M73, the file position.
        self.assertEqual(percent('printing', None, 0.05), 5)
        self.assertEqual(percent('printing', 0.22, 0.22), 22)
        # Paused and resumed: Kalico has forgotten the M73.
        self.assertEqual(percent('paused', None, 0.13), 22)
        self.assertEqual(percent('printing', None, 0.14), 22)
        self.assertEqual(percent('printing', 0.24, 0.24), 24)
        self.assertEqual(percent('complete', None, 1.0), 100)
        # The next print starts afresh.
        self.assertEqual(percent('printing', None, 0.02), 2)

    def test_remaining_time_blank_until_one_percent(self):
        snap = self.read(display_status={'progress': 0.01})
        self.assertIsNone(snap['remaining_min'])

    def test_progress_is_kept_within_zero_and_a_hundred(self):
        self.assertEqual(self.read(display_status={'progress': 1.2})['percent'], 100)
        self.assertEqual(self.read(display_status={'progress': -0.1})['percent'], 0)

    def test_status_message(self):
        snap = self.read(display_status={'message': 'Hello'})
        self.assertEqual(snap['message'], 'Hello')

    def test_shutdown_leaves_the_print_screen_and_says_so(self):
        # A shutdown mid-print leaves print_stats paused.
        snap = self.read(shutdown=True, print_stats={'state': 'paused'},
                         display_status={'message': 'Hello'})
        self.assertFalse(snap['printing'])
        self.assertEqual(snap['message'], state.SHUTDOWN_MESSAGE)


class PageTests(unittest.TestCase):
    def draw(self, page, snap, selected=0):
        s = screen.Screen()
        screens.draw_page(s, page, make_view(page, snap, selected))
        return s.take()

    def changes(self, page, snap, prev):
        s = screen.Screen()
        screens.changes(s, page, make_view(page, snap), make_view(page, prev))
        return s.take()

    def test_a_print_selects_the_print_page_until_it_ends(self):
        self.assertEqual(screens.base_page(idle_snapshot()), screens.MAIN)
        self.assertEqual(screens.base_page(print_snapshot()), screens.PRINT)
        self.assertEqual(screens.base_page(print_snapshot(paused=True)), screens.PRINT)

    def test_main_menu_shows_the_dashboard_values(self):
        snap = idle_snapshot(hotend=210, hotend_target=215, bed=60, bed_target=60,
                             speed=100, flow=95, fan=50, z_offset=-0.05,
                             x=10.0, y=None, z=0.3)
        shown = {(x, y): text for x, y, text in strings(self.draw(screens.MAIN, snap))}
        self.assertEqual(shown[(40, 383)], '210')
        self.assertEqual(shown[(80, 389)], '/215')
        self.assertEqual(shown[(172, 383)], ' 60')
        self.assertEqual(shown[(212, 389)], '/60 ')
        self.assertEqual(shown[(10, 431)], '100%')
        self.assertEqual(shown[(76, 431)], '95% ')
        self.assertEqual(shown[(142, 431)], '50% ')
        self.assertEqual(shown[(208, 431)], '-0.05 ')
        self.assertEqual(shown[(24, 458)], '10.00  ')
        self.assertEqual(shown[(112, 458)], '--     ')
        self.assertEqual(shown[(200, 458)], '0.30   ')

    def test_value_strings_paint_their_background(self):
        # Without it a shorter number leaves the old digits behind.
        data = self.draw(screens.MAIN, idle_snapshot(hotend=7))
        frame = next(f for f in split_frames(data) if f[1] == 0x11 and f[11:] == b'  7')
        self.assertTrue(frame[2] & 0x40)

    def test_no_change_draws_nothing(self):
        for page, snap in ((screens.MAIN, idle_snapshot()), (screens.PRINT, print_snapshot())):
            self.assertEqual(self.changes(page, snap, dict(snap)), b'')

    def test_only_the_changed_field_is_drawn(self):
        prev = idle_snapshot()
        data = self.changes(screens.MAIN, idle_snapshot(hotend=61), prev)
        self.assertEqual(strings(data), [(40, 383, ' 61')])
        self.assertEqual(len(split_frames(data)), 1)

    def test_each_dashboard_field_is_drawn_where_it_belongs(self):
        # A target above the temperature, so changing it changes only its text.
        prev = idle_snapshot(hotend=215, hotend_target=200)
        for key, value, where in (
            ('hotend_target', 210, (80, 389)), ('bed', 55, (172, 383)),
            ('speed', 120, (10, 431)), ('flow', 90, (76, 431)), ('fan', 100, (142, 431)),
            ('z_offset', 0.1, (208, 431)), ('x', 1.0, (24, 458)),
            ('y', 2.0, (112, 458)), ('z', 3.0, (200, 458)),
        ):
            data = self.changes(screens.MAIN, dict(prev, **{key: value}), prev)
            self.assertEqual([(x, y) for x, y, _ in strings(data)], [where], key)

    def title_word(self, data):
        (x, y, word), = [s for s in strings(data) if s[1] == 7]
        self.assertEqual((x + 8 * len(word), len(word)), (262, 8))
        frame = next(f for f in split_frames(data) if f[1] == 0x11 and f[9:11] == bytes([0, 7]))
        return word.strip(), int.from_bytes(frame[3:5], 'big')

    def test_the_title_bar_says_what_the_printer_is_doing(self):
        hot = dict(hotend=60, hotend_target=215)
        for snap, word, color in (
            (idle_snapshot(), 'Ready', ui.GREEN),
            (idle_snapshot(hotend=213, hotend_target=215), 'Ready', ui.GREEN),
            (idle_snapshot(hotend=212, hotend_target=215), 'Heating', ui.AMBER),
            (idle_snapshot(bed=23, bed_target=60), 'Heating', ui.AMBER),
            (print_snapshot(), 'Printing', ui.ACCENT),
            (print_snapshot(**hot), 'Heating', ui.AMBER),
            (print_snapshot(paused=True, **hot), 'Paused', ui.AMBER),
            (idle_snapshot(halted=True, **hot), 'Halted', ui.RED_TEXT),
        ):
            self.assertEqual(self.title_word(self.draw(screens.base_page(snap), snap)), (word, color))

    def test_a_temperature_is_soft_when_off_and_amber_while_heating(self):
        for changes, color in (
            (dict(hotend=24, hotend_target=0), ui.SOFT),
            (dict(hotend=60, hotend_target=215), ui.AMBER),
            (dict(hotend=214, hotend_target=215), ui.TEXT),
            (dict(hotend=214, hotend_target=215, halted=True), ui.SOFT),
        ):
            data = self.draw(screens.MAIN, idle_snapshot(**changes))
            frame = next(f for f in split_frames(data)
                         if f[1] == 0x11 and f[7:11] == bytes.fromhex('0028017f'))
            self.assertEqual(int.from_bytes(frame[3:5], 'big'), color, changes)

    def test_status_message_goes_on_the_status_line(self):
        data = self.changes(screens.MAIN, idle_snapshot(message='Heating'), idle_snapshot())
        self.assertEqual([t for _, y, t in strings(data)], ['Heating'])
        self.assertEqual(strings(data)[0][1], ui.STATUS_Y)

    def test_message_clears_when_it_goes_away(self):
        data = self.changes(screens.MAIN, idle_snapshot(), idle_snapshot(message='Heating'))
        self.assertEqual(strings(data), [])
        self.assertEqual(split_frames(data)[0][1], 0x05)

    def test_print_page_shows_its_fields(self):
        data = self.draw(screens.PRINT, print_snapshot(percent=42, elapsed_min=75, remaining_min=None))
        shown = {(x, y): text for x, y, text in strings(data)}
        self.assertEqual(shown[(16, 70)], '42')
        self.assertEqual(shown[(76, 90)], '%')
        self.assertEqual(shown[(188, 72)], ' 01:15')
        self.assertEqual(shown[(188, 100)], ' --:--')
        names = [t for _, y, t in strings(data) if y == screens.HEADER_Y]
        self.assertEqual(names, ['benchy.gcode'])
        for text in ('Aquila', 'Elapsed', 'Left', 'Tune', 'Pause', 'Stop'):
            self.assertIn(text.encode(), data)

    def test_print_page_does_not_draw_the_main_menu(self):
        data = self.draw(screens.PRINT, print_snapshot())
        for caption in (b'Prepare', b'Control', b'Level'):
            self.assertNotIn(caption, data)

    def test_print_page_buttons_follow_paused(self):
        running = icons(self.draw(screens.PRINT, print_snapshot()))
        paused = icons(self.draw(screens.PRINT, print_snapshot(paused=True)))
        self.assertIn((96, 214, ui.ICON_PAUSE), running)
        self.assertIn((96, 214, ui.ICON_RESUME), paused)
        self.assertIn((8, 214, ui.ICON_TUNE + 1), running)

    def test_pausing_redraws_only_that_button(self):
        data = self.changes(screens.PRINT, print_snapshot(paused=True), print_snapshot())
        self.assertEqual(icons(data), [(96, 214, ui.ICON_RESUME)])
        self.assertIn(b'Resume', data)
        # The bar turns amber with it.
        self.assertIn(ui.AMBER, [r[1] for r in rects(data)])

    def test_progress_redraws_the_bar_and_the_percent(self):
        data = self.changes(screens.PRINT, print_snapshot(percent=50), print_snapshot())
        self.assertEqual(icons(data), [])
        self.assertEqual(strings(data), [(16, 70, '50'), (76, 90, '%')])
        self.assertEqual(
            [r[1:] for r in rects(data) if r[3] == 148],
            [(ui.LINE, 12, 148, 259, 159), (ui.ACCENT, 12, 148, 135, 159)])

    def test_bar_at_the_ends(self):
        for percent, filled in ((0, []), (100, [(12, 259)])):
            data = self.draw(screens.PRINT, print_snapshot(percent=percent))
            self.assertEqual(
                [(r[2], r[4]) for r in rects(data) if r[3] == 148 and r[1] == ui.ACCENT], filled)

    def test_elapsed_and_remaining_are_hours_and_minutes(self):
        data = self.changes(screens.PRINT, print_snapshot(elapsed_min=61, remaining_min=125),
                            print_snapshot())
        self.assertEqual(strings(data), [(188, 72, ' 01:01'), (188, 100, ' 02:05')])

    def test_long_file_name_is_cut_and_centered(self):
        name = 'a' * 40
        data = self.changes(screens.PRINT, print_snapshot(filename=name), print_snapshot())
        (x, y, text), = strings(data)
        self.assertEqual(text, 'a' * 30)
        self.assertEqual(x, (272 - 30 * 8) // 2)

    def test_every_page_is_clean_and_on_the_screen(self):
        for page, snap in ((screens.MAIN, idle_snapshot(x=100.0, y=100.0, z=100.0)),
                           (screens.PRINT, print_snapshot(percent=100, paused=True))):
            data = self.draw(page, snap)
            frames = split_frames(data)
            self.assertEqual(frames[0], bytes.fromhex('aa010841'))
            self.assertEqual(frames[-1], bytes.fromhex('aa3d'))
            for f in frames:
                if f[1] == 0x11:
                    x = int.from_bytes(f[7:9], 'big')
                    self.assertLessEqual(x + 8 * len(f[11:]), screen.WIDTH + 2, f)
                elif f[1] == 0x05:
                    self.assertLessEqual(int.from_bytes(f[9:11], 'big'), screen.WIDTH)
                    self.assertLessEqual(int.from_bytes(f[11:13], 'big'), screen.HEIGHT - 1)

    def test_a_whole_page_fits_the_budget(self):
        self.assertLess(len(self.draw(screens.MAIN, idle_snapshot())), 1500)
        self.assertLess(len(self.draw(screens.PRINT, print_snapshot())), 2000)


class DisplayTests(unittest.TestCase):
    """The timer against a fake screen on the passthrough."""

    def setUp(self):
        self.printer = FakePrinter()
        self.mcu = FakeMcu(self.printer.reactor)
        self.printer.objects['mcu'] = self.mcu
        self.printer.objects.update(idle_objects())

        self.display = dwin_display.load_config(FakeConfig(self.printer))
        self.mcu.configure()
        self.callback = None

    def set_status(self, name, **changes):
        self.printer.objects[name].status.update(changes)

    def start(self, reply=True):
        """Run the first timer call: handshake and the first page."""
        self.assertIn('klippy:ready', self.printer.handlers)
        self.printer.handlers['klippy:ready']()
        self.callback, waketime = self.printer.reactor.timers[0]
        self.assertAlmostEqual(waketime, dwin_display.STARTUP_DELAY)
        self.now = waketime
        if reply:
            self.printer.reactor.on_pause = lambda: self.mcu.receive(
                bytes.fromhex('aa004f4b') + TAIL)
        return self.callback(waketime)

    def tick(self):
        """Run one more timer call, returning what it sent."""
        self.now += dwin_display.TICK
        before = len(self.mcu.screen_bytes)
        self.callback(self.now)
        return self.mcu.screen_bytes[before:]

    def test_a_drawing_bug_is_logged_not_raised(self):
        # Anything escaping the timer would make the reactor shut klippy down.
        def broken(*args):
            raise OverflowError("can't convert negative int to unsigned")

        with mock.patch.object(screens, 'draw_page', broken), \
                self.assertLogs(level=logging.ERROR):
            self.start()

    def test_a_failed_draw_is_retried_then_given_up(self):
        def broken(*args):
            raise OverflowError('boom')

        with mock.patch.object(screens, 'draw_page', broken), \
                self.assertLogs(level=logging.ERROR):
            results = [self.start()]
            for _ in range(dwin_display.MAX_FAILURES - 1):
                self.now += dwin_display.TICK
                results.append(self.callback(self.now))
        self.assertEqual(results[:-1], [dwin_display.STARTUP_DELAY + dwin_display.TICK * (i + 1)
                                        for i in range(len(results) - 1)])
        self.assertEqual(results[-1], FakeReactor.NEVER)

    def test_a_good_draw_clears_the_failure_count(self):
        with mock.patch.object(screens, 'draw_page', side_effect=ValueError), \
                self.assertLogs(level=logging.ERROR):
            self.start()
        self.assertEqual(self.display._failures, 1)
        self.tick()
        self.assertEqual(self.display._failures, 0)

    def test_after_a_failure_the_whole_page_is_drawn_again(self):
        self.start()
        self.set_status('extruder', temperature=60.0)
        with mock.patch.object(screens, 'changes', side_effect=ValueError), \
                self.assertLogs(level=logging.ERROR):
            self.tick()
        self.assertEqual(self.mcu.screen_bytes.count(bytes.fromhex('aa010841')), 1)
        sent = self.tick()
        self.assertIn(bytes.fromhex('aa010841'), sent)

    def test_handshake_then_portrait_then_menu(self):
        self.start()
        frames = split_frames(self.mcu.screen_bytes)
        self.assertEqual(frames[0], b'\xaa\x00')
        self.assertEqual(frames[1], bytes.fromhex('aa345aa501'))
        self.assertEqual(frames[2], bytes.fromhex('aa307f'))
        self.assertEqual(frames[3][:2], b'\xaa\x01')
        self.assertEqual(frames[-1], b'\xaa\x3d')
        self.assertIn(b'Aquila', self.mcu.screen_bytes)

    def test_no_reply_is_retried_then_given_up(self):
        with self.assertLogs(level=logging.ERROR):
            results = [self.start(reply=False)]
            for _ in range(dwin_display.MAX_FAILURES - 1):
                self.now += dwin_display.TICK
                results.append(self.callback(self.now))
        self.assertEqual(results[0], dwin_display.STARTUP_DELAY + dwin_display.TICK)
        self.assertEqual(results[-1], FakeReactor.NEVER)
        frames = split_frames(self.mcu.screen_bytes)
        self.assertEqual(frames, [b'\xaa\x00'] * dwin_display.MAX_FAILURES)

    def test_a_late_reply_brings_the_screen_up(self):
        with self.assertLogs(level=logging.ERROR):
            self.start(reply=False)
        self.printer.reactor.on_pause = lambda: self.mcu.receive(
            bytes.fromhex('aa004f4b') + TAIL)
        sent = self.tick()
        self.assertIn(b'Aquila', sent)
        self.assertEqual(self.display._failures, 0)

    def test_timer_repeats_every_tick(self):
        result = self.start()
        self.assertAlmostEqual(result, dwin_display.STARTUP_DELAY + dwin_display.TICK)

    def test_handshake_happens_once(self):
        self.start()
        self.set_status('extruder', temperature=60.0)
        self.assertNotIn(b'\xaa\x00' + TAIL, self.tick())

    def test_a_still_printer_costs_no_traffic(self):
        self.start()
        queries = self.mcu.queries
        self.assertEqual(self.tick(), b'')
        self.assertEqual(self.mcu.queries, queries)

    def test_heating_sends_just_the_number(self):
        self.start()
        self.set_status('extruder', temperature=60.0, target=210.0)
        self.tick()
        self.set_status('extruder', temperature=61.2)
        sent = self.tick()
        self.assertEqual(strings(sent), [(40, 383, ' 61')])
        self.assertEqual(split_frames(sent)[-1], b'\xaa\x3d')
        self.assertLess(len(sent), 80)

    def test_a_print_switches_the_page_and_back(self):
        self.start()
        self.set_status('print_stats', state='printing', filename='cube.gcode')
        sent = self.tick()
        # Every whole page sets portrait and brightness again, then clears.
        self.assertEqual(split_frames(sent)[:3],
                         [bytes.fromhex('aa345aa501'), bytes.fromhex('aa307f'),
                          bytes.fromhex('aa010841')])
        self.assertIn(b'Elapsed', sent)
        self.assertIn(b'cube.gcode', sent)
        self.set_status('display_status', progress=0.5)
        self.set_status('print_stats', print_duration=600.0)
        sent = self.tick()
        self.assertIn((16, 70, '50'), strings(sent))
        self.assertNotIn(b'Elapsed', sent)
        self.set_status('print_stats', state='complete')
        sent = self.tick()
        self.assertEqual(split_frames(sent)[2], bytes.fromhex('aa010841'))
        self.assertIn(b'Aquila', sent)

    def test_pause_swaps_the_button(self):
        self.start()
        self.set_status('print_stats', state='printing', filename='cube.gcode')
        self.tick()
        self.set_status('print_stats', state='paused')
        sent = self.tick()
        self.assertEqual(icons(sent), [(96, 214, ui.ICON_RESUME)])

    def test_dropped_write_redraws_the_screen(self):
        # The ring reports an overflow at the third query (the handshake
        # takes two).
        real_query = self.display.link.query_cmd.handler
        calls = []

        def query(params):
            result = real_query(params)
            calls.append(result)
            if len(calls) == 3:
                result['overflow'] = 1
            return result

        self.display.link.query_cmd.handler = query
        with self.assertLogs(level=logging.WARNING):
            self.start()
        # The redraw closes any frame the drop cut short, then repeats the
        # whole draw, portrait included.
        resend = bytes.fromhex('aa3d') + TAIL + TAIL + bytes.fromhex('aa345aa501') + TAIL
        self.assertIn(resend, self.mcu.screen_bytes)
        menus = [f for f in split_frames(self.mcu.screen_bytes) if f == bytes.fromhex('aa010841')]
        self.assertEqual(len(menus), 2)

    def test_a_dropped_update_redraws_the_whole_page(self):
        # A cut frame can make the screen draw anywhere, so repainting only
        # the changed fields would leave the damage.
        real_query = self.display.link.query_cmd.handler
        calls = []

        def overflow_once(params):
            result = real_query(params)
            calls.append(result)
            if len(calls) == 1:
                result['overflow'] = 1
            return result

        self.start()
        self.display.link.query_cmd.handler = overflow_once
        self.set_status('extruder', temperature=61.2)
        with self.assertLogs(level=logging.WARNING):
            sent = self.tick()
        update, redraw = sent.split(bytes.fromhex('aa3d') + TAIL + TAIL, 1)
        self.assertEqual(split_frames(redraw)[:3],
                         [bytes.fromhex('aa345aa501'), bytes.fromhex('aa307f'),
                          bytes.fromhex('aa010841')])
        self.assertIn(b'Aquila', redraw)
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertEqual(self.tick(), b'')

    def test_a_page_that_stays_incomplete_is_redrawn_next_tick(self):
        real_query = self.display.link.query_cmd.handler

        def always_overflow(params):
            result = real_query(params)
            result['overflow'] = 1
            return result

        self.start()
        self.display.link.query_cmd.handler = always_overflow
        self.set_status('extruder', temperature=61.2)
        with self.assertLogs(level=logging.WARNING):
            self.tick()
        self.display.link.query_cmd.handler = real_query
        self.assertIn(bytes.fromhex('aa010841'), self.tick())



if __name__ == '__main__':
    unittest.main()


def fake_build(files=('a.gcode', 'dir/b.gcode', 'c.gcode')):
    """A `build` for Ui with the four menus of the plan, limits as in the plan."""
    def back():
        return menu.Item(menu.BACK, 'Back', 13)

    def value(caption, key, effect, **fields):
        return menu.Item(menu.VALUE, caption, 0, key=key, effect=effect, **fields)

    def build(name):
        if name == 'files':
            return menu.Menu('files', 'Print a file', [back()] + [
                menu.Item(menu.ACTION, f, 14, effect='print', arg=f, confirm='confirm_print')
                for f in files])
        if name == 'prepare':
            return menu.Menu('prepare', 'Prepare', [
                back(),
                menu.Item(menu.ACTION, 'Auto Home', 29, effect='home'),
                menu.Item(menu.SUBMENU, 'Move Axis', 27, target='move'),
                menu.Item(menu.ACTION, 'Disable Steppers', 28, effect='motors_off'),
                value('Babystep Z', 'z_offset', 'babystep', decimals=2, span=1.0,
                      live=True, guard='homed:z'),
                menu.Item(menu.ACTION, 'Cooldown', 33, effect='cooldown'),
            ])
        if name == 'move':
            return menu.Menu('move', 'Move Axis', [
                back(),
                value('Move X', 'x', 'move_x', decimals=1, lo=0, hi=220, accel=True,
                      guard='homed:x'),
                value('Move Y', 'y', 'move_y', decimals=1, lo=0, hi=220, accel=True,
                      guard='homed:y'),
                value('Move Z', 'z', 'move_z', decimals=1, lo=0, hi=250, accel=True,
                      guard='homed:z'),
                value('Extrude', 'e', 'move_e', decimals=1, span=100, accel=True,
                      relative=True, guard='extrude'),
            ])
        if name == 'tune':
            return menu.Menu('tune', 'Tune', [
                back(),
                value('Speed', 'speed', 'speed', lo=10, hi=999, accel=True),
                value('Flow', 'flow', 'flow', lo=10, hi=999, accel=True),
                value('Hotend Temp', 'hotend_target', 'hotend', lo=0, hi=285, accel=True),
                value('Bed Temp', 'bed_target', 'bed', lo=0, hi=110, accel=True),
                value('Fan Speed', 'fan', 'fan', lo=0, hi=100, accel=True),
                value('Babystep Z', 'z_offset', 'babystep', decimals=2, span=1.0,
                      live=True, guard='homed:z'),
            ])
        raise KeyError(name)
    return build


def ui_snapshot(**changes):
    """A snapshot with what the menus read: homed axes and a hot enough hotend."""
    values = dict(x=100.0, y=100.0, z=10.0, can_extrude=True)
    values.update(changes)
    return idle_snapshot(**values)


class UiTestCase(unittest.TestCase):
    def setUp(self):
        self.ui = menu.Ui(fake_build())
        self.snap = ui_snapshot()
        self.now = 0.0

    def turn(self, direction=1, times=1, gap=1.0):
        """Turn the knob slowly (one detent a second by default); the last effect."""
        effect = None
        for _ in range(times):
            self.now += gap
            effect = self.ui.turn(direction, self.now)
        return effect

    def click(self, snap=None):
        return self.ui.click(snap or self.snap)

    def open_menu(self, button, *rows):
        """From the main page: select a button, click it, then walk to each row and click."""
        self.turn(1, button)
        self.click()
        for row in rows:
            self.turn(1, row - self.ui.top.selected)
            self.click()


class MenuTests(UiTestCase):
    def setUp(self):
        super().setUp()
        self.menu = fake_build()('tune')

    def test_one_row_per_detent(self):
        self.menu.move(1)
        self.assertEqual(self.menu.selected, 1)
        self.menu.move(-1)
        self.assertEqual(self.menu.selected, 0)

    def test_clamped_at_both_ends_no_wrap(self):
        self.menu.move(-1)
        self.assertEqual(self.menu.selected, 0)
        self.menu.move(50)
        self.assertEqual(self.menu.selected, len(self.menu.items) - 1)
        self.menu.move(1)
        self.assertEqual(self.menu.selected, len(self.menu.items) - 1)

    def long_menu(self):
        """Back and eight files: one row more than the screen holds."""
        return fake_build(tuple('%d.gcode' % i for i in range(8)))('files')

    def test_back_is_row_zero_and_scrolls_off(self):
        self.menu = self.long_menu()
        self.assertEqual(self.menu.items[0].kind, menu.BACK)
        for _ in range(menu.ROWS):
            self.menu.move(1)
        self.assertEqual(self.menu.top, 1)

    def test_the_ninth_row_scrolls_by_one_and_back_scrolls_back(self):
        self.menu = self.long_menu()
        self.assertEqual((menu.ROWS, len(self.menu.items)), (8, 9))
        self.menu.move(8)
        self.assertEqual((self.menu.selected, self.menu.top), (8, 1))
        self.menu.move(-8)
        self.assertEqual((self.menu.selected, self.menu.top), (0, 0))

    def test_the_window_follows_the_selection_only_at_its_edges(self):
        self.menu = self.long_menu()
        self.menu.move(8)
        self.menu.move(-3)
        self.assertEqual((self.menu.selected, self.menu.top), (5, 1))

    def test_a_menu_is_never_accelerated(self):
        self.ui._stack.append(self.menu)
        for _ in range(30):
            self.ui.turn(1, 0.0)
        self.assertEqual(self.menu.selected, 6)


class NavigationTests(UiTestCase):
    def test_submenu_pushes_and_back_pops(self):
        self.open_menu(1)
        self.assertEqual(self.ui.top.name, 'prepare')
        self.turn(1, 2)
        self.click()
        self.assertEqual(self.ui.top.name, 'move')
        self.turn(-1, 5)
        self.click()
        self.assertEqual(self.ui.top.name, 'prepare')
        self.turn(-1, 2)
        self.click()
        self.assertIsNone(self.ui.top)

    def test_back_from_a_first_level_menu_keeps_the_button(self):
        self.open_menu(1)
        self.click()
        self.assertIsNone(self.ui.top)
        self.assertEqual(self.ui.button, 1)

    def test_main_buttons_clamp_at_both_ends(self):
        self.turn(-1, 3)
        self.assertEqual(self.ui.button, 0)
        self.turn(1, 9)
        self.assertEqual(self.ui.button, 3)

    def test_print_buttons_clamp_at_both_ends(self):
        self.ui.reset(menu.PRINT)
        self.turn(-1, 3)
        self.assertEqual(self.ui.button, 0)
        self.turn(1, 9)
        self.assertEqual(self.ui.button, 2)

    def test_print_opens_files_through_build(self):
        self.click()
        self.assertEqual(self.ui.top.name, 'files')

    def test_actions_return_their_effect(self):
        self.open_menu(1)
        self.turn(1)
        self.assertEqual(self.click(), menu.Effect('home'))
        self.assertEqual(self.ui.top.name, 'prepare')
        self.turn(1, 2)
        self.assertEqual(self.click(), menu.Effect('motors_off'))


class PrintPageTests(UiTestCase):
    def setUp(self):
        super().setUp()
        self.ui.reset(menu.PRINT)

    def test_the_page_opens_on_tune(self):
        self.assertEqual(self.ui.button, 0)
        self.click()
        self.assertEqual(self.ui.top.name, 'tune')

    def test_pause_then_resume_while_paused(self):
        self.turn(1)
        self.assertEqual(self.click(), menu.Effect('pause'))
        self.assertEqual(self.click(ui_snapshot(paused=True)), menu.Effect('resume'))

    def test_stop_opens_the_popup_on_cancel(self):
        self.turn(1, 2)
        self.assertIsNone(self.click())
        popup = self.ui.top
        self.assertEqual(popup.name, 'confirm_stop')
        self.assertFalse(popup.yes)

    def test_counter_clockwise_selects_confirm_clockwise_cancel(self):
        self.turn(1, 2)
        self.click()
        self.turn(-1)
        self.assertTrue(self.ui.top.yes)
        self.turn(1)
        self.assertFalse(self.ui.top.yes)

    def test_confirm_cancels_and_closes(self):
        self.turn(1, 2)
        self.click()
        self.turn(-1)
        self.assertEqual(self.click(), menu.Effect('cancel'))
        self.assertIsNone(self.ui.top)

    def test_cancel_closes_with_no_effect(self):
        self.turn(1, 2)
        self.click()
        self.assertIsNone(self.click())
        self.assertIsNone(self.ui.top)
        self.assertEqual(self.ui.button, 2)


class FilesTests(UiTestCase):
    def test_a_file_click_opens_the_print_confirm_with_its_path(self):
        self.open_menu(0, 2)
        popup = self.ui.top
        self.assertEqual((popup.name, popup.text, popup.yes), ('confirm_print', 'dir/b.gcode', False))

    def test_print_gives_the_effect_and_empties_the_stack(self):
        self.open_menu(0, 2)
        self.turn(-1)
        self.assertEqual(self.click(), menu.Effect('print', 'dir/b.gcode'))
        self.assertIsNone(self.ui.top)
        self.assertEqual(self.ui.button, 0)

    def test_cancel_returns_to_the_list_with_the_selection_kept(self):
        self.open_menu(0, 2)
        self.assertIsNone(self.click())
        self.assertEqual(self.ui.top.name, 'files')
        self.assertEqual(self.ui.top.selected, 2)

    def test_no_files_leaves_back_only(self):
        ui_ = menu.Ui(fake_build(files=()))
        ui_.click(self.snap)
        self.assertEqual([i.kind for i in ui_.top.items], [menu.BACK])


class EditTests(UiTestCase):
    def open_tune(self, row, **snap):
        self.snap = ui_snapshot(**snap)
        self.ui.reset(menu.PRINT)
        self.click()
        self.turn(1, row)
        self.click()

    def test_click_opens_on_the_snapshot_value(self):
        self.open_tune(1, speed=120)
        self.assertEqual(self.ui.editing.value, 120)

    def test_a_detent_changes_one_unit(self):
        self.open_tune(1, speed=120)
        self.turn(1)
        self.assertEqual(self.ui.editing.value, 121)
        self.turn(-1, 2)
        self.assertEqual(self.ui.editing.value, 119)

    def test_clamps_at_lo_and_hi(self):
        self.open_tune(1, speed=11)
        self.turn(-1, 5)
        self.assertEqual(self.ui.editing.value, 10)
        self.turn(1, 2000, gap=1.0)
        self.assertEqual(self.ui.editing.value, 999)

    def test_click_with_a_changed_value_gives_the_effect(self):
        self.open_tune(1, speed=120)
        self.turn(1, 3)
        self.assertEqual(self.click(), menu.Effect('speed', 123))
        self.assertIsNone(self.ui.editing)

    def test_click_with_an_unchanged_value_gives_none(self):
        self.open_tune(1, speed=120)
        self.turn(1)
        self.turn(-1)
        self.assertIsNone(self.click())
        self.assertIsNone(self.ui.editing)

    def test_a_new_snapshot_during_the_edit_leaves_its_value_alone(self):
        self.open_tune(1, speed=120)
        self.turn(1)
        self.snap = ui_snapshot(speed=50)
        self.assertEqual(self.ui.editing.value, 121)
        self.assertEqual(self.click(), menu.Effect('speed', 121))

    def test_a_start_outside_the_range_is_clamped(self):
        self.open_tune(3, hotend_target=300)
        self.assertEqual(self.ui.editing.value, 285)
        self.assertIsNone(self.click())

    def test_decimal_steps_do_not_drift(self):
        self.open_menu(1, 2, 1)
        self.snap = ui_snapshot()
        self.assertEqual(self.ui.editing.value, 100.0)
        self.turn(-1, 3)
        self.assertEqual(self.ui.editing.value, 99.7)
        self.assertEqual(self.click(), menu.Effect('move_x', 99.7))

    def test_turning_in_an_edit_moves_the_value_not_the_row(self):
        self.open_tune(1, speed=120)
        self.turn(1, 3)
        self.assertEqual(self.ui.top.selected, 1)


class MoveAndETests(UiTestCase):
    def open_move(self, row, **snap):
        self.snap = ui_snapshot(**snap)
        self.open_menu(1, 2)
        self.turn(1, row)
        self.click()

    def test_an_axis_move_goes_to_the_value_shown(self):
        self.open_move(1, x=100.0)
        self.turn(1, 5)
        self.assertEqual(self.click(), menu.Effect('move_x', 100.5))

    def test_an_axis_opened_outside_its_range_still_goes_to_the_value_shown(self):
        # Z at -0.3 against a 0 minimum opens at 0: 5.0 must mean 5.0, not 4.7.
        self.open_move(3, z=-0.3)
        self.assertEqual(self.ui.editing.value, 0.0)
        self.turn(1, 50)
        self.assertEqual(self.click(), menu.Effect('move_z', 5.0))

    def test_move_up_and_down_back_to_the_start_sends_nothing(self):
        self.open_move(3, z=10.0)
        self.turn(1, 4)
        self.turn(-1, 4)
        self.assertIsNone(self.click())

    def test_the_e_counter_is_zero_on_opening_move(self):
        self.ui.e = 7.0
        self.open_move(4)
        self.assertEqual(self.ui.editing.value, 0.0)

    def test_the_e_counter_holds_the_applied_value(self):
        self.open_move(4)
        self.turn(1, 25)
        self.assertEqual(self.click(), menu.Effect('move_e', 2.5))
        self.assertEqual(self.ui.e, 2.5)
        self.click()
        self.assertEqual(self.ui.editing.value, 2.5)
        self.turn(-1, 5)
        self.assertEqual(self.click(), menu.Effect('move_e', -0.5))
        self.assertEqual(self.ui.e, 2.0)

    def move_e(self, detents):
        if self.ui.editing is None:
            self.click()
        self.turn(1 if detents > 0 else -1, abs(detents))
        return self.click()

    def test_a_refused_e_move_is_not_counted(self):
        self.open_move(4)
        self.move_e(25)
        refused = self.move_e(10)
        self.ui.refused(refused)
        self.assertEqual(self.ui.e, 2.5)

    def test_taking_back_the_only_e_move_shows_zero_not_minus_zero(self):
        self.open_move(4)
        first, second, third = self.move_e(1), self.move_e(1), self.move_e(1)
        for move in (first, second, third):
            self.ui.refused(move)
        self.assertEqual("%.1f" % self.ui.e, "0.0")

    def test_an_e_move_refused_during_the_next_edit_stays_out(self):
        self.open_move(4)
        first = self.move_e(20)
        self.click()                        # a second edit, opened at 2.0
        self.ui.refused(first)
        self.turn(1, 10)
        self.assertEqual(self.click(), menu.Effect('move_e', 1.0))
        self.assertEqual(self.ui.e, 1.0)

    def test_a_refusal_from_before_move_was_reopened_is_ignored(self):
        self.open_move(4)
        old = self.move_e(20)
        self.turn(-1, 4)
        self.click()                        # Back to Prepare
        self.click()                        # Move again
        self.ui.refused(old)
        self.assertEqual(self.ui.e, 0.0)

    def test_refusing_an_effect_that_is_not_an_e_move_changes_nothing(self):
        self.open_move(4)
        self.move_e(20)
        self.ui.refused(menu.Effect('move_e', 2.0))
        self.ui.refused(menu.Effect('home'))
        self.assertEqual(self.ui.e, 2.0)

    def test_opening_move_again_resets_the_counter(self):
        self.open_move(4)
        self.turn(1, 5)
        self.click()
        self.turn(-1, 4)
        self.click()
        self.assertEqual(self.ui.top.name, 'prepare')
        self.click()
        self.assertEqual(self.ui.top.name, 'move')
        self.assertEqual(self.ui.e, 0.0)

    def test_the_e_range_is_start_plus_or_minus_max_e_dist(self):
        self.open_move(4)
        self.turn(1, 1500, gap=1.0)
        self.assertEqual(self.ui.editing.value, 100.0)
        self.turn(-1, 3000, gap=1.0)
        self.assertEqual(self.ui.editing.value, -100.0)


class BabystepTests(UiTestCase):
    def open_babystep(self, z_offset=7.15):
        self.snap = ui_snapshot(z_offset=z_offset)
        self.open_menu(1, 4)

    def test_each_detent_gives_the_effect_at_once(self):
        self.open_babystep()
        self.assertEqual(self.turn(1), menu.Effect('babystep', 0.01))
        self.assertEqual(self.turn(-1), menu.Effect('babystep', -0.01))

    def test_never_accelerated(self):
        self.open_babystep()
        effects = [self.ui.turn(1, 0.0) for _ in range(40)]
        self.assertEqual({e.arg for e in effects}, {0.01})

    def test_the_range_is_one_mm_each_way_from_the_start(self):
        self.open_babystep(7.15)
        for _ in range(110):
            self.turn(1)
        self.assertEqual(self.ui.editing.value, 8.15)
        self.assertIsNone(self.turn(1))
        for _ in range(210):
            self.turn(-1)
        self.assertEqual(self.ui.editing.value, 6.15)

    def test_click_gives_nothing_more(self):
        self.open_babystep()
        self.turn(1, 3)
        self.assertIsNone(self.click())
        self.assertIsNone(self.ui.editing)


class GuardTests(UiTestCase):
    def test_an_unhomed_axis_refuses_the_edit(self):
        self.snap = ui_snapshot(x=None)
        self.open_menu(1, 2, 1)
        self.assertIsNone(self.ui.editing)
        self.assertEqual(self.ui.status(''), menu.NOT_HOMED)

    def test_a_cold_hotend_refuses_the_extruder(self):
        self.snap = ui_snapshot(can_extrude=False)
        self.open_menu(1, 2, 4)
        self.assertIsNone(self.ui.editing)
        self.assertEqual(self.ui.status(''), menu.TOO_COLD)

    def test_babystep_needs_z_homed(self):
        self.snap = ui_snapshot(z=None)
        self.open_menu(1, 4)
        self.assertIsNone(self.ui.editing)
        self.assertEqual(self.ui.status(''), menu.NOT_HOMED)

    def test_other_axes_homed_does_not_open_an_unhomed_one(self):
        self.snap = ui_snapshot(y=None)
        self.open_menu(1, 2, 1)
        self.assertIsNotNone(self.ui.editing)

    def test_a_hotend_cooled_during_the_edit_refuses_it_and_keeps_e(self):
        self.open_menu(1, 2, 4)
        self.turn(1, 5)
        self.assertIsNone(self.click(ui_snapshot(can_extrude=False)))
        self.assertIsNone(self.ui.editing)
        self.assertEqual(self.ui.e, 0.0)
        self.assertEqual(self.ui.status(''), menu.TOO_COLD)

    def test_motors_off_during_the_edit_refuses_it(self):
        self.open_menu(1, 2, 1)
        self.turn(1, 5)
        self.assertIsNone(self.click(ui_snapshot(x=None)))
        self.assertEqual(self.ui.status(''), menu.NOT_HOMED)

    def test_an_unchanged_edit_closes_quietly_whatever_the_guard(self):
        self.open_menu(1, 2, 4)
        self.assertIsNone(self.click(ui_snapshot(can_extrude=False)))
        self.assertEqual(self.ui.status(''), '')


class ResetTests(UiTestCase):
    def test_clears_stack_edit_popup_notice_and_button(self):
        self.open_menu(1, 2, 1)
        self.turn(1)
        self.ui.set_notice('hello', '')
        self.ui.reset(menu.PRINT)
        self.assertIsNone(self.ui.top)
        self.assertIsNone(self.ui.editing)
        self.assertEqual(self.ui.status(''), '')
        self.assertEqual((self.ui.base, self.ui.button), (menu.PRINT, 0))

    def test_clears_an_open_popup(self):
        self.ui.reset(menu.PRINT)
        self.turn(1, 2)
        self.click()
        self.ui.reset(menu.MAIN)
        self.assertIsNone(self.ui.top)


class NoticeTests(UiTestCase):
    def test_shown_while_the_message_is_unchanged(self):
        self.ui.set_notice('Nope', under='')
        self.assertEqual(self.ui.status(''), 'Nope')

    def test_cleared_by_the_next_input(self):
        self.ui.set_notice('Nope', under='')
        self.turn(1)
        self.assertEqual(self.ui.status(''), '')
        self.ui.set_notice('Nope', under='')
        self.click()
        self.assertEqual(self.ui.status(''), '')

    def test_superseded_when_the_snapshots_message_changes(self):
        self.ui.set_notice('Nope', under='old')
        self.assertEqual(self.ui.status('new'), 'new')
        self.assertEqual(self.ui.status('old'), 'Nope')

    def test_a_refusal_sits_on_top_of_the_current_message(self):
        self.snap = ui_snapshot(x=None, message='M117 text')
        self.open_menu(1, 2, 1)
        self.assertEqual(self.ui.status('M117 text'), menu.NOT_HOMED)
        self.assertEqual(self.ui.status('other'), 'other')


class RateTests(unittest.TestCase):
    def burst(self, count, window=0.09, direction=1, rate=None):
        rate = rate or menu.Rate()
        multiplier = 1
        for i in range(count):
            multiplier = rate.multiplier(direction, i * window / max(count - 1, 1))
        return multiplier

    def test_slow_turning_is_x1(self):
        rate = menu.Rate()
        self.assertEqual([rate.multiplier(1, t) for t in (0.0, 1.0, 2.0, 3.0)], [1, 1, 1, 1])

    def test_detents_in_the_window_earn_x5_to_x1000(self):
        self.assertEqual(self.burst(2), 1)
        self.assertEqual(self.burst(3), 5)
        self.assertEqual(self.burst(4), 10)
        self.assertEqual(self.burst(5), 10)
        self.assertEqual(self.burst(6), 50)
        self.assertEqual(self.burst(8), 50)
        self.assertEqual(self.burst(9), 200)
        self.assertEqual(self.burst(11), 200)
        self.assertEqual(self.burst(12), 1000)

    def test_detents_sharing_one_eventtime_count_as_fast(self):
        rate = menu.Rate()
        self.assertEqual([rate.multiplier(1, 5.0) for _ in range(3)][-1], 5)

    def test_old_detents_leave_the_window(self):
        rate = menu.Rate()
        for _ in range(8):
            rate.multiplier(1, 0.0)
        self.assertEqual(rate.multiplier(1, 0.2), 1)

    def test_a_change_of_direction_restarts_the_count(self):
        rate = menu.Rate()
        for _ in range(10):
            rate.multiplier(1, 0.0)
        self.assertEqual(rate.multiplier(-1, 0.0), 1)
        self.assertEqual(rate.multiplier(1, 0.0), 1)


class RateInEditsTests(UiTestCase):
    def open_tune(self, row, **snap):
        self.snap = ui_snapshot(**snap)
        self.ui.reset(menu.PRINT)
        self.click()
        self.turn(1, row)
        self.click()

    def test_a_fast_spin_on_an_accel_item_multiplies_the_step(self):
        self.open_tune(1, speed=100)
        for _ in range(11):
            self.ui.turn(1, 5.0)
        # Detents 1-2 at x1, 3 at x5, 4-5 at x10, 6-8 at x50, 9-11 at x200.
        self.assertEqual(self.ui.editing.value, 100 + 2 + 5 + 2 * 10 + 3 * 50 + 3 * 200)
        # The 12th, at x1000, stops at the limit.
        self.ui.turn(1, 5.0)
        self.assertEqual(self.ui.editing.value, 999)

    def test_a_non_accel_item_ignores_the_rate(self):
        self.snap = ui_snapshot(z_offset=0.0)
        self.open_menu(1, 4)
        for _ in range(30):
            self.ui.turn(1, 5.0)
        self.assertEqual(self.ui.editing.value, 0.3)

    def test_a_menu_ignores_the_rate(self):
        self.open_menu(1)
        for _ in range(30):
            self.ui.turn(1, 5.0)
        self.assertEqual(self.ui.top.selected, 5)

    def test_each_edit_starts_a_fresh_count(self):
        self.open_tune(1, speed=100)
        for _ in range(22):
            self.ui.turn(1, 5.0)
        self.click()
        self.click()
        self.ui.turn(1, 5.0)
        self.assertEqual(self.ui.editing.value, 101)


def rects(data):
    """The rectangle frames of a stream as (mode, color, x1, y1, x2, y2)."""
    out = []
    for f in split_frames(data):
        if f[1] == 0x05:
            out.append((f[2], int.from_bytes(f[3:5], 'big')) + tuple(
                int.from_bytes(f[i:i + 2], 'big') for i in (5, 7, 9, 11)))
    return out


def string_frames(data):
    """The string frames of a stream as (x, y, text, color, background, show_bg)."""
    out = []
    for f in split_frames(data):
        if f[1] == 0x11:
            out.append((int.from_bytes(f[7:9], 'big'), int.from_bytes(f[9:11], 'big'),
                        f[11:].decode(), int.from_bytes(f[3:5], 'big'),
                        int.from_bytes(f[5:7], 'big'), bool(f[2] & 0x40)))
    return out


def real_build(paths=('benchy.gcode', 'dir/cube.gcode'), **limit_changes):
    """A `build` for Ui made by screens.build_menu, on the fake printer's limits
    (with `limit_changes` on top)."""
    printer = FakePrinter()
    printer.objects.update(idle_objects())
    limits = state.limits(printer, 0.0)
    limits.update(limit_changes)
    sdcard = FakeSdcard(paths)
    return lambda name: screens.build_menu(
        name, limits, lambda: sdcard.get_file_list(check_subdirs=True))


def open_page(name, paths=('benchy.gcode', 'dir/cube.gcode'), snap=None):
    """A Ui with page `name` open, reached the way the knob reaches it."""
    model = menu.Ui(real_build(paths))
    snap = snap or ui_snapshot()
    if name in ('confirm_stop', 'tune'):
        model.reset(menu.PRINT)
        if name == 'confirm_stop':
            model.turn(1, 0.0)
            model.turn(1, 1.0)
        model.click(snap)
    elif name == 'files':
        model.click(snap)
    elif name == 'confirm_print':
        model.click(snap)
        model.turn(1, 0.0)
        model.click(snap)
    else:
        model.turn(1, 0.0)
        model.click(snap)
        if name == 'move':
            model.turn(1, 1.0)
            model.turn(1, 2.0)
            model.click(snap)
    assert screens.page_for(model) == name, (name, screens.page_for(model))
    return model


def draw_view(page, view):
    s = screen.Screen()
    screens.draw_page(s, page, view)
    return s.take()


def change_view(page, view, prev):
    s = screen.Screen()
    screens.changes(s, page, view, prev)
    return s.take()


class StateLimitsTests(unittest.TestCase):
    def test_can_extrude_is_read_from_the_extruder(self):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        self.assertFalse(state.read(printer, 0.0, state.LastM73())['can_extrude'])
        printer.objects['extruder'].status['can_extrude'] = True
        self.assertTrue(state.read(printer, 0.0, state.LastM73())['can_extrude'])

    def test_limits(self):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        self.assertEqual(state.limits(printer, 0.0), {
            'hotend': 285, 'bed': 110, 'max_e': 100.0,
            'x': (0.0, 220.0), 'y': (0.0, 220.0), 'z': (-2.0, 250.0),
            'mpc': True, 'mpc_tune': False, 'mesh': True,
            'tram': [(32.5, 32.0), (203.5, 32.0), (203.5, 203.0), (32.5, 203.0),
                     (118.0, 117.5)]})

    def test_no_tramming_positions_without_the_screws(self):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        del printer.objects['screws_tilt_adjust']
        self.assertIsNone(state.limits(printer, 0.0)['tram'])
        printer.objects['screws_tilt_adjust'] = FakeScrews()
        printer.objects['screws_tilt_adjust'].screws.pop()
        self.assertIsNone(state.limits(printer, 0.0)['tram'])


class BuildMenuTests(unittest.TestCase):
    def test_every_menu_starts_with_back(self):
        build = real_build()
        for name in ('files', 'prepare', 'move', 'tune'):
            self.assertEqual(build(name).items[0].kind, menu.BACK, name)

    def test_the_menus_of_the_plan(self):
        build = real_build()
        names = {name: [i.caption for i in build(name).items]
                 for name in ('prepare', 'level', 'move', 'tune')}
        self.assertEqual(names['prepare'], [
            'Back', 'Auto Home', 'Move Axis', 'Disable Steppers', 'Cooldown'])
        self.assertEqual(names['level'], ['Back', 'Bed Tramming', 'Auto Bed Mesh', 'Babystep Z'])
        self.assertEqual(names['move'], ['Back', 'Move X', 'Move Y', 'Move Z', 'Extrude'])
        self.assertEqual(names['tune'], [
            'Back', 'Babystep Z', 'Speed', 'Flow', 'Hotend Temp', 'Bed Temp', 'Fan Speed'])
        self.assertEqual(build('tune').selected, 1)
        self.assertEqual(build('files').title, 'Print a file')

    def test_value_ranges(self):
        items = {i.caption: i for i in real_build()('tune').items[1:]}
        self.assertEqual((items['Speed'].lo, items['Speed'].hi), (10, 999))
        self.assertEqual((items['Flow'].lo, items['Flow'].hi), (10, 999))
        self.assertEqual((items['Hotend Temp'].lo, items['Hotend Temp'].hi), (0, 285))
        self.assertEqual((items['Bed Temp'].lo, items['Bed Temp'].hi), (0, 110))
        self.assertEqual((items['Fan Speed'].lo, items['Fan Speed'].hi), (0, 100))
        babystep = items['Babystep Z']
        self.assertEqual((babystep.span, babystep.decimals, babystep.live, babystep.accel),
                         (1.0, 2, True, False))
        move = {i.caption: i for i in real_build()('move').items[1:]}
        self.assertEqual((move['Move Z'].lo, move['Move Z'].hi), (-2.0, 250.0))
        self.assertEqual(move['Extrude'].span, 100.0)
        self.assertTrue(all(i.accel for i in move.values()))
        # Only E moves by the change: X, Y and Z go to the value shown.
        self.assertEqual([c for c, i in move.items() if i.relative], ['Extrude'])

    def test_button_counts_match_the_drawn_buttons(self):
        self.assertEqual(menu.BUTTON_COUNT,
                         {menu.MAIN: len(screens.BUTTONS), menu.PRINT: len(screens.PRINT_BUTTONS),
                          menu.HALTED: 1})

    def test_files_are_shown_without_extension_cut_at_24(self):
        build = real_build(('benchy.gcode', 'dir/cube.gcode', 'x' * 40 + '.gcode'))
        items = build('files').items
        self.assertEqual([i.caption for i in items[1:]], ['benchy', 'dir/cube', 'x' * 24])
        self.assertEqual(items[2].arg, 'dir/cube.gcode')

    def test_no_files_is_back_only(self):
        self.assertEqual(len(real_build(())('files').items), 1)

    def test_file_list_is_read_when_the_menu_opens(self):
        sdcard = FakeSdcard(('a.gcode',))
        build = lambda name: screens.build_menu(
            name, {}, lambda: sdcard.get_file_list(check_subdirs=True))
        first = build('files')
        sdcard.paths = ('a.gcode', 'b.gcode')
        self.assertEqual((len(first.items), len(build('files').items)), (2, 3))


class MenuPageTests(unittest.TestCase):
    PAGES = ('files', 'prepare', 'move', 'tune', 'confirm_stop', 'confirm_print')

    def draw(self, name, **snap):
        model = open_page(name)
        return draw_view(name, make_view(name, ui_snapshot(**snap), model=model))

    def test_title_bar_names_the_menu(self):
        for name, title in (('files', 'Print a file'), ('prepare', 'Prepare'),
                            ('move', 'Move Axis'), ('tune', 'Tune'),
                            ('confirm_stop', 'Aquila')):
            self.assertEqual(string_frames(self.draw(name))[0][2], title)

    def test_a_list_shows_eight_rows_and_a_bar_where_it_is_longer(self):
        files = tuple('%d.gcode' % i for i in range(12))
        model = open_page('files', paths=files)
        view = make_view('files', ui_snapshot(), model=model)
        self.assertEqual((len(view['rows']), view['scroll']), (8, (0, 13)))
        bar = [r for r in rects(draw_view('files', view)) if r[2] == ui.SCROLL_X]
        # The track, then the thumb: 8 of 13 rows of it, at the top.
        self.assertEqual([(r[1], r[3], r[5]) for r in bar], [(ui.LINE, 32, 351), (ui.DIM, 32, 228)])
        model.turn(1, 5.0)
        for i in range(11):
            model.turn(1, 6.0 + i)
        thumb = [r for r in rects(draw_view(
            'files', make_view('files', ui_snapshot(), model=model))) if r[1] == ui.DIM]
        self.assertEqual([(r[2], r[5]) for r in thumb], [(ui.SCROLL_X, 351)])
        self.assertIsNone(make_view(
            'prepare', ui_snapshot(), model=open_page('prepare'))['scroll'])

    def test_the_selected_row_is_a_card_with_an_accent_bar(self):
        model = open_page('prepare')
        model.turn(1, 5.0)
        model.turn(1, 6.0)
        data = draw_view('prepare', make_view('prepare', ui_snapshot(), model=model))
        top = ui.row_y(2)
        self.assertEqual([r for r in rects(data) if r[1] == ui.ACCENT],
                         [(1, ui.ACCENT, 0, top, 4, top + 38)])
        self.assertIn((1, ui.CARD, 0, top, ui.ROW_W - 1, top + 38), rects(data))
        captions = {s[2]: s[3] for s in string_frames(data)}
        self.assertEqual((captions['Move Axis'], captions['Auto Home']), (ui.TEXT, ui.SOFT))

    def test_a_row_has_its_icon_caption_and_rule(self):
        data = self.draw('prepare')
        top = ui.row_y(1)
        self.assertIn((14, top + 10, ui.ICON_HOMING), icons(data))
        self.assertIn((44, top + 12), [(x, y) for x, y, *_ in string_frames(data)])
        rules = [r for r in rects(data) if r[1] == ui.LINE and r[3] == r[5] < ui.STATUS_Y]
        self.assertEqual([(r[2], r[4], r[3]) for r in rules],
                         [(14, 259, ui.row_y(row) + 39) for row in range(5)])

    def test_submenus_have_the_more_icon(self):
        data = self.draw('prepare')
        self.assertEqual([i for i in icons(data) if i[2] == ui.ICON_MORE],
                         [(242, ui.row_y(2) + 10, ui.ICON_MORE)])

    def test_a_value_ends_at_x_260(self):
        data = self.draw('tune', speed=120)
        values = [s for s in string_frames(data) if s[1] == ui.row_y(2) + 12 and s[0] > 44]
        self.assertEqual([(x + 8 * len(text), text) for x, _, text, *_ in values], [(260, '120')])

    def test_values_come_from_the_snapshot_and_unhomed_axes_show_dashes(self):
        data = self.draw('move', x=None, y=12.5)
        values = {s[1]: s[2] for s in string_frames(data) if s[0] > 44 and s[1] < ui.STATUS_Y}
        self.assertEqual(values[ui.row_y(1) + 12], '---')
        self.assertEqual(values[ui.row_y(2) + 12], '12.5')

    def test_every_whole_page_is_clean_on_the_screen_and_small(self):
        for name in self.PAGES:
            data = self.draw(name)
            frames = split_frames(data)
            self.assertEqual(frames[0], bytes.fromhex('aa010841'), name)
            self.assertEqual(frames[-1], bytes.fromhex('aa3d'), name)
            self.assertLess(len(data), 2000, name)
            for f in frames:
                if f[1] == 0x11:
                    x = int.from_bytes(f[7:9], 'big')
                    self.assertLessEqual(x + 8 * len(f[11:]), screen.WIDTH + 2, (name, f))
                elif f[1] == 0x05:
                    self.assertLessEqual(int.from_bytes(f[9:11], 'big'), screen.WIDTH)
                    self.assertLessEqual(int.from_bytes(f[11:13], 'big'), screen.HEIGHT - 1)

    def test_no_menu_covers_the_status_line_or_the_dashboard(self):
        for name in self.PAGES:
            for r in rects(self.draw(name)):
                # But for the status line itself and the dashboard under it.
                if r[3] < 378 and r[3] != ui.STATUS_Y:
                    self.assertLess(r[5], ui.STATUS_Y, (name, r))


class MenuChangesTests(unittest.TestCase):
    def views(self, name, act, snap=None, snap2=None):
        """The view of page `name`, then after `act(model)`; and the changes."""
        model = open_page(name)
        before = make_view(name, snap or ui_snapshot(), model=model)
        act(model)
        after = make_view(name, snap2 or snap or ui_snapshot(), model=model)
        return before, after

    def test_a_cursor_move_redraws_the_two_rows_it_touches(self):
        before, after = self.views('prepare', lambda m: m.turn(1, 5.0))
        data = change_view('prepare', after, before)
        fills = [(r[1], r[3]) for r in rects(data) if r[4] == ui.ROW_W - 1]
        self.assertEqual(fills, [(ui.BACKGROUND, ui.row_y(0)), (ui.CARD, ui.row_y(1))])
        self.assertLess(len(data) + 6, 160)

    def test_a_scroll_redraws_the_eight_rows_without_a_clear(self):
        model = open_page('files', paths=tuple('%d.gcode' % i for i in range(12)))
        for i in range(7):
            model.turn(1, 5.0 + i)
        before = make_view('files', ui_snapshot(), model=model)
        model.turn(1, 20.0)
        after = make_view('files', ui_snapshot(), model=model)
        self.assertEqual(model.top.top, 1)
        data = change_view('files', after, before)
        self.assertNotIn(0x01, [f[1] for f in split_frames(data)])
        fills = [r for r in rects(data) if r[4] == ui.ROW_W - 1]
        self.assertEqual([r[3] for r in fills], [ui.row_y(row) for row in range(8)])
        # The bar moved with the window.
        self.assertIn(ui.DIM, [r[1] for r in rects(data) if r[2] == ui.SCROLL_X])

    def test_a_value_changed_from_mainsail_redraws_only_its_cells(self):
        before, after = self.views(
            'tune', lambda m: None, ui_snapshot(speed=100), ui_snapshot(speed=110))
        data = change_view('tune', after, before)
        # Its cells in the menu, and the dashboard's own speed field.
        self.assertEqual(
            sorted((s[0], s[1], s[2]) for s in string_frames(data)),
            [(10, 431, '110%'), (236, ui.row_y(2) + 12, '110')])
        # Only the value's own patch is cleared.
        self.assertEqual([r[2] for r in rects(data)], [260 - 7 * 8 - 6])

    def test_editing_puts_the_value_on_the_accent_and_applying_takes_it_off(self):
        model = open_page('tune')
        model.turn(1, 5.0)
        base = make_view('tune', ui_snapshot(speed=100), model=model)
        model.click(ui_snapshot(speed=100))
        editing = make_view('tune', ui_snapshot(speed=100), model=model)
        top = ui.row_y(2)
        box = (1, ui.ACCENT, 230, top + 9, 265, top + 30)
        data = change_view('tune', editing, base)
        self.assertIn(box, rects(data))
        self.assertEqual([(s[2], s[3]) for s in string_frames(data)], [('100', ui.BACKGROUND)])
        model.turn(1, 6.0)
        moved = make_view('tune', ui_snapshot(speed=100), model=model)
        data = change_view('tune', moved, editing)
        self.assertIn(box, rects(data))
        self.assertEqual([(s[2], s[3]) for s in string_frames(data)], [('101', ui.BACKGROUND)])
        model.click(ui_snapshot(speed=100))
        applied = make_view('tune', ui_snapshot(speed=101), model=model)
        data = change_view('tune', applied, moved)
        self.assertNotIn(box, rects(data))
        self.assertIn(('101', ui.TEXT), [(s[2], s[3]) for s in string_frames(data)])

    def test_a_tick_during_an_edit_redraws_only_what_changed(self):
        model = open_page('tune')
        model.turn(1, 5.0)
        model.click(ui_snapshot(speed=100))
        model.turn(1, 6.0)
        before = make_view('tune', ui_snapshot(speed=100, hotend=20), model=model)
        after = make_view('tune', ui_snapshot(speed=100, hotend=21), model=model)
        self.assertEqual([s[2] for s in string_frames(change_view('tune', after, before))], ['21'.rjust(3)])

    def test_button_selection_redraws_exactly_two_buttons(self):
        for page, buttons in (('main', 4), ('print', 3)):
            model = menu.Ui(real_build())
            model.reset(page)
            snap = idle_snapshot() if page == 'main' else print_snapshot()
            before = make_view(page, snap, model=model)
            model.turn(1, 0.0)
            after = make_view(page, snap, model=model)
            data = change_view(page, after, before)
            # The two tiles and their captions, nothing else.
            self.assertEqual(len(icons(data)), 2, page)
            self.assertEqual(len(split_frames(data)), 4, page)

    def test_a_popup_toggle_redraws_only_the_buttons(self):
        before, after = self.views('confirm_stop', lambda m: m.turn(-1, 5.0))
        data = change_view('confirm_stop', after, before)
        # The two fills and their captions.
        self.assertEqual(len(rects(data)), 2)
        self.assertEqual(len(split_frames(data)), 4)


class PopupTests(unittest.TestCase):
    def draw(self, name, **snap):
        model = open_page(name)
        return draw_view(name, make_view(name, ui_snapshot(**snap), model=model))

    def card(self, data, top):
        """A question's card, `top` the colour of the bar along its top."""
        self.assertIn((1, ui.CARD, 14, 84, 257, 283), rects(data))
        self.assertIn((1, top, 14, 84, 257, 86), rects(data))

    def buttons(self, data, y=226):
        """(caption, fill, text colour) of the pair of buttons at `y`, left first."""
        captions = {s[0] < 146: (s[2], s[3]) for s in string_frames(data) if s[1] == y + 11}
        fills = {r[2]: r[1] for r in rects(data) if r[3] == y and r[5] == y + 37}
        return [(captions[True][0], fills[26], captions[True][1]),
                (captions[False][0], fills[146], captions[False][1])]

    def test_the_stop_question_says_how_far_the_print_is(self):
        data = self.draw('confirm_stop', percent=68)
        self.card(data, ui.RED)
        drawn = {s[2]: s for s in string_frames(data)}
        # Centered in the card: 11 characters of 12 pixels, then 8 of 8.
        self.assertEqual(drawn['Stop print?'][:2], (14 + (244 - 11 * 12) // 2, 124))
        self.assertEqual(drawn['68% done'][:2], (14 + (244 - 8 * 8) // 2, 168))
        self.assertEqual(drawn['68% done'][3], ui.SOFT)

    def test_the_print_question_names_the_file_without_its_extension(self):
        data = self.draw('confirm_print')
        self.card(data, ui.ACCENT)
        drawn = {s[2]: s for s in string_frames(data)}
        self.assertEqual((drawn['Print this file?'][1], drawn['benchy'][1]), (124, 168))
        self.assertEqual([b[0] for b in self.buttons(data)], ['Print', 'Cancel'])

    def test_a_long_file_name_is_cut_to_the_card(self):
        model = open_page('confirm_print', paths=('n' * 40 + '.gcode',))
        data = draw_view('confirm_print', make_view('confirm_print', ui_snapshot(), model=model))
        self.assertIn('n' * 28, [s[2] for s in string_frames(data)])

    def test_cancel_is_selected_at_first(self):
        for name, yes in (('confirm_stop', 'Stop'), ('confirm_print', 'Print')):
            self.assertEqual(
                self.buttons(self.draw(name)),
                [(yes, ui.IDLE_FILL, ui.SOFT), ('Cancel', ui.ACCENT_FILL, ui.TEXT)], name)

    def test_only_a_selected_stop_is_red(self):
        for name, yes, fill in (('confirm_stop', 'Stop', ui.RED),
                                ('confirm_print', 'Print', ui.ACCENT_FILL)):
            model = open_page(name)
            model.turn(-1, 5.0)
            data = draw_view(name, make_view(name, ui_snapshot(), model=model))
            self.assertEqual(
                self.buttons(data),
                [(yes, fill, ui.TEXT), ('Cancel', ui.IDLE_FILL, ui.SOFT)], name)

    def test_another_files_confirm_replaces_the_path(self):
        model = open_page('confirm_print')
        before = make_view('confirm_print', ui_snapshot(), model=model)
        model.click(ui_snapshot())
        model.turn(1, 5.0)
        model.click(ui_snapshot())
        after = make_view('confirm_print', ui_snapshot(), model=model)
        data = change_view('confirm_print', after, before)
        self.assertEqual([s[2] for s in string_frames(data)], ['dir/cube'])
        self.assertEqual([r[1] for r in rects(data)], [ui.CARD])

    def test_the_dashboard_still_updates_under_popups_and_menus(self):
        for name in ('confirm_stop', 'confirm_print', 'tune', 'prepare', 'files'):
            model = open_page(name)
            before = make_view(name, ui_snapshot(hotend=20), model=model)
            after = make_view(name, ui_snapshot(hotend=21), model=model)
            data = change_view(name, after, before)
            self.assertEqual([s[2] for s in string_frames(data)], [' 21'], name)

    def test_a_notice_is_on_the_status_line_then_the_message_returns(self):
        model = open_page('prepare')
        snap = ui_snapshot(message='M117 text')
        before = make_view('prepare', snap, model=model)
        model.set_notice('Home axes first', under='M117 text')
        shown = make_view('prepare', snap, model=model)
        data = change_view('prepare', shown, before)
        self.assertEqual([s[2] for s in string_frames(data)], ['Home axes first'])
        model.turn(1, 5.0)
        back = make_view('prepare', snap, model=model)
        data = change_view('prepare', back, shown)
        self.assertIn('M117 text', [s[2] for s in string_frames(data)])


class KnobCase(unittest.TestCase):
    """A display with a fake screen, MCU, knob and beeper; up after one tick."""

    options = KNOB
    started = True
    # [save_variables]' allVariables; None: the config has no such section.
    saved_variables = None
    knob_firmware = True

    def setUp(self):
        self.printer = FakePrinter()
        self.mcu = FakeMcu(self.printer.reactor)
        self.mcu.knob_firmware = self.knob_firmware
        self.printer.objects['mcu'] = self.mcu
        self.printer.objects.update(idle_objects())
        self.printer.objects['buttons'] = self.buttons = FakeButtons()
        self.printer.objects['pins'] = self.pins = FakePins(self.mcu)
        self.printer.objects['gcode'] = self.gcode = FakeGcode()
        if self.saved_variables is not None:
            self.printer.objects['save_variables'] = types.SimpleNamespace(
                allVariables=dict(self.saved_variables))
        self.display = dwin_display.load_config(FakeConfig(self.printer, self.options))
        self.mcu.configure()
        self.printer.handlers['klippy:ready']()
        self.callback, waketime = self.printer.reactor.timers[0]
        self.now = waketime
        self.printer.reactor.on_pause = lambda: self.mcu.receive(
            bytes.fromhex('aa004f4b') + TAIL)
        if self.started:
            self.tick()

    def tick(self):
        self.now += dwin_display.TICK
        self.printer.reactor.now = self.now
        return self.callback(self.now)

    def set_status(self, name, **changes):
        self.printer.objects[name].status.update(changes)

    def sent_since(self, mark):
        return self.mcu.screen_bytes[mark:]

    def spin(self, states, which=0):
        """Feed one encoder the pin states a turn produces, as the MCU reports them."""
        callback = self.buttons.encoders[which][3]
        self.now += 0.01
        for state_ in states:
            callback(self.now, state_)

    def knob_down(self):
        self.now += 0.01
        self.buttons.clicks[0][1](self.now, 1)

    def knob_let_go(self):
        """The knob up, not yet long enough to count."""
        self.now += 0.01
        self.buttons.clicks[0][1](self.now, 0)

    def knob_up(self):
        self.knob_let_go()
        self.run_due(self.display._release_timer, dwin_display.RELEASE_TIME)

    def run_due(self, timer, after):
        """Let `after` seconds pass, then run `timer` if it is due; whether it
        was. Run as at its own time: late runs are StalledKnobTests'."""
        self.now = max(self.now, self.printer.reactor.now) + after
        self.printer.reactor.now = self.now
        callback, waketime = self.printer.reactor.timers[timer]
        due = waketime <= self.now
        if due:
            self.printer.reactor.update_timer(timer, callback(waketime))
        return due

    def press(self):
        """A click: the knob down and up again, too quick to be a hold."""
        self.knob_down()
        self.knob_up()

    def keep_down(self):
        """Let the knob, already down, reach the hold time."""
        self.assertTrue(self.run_due(self.display._hold_timer, dwin_display.HOLD_TIME))

    def hold(self):
        self.knob_down()
        self.keep_down()
        self.knob_up()


class TickMenuTests(KnobCase):
    """The timer draws whatever the menu model holds."""

    def test_limits_are_read_at_the_first_tick(self):
        self.assertEqual(self.display._limits['hotend'], 285)

    def test_an_open_menu_is_drawn_at_the_next_tick(self):
        self.display._ui.click(self.display._snap)
        self.tick()
        self.assertEqual(self.display._page, 'files')
        self.assertEqual(self.display._view['rows'][0][1], 'Back')

    def test_the_cursor_moves_with_a_tick(self):
        self.display._ui.click(self.display._snap)
        self.tick()
        before = len(self.mcu.screen_bytes)
        self.display._ui.turn(1, 0.0)
        self.tick()
        self.assertLess(len(self.mcu.screen_bytes) - before, 160)

    def test_pausing_keeps_tune_open(self):
        self.set_status('print_stats', state='printing')
        self.tick()
        self.display._ui.click(self.display._snap)
        self.tick()
        self.set_status('print_stats', state='paused')
        self.tick()
        self.assertEqual(self.display._page, 'tune')


class ScriptTests(unittest.TestCase):
    def script(self, name, arg=None):
        return actions.script(menu.Effect(name, arg))

    def test_each_effect_has_its_script(self):
        for effect, expected in (
            (('print', 'dir/a b.gcode'), 'SDCARD_PRINT_FILE FILENAME="dir/a b.gcode"'),
            (('pause', None), 'PAUSE'), (('resume', None), 'RESUME'),
            (('cancel', None), 'CANCEL_PRINT'), (('home', None), 'G28'),
            (('motors_off', None), 'M84'), (('cooldown', None), 'TURN_OFF_HEATERS'),
            (('speed', 120), 'M220 S120'), (('flow', 95), 'M221 S95'),
            (('hotend', 210), 'M104 S210'), (('bed', 60), 'M140 S60'),
            (('babystep', 0.03), 'SET_GCODE_OFFSET Z_ADJUST=0.03 MOVE=1'),
            (('babystep', -0.01), 'SET_GCODE_OFFSET Z_ADJUST=-0.01 MOVE=1'),
        ):
            self.assertEqual(self.script(*effect), expected, effect)

    def test_fan_is_percent_to_0_255(self):
        self.assertEqual(self.script('fan', 0), 'M107')
        self.assertEqual(self.script('fan', 50), 'M106 S128')
        self.assertEqual(self.script('fan', 100), 'M106 S255')
        self.assertEqual(self.script('fan', 30), 'M106 S77')

    def test_an_axis_move_is_absolute_inside_a_saved_gcode_state(self):
        self.assertEqual(self.script('move_x', 99.7).split('\n'), [
            'SAVE_GCODE_STATE NAME=dwin_move', 'G90', 'G1 X99.7 F3600',
            'RESTORE_GCODE_STATE NAME=dwin_move'])

    def test_an_extruder_move_is_relative(self):
        self.assertEqual(self.script('move_e', -0.5).split('\n')[1:3], ['G91', 'G1 E-0.5 F120'])

    def test_each_axis_has_its_feed(self):
        for axis, feed in (('x', 3600), ('y', 3600), ('z', 600), ('e', 120)):
            self.assertIn('G1 %s1.5 F%d' % (axis.upper(), feed), self.script('move_' + axis, 1.5))

    def test_an_unknown_effect_is_an_error(self):
        with self.assertRaises(ValueError):
            self.script('format_disk')

    def test_unsafe_file_names_are_refused(self):
        for bad in ('a"b.gcode', 'a\\b.gcode', 'a;b.gcode', 'a#b.gcode', 'a*b.gcode',
                    'a\nb.gcode', 'a\x01b.gcode', 'a\tb.gcode'):
            self.assertFalse(actions.printable(bad), repr(bad))
        for good in ('a.gcode', 'dir/My Model (v2).gcode', "it's-1.gcode"):
            self.assertTrue(actions.printable(good), good)


class RunnerTests(unittest.TestCase):
    def setUp(self):
        self.printer = FakePrinter()
        self.printer.objects.update(idle_objects())
        self.gcode = FakeGcode()
        self.printer.objects['gcode'] = self.gcode
        self.notices = []
        self.trams = []
        self.runner = actions.Actions(
            self.printer, lambda text, _effect: self.notices.append(text),
            lambda *report: self.trams.append(report), 0.05)

    def dispatch(self):
        self.printer.reactor.run_callbacks()

    def test_jobs_run_in_order_from_a_registered_callback_not_inside_run(self):
        self.runner.run(menu.Effect('home'))
        self.runner.run(menu.Effect('motors_off'))
        self.assertEqual(self.gcode.scripts, [])
        self.dispatch()
        self.assertEqual(self.gcode.scripts, ['G28', 'M84'])

    def test_one_dispatch_is_registered_while_jobs_wait(self):
        self.runner.run(menu.Effect('home'))
        self.runner.run(menu.Effect('motors_off'))
        self.assertEqual(len(self.printer.reactor.callbacks), 1)
        self.dispatch()
        self.runner.run(menu.Effect('home'))
        self.assertEqual(len(self.printer.reactor.callbacks), 1)

    def test_a_job_queued_while_one_runs_follows_it(self):
        self.gcode.on_run = lambda text: (
            self.runner.run(menu.Effect('motors_off')) if text == 'G28' else None)
        self.runner.run(menu.Effect('home'))
        self.dispatch()
        self.assertEqual(self.gcode.scripts, ['G28', 'M84'])

    def test_fast_babysteps_become_one(self):
        for _ in range(3):
            self.runner.run(menu.Effect('babystep', 0.01))
        self.dispatch()
        self.assertEqual(self.gcode.scripts, ['SET_GCODE_OFFSET Z_ADJUST=0.03 MOVE=1'])

    def test_babysteps_do_not_merge_across_another_job(self):
        self.runner.run(menu.Effect('babystep', 0.01))
        self.runner.run(menu.Effect('home'))
        self.runner.run(menu.Effect('babystep', 0.01))
        self.dispatch()
        self.assertEqual(len(self.gcode.scripts), 3)

    def test_a_started_babystep_is_not_merged_into(self):
        self.runner.run(menu.Effect('babystep', 0.01))

        def queue_another(text):
            self.gcode.on_run = None
            self.runner.run(menu.Effect('babystep', 0.01))

        self.gcode.on_run = queue_another
        self.dispatch()
        self.assertEqual(self.gcode.scripts, ['SET_GCODE_OFFSET Z_ADJUST=0.01 MOVE=1'] * 2)

    def test_a_command_error_notifies_its_first_line_and_the_runner_goes_on(self):
        self.gcode.fail['G28'] = CommandError('Must home axis first\nmore detail')
        with self.assertLogs(level='INFO') as logs:
            self.runner.run(menu.Effect('home'))
            self.runner.run(menu.Effect('motors_off'))
            self.dispatch()
        self.assertEqual(self.notices, ['Must home axis first'])
        self.assertEqual(self.gcode.scripts, ['G28', 'M84'])
        self.assertIn('G28', logs.output[0])

    def test_another_exception_is_logged_and_the_runner_goes_on(self):
        self.gcode.fail['G28'] = ValueError('bug')
        with self.assertLogs(level='ERROR'):
            self.runner.run(menu.Effect('home'))
            self.runner.run(menu.Effect('motors_off'))
            self.dispatch()
        self.assertEqual(self.notices, [actions.SCRIPT_FAILED])
        self.assertEqual(self.gcode.scripts, ['G28', 'M84'])
        # And the next job still gets a dispatch of its own.
        self.runner.run(menu.Effect('home'))
        self.assertEqual(len(self.printer.reactor.callbacks), 1)

    def test_an_effect_with_no_script_is_logged_and_the_runner_goes_on(self):
        with self.assertLogs(level='ERROR'):
            self.runner.run(menu.Effect('format_disk'))
            self.runner.run(menu.Effect('home'))
            self.dispatch()
        self.assertEqual(self.notices, [actions.SCRIPT_FAILED])
        self.assertEqual(self.gcode.scripts, ['G28'])

    def test_clear_drops_jobs_not_started_but_not_the_running_one(self):
        self.gcode.on_run = lambda text: self.runner.clear()
        self.runner.run(menu.Effect('home'))
        self.runner.run(menu.Effect('motors_off'))
        self.dispatch()
        self.assertEqual(self.gcode.scripts, ['G28'])

    def set_print(self, state_):
        self.printer.objects['print_stats'].status['state'] = state_

    def test_a_print_started_while_a_job_waits_drops_it(self):
        # G28 running, M84 queued behind it, then a print from the web UI: its
        # SDCARD_PRINT_FILE gets the mutex before M84 does.
        self.runner.run(menu.Effect('home'))
        self.runner.run(menu.Effect('motors_off'))
        self.gcode.on_run = lambda text: setattr(
            self.gcode, 'on_wait', lambda: self.set_print('printing'))
        with self.assertLogs(level='INFO') as logs:
            self.dispatch()
        self.assertEqual(self.gcode.scripts, ['G28'])
        self.assertIn('motors_off', logs.output[0])
        self.assertEqual(self.notices, [])

    def test_an_active_sdcard_is_a_print_before_print_stats_says_so(self):
        self.printer.objects['virtual_sdcard'].active = True
        self.runner.run(menu.Effect('restart'))
        with self.assertLogs(level='INFO'):
            self.dispatch()
        self.assertEqual(self.gcode.scripts, [])

    def test_a_job_from_the_print_page_runs_during_the_print_and_not_after(self):
        for state_ in ('printing', 'paused'):
            self.set_print(state_)
            self.runner.run(menu.Effect('speed', 120), menu.PRINT)
            self.dispatch()
        self.assertEqual(self.gcode.scripts, ['M220 S120'] * 2)
        self.set_print('complete')
        self.runner.run(menu.Effect('speed', 130), menu.PRINT)
        with self.assertLogs(level='INFO'):
            self.dispatch()
        self.assertEqual(len(self.gcode.scripts), 2)

    def test_a_settings_save_runs_though_a_print_started_or_ended(self):
        save = menu.Effect('save_setting', ('sound', False))
        self.set_print('printing')
        self.runner.run(save, menu.MAIN)
        self.dispatch()
        self.set_print('complete')
        self.runner.run(save, menu.PRINT)
        self.dispatch()
        self.assertEqual(
            self.gcode.scripts, ['SAVE_VARIABLE VARIABLE=dwin_sound VALUE=False'] * 2)

    def test_a_settings_save_is_dropped_after_a_shutdown(self):
        self.printer.shutdown = True
        self.runner.run(menu.Effect('save_setting', ('sound', False)))
        with self.assertLogs(level='INFO'):
            self.dispatch()
        self.assertEqual((self.gcode.scripts, self.notices), ([], []))

    def test_clear_keeps_a_settings_save(self):
        self.runner.run(menu.Effect('home'))
        self.runner.run(menu.Effect('save_setting', ('brightness', 60)))
        self.runner.clear()
        self.dispatch()
        self.assertEqual(
            self.gcode.scripts, ['SAVE_VARIABLE VARIABLE=dwin_brightness VALUE=60'])

    def test_a_refused_move_gets_its_gcode_state_back(self):
        for axis in 'xyze':
            move = menu.Effect('move_' + axis, 1.5)
            self.gcode.scripts.clear()
            self.gcode.fail[actions.script(move)] = CommandError('Move out of range')
            with self.assertLogs(level='INFO'):
                self.runner.run(move)
                self.dispatch()
            # The fake asserts that the restore too runs under the mutex.
            self.assertEqual(self.gcode.scripts, [
                actions.script(move), 'RESTORE_GCODE_STATE NAME=dwin_move'])
        self.assertEqual(self.notices, ['Move out of range'] * 4)

    def test_a_refused_file_name_queues_nothing(self):
        self.runner.run(menu.Effect('print', 'a;b.gcode'))
        self.assertEqual(self.notices, [actions.NAME_REFUSED])
        self.assertEqual(self.printer.reactor.callbacks, [])


class EncoderTests(unittest.TestCase):
    """The order of the pins decides which way is clockwise."""

    def turns(self, engine, states, swapped=False):
        buttons = FakeButtons(engine)
        calls = []
        buttons.register_rotary_encoder(
            'p1', 'p2', lambda t: calls.append('cw'), lambda t: calls.append('ccw'), 4)
        callback = buttons.encoders[0][3]
        for state_ in states:
            if swapped:
                state_ = ((state_ & 1) << 1) | (state_ >> 1)
            callback(0.0, state_)
        return calls

    def test_both_engines_ship_the_same_state_machine(self):
        for engine in ('kalico', 'klipper'):
            # C1's clockwise: EN1 falls, EN2 falls, EN1 rises, EN2 rises.
            self.assertEqual(self.turns(engine, (3,) + CLOCKWISE), ['cw'], engine)
            self.assertEqual(self.turns(engine, (3,) + COUNTER_CLOCKWISE), ['ccw'], engine)

    def test_c1s_stray_en2_blip_calls_neither(self):
        for engine in ('kalico', 'klipper'):
            self.assertEqual(self.turns(engine, (3, 2, 3)), [], engine)

    def test_ten_detents_are_ten_calls(self):
        self.assertEqual(self.turns('kalico', (3,) + CLOCKWISE * 10), ['cw'] * 10)

    def test_with_the_pins_the_other_way_round_every_turn_runs_backwards(self):
        for engine in ('kalico', 'klipper'):
            self.assertEqual(self.turns(engine, (3,) + CLOCKWISE, swapped=True), ['ccw'], engine)


class WiringTests(KnobCase):
    def test_the_config_registers_the_knob_in_ens_order(self):
        self.assertEqual([e[:3] for e in self.buttons.encoders], [('^PB12', '^PB15', 4)])
        self.assertEqual([p[0] for p in self.buttons.clicks], ['^!PB14'])
        self.assertEqual(self.pins.requested, [('digital_out', 'PB13')])

    def test_a_clockwise_detent_moves_the_selection_right_and_is_flushed_at_once(self):
        mark = len(self.mcu.screen_bytes)
        self.spin(CLOCKWISE)
        self.assertEqual(self.display._ui.button, 1)
        # Drawn by the knob's own callback, with no tick in between.
        self.assertEqual([i[2] for i in icons(self.sent_since(mark))],
                         [ui.ICON_PRINT, ui.ICON_PREPARE + 1])

    def test_counter_clockwise_moves_back(self):
        self.spin((3,) + CLOCKWISE)
        self.spin(COUNTER_CLOCKWISE)
        self.assertEqual(self.display._ui.button, 0)

    def test_a_click_opens_the_selection(self):
        mark = len(self.mcu.screen_bytes)
        self.press()
        self.assertEqual(self.display._page, 'files')
        self.assertIn(b'Print a file', self.sent_since(mark))

    def test_a_click_that_makes_an_effect_runs_a_script(self):
        self.press()                    # files
        self.spin((3,) + CLOCKWISE)     # benchy
        self.press()                    # confirm
        self.spin((3,) + COUNTER_CLOCKWISE)   # Print
        self.press()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['SDCARD_PRINT_FILE FILENAME="benchy.gcode"'])
        self.assertIsNone(self.display._ui.top)

    def test_the_screen_still_ticks_between_input(self):
        self.spin((3,) + CLOCKWISE)
        self.set_status('extruder', temperature=61.0)
        mark = len(self.mcu.screen_bytes)
        self.tick()
        self.assertEqual([s[2] for s in string_frames(self.sent_since(mark))], [' 61'])


class NoKnobWiringTests(KnobCase):
    options = {}

    def test_without_pins_nothing_is_registered_and_the_screen_still_ticks(self):
        self.assertEqual((self.buttons.encoders, self.buttons.clicks, self.pins.requested), ([], [], []))
        self.set_status('extruder', temperature=61.0)
        mark = len(self.mcu.screen_bytes)
        self.tick()
        self.assertEqual([s[2] for s in string_frames(self.sent_since(mark))], [' 61'])


class PinsConfigTests(KnobCase):
    options = dict(encoder_pins='^PB12')

    def setUp(self):
        pass

    def test_one_encoder_pin_is_a_config_error(self):
        with self.assertRaises(ConfigError):
            KnobCase.setUp(self)


class BeeperTests(KnobCase):
    def test_a_click_beeps_for_beep_time_at_least_the_lead_ahead(self):
        self.press()
        (on_t, on), (off_t, off) = self.pins.pin.calls
        self.assertEqual((on, off), (1, 0))
        self.assertGreaterEqual(on_t, self.now + dwin_display.BEEP_LEAD - 1e-9)
        self.assertAlmostEqual(off_t - on_t, dwin_display.BEEP_TIME)

    def test_turning_does_not_beep(self):
        self.spin((3,) + CLOCKWISE)
        self.assertEqual(self.pins.pin.calls, [])

    def test_rapid_clicks_never_schedule_back_in_time(self):
        for _ in range(4):
            self.press()
        times = [t for t, _ in self.pins.pin.calls]
        self.assertEqual(times, sorted(times))
        starts = times[0::2]
        ends = times[1::2]
        self.assertTrue(all(starts[i + 1] >= ends[i] for i in range(3)))

    def test_no_beeper_pin_still_clicks(self):
        self.display._beeper = None
        self.press()
        self.assertEqual(self.display._page, 'files')


class WaitedMutex(FakeMutex):
    """A mutex that someone else holds first: `meanwhile` is what they do."""

    meanwhile = None

    def __enter__(self):
        if self.meanwhile:
            self.meanwhile()
        super().__enter__()


class PressTests(KnobCase):
    """A click acts on the release, and only if nothing happened meanwhile."""

    def start_wizard_on_screen(self):
        self.printer.objects['toolhead'].status['homed_axes'] = 'xyz'
        self.tick()
        self.spin((3,) + CLOCKWISE * 3)
        self.press()                                  # Level
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Bed Tramming
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Tramming Wizard
        self.spin((3,) + COUNTER_CLOCKWISE)
        self.press()                                  # Confirm

    def test_the_click_comes_with_the_release(self):
        mark = len(self.mcu.screen_bytes)
        self.knob_down()
        self.assertEqual((self.display._page, self.pins.pin.calls, self.sent_since(mark)),
                         (screens.MAIN, [], b''))
        self.knob_up()
        self.assertEqual(self.display._page, 'files')
        self.assertEqual(len(self.pins.pin.calls), 2)

    def test_a_knob_held_down_is_never_a_click(self):
        self.set_status('print_stats', state='printing')
        self.tick()
        mark = len(self.mcu.screen_bytes)
        self.knob_down()
        self.printer.reactor.now = self.now + dwin_display.HOLD_TIME - 0.1
        self.assertGreater(
            self.printer.reactor.timers[self.display._hold_timer][1], self.printer.reactor.now)
        self.keep_down()
        self.knob_up()
        self.assertEqual((self.display._page, self.pins.pin.calls, self.sent_since(mark)),
                         (screens.PRINT, [], b''))
        self.press()
        self.assertEqual(self.display._page, 'tune')

    def test_a_bounce_as_the_knob_comes_up_is_one_click(self):
        self.knob_down()
        self.knob_let_go()
        self.assertEqual((self.display._page, self.pins.pin.calls), (screens.MAIN, []))
        self.spin((3,) + CLOCKWISE)
        self.knob_down()
        self.knob_up()
        self.assertEqual(
            (self.display._page, self.display._ui.top.selected), ('files', 0))
        self.assertEqual(len(self.pins.pin.calls), 2)

    def test_a_bounce_after_a_hold_is_no_click(self):
        self.knob_down()
        self.keep_down()
        self.knob_let_go()
        self.knob_down()
        self.knob_up()
        self.assertEqual(
            (self.display._page, self.display._ui.top.selected), ('quick', 1))
        self.assertEqual(len(self.pins.pin.calls), 2)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])

    def test_a_bounce_does_not_start_the_hold_again(self):
        self.knob_down()
        due = self.display._press.due
        self.knob_let_go()
        self.knob_down()
        self.assertEqual(self.printer.reactor.timers[self.display._hold_timer][1], due)
        self.keep_down()
        self.assertEqual(self.display._page, 'quick')

    def test_no_hold_while_the_knob_is_up(self):
        self.knob_down()
        self.printer.reactor.now = self.now = self.display._press.due - 0.02
        self.knob_let_go()
        # The hold time comes before the release counts.
        self.run_due(self.display._hold_timer, 0.015)
        self.assertEqual((self.display._page, self.pins.pin.calls), (screens.MAIN, []))
        self.run_due(self.display._release_timer, dwin_display.RELEASE_TIME)
        self.assertEqual(self.display._page, 'files')

    def test_turns_are_dropped_while_the_knob_is_down(self):
        self.spin((3,) + CLOCKWISE)
        self.knob_down()
        self.spin((3,) + CLOCKWISE)
        self.assertEqual(self.display._ui.button, 1)
        self.knob_up()
        self.assertEqual(self.display._page, 'prepare')
        self.spin((3,) + CLOCKWISE)
        self.assertEqual(self.display._ui.top.selected, 1)

    def test_a_press_on_a_dark_screen_only_wakes_it(self):
        self.options = dict(KNOB, screen_timeout=1)
        for long_press in (False, True):
            with self.subTest(long_press=long_press):
                KnobCase.setUp(self)
                self.printer.reactor.now = self.now = self.now + 61
                self.callback(self.now)
                self.assertTrue(self.display._dark)
                mark = len(self.mcu.screen_bytes)
                self.knob_down()
                self.assertFalse(self.display._dark)
                self.assertIn(BRIGHT_FULL, self.sent_since(mark))
                self.assertEqual(len(self.pins.pin.calls), 2)
                if long_press:
                    self.keep_down()
                self.knob_up()
                self.assertEqual(self.display._page, screens.MAIN)
                self.assertIsNone(self.display._ui.top)
                self.assertEqual(len(self.pins.pin.calls), 2)

    def test_a_dark_press_is_used_up_though_the_screen_is_woken_as_it_waits(self):
        self.options = dict(KNOB, screen_timeout=1)
        KnobCase.setUp(self)
        self.printer.reactor.now = self.now = self.now + 61
        self.callback(self.now)
        self.assertTrue(self.display._dark)
        # A wizard's report holds the mutex as the knob goes down, and wakes.
        self.display._mutex = mutex = WaitedMutex()
        mutex.meanwhile = lambda: self.display._wake(self.now)
        self.knob_down()
        self.assertTrue(self.display._press.used)
        mutex.meanwhile = None
        self.knob_up()
        self.assertEqual((self.display._page, self.display._ui.top), (screens.MAIN, None))

    def test_a_page_that_changed_under_the_knob_takes_no_click(self):
        self.start_wizard_on_screen()
        self.knob_down()
        self.printer.objects['screws_tilt_adjust'].results.update(
            screw_results((1.0, 1.2, 0.8, 1.0)))
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, 'tram_result')
        calls = len(self.pins.pin.calls)
        self.knob_up()
        # On the result, Again is selected: the click would have probed again.
        self.assertEqual(self.display._page, 'tram_result')
        self.assertEqual(len(self.pins.pin.calls), calls)

    def test_a_print_starting_under_the_knob_forgets_the_press(self):
        self.knob_down()
        self.set_status('print_stats', state='printing')
        self.tick()
        self.spin((3,) + CLOCKWISE)
        self.assertEqual(self.display._ui.button, 1)
        self.knob_up()
        self.assertIsNone(self.display._ui.top)

    def test_a_shutdown_under_the_knob_leaves_the_polled_knob_working(self):
        self.knob_down()
        self.printer.shutdown = True
        self.printer.handlers['klippy:shutdown']()
        self.tick()
        self.assertIsNone(self.display._press)
        for counts in ([0, 0], [0, 1]):
            self.mcu.knob_counts = counts
            self.printer.reactor.timers[1][0](self.now)
        self.assertEqual(self.display._page, 'confirm_restart')

    def test_a_press_before_the_first_page_is_not_kept(self):
        self.display._snap = None
        self.knob_down()
        self.assertIsNone(self.display._press)


class PausingMutex(FakeMutex):
    """Kalico's mutex: a greenlet that finds it held waits its turn, and is
    handed it, still held, in `ready`."""

    def __init__(self, ready):
        super().__init__()
        self.ready = ready
        self.waiting = []

    def __enter__(self):
        if self.held:
            me = greenlet.getcurrent()
            self.waiting.append(me)
            me.parent.switch()
        self.held = True

    def __exit__(self, *exc):
        if self.waiting:
            self.ready.append(self.waiting.pop(0))
        else:
            self.held = False


@unittest.skipUnless(greenlet, 'greenlet is not installed')
class StalledKnobTests(KnobCase):
    """klippy stalls while knob edges arrive. Kalico's reactor then runs its
    overdue timers before the callbacks queued meanwhile, which it appends
    after them. A draw pauses on the MCU, so those run in the middle of it."""

    def play(self, edges, stall=(0.0, 0.0)):
        """Deliver `edges`, (seconds, 'down', 'up' or 'turn') received at those
        times, with nothing run between stall's two times. Returns the clicks
        and holds the menu got, and the page drawn."""
        reactor = self.printer.reactor
        start = self.now + 0.1
        pending = [(start + at, what) for at, what in edges]
        begin, end = (start + at for at in stall)
        timers = (self.display._hold_timer, self.display._release_timer)
        ui = self.display._ui
        # Greenlets the mutex was handed to, and those paused in a draw.
        ready, drawing = [], []
        self.display._mutex = PausingMutex(ready)
        flush = self.display.link.flush

        def pausing_flush(data):
            me = greenlet.getcurrent()
            drawing.append(me)
            me.parent.switch()
            return flush(data)

        def run_timer(timer, callback, now):
            reactor.update_timer(timer, reactor.NEVER)
            reactor.update_timer(timer, callback(now))

        with mock.patch.object(ui, 'click', wraps=ui.click) as click, \
                mock.patch.object(ui, 'hold', wraps=ui.hold) as hold, \
                mock.patch.object(self.display.link, 'flush', pausing_flush):
            while True:
                while ready:
                    ready.pop(0).switch()
                due = [reactor.timers[timer][1] for timer in timers]
                due += [at for at, _ in pending[:1]]
                # Nothing else to run: the MCU's reply is in.
                if drawing and min(due) > reactor.now:
                    drawing.pop(0).switch()
                    continue
                if min(due) == reactor.NEVER:
                    break
                now = max(reactor.now, min(due))
                if begin < now < end:
                    now = end
                self.now = reactor.now = now
                queued = [edge for edge in pending if edge[0] <= now]
                del pending[:len(queued)]
                for timer in timers:
                    callback, waketime = reactor.timers[timer]
                    if waketime <= now:
                        greenlet.greenlet(run_timer).switch(timer, callback, now)
                for edge in queued:
                    greenlet.greenlet(self.deliver).switch(*edge)
        return click.call_count, hold.call_count, self.display._page

    def deliver(self, received, what):
        if what == 'turn':
            for state_ in (3,) + CLOCKWISE:
                self.buttons.encoders[0][3](received, state_)
        else:
            self.buttons.clicks[0][1](received, what == 'down')

    def test_a_bounce_after_a_hold_waiting_in_a_stall_is_no_click(self):
        edges = [(0, 'down'), (0.7, 'up'), (0.706, 'down'), (0.709, 'up')]
        self.assertEqual(self.play(edges, (0.703, 0.745)), (0, 1, 'quick'))

    def test_a_click_that_bounces_into_a_stall_is_one_click(self):
        edges = [(0, 'down'), (0.1, 'up'), (0.106, 'down'), (0.109, 'up')]
        self.assertEqual(self.play(edges, (0.103, 0.145)), (1, 0, 'files'))

    def test_a_click_whose_release_waits_past_the_hold_time_is_no_hold(self):
        edges = [(0, 'down'), (0.1, 'up')]
        self.assertEqual(self.play(edges, (0.05, 0.52)), (1, 0, 'files'))

    def test_a_hold_is_a_hold_whatever_the_stall(self):
        # The release comes after klippy resumes, or waited out the stall too.
        for stall in ((0.05, 0.6), (0.05, 0.75)):
            with self.subTest(stall=stall):
                KnobCase.setUp(self)
                edges = [(0, 'down'), (0.7, 'up')]
                self.assertEqual(self.play(edges, stall), (0, 1, 'quick'))

    def test_two_clicks_waiting_in_a_stall_are_two_clicks(self):
        # In Prepare, on a row whose click leaves the menu open.
        self.spin((3,) + CLOCKWISE)
        self.press()
        self.spin((3,) + CLOCKWISE * 3)
        for second_up, stall in ((0.52, (0.05, 0.48)), (0.53, (0.05, 0.52))):
            with self.subTest(stall=stall):
                edges = [(0, 'down'), (0.1, 'up'), (0.45, 'down'), (second_up, 'up')]
                self.assertEqual(self.play(edges, stall), (2, 0, 'prepare'))

    def test_a_second_click_in_a_stall_is_lost_if_the_first_changes_the_page(self):
        for second_up, stall in ((0.52, (0.05, 0.48)), (0.53, (0.05, 0.52))):
            with self.subTest(stall=stall):
                KnobCase.setUp(self)
                edges = [(0, 'down'), (0.1, 'up'), (0.45, 'down'), (second_up, 'up')]
                self.assertEqual(self.play(edges, stall), (1, 0, 'files'))

    def test_a_click_after_a_hold_waiting_in_a_stall_is_not_on_the_quick_menu(self):
        edges = [(0, 'down'), (0.7, 'up'), (0.8, 'down'), (0.9, 'up')]
        self.assertEqual(self.play(edges, (0.05, 1.0)), (0, 1, 'quick'))
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])

    def test_two_presses_on_a_dark_screen_in_a_stall_only_wake_it(self):
        self.options = dict(KNOB, screen_timeout=1)
        KnobCase.setUp(self)
        self.printer.reactor.now = self.now = self.now + 61
        self.callback(self.now)
        self.assertTrue(self.display._dark)
        edges = [(0, 'down'), (0.1, 'up'), (0.3, 'down'), (0.4, 'up')]
        self.assertEqual(self.play(edges, (-0.05, 0.5)), (0, 0, screens.MAIN))
        self.assertFalse(self.display._dark)
        # A press made on the lit screen clicks.
        self.press()
        self.assertEqual(self.display._page, 'files')

    def test_a_turn_received_after_the_release_is_not_dropped(self):
        edges = [(0, 'down'), (0.1, 'up'), (0.2, 'turn')]
        self.assertEqual(self.play(edges, (0.05, 0.48)), (1, 0, 'files'))
        self.assertEqual(self.display._ui.top.selected, 1)

    def test_a_bounce_across_the_hold_time_is_still_one_hold(self):
        edges = [(0, 'down'), (0.49, 'up'), (0.505, 'down'), (0.8, 'up')]
        self.assertEqual(self.play(edges), (0, 1, 'quick'))

    def test_a_release_during_the_draw_of_the_click_before_is_kept(self):
        flush = self.display.link.flush

        def release_mid_draw(data):
            self.display.link.flush = flush
            self.knob_let_go()
            return flush(data)

        self.knob_down()
        self.knob_let_go()
        self.now += dwin_display.RELEASE_TIME
        self.display.link.flush = release_mid_draw
        # Down again before the release timer ran: counts the first click, and
        # the second release arrives while that one draws.
        self.knob_down()
        self.assertTrue(self.run_due(self.display._release_timer, dwin_display.RELEASE_TIME))
        # That press was made on the main menu, so it clicks nothing on the list.
        self.assertEqual((self.display._page, self.display._press), ('files', None))


class QuickMenuTests(unittest.TestCase):
    """The menu a held knob opens."""

    def setUp(self):
        self.snap = ui_snapshot()
        self.ui = menu.Ui(real_build())

    def test_it_opens_over_home_on_auto_home(self):
        self.assertTrue(self.ui.hold())
        self.assertEqual(self.ui.top.title, 'Quick menu')
        self.assertEqual(captions(self.ui.top), [
            'Back', 'Auto Home', 'Cooldown', 'Raise Z 20 mm', 'Hotend Temp', 'Extrude',
            'Restart Printer'])
        self.assertEqual(self.ui.top.selected, 1)
        go(self.ui, self.snap, 0)
        self.assertIsNone(self.ui.top)

    def test_back_returns_to_the_menu_it_opened_over(self):
        self.ui.turn(1, next_time(self.ui))
        go_from_main = self.ui.click(self.snap)         # Prepare
        self.assertIsNone(go_from_main)
        self.ui.turn(1, next_time(self.ui))
        self.ui.turn(1, next_time(self.ui))
        self.assertTrue(self.ui.hold())
        go(self.ui, self.snap, 0)
        self.assertEqual((self.ui.top.name, self.ui.top.selected), ('prepare', 2))

    def test_a_hold_does_nothing_elsewhere(self):
        def printing(ui_):
            ui_.reset(menu.PRINT)

        def halted(ui_):
            ui_.reset(menu.HALTED)

        def tune(ui_):
            ui_.reset(menu.PRINT)
            ui_.click(self.snap)

        def editing(ui_):
            ui_.hold()
            go(ui_, self.snap, 4)                       # Hotend Temp

        def question(ui_):
            ui_.hold()
            go(ui_, self.snap, 6)                       # Restart Printer

        def wizard(ui_):
            start_wizard(tram_ui(ui_))

        def quick(ui_):
            ui_.hold()

        for scene in (printing, halted, tune, editing, question, wizard, quick):
            with self.subTest(scene.__name__):
                model = menu.Ui(real_build())
                scene(model)
                before = list(model._stack), model.editing
                self.assertFalse(model.hold())
                self.assertEqual((model._stack, model.editing), before)

    def test_each_row_gives_its_effect(self):
        for row, effect in ((1, menu.Effect('home')), (2, menu.Effect('cooldown')),
                            (3, menu.Effect('raise_z'))):
            with self.subTest(row=row):
                model = menu.Ui(real_build())
                model.hold()
                if row != 1:
                    model.turn(row - 1, next_time(model))
                self.assertEqual(model.click(self.snap), effect)

    def test_restart_asks_first_and_cancel_returns_to_the_quick_menu(self):
        self.ui.hold()
        go(self.ui, self.snap, 6)
        self.assertEqual(screens.page_for(self.ui), 'confirm_restart')
        self.ui.click(self.snap)
        self.assertEqual(screens.page_for(self.ui), 'quick')

    def test_raise_z_needs_z_homed(self):
        self.ui.hold()
        self.ui.turn(1, next_time(self.ui))
        self.ui.turn(1, next_time(self.ui))
        self.assertIsNone(self.ui.click(ui_snapshot(z=None)))
        self.assertEqual(self.ui.status(''), menu.NOT_HOMED)

    def test_the_hotend_is_set_from_it(self):
        self.ui.hold()
        go(self.ui, self.snap, 4)
        self.ui.turn(1, next_time(self.ui))
        self.assertEqual(self.ui.click(self.snap), menu.Effect('hotend', 1))

    def test_opening_it_zeroes_the_extruder_row(self):
        self.ui.hold()
        go(self.ui, self.snap, 5)
        self.ui.turn(1, next_time(self.ui))
        move = self.ui.click(self.snap)
        self.assertEqual((move, self.ui.e), (menu.Effect('move_e', 0.1), 0.1))
        go(self.ui, self.snap, 0)
        self.ui.hold()
        self.assertEqual(self.ui.e, 0.0)
        # The earlier move is no longer counted, so refusing it takes nothing.
        self.ui.refused(move)
        self.assertEqual(self.ui.e, 0.0)


class QuickDisplayTests(KnobCase):
    def test_a_hold_opens_it_with_one_beep_and_the_release_does_nothing(self):
        self.knob_down()
        self.keep_down()
        self.assertEqual(self.display._page, 'quick')
        self.assertEqual(len(self.pins.pin.calls), 2)
        self.knob_up()
        self.assertEqual(self.display._page, 'quick')
        self.assertEqual(self.display._ui.top.selected, 1)
        self.assertEqual(len(self.pins.pin.calls), 2)

    def test_a_hold_that_opens_nothing_does_not_beep(self):
        self.set_status('print_stats', state='paused')
        self.tick()
        self.hold()
        self.assertEqual((self.display._page, self.pins.pin.calls), (screens.PRINT, []))

    def test_a_print_starting_closes_it(self):
        self.hold()
        self.set_status('print_stats', state='printing')
        self.tick()
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertIsNone(self.display._ui.top)

    def raise_z(self, z, gcode_z, homed='xyz'):
        self.set_status('toolhead', homed_axes=homed, position=(0.0, 0.0, z, 0.0))
        self.set_status('gcode_move', gcode_position=(0.0, 0.0, gcode_z, 0.0))
        self.set_status('motion_report', live_position=(0.0, 0.0, z, 0.0))
        self.tick()
        self.hold()
        self.spin((3,) + CLOCKWISE * 2)
        self.press()
        self.printer.reactor.run_callbacks()

    def raised_to(self, height):
        return ['SAVE_GCODE_STATE NAME=dwin_move\nG90\nG1 Z%s F600\n'
                'RESTORE_GCODE_STATE NAME=dwin_move' % height]

    def test_raise_z_goes_20_mm_up_in_gcode_terms(self):
        # The G-code height differs from the toolhead's by the offsets.
        self.raise_z(10.0, 11.42)
        self.assertEqual(self.gcode.scripts, self.raised_to('31.420'))

    def test_raise_z_stops_short_of_the_top_of_travel(self):
        self.raise_z(240.0, 241.0)
        self.assertEqual(self.gcode.scripts, self.raised_to('250.999'))

    def test_raise_z_at_the_top_stays(self):
        self.raise_z(250.0, 250.0)
        self.assertEqual(self.gcode.scripts, self.raised_to('250.000'))

    def test_motors_off_since_the_click_is_kalicos_refusal(self):
        self.set_status('toolhead', homed_axes='xyz', position=(0.0, 0.0, 10.0, 0.0))
        self.set_status('gcode_move', gcode_position=(0.0, 0.0, 10.0, 0.0))
        self.set_status('motion_report', live_position=(0.0, 0.0, 10.0, 0.0))
        self.gcode.fail[self.raised_to('30.000')[0]] = CommandError('Must home axis first')
        with self.assertLogs(level='INFO'):
            self.raise_z(10.0, 10.0)
        # The script ended short of its restore.
        self.assertEqual(self.gcode.scripts[1:], [actions.RESTORE_MOVE])


def mesh_ui(snap=None):
    """A Ui on the real menus, walked from the main page into Level."""
    model = menu.Ui(real_build())
    for _ in range(3):
        model.turn(1, next_time(model))
    model.click(snap or ui_snapshot())
    return model


def start_mesh(model, snap=None):
    """Click Auto Bed Mesh and Confirm; the effect."""
    snap = snap or ui_snapshot()
    go(model, snap, 2)
    assert screens.page_for(model) == 'confirm_mesh'
    model.turn(-1, next_time(model))
    return model.click(snap)


MESH_ROWS = (('Lowest', '-0.100 mm'), ('Highest', '0.200 mm'), ('Range', '0.300 mm'))


class MeshTextTests(unittest.TestCase):
    def test_lowest_highest_and_range(self):
        self.assertEqual(mesh.results([[0.0, -0.1], [0.2, 0.05]]), MESH_ROWS)

    def test_no_minus_zero(self):
        self.assertEqual(mesh.results([[-0.0001, 0.0]])[0], ('Lowest', '0.000 mm'))

    def test_no_points_is_an_error(self):
        with self.assertRaisesRegex(ValueError, mesh.NO_MESH):
            mesh.results([[]])

    def test_what_else_saving_would_save(self):
        for own, pending, line in (
                ('bed_mesh', ('bed_mesh default',), ''),
                ('bed_mesh', ('heater_bed', 'bed_mesh default'), 'Also saves: bed PID'),
                ('bed_mesh', ('extruder', 'heater_bed'), 'Also saves: hotend MPC, bed PID'),
                ('bed_mesh', ('probe',), 'Also saves: probe'),
                ('heater_bed', ('heater_bed',), ''),
                ('heater_bed', ('bed_mesh default', 'heater_bed', 'bed_mesh b'),
                 'Also saves: bed mesh'),
                ('extruder', ('bed_mesh default', 'heater_bed', 'extruder'),
                 'Also saves: bed mesh, bed PID')):
            with self.subTest(own=own, pending=pending):
                self.assertEqual(actions.also_saves(dict.fromkeys(pending, {}), own), line)


class MeshWizardTests(unittest.TestCase):
    def setUp(self):
        self.snap = ui_snapshot()
        self.ui = mesh_ui()

    def test_no_row_without_the_macro(self):
        model = menu.Ui(real_build(mesh=False))
        self.assertNotIn('Auto Bed Mesh', [i.caption for i in model._build('level').items])

    def test_no_row_without_bed_mesh_or_the_macro_in_the_config(self):
        for name in ('bed_mesh', 'gcode_macro G29'):
            printer = FakePrinter()
            printer.objects.update(idle_objects())
            del printer.objects[name]
            self.assertFalse(state.limits(printer, 0.0)['mesh'], name)

    def test_it_asks_with_cancel_selected_then_probes(self):
        go(self.ui, self.snap, 2)
        self.assertEqual(
            (screens.page_for(self.ui), self.ui.top.text, self.ui.top.yes),
            ('confirm_mesh', 'Start bed mesh?', False))
        self.ui.turn(-1, next_time(self.ui))
        self.assertEqual(self.ui.click(self.snap), menu.Effect('mesh'))
        self.assertEqual(screens.page_for(self.ui), 'mesh_probing')

    def test_the_question_shows_the_beds_temperature(self):
        go(self.ui, self.snap, 2)
        data = draw_view(*(('confirm_mesh', make_view(
            'confirm_mesh', ui_snapshot(bed=41), model=self.ui))))
        self.assertIn('Bed is 41 C now', [s[2] for s in string_frames(data)])

    def test_refused_while_printing(self):
        go(self.ui, self.snap, 2)
        self.ui.turn(-1, next_time(self.ui))
        self.assertIsNone(self.ui.click(dict(self.snap, printing=True)))
        self.assertEqual(screens.page_for(self.ui), 'level')
        self.assertEqual(self.ui.status(self.snap['message']), menu.NOT_WHILE_PRINTING)

    def test_the_knob_does_nothing_while_it_probes(self):
        start_mesh(self.ui)
        for direction in (1, -1):
            self.assertIsNone(self.ui.turn(direction, next_time(self.ui)))
        self.assertIsNone(self.ui.click(self.snap))
        self.assertFalse(self.ui.hold())
        self.assertEqual(screens.page_for(self.ui), 'mesh_probing')

    def test_the_result_opens_on_save_and_returns_to_level(self):
        start_mesh(self.ui)
        self.ui.wizard_done(menu.MESH, MESH_ROWS)
        self.assertEqual(screens.page_for(self.ui), 'mesh_result')
        self.assertTrue(self.ui.top.yes)
        self.assertEqual(self.ui.click(self.snap), menu.Effect('save_mesh'))
        self.assertEqual(screens.page_for(self.ui), 'level')

    def test_cancel_returns_to_level_and_saves_nothing(self):
        start_mesh(self.ui)
        self.ui.wizard_done(menu.MESH, MESH_ROWS)
        self.ui.turn(1, next_time(self.ui))
        self.assertIsNone(self.ui.click(self.snap))
        self.assertEqual(screens.page_for(self.ui), 'level')

    def test_a_failure_shows_and_back_loads_the_mesh_again(self):
        start_mesh(self.ui)
        self.ui.wizard_failed(menu.MESH, 'No trigger on probe')
        self.assertEqual(screens.page_for(self.ui), 'mesh_failed')
        self.assertEqual(self.ui.click(self.snap), menu.Effect('mesh_load'))
        self.assertEqual(screens.page_for(self.ui), 'level')

    def test_another_wizards_report_does_not_land_on_it(self):
        start_mesh(self.ui)
        self.ui.wizard_done(menu.TRAM, ())
        self.ui.wizard_failed(menu.BED_TUNE, 'late')
        self.assertEqual(screens.page_for(self.ui), 'mesh_probing')


class MeshScriptTests(unittest.TestCase):
    def test_it_homes_only_where_not_homed(self):
        self.assertEqual(actions.script(menu.Effect('mesh'), homed=True), 'G29')
        self.assertEqual(actions.script(menu.Effect('mesh'), homed=False), 'G28\nG29')

    def test_saving_does_not_restart(self):
        self.assertEqual(actions.script(menu.Effect('save_mesh')), 'SAVE_CONFIG RESTART=0')


class MeshDisplayTests(KnobCase):
    """From the knob to the G-code and back to the screen."""

    def start(self, pending=None):
        self.printer.objects['configfile'] = FakeObject(save_config_pending_items=pending or {})
        self.set_status('toolhead', homed_axes='xyz')
        self.tick()
        self.spin((3,) + CLOCKWISE * 3)
        self.press()                                  # Level
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                                  # Auto Bed Mesh
        self.spin((3,) + COUNTER_CLOCKWISE)
        self.press()                                  # Confirm
        self.assertEqual(self.display._page, 'mesh_probing')

    def finish(self):
        self.set_status('bed_mesh', probed_matrix=[[0.0, -0.1], [0.2, 0.05]])
        mark = len(self.mcu.screen_bytes)
        self.printer.reactor.run_callbacks()
        return [s[2] for s in string_frames(self.sent_since(mark))]

    def save(self):
        self.press()                                  # Save
        self.printer.reactor.run_callbacks()
        mark = len(self.mcu.screen_bytes)
        self.tick()
        return [s[2] for s in string_frames(self.sent_since(mark))]

    def test_a_mesh_is_shown_then_saved(self):
        self.start()
        texts = self.finish()
        self.assertEqual(self.display._page, 'mesh_result')
        for text in ('-0.100 mm', '0.200 mm', '0.300 mm', 'Save mesh?'):
            self.assertIn(text, texts)
        self.assertFalse([t for t in texts if t.startswith('Also saves')])
        self.assertIn(actions.MESH_SAVED, self.save())
        self.assertEqual(self.gcode.scripts, ['G29', 'SAVE_CONFIG RESTART=0'])
        self.assertEqual(self.display._page, 'level')

    def test_other_pending_values_are_named_under_it(self):
        self.start({'heater_bed': {'pid_kp': '1'}, 'bed_mesh default': {}})
        self.assertIn('Also saves: bed PID', self.finish())

    def test_cancel_saves_nothing(self):
        self.start()
        self.finish()
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Cancel
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['G29'])
        self.assertEqual(self.display._page, 'level')

    def test_a_failed_save_says_why(self):
        self.gcode.fail['SAVE_CONFIG RESTART=0'] = CommandError('Unable to write config file')
        self.start()
        self.finish()
        with self.assertLogs(level='INFO'):
            texts = self.save()
        self.assertIn('Unable to write config file', texts)
        self.assertNotIn(actions.MESH_SAVED, texts)

    def test_a_failed_probing_shows_kalicos_message(self):
        self.gcode.fail['G29'] = CommandError('No trigger on probe')
        self.start()
        with self.assertLogs(level='INFO'):
            texts = self.finish()
        self.assertEqual(self.display._page, 'mesh_failed')
        self.assertIn('No trigger on probe', texts)
        self.press()                                  # Back
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['G29', 'BED_MESH_PROFILE LOAD=default'])
        self.assertEqual(self.display._page, 'level')

    def test_no_mesh_left_is_a_failure(self):
        self.start()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, 'mesh_failed')
        self.assertEqual(self.display._ui.top.message, mesh.NO_MESH)


class InputRulesTests(KnobCase):
    def test_ignored_after_the_screen_is_given_up_on(self):
        self.display._stopped = True
        mark = len(self.mcu.screen_bytes)
        self.press()
        self.spin((3,) + CLOCKWISE)
        self.assertEqual((self.sent_since(mark), self.pins.pin.calls, self.display._ui.button), (b'', [], 0))

    def test_ignored_in_shutdown_with_no_beep_and_no_bytes(self):
        self.printer.shutdown = True
        mark = len(self.mcu.screen_bytes)
        self.press()
        self.spin((3,) + CLOCKWISE)
        self.assertEqual((self.sent_since(mark), self.pins.pin.calls, self.display._ui.button), (b'', [], 0))

    def test_ignored_before_the_first_page_is_drawn(self):
        self.display._snap = None
        self.press()
        self.assertEqual(self.pins.pin.calls, [])

    def test_every_flush_holds_the_mutex(self):
        self.press()
        self.spin((3,) + CLOCKWISE)
        self.tick()
        self.assertTrue(self.mcu.held_at_write)
        self.assertTrue(all(self.mcu.held_at_write))

    def test_input_during_a_flush_waits_for_the_mutex(self):
        self.printer.reactor.draw_mutex.held = True
        with self.assertRaises(WouldBlock):
            self.press()

    def test_an_exception_in_input_is_logged_and_the_next_draw_is_whole(self):
        with mock.patch.object(self.display._ui, 'click', side_effect=ValueError), \
                self.assertLogs(level='ERROR'):
            self.press()
        self.assertIsNone(self.display._page)
        self.assertEqual(self.display._failures, 1)
        mark = len(self.mcu.screen_bytes)
        self.tick()
        self.assertIn(bytes.fromhex('aa010841'), self.sent_since(mark))

    def test_input_failures_count_toward_giving_up(self):
        with mock.patch.object(self.display._ui, 'click', side_effect=ValueError), \
                self.assertLogs(level='ERROR'):
            for _ in range(dwin_display.MAX_FAILURES):
                self.press()
        self.assertTrue(self.display._stopped)
        self.assertEqual(self.tick(), self.printer.reactor.NEVER)

    def test_input_acts_under_the_mutex_and_fails_under_it(self):
        held = []

        def click(snap):
            held.append(self.printer.reactor.draw_mutex.held)
            raise ValueError

        with mock.patch.object(self.display._ui, 'click', side_effect=click), \
                self.assertLogs(level='ERROR'):
            self.press()
        self.assertEqual(held, [True])
        self.assertIsNone(self.display._page)

    def test_no_draw_once_the_screen_is_given_up_on(self):
        self.display._stopped = True
        mark = len(self.mcu.screen_bytes)
        self.display._redraw(self.now)
        self.assertEqual(self.sent_since(mark), b'')

    def test_input_reads_the_printer_now_not_at_the_receive_time(self):
        now = self.printer.reactor.now = self.now + 0.5
        with mock.patch.object(state, 'read', wraps=state.read) as read:
            self.spin((3,) + CLOCKWISE)
            self.knob_down()
            self.knob_let_go()
            # Run at its own time, with the reactor's clock left alone.
            self.display._on_release_time(self.display._press.up)
        self.assertEqual(self.display._page, 'prepare')
        self.assertEqual({call.args[1] for call in read.call_args_list}, {now})

    def test_a_good_tick_clears_the_count(self):
        with mock.patch.object(self.display._ui, 'click', side_effect=ValueError), \
                self.assertLogs(level='ERROR'):
            self.press()
        self.tick()
        self.assertEqual(self.display._failures, 0)


class BeforeTheFirstTickTests(KnobCase):
    started = False

    def test_input_is_ignored_before_the_handshake(self):
        self.press()
        self.assertEqual((self.display._page, self.mcu.screen_bytes, self.pins.pin.calls),
                         (None, b'', []))


class PrintStartEndTests(KnobCase):
    def test_a_print_starting_drops_the_open_edit_and_queued_jobs(self):
        self.set_status('toolhead', homed_axes='xyz')
        self.set_status('motion_report', live_position=(100.0, 100.0, 10.0, 0.0))
        self.tick()
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Prepare
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                                  # Move Axis
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Move X: an edit
        self.assertIsNotNone(self.display._ui.editing)
        self.display._actions.run(menu.Effect('home'))
        self.set_status('print_stats', state='printing')
        self.tick()
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertIsNone(self.display._ui.top)
        self.assertIsNone(self.display._ui.editing)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])

    def test_a_print_starting_before_a_queued_job_runs_drops_it(self):
        # No tick in between, so it is the runner that has to see the print.
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Prepare
        self.spin((3,) + CLOCKWISE * 3)               # Disable Steppers
        self.press()
        self.set_status('print_stats', state='printing')
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])

    def test_a_job_from_the_print_page_runs(self):
        self.set_status('print_stats', state='printing')
        self.tick()
        self.press()                                  # Tune
        self.spin((3,) + CLOCKWISE)                   # Speed
        self.press()
        self.spin((3,) + CLOCKWISE)
        self.press()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['M220 S101'])

    def test_a_print_ending_closes_tune_and_the_stop_popup(self):
        self.set_status('print_stats', state='printing')
        self.tick()
        self.press()                                  # Tune
        self.assertEqual(self.display._page, 'tune')
        self.set_status('print_stats', state='complete')
        self.tick()
        self.assertEqual(self.display._page, screens.MAIN)

        self.set_status('print_stats', state='printing')
        self.tick()
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                                  # Stop
        self.assertEqual(self.display._page, 'confirm_stop')
        self.set_status('print_stats', state='standby')
        self.tick()
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertEqual(self.display._ui.button, 0)

    def test_pausing_keeps_tune_open(self):
        self.set_status('print_stats', state='printing')
        self.tick()
        self.press()
        self.set_status('print_stats', state='paused')
        self.tick()
        self.assertEqual(self.display._page, 'tune')

    def test_a_click_after_a_print_started_but_before_the_tick_is_dropped(self):
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Prepare
        self.spin((3,) + CLOCKWISE * 3)               # Disable Steppers
        self.set_status('print_stats', state='printing')
        self.press()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertIsNone(self.display._ui.top)

    def test_a_turn_after_a_print_ended_but_before_the_tick_is_dropped(self):
        self.set_status('print_stats', state='printing')
        self.tick()
        self.press()                                  # Tune
        self.spin((3,) + CLOCKWISE)                   # Speed
        self.press()                                  # edit
        self.set_status('print_stats', state='complete')
        self.spin(CLOCKWISE)
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertIsNone(self.display._ui.editing)


class RunnerNoticeTests(KnobCase):
    def test_a_refused_extrusion_leaves_the_e_row_where_it_was(self):
        self.set_status('extruder', can_extrude=True)
        self.tick()
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Prepare
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                                  # Move Axis
        self.spin((3,) + CLOCKWISE * 4)
        self.press()                                  # Extrude
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # 0.1 mm
        self.assertEqual(self.display._ui.e, 0.1)
        self.gcode.on_run = mock.Mock(side_effect=CommandError('Extrude below minimum temp'))
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        mark = len(self.mcu.screen_bytes)
        self.tick()
        self.assertEqual(self.display._ui.e, 0.0)
        self.assertIn('0.0', [s[2] for s in string_frames(self.sent_since(mark))])

    def test_a_failed_scripts_message_is_on_the_status_line_after_the_next_tick(self):
        self.gcode.fail['G28'] = CommandError('Must home axis first')
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Prepare
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Auto Home
        mark = len(self.mcu.screen_bytes)
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.tick()
        self.assertIn('Must home axis first', [s[2] for s in string_frames(self.sent_since(mark))])


BRIGHT_FULL = bytes.fromhex('aa307f') + TAIL
BRIGHT_OFF = bytes.fromhex('aa3000') + TAIL


def brightness_frames(data):
    return [f for f in split_frames(data) if f[:2] == b'\xaa\x30']


class ScreenTimeoutTests(KnobCase):
    """The backlight goes dark after `screen_timeout` minutes without input."""

    options = dict(KNOB, screen_timeout=1)

    def setUp(self):
        super().setUp()
        # The handshake, where the countdown starts.
        self.t0 = self.now

    def at(self, seconds):
        """Run a tick `seconds` after the handshake, returning what it sent."""
        self.now = self.t0 + seconds
        self.printer.reactor.now = self.now
        mark = len(self.mcu.screen_bytes)
        self.callback(self.now)
        return self.sent_since(mark)

    def input_at(self, seconds, action):
        self.now = self.t0 + seconds
        self.printer.reactor.now = self.now
        mark = len(self.mcu.screen_bytes)
        action()
        return self.sent_since(mark)

    def go_dark(self):
        self.assertEqual(self.at(61), BRIGHT_OFF)

    def test_the_frame_is_the_level_as_one_byte(self):
        scr = screen.Screen()
        scr.brightness(127)
        self.assertEqual(scr.take(), BRIGHT_FULL)

    def test_the_first_whole_page_carries_the_default_level(self):
        frames = split_frames(self.mcu.screen_bytes)
        self.assertEqual(frames[1:3], [bytes.fromhex('aa345aa501'), bytes.fromhex('aa307f')])
        self.assertEqual(len(brightness_frames(self.mcu.screen_bytes)), 1)

    def test_the_config_level_is_sent(self):
        self.options = dict(KNOB, brightness=200)
        KnobCase.setUp(self)
        self.assertEqual(brightness_frames(self.mcu.screen_bytes), [bytes.fromhex('aa30c8')])

    def test_dark_after_a_minute_with_nothing_else_sent(self):
        self.assertEqual(self.at(59), b'')
        self.assertEqual(self.at(61), BRIGHT_OFF)
        self.assertTrue(self.display._dark)

    def test_the_default_is_ten_minutes(self):
        self.options = KNOB
        KnobCase.setUp(self)
        self.t0 = self.now
        self.assertEqual(self.at(599), b'')
        self.assertEqual(self.at(601), BRIGHT_OFF)

    def test_the_page_goes_on_updating_while_dark_without_resending_the_level(self):
        self.go_dark()
        self.set_status('extruder', temperature=61.0)
        sent = self.at(62)
        self.assertEqual([s[2] for s in string_frames(sent)], [' 61'])
        self.assertEqual(brightness_frames(sent), [])
        self.assertEqual(self.at(63), b'')

    def test_a_turn_lights_the_screen_and_leaves_the_selection(self):
        self.go_dark()
        sent = self.input_at(100, lambda: self.spin((3,) + CLOCKWISE))
        self.assertEqual(sent, BRIGHT_FULL)
        self.assertEqual(self.display._ui.button, 0)
        self.assertFalse(self.display._dark)

    def test_the_next_turn_moves_the_selection(self):
        self.go_dark()
        self.input_at(100, lambda: self.spin((3,) + CLOCKWISE))
        self.input_at(101, lambda: self.spin(CLOCKWISE))
        self.assertEqual(self.display._ui.button, 1)

    def test_a_click_lights_the_screen_and_beeps_but_opens_nothing(self):
        self.go_dark()
        sent = self.input_at(100, self.press)
        self.assertEqual(sent, BRIGHT_FULL)
        self.assertEqual(len(self.pins.pin.calls), 2)
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertIsNone(self.display._ui.top)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])
        self.input_at(101, self.press)
        self.assertEqual(self.display._page, 'files')

    def test_input_moves_going_dark_a_minute_on(self):
        self.input_at(50, lambda: self.spin((3,) + CLOCKWISE))
        self.assertEqual(self.at(109), b'')
        self.assertEqual(self.at(111), BRIGHT_OFF)

    def test_input_while_lit_sends_no_level(self):
        sent = self.input_at(10, lambda: self.spin((3,) + CLOCKWISE))
        self.assertEqual(brightness_frames(sent), [])

    def test_zero_never_goes_dark(self):
        self.options = dict(KNOB, screen_timeout=0)
        KnobCase.setUp(self)
        self.t0 = self.now
        self.assertEqual(self.at(100000), b'')
        self.assertFalse(self.display._dark)

    def test_a_print_starting_while_dark_lights_the_print_page(self):
        self.go_dark()
        self.set_status('print_stats', state='printing')
        sent = self.at(70)
        self.assertEqual(brightness_frames(sent), [bytes.fromhex('aa307f')])
        self.assertFalse(self.display._dark)
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertIn(bytes.fromhex('aa010841'), split_frames(sent))

    def test_a_print_ending_while_dark_lights_the_main_page(self):
        self.set_status('print_stats', state='printing')
        self.at(1)
        self.assertEqual(self.at(62), BRIGHT_OFF)
        self.set_status('print_stats', state='complete')
        sent = self.at(63)
        self.assertEqual(brightness_frames(sent), [bytes.fromhex('aa307f')])
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertFalse(self.display._dark)

    def test_pausing_does_not_light_the_screen(self):
        self.set_status('print_stats', state='printing')
        self.at(1)
        self.assertEqual(self.at(62), BRIGHT_OFF)
        self.set_status('print_stats', state='paused')
        self.assertEqual(brightness_frames(self.at(63)), [])
        self.assertTrue(self.display._dark)

    def test_a_failed_flush_while_dark_resends_the_page_with_the_dark_level(self):
        self.go_dark()
        real_query = self.display.link.query_cmd.handler
        calls = []

        def overflow_once(params):
            result = real_query(params)
            calls.append(result)
            if len(calls) == 1:
                result['overflow'] = 1
            return result

        self.display.link.query_cmd.handler = overflow_once
        self.set_status('extruder', temperature=61.2)
        with self.assertLogs(level=logging.WARNING):
            sent = self.at(62)
        self.assertEqual(brightness_frames(sent), [bytes.fromhex('aa3000')])
        self.assertIn(bytes.fromhex('aa010841'), split_frames(sent))
        self.assertTrue(self.display._dark)

    def test_the_screen_going_dark_and_awake_is_logged(self):
        with self.assertLogs(level='INFO') as logs:
            self.go_dark()
            self.input_at(100, lambda: self.spin((3,) + CLOCKWISE))
        self.assertEqual([r.getMessage() for r in logs.records if 'screen' in r.getMessage()],
                         ['dwin_display: screen dark after 1 min idle',
                          'dwin_display: screen awake'])

    def test_options_out_of_range_are_config_errors(self):
        for option, value in (('screen_timeout', -1), ('screen_timeout', 100),
                              ('brightness', 0), ('brightness', 251)):
            with self.subTest(option=option, value=value):
                self.options = {option: value}
                with self.assertRaises(ConfigError):
                    KnobCase.setUp(self)



# The tramming wizard (step E).


class TramMathTests(unittest.TestCase):
    def test_the_nozzle_goes_the_probe_offset_from_each_screw_position(self):
        points = tram.nozzle_positions(FakeScrews().screws, (6.5, 26.5, -2.0))
        self.assertEqual(points, [(34.5, 32.0), (205.5, 32.0), (205.5, 203.0),
                                  (34.5, 203.0), (120.0, 117.5)])

    def test_a_higher_screw_is_lowered_a_lower_one_raised(self):
        corners = tram.evaluate(screw_results((1.0, 1.2, 0.8, 1.0)), 0.05)
        self.assertEqual([c.verdict for c in corners],
                         [tram.BASE, tram.LOWER, tram.RAISE, tram.OK])
        self.assertEqual([c.name for c in corners], list(tram.CORNERS))

    def test_the_turn_is_kalicos(self):
        corners = tram.evaluate(screw_results((1.0, 1.2, 0.8, 1.0)), 0.05)
        self.assertEqual([c.turn for c in corners], ['00:00', '00:15', '00:30', '00:45'])

    def test_within_the_tolerance_is_ok_past_it_is_not(self):
        corners = tram.evaluate(screw_results((1.0, 1.04, 0.96, 1.06)), 0.05)
        self.assertEqual([c.verdict for c in corners],
                         [tram.BASE, tram.OK, tram.OK, tram.LOWER])

    def test_leveled_means_no_turns(self):
        self.assertTrue(tram.leveled(tram.evaluate(screw_results((1.0, 1.02, 0.97, 1.0)), 0.05)))
        self.assertFalse(tram.leveled(tram.evaluate(screw_results((1.0, 1.2, 1.0, 1.0)), 0.05)))

    def test_results_that_are_not_four_screws_are_an_error(self):
        for results in ({}, dict(list(screw_results((1, 1, 1, 1)).items())[:3])):
            with self.assertRaises(ValueError):
                tram.evaluate(results, 0.05)


class TramScriptTests(unittest.TestCase):
    def test_the_wizard_clears_the_mesh_then_probes(self):
        self.assertEqual(actions.script(menu.Effect('tram')).split('\n'),
                         ['BED_MESH_CLEAR', 'SCREWS_TILT_CALCULATE'])

    def test_it_homes_first_only_if_it_must(self):
        self.assertEqual(actions.script(menu.Effect('tram'), homed=False).split('\n'),
                         ['BED_MESH_CLEAR', 'G28', 'SCREWS_TILT_CALCULATE'])

    def test_a_paper_test_move_goes_up_across_and_down_in_a_saved_state(self):
        text = actions.script(menu.Effect('tram_move', (34.5, 32.0)))
        self.assertEqual(text.split('\n'), [
            'BED_MESH_CLEAR', 'DETACH_PROBE', 'SAVE_GCODE_STATE NAME=dwin_move', 'G90',
            'G1 Z5 F300', 'G1 X34.5 Y32.0 F5000', 'G1 Z0 F300',
            'RESTORE_GCODE_STATE NAME=dwin_move'])
        self.assertEqual(
            actions.script(menu.Effect('tram_move', (34.5, 32.0)), homed=False).split('\n')[:4],
            ['BED_MESH_CLEAR', 'G28', 'DETACH_PROBE', 'SAVE_GCODE_STATE NAME=dwin_move'])

    def test_a_move_rises_to_the_clearance_but_never_descends_before_the_xy(self):
        def lines(z, **kw):
            return actions.script(menu.Effect('tram_move', (34.5, 32.0)), z=z, **kw).split('\n')
        self.assertIn('G1 Z5 F300', lines(0.0))
        self.assertIn('G1 Z5 F300', lines(4.9))
        for z in (5.0, 12.34):
            self.assertEqual([l for l in lines(z) if l.startswith('G1 Z') and 'Z0' not in l], [])
        # Unhomed, G28 leaves the height unknown: the rise is always there.
        self.assertIn('G1 Z5 F300', lines(12.0, homed=False))

    def test_leaving_the_bed_tramming_menu_loads_the_default_mesh(self):
        self.assertEqual(actions.script(menu.Effect('mesh_load')), 'BED_MESH_PROFILE LOAD=default')


class TramRunnerTests(unittest.TestCase):
    def setUp(self):
        self.printer = FakePrinter()
        self.printer.objects.update(idle_objects())
        self.gcode = self.printer.objects['gcode'] = FakeGcode()
        self.results = screw_results((1.0, 1.2, 0.8, 1.0))
        self.printer.objects['screws_tilt_adjust'] = FakeScrews(self.results)
        self.set_homed('xyz')
        self.notices, self.reports = [], []
        self.runner = actions.Actions(
            self.printer, lambda text, _effect: self.notices.append(text),
            lambda kind, result, note, message: self.reports.append((result, message)), 0.05)

    def set_homed(self, axes):
        self.printer.objects['toolhead'].status['homed_axes'] = axes

    def run_effect(self, *effect):
        self.runner.run(menu.Effect(*effect))
        self.printer.reactor.run_callbacks()

    def test_the_results_are_reported_after_the_probing(self):
        self.run_effect('tram')
        self.assertEqual(self.gcode.scripts, ['BED_MESH_CLEAR\nSCREWS_TILT_CALCULATE'])
        self.assertEqual(self.reports, [(tram.evaluate(self.results, 0.05), None)])
        self.assertEqual(self.notices, [])

    def test_an_unhomed_printer_is_homed_first(self):
        self.set_homed('xy')
        self.run_effect('tram')
        self.assertEqual(self.gcode.scripts, ['BED_MESH_CLEAR\nG28\nSCREWS_TILT_CALCULATE'])

    def test_a_command_error_reports_its_first_line_not_the_stale_results(self):
        self.gcode.fail['BED_MESH_CLEAR\nSCREWS_TILT_CALCULATE'] = CommandError(
            'Probe failed\nmore')
        with self.assertLogs(level='INFO'):
            self.run_effect('tram')
        self.assertEqual(self.reports, [(None, 'Probe failed')])
        self.assertEqual(self.notices, [])

    def test_another_exception_reports_the_generic_failure(self):
        self.gcode.fail['BED_MESH_CLEAR\nSCREWS_TILT_CALCULATE'] = RuntimeError('boom')
        with self.assertLogs(level='ERROR'):
            self.run_effect('tram')
        self.assertEqual(self.reports, [(None, actions.SCRIPT_FAILED)])

    def test_a_move_failing_is_a_notice_not_a_report(self):
        self.gcode.fail['BED_MESH_CLEAR\nDETACH_PROBE\nSAVE_GCODE_STATE NAME=dwin_move\nG90\n'
                        'G1 Z5 F300\nG1 X34.5 Y32.0 F5000\nG1 Z0 F300\nRESTORE_GCODE_STATE NAME=dwin_move'
                        ] = CommandError('Move out of range')
        with self.assertLogs(level='INFO'):
            self.run_effect('tram_move', (34.5, 32.0))
        self.assertEqual((self.notices, self.reports), (['Move out of range'], []))
        self.assertEqual(len(self.gcode.scripts), 1)

    def test_a_dropped_probing_reports_a_failure(self):
        self.printer.objects['print_stats'].status['state'] = 'printing'
        with self.assertLogs(level='INFO'):
            self.run_effect('tram')
        self.assertEqual(self.gcode.scripts, [])
        self.assertEqual(self.reports, [(None, actions.DROPPED)])
        self.assertEqual(self.notices, [])

    def test_a_move_starts_from_the_toolheads_height(self):
        self.printer.objects['toolhead'].status['position'] = (50.0, 60.0, 12.5, 0.0)
        self.run_effect('tram_move', (34.5, 32.0))
        self.assertNotIn('G1 Z5 F300', self.gcode.scripts[0])
        self.printer.objects['toolhead'].status['position'] = (50.0, 60.0, 1.0, 0.0)
        self.run_effect('tram_move', (34.5, 32.0))
        self.assertIn('G1 Z5 F300', self.gcode.scripts[1])

    def test_a_failed_mesh_load_is_a_notice(self):
        self.gcode.fail['BED_MESH_PROFILE LOAD=default'] = CommandError('Unknown profile')
        with self.assertLogs(level='INFO'):
            self.run_effect('mesh_load')
        self.assertEqual((self.notices, self.reports), (['Unknown profile'], []))

    def test_other_effects_do_not_look_at_the_homed_axes(self):
        del self.printer.objects['toolhead']
        self.run_effect('home')
        self.assertEqual(self.gcode.scripts, ['G28'])


def tram_ui(model=None, snap=None):
    """A Ui on the real menus (`model`, or a new one), walked from the main page to
    the Bed Tramming menu."""
    model = model or menu.Ui(real_build())
    snap = snap or ui_snapshot()
    for t in range(3):
        model.turn(1, t)
    model.click(snap)                                   # Level
    model.turn(1, 4.0)
    model.click(snap)                                   # Bed Tramming
    assert screens.page_for(model) == 'tramming'
    return model


def start_wizard(model, snap=None):
    """Click Tramming Wizard and Confirm; the effect."""
    snap = snap or ui_snapshot()
    model.turn(1, 10.0)
    model.click(snap)
    assert screens.page_for(model) == 'confirm_tram'
    model.turn(-1, 11.0)
    return model.click(snap)


LEVEL_CORNERS = tram.evaluate(screw_results((1.0, 1.0, 1.0, 1.0)), 0.05)
OFF_CORNERS = tram.evaluate(screw_results((1.0, 1.2, 0.8, 1.0)), 0.05)


class TramMenuTests(unittest.TestCase):
    def test_the_tramming_menu_of_the_plan(self):
        menu_ = real_build()('tramming')
        self.assertEqual([i.caption for i in menu_.items], [
            'Back', 'Tramming Wizard', 'Front Left', 'Front Right', 'Back Right',
            'Back Left', 'Center'])
        self.assertEqual(menu_.title, 'Bed Tramming')

    def test_each_corner_moves_to_its_screw(self):
        items = real_build()('tramming').items[2:]
        self.assertEqual([(i.effect, i.arg) for i in items], [
            ('tram_move', (32.5, 32.0)), ('tram_move', (203.5, 32.0)),
            ('tram_move', (203.5, 203.0)), ('tram_move', (32.5, 203.0)),
            ('tram_move', (118.0, 117.5))])

    def test_a_printer_without_the_screws_has_no_such_item(self):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        del printer.objects['screws_tilt_adjust']
        limits = state.limits(printer, 0.0)
        prepare = screens.build_menu('prepare', limits, lambda: [])
        self.assertNotIn('Bed Tramming', [i.caption for i in prepare.items])

    def test_a_corner_click_returns_the_move(self):
        model = tram_ui()
        model.turn(1, 10.0)
        model.turn(1, 11.0)
        self.assertEqual(model.click(ui_snapshot()), menu.Effect('tram_move', (32.5, 32.0)))
        self.assertEqual(screens.page_for(model), 'tramming')


class TramMeshReloadTests(unittest.TestCase):
    """Leaving Bed Tramming brings the mesh back, if tramming cleared it."""

    def back(self, model):
        for t in range(6):
            model.turn(-1, 20.0 + t)
        return model.click(ui_snapshot())

    def test_nothing_ran_nothing_to_reload(self):
        model = tram_ui()
        self.assertIsNone(self.back(model))
        self.assertEqual(screens.page_for(model), 'level')

    def test_a_paper_test_move_makes_leaving_reload(self):
        model = tram_ui()
        model.turn(1, 10.0)
        model.turn(1, 11.0)
        model.click(ui_snapshot())
        self.assertEqual(self.back(model), menu.Effect('mesh_load'))
        self.assertEqual(screens.page_for(model), 'level')

    def test_the_wizard_makes_leaving_reload_once(self):
        model = tram_ui()
        start_wizard(model)
        model.wizard_done(menu.TRAM, LEVEL_CORNERS)
        model.click(ui_snapshot())                      # Done, back to the menu
        self.assertEqual(screens.page_for(model), 'tramming')
        self.assertEqual(self.back(model), menu.Effect('mesh_load'))
        model = tram_ui()
        self.assertIsNone(self.back(model))

    def test_a_visit_that_ran_nothing_after_a_reload_does_not_reload_again(self):
        model = tram_ui()
        model.turn(1, 10.0)
        model.turn(1, 11.0)
        model.click(ui_snapshot())
        self.assertEqual(self.back(model), menu.Effect('mesh_load'))
        model.click(ui_snapshot())                      # Bed Tramming again
        self.assertEqual(screens.page_for(model), 'tramming')
        self.assertIsNone(self.back(model))

    def test_a_reset_forgets_the_visit(self):
        model = tram_ui()
        start_wizard(model)
        model.reset(menu.MAIN)
        tram_ui(model)
        self.assertIsNone(self.back(model))


class TramWizardTests(unittest.TestCase):
    def setUp(self):
        self.ui = tram_ui()
        self.snap = ui_snapshot()

    def test_the_wizard_asks_first_with_cancel_selected(self):
        self.ui.turn(1, 10.0)
        self.assertIsNone(self.ui.click(self.snap))
        self.assertEqual(screens.page_for(self.ui), 'confirm_tram')
        self.assertFalse(self.ui.top.yes)
        self.assertEqual(self.ui.top.text, 'Start tramming?')

    def test_cancel_goes_back_to_the_menu(self):
        self.ui.turn(1, 10.0)
        self.ui.click(self.snap)
        self.assertIsNone(self.ui.click(self.snap))
        self.assertEqual(screens.page_for(self.ui), 'tramming')

    def test_confirm_starts_the_probing(self):
        self.assertEqual(start_wizard(self.ui), menu.Effect('tram'))
        self.assertEqual(screens.page_for(self.ui), 'tram_probing')

    def test_the_knob_does_nothing_while_probing(self):
        start_wizard(self.ui)
        for direction in (1, -1):
            self.assertIsNone(self.ui.turn(direction, 20.0))
        self.assertIsNone(self.ui.click(self.snap))
        self.assertEqual(screens.page_for(self.ui), 'tram_probing')

    def test_results_open_on_again_unless_all_are_ok(self):
        start_wizard(self.ui)
        self.ui.wizard_done(menu.TRAM, OFF_CORNERS)
        self.assertEqual(screens.page_for(self.ui), 'tram_result')
        self.assertTrue(self.ui.top.yes)
        self.ui.reset(menu.MAIN)
        self.ui = tram_ui()
        start_wizard(self.ui)
        self.ui.wizard_done(menu.TRAM, LEVEL_CORNERS)
        self.assertFalse(self.ui.top.yes)

    def test_again_probes_without_a_popup(self):
        start_wizard(self.ui)
        self.ui.wizard_done(menu.TRAM, OFF_CORNERS)
        self.assertEqual(self.ui.click(self.snap), menu.Effect('tram'))
        self.assertEqual(screens.page_for(self.ui), 'tram_probing')
        self.assertEqual(self.ui.top.result, ())

    def test_done_goes_back_to_the_tramming_menu(self):
        start_wizard(self.ui)
        self.ui.wizard_done(menu.TRAM, OFF_CORNERS)
        self.ui.turn(1, 30.0)
        self.assertFalse(self.ui.top.yes)
        self.assertIsNone(self.ui.click(self.snap))
        self.assertEqual(screens.page_for(self.ui), 'tramming')
        self.assertEqual(self.ui.top.selected, 1)

    def test_the_knob_moves_between_again_and_done(self):
        start_wizard(self.ui)
        self.ui.wizard_done(menu.TRAM, OFF_CORNERS)
        self.ui.turn(1, 30.0)
        self.ui.turn(-1, 31.0)
        self.assertTrue(self.ui.top.yes)

    def test_a_failure_shows_and_back_returns_to_the_menu(self):
        start_wizard(self.ui)
        self.ui.wizard_failed(menu.TRAM, 'Probe failed')
        self.assertEqual(screens.page_for(self.ui), 'tram_failed')
        self.assertEqual(self.ui.top.message, 'Probe failed')
        self.ui.turn(1, 30.0)
        self.assertIsNone(self.ui.click(self.snap))
        self.assertEqual(screens.page_for(self.ui), 'tramming')

    def test_a_late_report_after_a_reset_or_off_the_probing_page_is_ignored(self):
        start_wizard(self.ui)
        self.ui.reset(menu.PRINT)
        self.ui.wizard_done(menu.TRAM, OFF_CORNERS)
        self.ui.wizard_failed(menu.TRAM, 'late')
        self.assertIsNone(self.ui.top)
        ui_ = tram_ui()
        start_wizard(ui_)
        ui_.wizard_done(menu.TRAM, OFF_CORNERS)
        ui_.wizard_failed(menu.TRAM, 'again')
        self.assertEqual(screens.page_for(ui_), 'tram_result')


class TramPageTests(unittest.TestCase):
    def view(self, model):
        page = screens.page_for(model)
        return page, make_view(page, ui_snapshot(), model=model)

    def wizard_at(self, phase):
        model = tram_ui()
        start_wizard(model)
        if phase == 'result':
            model.wizard_done(menu.TRAM, OFF_CORNERS)
        elif phase == 'level':
            model.wizard_done(menu.TRAM, LEVEL_CORNERS)
        elif phase == 'failed':
            model.wizard_failed(
                menu.TRAM,
                'Probe triggered prior to movement, which is a long message that must be '
                'cut to fit the page, however long Kalico makes it, and then some more')
        return self.view(model)

    def test_the_confirm_page_is_a_question_with_what_the_wizard_does(self):
        model = tram_ui()
        model.turn(1, 10.0)
        model.click(ui_snapshot())
        page, view = self.view(model)
        data = draw_view(page, view)
        self.assertEqual(
            [(s[1], s[2]) for s in string_frames(data) if s[1] in (124, 168)],
            [(124, 'Start tramming?'), (168, 'Homes, then probes 4 corners')])
        self.assertIn((1, ui.CARD, 14, 84, 257, 283), rects(data))

    def test_the_probing_page_says_so(self):
        page, view = self.wizard_at('probing')
        data = draw_view(page, view)
        self.assertEqual([s[2] for s in string_frames(data)][:2], ['Bed Tramming', 'Probing...'])
        self.assertLess(len(data), 2000)

    def test_the_result_blocks_sit_as_the_screws_do_on_the_bed(self):
        page, view = self.wizard_at('result')
        text = {s[2]: s for s in string_frames(draw_view(page, view))}
        left, right = 12, 140
        # Front Left below Back Left, Front Right below Back Right; left of right.
        self.assertGreater(text['Front Left'][1], text['Back Left'][1])
        self.assertEqual(text['Front Left'][1], text['Front Right'][1])
        self.assertEqual(text['Back Left'][1], text['Back Right'][1])
        self.assertLess(text['Front Left'][0], text['Front Right'][0])
        self.assertLess(text['Back Left'][0], text['Back Right'][0])
        self.assertLess(text['Front Left'][0], left + 120)
        self.assertGreaterEqual(text['Front Right'][0], right)

    def test_each_block_says_what_to_do_in_its_color(self):
        page, view = self.wizard_at('result')
        data = draw_view(page, view)
        words = [(s[2], s[3]) for s in string_frames(data) if s[1] < ui.STATUS_Y]
        self.assertIn(('Base', ui.TEXT), words)
        self.assertIn(('Lower', ui.AMBER), words)
        self.assertIn(('1/4 turn', ui.TEXT), words)
        self.assertIn(('Raise', ui.AMBER), words)
        self.assertIn(('1/2 turn', ui.TEXT), words)
        self.assertIn(('OK', ui.GREEN), words)
        self.assertNotIn('3/4 turn', [w[0] for w in words])
        self.assertIn(('Turn the screws, then Again', ui.SOFT), words)
        self.assertNotIn(ui.RED, [r[1] for r in rects(data)])

    def test_a_turn_is_a_fraction_to_the_nearest_eighth(self):
        for turn, text in (
            ('00:15', '1/4 turn'), ('00:45', '3/4 turn'), ('01:23', '1 3/8 turn'),
            ('01:00', '1 turn'), ('02:00', '2 turn'), ('00:56', '7/8 turn'),
            ('00:57', '1 turn'), ('00:04', '1/8 turn'), ('00:01', '1/8 turn'),
        ):
            self.assertEqual(tram.fraction(turn), text, turn)

    def test_leveled_corners_say_so_and_remind_about_the_mesh(self):
        page, view = self.wizard_at('level')
        texts = [s[2] for s in string_frames(draw_view(page, view))]
        for line in ('Corners leveled', 'Now run Auto Bed Mesh'):
            self.assertIn(line, texts)
        self.assertEqual(texts.count('OK'), 3)
        page, view = self.wizard_at('result')
        self.assertNotIn('Corners leveled', [s[2] for s in string_frames(draw_view(page, view))])

    def test_again_and_done_are_the_buttons_with_the_selection_lit(self):
        for phase, lit in (('result', 26), ('level', 146)):
            page, view = self.wizard_at(phase)
            data = draw_view(page, view)
            self.assertEqual(
                {s[2] for s in string_frames(data) if s[1] == 302 + 11}, {'Again', 'Done'})
            self.assertEqual(
                [r[2] for r in rects(data) if r[1] == ui.ACCENT_FILL and r[3] == 302], [lit])

    def test_the_selection_change_redraws_only_the_buttons(self):
        model = tram_ui()
        start_wizard(model)
        model.wizard_done(menu.TRAM, OFF_CORNERS)
        page, before = self.view(model)
        model.turn(1, 30.0)
        _, after = self.view(model)
        data = change_view(page, after, before)
        self.assertEqual(len(rects(data)), 2)
        self.assertEqual(len(split_frames(data)), 4)

    def test_a_failure_shows_the_message_cut_to_fit(self):
        page, view = self.wizard_at('failed')
        data = draw_view(page, view)
        strings_ = string_frames(data)
        self.assertIn('Tramming failed', [s[2] for s in strings_])
        lines = [s for s in strings_ if 130 <= s[1] < 130 + 20 * 6]
        self.assertTrue(lines)
        self.assertTrue(all(len(s[2]) <= 32 and s[0] >= 0 for s in lines))
        self.assertIn('Back', [s[2] for s in strings_])
        self.assertEqual(lines[0][2], 'Probe triggered prior to')

    def test_a_very_long_message_ends_in_dots(self):
        model = tram_ui()
        start_wizard(model)
        model.wizard_failed(menu.TRAM, 'word ' * 100)
        page, view = self.view(model)
        lines = [s for s in string_frames(draw_view(page, view)) if s[1] >= 130 and s[1] < 250]
        self.assertEqual(len(lines), 6)
        self.assertTrue(lines[-1][2].endswith('...'))

    def test_every_page_fits_the_budget(self):
        for phase in ('probing', 'result', 'level', 'failed'):
            page, view = self.wizard_at(phase)
            self.assertLess(len(draw_view(page, view)), 2000, phase)

    def test_the_menu_page_is_a_menu(self):
        model = tram_ui()
        page, view = self.view(model)
        self.assertEqual(len(view['rows']), 7)
        self.assertEqual(view['rows'][1][1], 'Tramming Wizard')


class TramDisplayTests(KnobCase):
    """The wizard's result arriving at the display, from the runner."""

    def start(self):
        self.printer.objects['toolhead'].status['homed_axes'] = 'xyz'
        self.tick()
        self.spin((3,) + CLOCKWISE * 3)
        self.press()                                  # Level
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Bed Tramming
        self.spin((3,) + CLOCKWISE)
        self.press()                                  # Tramming Wizard
        self.spin((3,) + COUNTER_CLOCKWISE)
        self.press()                                  # Confirm
        self.assertEqual(self.display._ui.top.name, 'tram_probing')

    def finish(self, zs):
        self.printer.objects['screws_tilt_adjust'].results.update(screw_results(zs))
        self.printer.reactor.run_callbacks()

    def test_the_results_are_drawn_when_the_probing_ends(self):
        self.start()
        self.assertEqual(self.display._page, 'tram_probing')
        self.assertEqual(self.gcode.scripts, [])
        mark = len(self.mcu.screen_bytes)
        self.finish((1.0, 1.2, 0.8, 1.0))
        self.assertEqual(self.gcode.scripts, ['BED_MESH_CLEAR\nSCREWS_TILT_CALCULATE'])
        self.assertEqual(self.display._page, 'tram_result')
        self.assertIn('Lower', [s[2] for s in string_frames(self.sent_since(mark))])

    def test_the_tolerance_is_the_config_option(self):
        self.options = dict(KNOB, tramming_tolerance=0.3)
        KnobCase.setUp(self)
        self.start()
        self.finish((1.0, 1.2, 0.8, 1.0))
        self.assertTrue(tram.leveled(self.display._ui.top.result))
        self.options = dict(KNOB, tramming_tolerance=0.0)
        with self.assertRaises(ConfigError):
            KnobCase.setUp(self)

    def test_a_failed_probing_shows_kalicos_message(self):
        self.start()
        self.gcode.fail['BED_MESH_CLEAR\nSCREWS_TILT_CALCULATE'] = CommandError('Probe failed')
        mark = len(self.mcu.screen_bytes)
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, 'tram_failed')
        self.assertIn('Probe failed', [s[2] for s in string_frames(self.sent_since(mark))])

    def test_results_that_are_not_four_screws_are_a_failure(self):
        self.start()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, 'tram_failed')
        self.assertEqual(self.display._ui.top.message, 'No results from Kalico')

    def test_a_klippy_shutdown_during_the_probing_ends_on_the_halted_page(self):
        self.start()
        self.printer.shutdown = True
        self.gcode.fail['BED_MESH_CLEAR\nSCREWS_TILT_CALCULATE'] = CommandError('Shutdown')
        self.printer.reactor.run_callbacks()
        self.tick()
        self.assertEqual(self.display._page, screens.HALTED)
        self.assertIsNone(self.display._ui.top)

    def test_a_print_starting_during_the_probing_drops_the_wizard_and_its_late_report(self):
        self.start()
        self.set_status('print_stats', state='printing')
        self.tick()
        self.assertEqual(self.display._page, screens.PRINT)
        self.finish((1.0, 1.2, 0.8, 1.0))
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertIsNone(self.display._ui.top)

    def test_a_print_over_before_the_next_tick_leaves_no_probing_page(self):
        self.start()
        self.set_status('print_stats', state='printing')
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.set_status('print_stats', state='complete')
        self.tick()
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertIsNone(self.display._ui.top)

    def test_a_dropped_probing_shows_that_it_did_not_run(self):
        self.start()
        # Active before print_stats says so: the screen is still on main.
        self.printer.objects['virtual_sdcard'].active = True
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, 'tram_failed')
        self.assertEqual(self.display._ui.top.message, actions.DROPPED)

    def test_the_result_lights_a_dark_screen(self):
        self.options = dict(KNOB, screen_timeout=1)
        KnobCase.setUp(self)
        self.start()
        self.display._dark = True
        self.finish((1.0, 1.2, 0.8, 1.0))
        self.assertFalse(self.display._dark)
        self.assertEqual(self.display._ui.top.name, 'tram_result')


class LimitsMpcTests(unittest.TestCase):
    def limits(self, **objects):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        printer.objects.update(objects)
        return state.limits(printer, 0.0)

    def test_stock_klipper_has_no_mpc(self):
        gcode = FakeGcode()
        gcode.ready_gcode_handlers = {}
        self.assertFalse(self.limits(gcode=gcode)['mpc'])

    def test_the_macro_is_found_by_its_section_name(self):
        limits = self.limits(**{'gcode_macro MPC_TUNE_HOTEND': object()})
        self.assertTrue(limits['mpc_tune'])


class TuningValuesTests(unittest.TestCase):
    def read(self, **controls):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        printer.objects['heaters'].controls.update(controls)
        return state.read(printer, 0.0, state.LastM73())

    def test_the_bed_gains_are_as_printer_cfg_writes_them(self):
        snap = self.read()
        self.assertEqual((snap['bed_kp'], snap['bed_ki'], snap['bed_kd']), (22.865, 1.0, 0.5))

    def test_a_four_digit_kd_keeps_one_decimal(self):
        control = types.SimpleNamespace(Kp=0.1, Ki=0.01, Kd=1234.5678 / 255)
        self.assertEqual(self.read(heater_bed=control)['bed_kd'], 1234.6)

    def test_the_mpc_constants_with_the_fans_full_speed_value(self):
        snap = self.read()
        self.assertEqual(
            (snap['mpc_power'], snap['mpc_capacity'], snap['mpc_response'],
             snap['mpc_ambient'], snap['mpc_fan']),
            (40.0, 12.3456, 0.1827, 0.1018, 0.2))

    def test_a_control_without_them_gives_none(self):
        snap = self.read(extruder=types.SimpleNamespace(), heater_bed=types.SimpleNamespace())
        self.assertEqual(
            [snap[k] for k in ('bed_kp', 'mpc_power', 'mpc_fan')], [None, None, None])

    def test_an_empty_fan_list_gives_none(self):
        control = types.SimpleNamespace(const_fan_ambient_transfer=[])
        self.assertIsNone(self.read(extruder=control)['mpc_fan'])


def next_time(model, _clock=[0.0]):
    """A turn time that moves on, so menu walks never read as a fast spin."""
    _clock[0] += 10.0
    return _clock[0]


def go(model, snap, *rows):
    """In the open menu: select each row (an index) in turn and click it."""
    for row in rows:
        n = row - model.top.selected
        for _ in range(abs(n)):
            model.turn(1 if n > 0 else -1, next_time(model))
        model.click(snap)


def control_ui(snap=None, **limit_changes):
    """A Ui on the real menus, walked from the main page into Control."""
    model = menu.Ui(real_build(**limit_changes))
    snap = snap or ui_snapshot()
    model.turn(1, next_time(model))
    model.turn(1, next_time(model))
    model.click(snap)
    assert screens.page_for(model) == 'control'
    return model


def captions(page):
    return [item.caption for item in page.items]


class ControlMenuTests(unittest.TestCase):
    def setUp(self):
        self.snap = ui_snapshot()

    def test_control_opens_its_menu_and_back_returns_with_control_selected(self):
        model = control_ui()
        self.assertEqual(
            captions(model.top),
            ['Back', 'Temperature', 'Advanced Settings', 'Restart Printer', 'Info'])
        self.assertEqual(model.top.title, 'Control')
        go(model, self.snap, 0)
        self.assertIsNone(model.top)
        self.assertEqual(model.button, 2)

    def test_the_temperature_menu(self):
        model = control_ui()
        go(model, self.snap, 1)
        self.assertEqual(captions(model.top), [
            'Back', 'Hotend Temp', 'Bed Temp', 'Fan Speed', 'MPC Settings',
            'Bed PID Settings'])

    def test_the_mpc_menu_is_left_out_without_mpc(self):
        model = control_ui(mpc=False)
        go(model, self.snap, 1)
        self.assertNotIn('MPC Settings', captions(model.top))

    def test_the_hotend_and_bed_targets_are_edited_as_in_tune(self):
        model = control_ui()
        go(model, self.snap, 1, 1)
        model.turn(1, next_time(model))
        self.assertEqual(model.click(self.snap), menu.Effect('hotend', 1))
        go(model, self.snap, 2)
        model.turn(1, next_time(model))
        model.turn(1, next_time(model))
        self.assertEqual(model.click(self.snap), menu.Effect('bed', 2))

    def test_no_autotune_row_without_the_macro(self):
        model = control_ui(mpc_tune=False)
        go(model, self.snap, 1, 4)
        self.assertEqual(captions(model.top)[:2], ['Back', 'Heater Power W'])

    def test_the_autotune_row_with_the_macro(self):
        model = control_ui(mpc_tune=True)
        go(model, self.snap, 1, 4)
        self.assertEqual(captions(model.top)[:3], ['Back', 'MPC Autotune', 'Heater Power W'])

    def test_the_mpc_values_are_read_only_rows(self):
        model = control_ui()
        go(model, self.snap, 1, 4)
        self.assertEqual(
            [i.kind for i in model.top.items], ['back'] + ['info'] * 5)

    def test_the_bed_pid_menu(self):
        model = control_ui()
        go(model, self.snap, 1, 5)
        self.assertEqual(captions(model.top), [
            'Back', 'Bed PID Autotune', 'Temperature', 'Kp', 'Ki', 'Kd'])
        self.assertEqual(model.top.title, 'Bed PID Settings')


class InfoRowTests(unittest.TestCase):
    def setUp(self):
        self.snap = ui_snapshot()
        self.model = control_ui()
        go(self.model, self.snap, 1, 5, 3)      # the Kp row of Bed PID Settings

    def test_a_click_does_nothing_and_opens_no_edit(self):
        self.assertTrue(self.model.on_info)
        self.assertIsNone(self.model.click(self.snap))
        self.assertIsNone(self.model.editing)
        self.assertEqual(screens.page_for(self.model), 'bedpid')

    def test_other_rows_are_not_info(self):
        self.model.turn(-1, next_time(self.model))
        self.assertFalse(self.model.on_info)

    def test_the_row_shows_its_snapshot_value(self):
        view = screens.view('bedpid', self.snap, self.model)
        self.assertEqual(
            [row[3] for row in view['rows'][3:]], ['22.865', '1.000', '0.5'])

    def test_a_four_digit_kd_is_drawn_whole(self):
        view = screens.view('bedpid', dict(self.snap, bed_kd=1234.6), self.model)
        texts = [f[2].strip() for f in string_frames(draw_view('bedpid', view))]
        self.assertIn('1234.6', texts)

    def test_a_value_the_control_lacks_shows_dashes(self):
        snap = dict(self.snap, bed_kp=None)
        view = screens.view('bedpid', snap, self.model)
        self.assertEqual(view['rows'][3][3], '---')

    def test_the_fans_coefficient_is_drawn_with_four_places(self):
        model = control_ui()
        go(model, self.snap, 1, 4)
        view = screens.view('mpc', self.snap, model)
        self.assertEqual([row[3] for row in view['rows'][1:]],
                         ['40.00', '12.35', '0.1827', '0.1018', '0.2000'])


class TuneToolTests(unittest.TestCase):
    def test_the_scripts(self):
        self.assertEqual(
            tune.script(tune.BED, 60), 'PID_CALIBRATE HEATER=heater_bed TARGET=60')
        self.assertEqual(tune.script(tune.MPC), 'MPC_TUNE_HOTEND')

    def test_the_bed_results_in_order(self):
        pending = {'heater_bed': {'control': 'pid', 'pid_kp': '22.865', 'pid_ki': '1.2',
                                  'pid_kd': '300'}, 'extruder': {'control': 'mpc'}}
        self.assertEqual(
            tune.results(tune.BED, pending), (('Kp', '22.865'), ('Ki', '1.2'), ('Kd', '300')))

    def test_stock_klippers_mixed_case_keys_are_read(self):
        pending = {'heater_bed': {'pid_Kp': '22.865', 'pid_Ki': '1.2', 'pid_Kd': '300'}}
        self.assertEqual(
            [caption for caption, _ in tune.results(tune.BED, pending)], ['Kp', 'Ki', 'Kd'])

    def test_the_mpc_results(self):
        pending = {'extruder': {
            'control': 'mpc', 'block_heat_capacity': '12.3456', 'sensor_responsiveness': '0.18',
            'ambient_transfer': '0.1', 'fan_ambient_transfer': '0.1, 0.15, 0.2'}}
        self.assertEqual(
            tune.results(tune.MPC, pending),
            (('Heat Capacity', '12.3456'), ('Sensor Resp.', '0.18'),
             ('Ambient Coeff.', '0.1'), ('Fan coeff.', '0.2')))

    def test_nothing_pending_for_the_heater_is_a_failure(self):
        for pending in ({}, {'extruder': {'pid_kp': '1'}}, {'heater_bed': None},
                        {'heater_bed': {'control': 'pid'}}):
            with self.assertRaises(ValueError):
                tune.results(tune.BED, pending)


def tune_ui(snap=None, mpc=False, **limit_changes):
    """A Ui at the Bed PID Settings menu (or MPC Settings with the macro)."""
    model = control_ui(snap, mpc_tune=mpc, **limit_changes)
    go(model, snap or ui_snapshot(), 1, 4 if mpc else 5)
    return model


def start_tune(model, snap=None, row=1):
    """Click the autotune row and Confirm; the effect."""
    snap = snap or ui_snapshot()
    go(model, snap, row)
    assert screens.page_for(model) in ('confirm_bedpid', 'confirm_mpc')
    model.turn(-1, next_time(model))
    return model.click(snap)


class AutotuneFlowTests(unittest.TestCase):
    def setUp(self):
        self.snap = ui_snapshot()
        self.model = tune_ui()

    def test_the_popup_asks_first_with_cancel_selected(self):
        go(self.model, self.snap, 1)
        self.assertEqual(screens.page_for(self.model), 'confirm_bedpid')
        self.assertEqual(self.model.top.text, 'Start bed PID tune?')
        self.assertFalse(self.model.top.yes)

    def test_cancel_goes_back_to_the_menu(self):
        go(self.model, self.snap, 1)
        self.assertIsNone(self.model.click(self.snap))
        self.assertEqual(screens.page_for(self.model), 'bedpid')

    def test_confirm_runs_it_at_the_set_temperature(self):
        self.assertEqual(start_tune(self.model), menu.Effect('autotune_bed', 60))
        self.assertEqual(screens.page_for(self.model), 'tune_running')

    def test_the_temperature_row_sets_the_target_and_runs_nothing(self):
        go(self.model, self.snap, 2)
        for _ in range(5):
            self.model.turn(1, next_time(self.model))
        self.assertIsNone(self.model.click(self.snap))
        self.assertEqual(self.model.bed_pid_temp, 65)
        self.assertEqual(start_tune(self.model, row=1), menu.Effect('autotune_bed', 65))

    def test_the_temperature_row_stays_within_its_range(self):
        go(self.model, self.snap, 2)
        for _ in range(30):
            self.model.turn(-1, next_time(self.model))
        self.model.click(self.snap)
        self.assertEqual(self.model.bed_pid_temp, 40)

    def test_the_mpc_autotune(self):
        model = tune_ui(mpc=True)
        self.assertEqual(start_tune(model), menu.Effect('autotune_mpc'))
        self.assertEqual(screens.page_for(model), 'tune_running')

    def test_the_knob_does_nothing_while_it_runs(self):
        start_tune(self.model)
        for direction in (1, -1):
            self.assertIsNone(self.model.turn(direction, next_time(self.model)))
        self.assertIsNone(self.model.click(self.snap))
        self.assertEqual(screens.page_for(self.model), 'tune_running')

    def test_the_result_asks_to_save_with_cancel_selected(self):
        start_tune(self.model)
        self.model.wizard_done(menu.BED_TUNE, (('Kp', '22.865'),))
        self.assertEqual(screens.page_for(self.model), 'tune_result')
        self.assertFalse(self.model.top.yes)

    def test_confirm_saves(self):
        start_tune(self.model)
        self.model.wizard_done(menu.BED_TUNE, (('Kp', '22.865'),))
        self.model.turn(-1, next_time(self.model))
        self.assertTrue(self.model.top.yes)
        self.assertEqual(self.model.click(self.snap), menu.Effect('save_config'))
        self.assertEqual(screens.page_for(self.model), 'bedpid')

    def test_cancel_leaves_the_values_pending(self):
        start_tune(self.model)
        self.model.wizard_done(menu.BED_TUNE, (('Kp', '22.865'),))
        self.model.turn(-1, next_time(self.model))
        self.model.turn(1, next_time(self.model))
        self.assertIsNone(self.model.click(self.snap))
        self.assertEqual(screens.page_for(self.model), 'bedpid')

    def test_a_failure_shows_and_back_returns_to_the_menu(self):
        start_tune(self.model)
        self.model.wizard_failed(menu.BED_TUNE, 'Heater not heating')
        self.assertEqual(screens.page_for(self.model), 'tune_failed')
        self.assertEqual(self.model.top.message, 'Heater not heating')
        self.assertIsNone(self.model.click(self.snap))
        self.assertEqual(screens.page_for(self.model), 'bedpid')

    def test_refused_while_printing(self):
        go(self.model, self.snap, 1)
        self.model.turn(-1, next_time(self.model))
        printing = dict(self.snap, printing=True)
        self.assertIsNone(self.model.click(printing))
        self.assertEqual(screens.page_for(self.model), 'bedpid')
        self.assertEqual(self.model.status(printing['message']), menu.NOT_WHILE_PRINTING)

    def test_a_late_report_after_a_reset_or_off_the_running_page_is_ignored(self):
        start_tune(self.model)
        self.model.reset(menu.PRINT)
        self.model.wizard_done(menu.BED_TUNE, (('Kp', '1'),))
        self.model.wizard_failed(menu.BED_TUNE, 'late')
        self.assertIsNone(self.model.top)
        model = tune_ui()
        start_tune(model)
        model.wizard_done(menu.BED_TUNE, (('Kp', '1'),))
        model.wizard_failed(menu.BED_TUNE, 'again')
        self.assertEqual(screens.page_for(model), 'tune_result')


class RestartPopupTests(unittest.TestCase):
    def setUp(self):
        self.snap = ui_snapshot()
        self.model = control_ui()
        go(self.model, self.snap, 3)

    def test_it_asks_with_cancel_selected(self):
        self.assertEqual(screens.page_for(self.model), 'confirm_restart')
        self.assertEqual(self.model.top.text, 'Restart printer?')
        self.assertFalse(self.model.top.yes)

    def test_cancel_goes_back_to_control(self):
        self.assertIsNone(self.model.click(self.snap))
        self.assertEqual(screens.page_for(self.model), 'control')
        self.assertEqual(self.model.top.selected, 3)

    def test_confirm_restarts(self):
        self.model.turn(-1, next_time(self.model))
        self.assertEqual(self.model.click(self.snap), menu.Effect('restart'))


class TuneScriptTests(unittest.TestCase):
    def test_the_scripts(self):
        for effect, expected in (
            (menu.Effect('restart'), 'FIRMWARE_RESTART'),
            (menu.Effect('save_config'), 'SAVE_CONFIG'),
            (menu.Effect('autotune_bed', 65), 'PID_CALIBRATE HEATER=heater_bed TARGET=65'),
            (menu.Effect('autotune_mpc'), 'MPC_TUNE_HOTEND'),
        ):
            self.assertEqual(actions.script(effect), expected)


class TuneRunnerTests(unittest.TestCase):
    def setUp(self):
        self.printer = FakePrinter()
        self.printer.objects.update(idle_objects())
        self.gcode = self.printer.objects['gcode'] = FakeGcode()
        self.pending = {'heater_bed': {'pid_kp': '22.865', 'pid_ki': '1.2', 'pid_kd': '300'}}
        self.printer.objects['configfile'] = FakeObject(save_config_pending_items=self.pending)
        self.notices, self.tunes = [], []
        self.runner = actions.Actions(
            self.printer, lambda text, _effect: self.notices.append(text),
            lambda kind, result, note, message: self.tunes.append((result, message)), 0.05)

    def run_effect(self, *effect):
        self.runner.run(menu.Effect(*effect))
        self.printer.reactor.run_callbacks()

    def test_the_new_values_are_reported_after_the_run(self):
        self.run_effect('autotune_bed', 60)
        self.assertEqual(self.gcode.scripts, ['PID_CALIBRATE HEATER=heater_bed TARGET=60'])
        self.assertEqual(self.tunes, [((('Kp', '22.865'), ('Ki', '1.2'), ('Kd', '300')), None)])
        self.assertEqual(self.notices, [])

    def test_a_command_error_reports_its_first_line(self):
        self.gcode.fail['PID_CALIBRATE HEATER=heater_bed TARGET=60'] = CommandError(
            'Heater heater_bed not heating at expected rate\nmore')
        with self.assertLogs(level='INFO'):
            self.run_effect('autotune_bed', 60)
        self.assertEqual(self.tunes, [(None, 'Heater heater_bed not heating at expected rate')])
        self.assertEqual(self.notices, [])

    def test_a_run_that_leaves_nothing_pending_is_a_failure(self):
        self.pending.clear()
        self.run_effect('autotune_bed', 60)
        self.assertEqual(self.tunes, [(None, tune.NO_VALUES)])

    def test_another_exception_reports_the_generic_failure(self):
        self.gcode.fail['PID_CALIBRATE HEATER=heater_bed TARGET=60'] = RuntimeError('boom')
        with self.assertLogs(level='ERROR'):
            self.run_effect('autotune_bed', 60)
        self.assertEqual(self.tunes, [(None, actions.SCRIPT_FAILED)])

    def test_a_dropped_run_reports_a_failure(self):
        self.printer.objects['print_stats'].status['state'] = 'printing'
        with self.assertLogs(level='INFO'):
            self.run_effect('autotune_bed', 60)
        self.assertEqual(self.gcode.scripts, [])
        self.assertEqual(self.tunes, [(None, actions.DROPPED)])
        self.assertEqual(self.notices, [])

    def test_restart_and_save_report_nothing(self):
        self.run_effect('restart')
        self.run_effect('save_config')
        self.assertEqual(self.gcode.scripts, ['FIRMWARE_RESTART', 'SAVE_CONFIG'])
        self.assertEqual((self.tunes, self.notices), ([], []))

    def test_a_failed_restart_is_a_notice(self):
        self.gcode.fail['SAVE_CONFIG'] = CommandError('Nothing to save')
        with self.assertLogs(level='INFO'):
            self.run_effect('save_config')
        self.assertEqual((self.notices, self.tunes), (['Nothing to save'], []))


class ControlPageTests(unittest.TestCase):
    def page(self, model, snap=None):
        page = screens.page_for(model)
        return page, make_view(page, snap or ui_snapshot(), model=model)

    def tuning(self):
        model = tune_ui()
        start_tune(model)
        return model

    def test_the_restart_question_asks_on_an_accent_card(self):
        model = control_ui()
        go(model, ui_snapshot(), 3)
        data = draw_view(*self.page(model))
        self.assertEqual(string_frames(data)[0][2], 'Aquila')
        self.assertEqual(
            [s[2] for s in string_frames(data) if s[1] in (124, 168)], ['Restart printer?'])
        self.assertIn((1, ui.ACCENT, 14, 84, 257, 86), rects(data))
        self.assertIn((1, ui.ACCENT_FILL, 146, 226, 245, 263), rects(data))

    def test_the_autotune_popup_names_the_tune(self):
        model = tune_ui()
        go(model, ui_snapshot(), 1)
        data = draw_view(*self.page(model))
        self.assertIn('Start bed PID tune?', [s[2] for s in string_frames(data)])

    def test_the_running_page_shows_the_live_temperature_and_target(self):
        model = self.tuning()
        snap = ui_snapshot(bed=42, bed_target=60)
        data = draw_view(*self.page(model, snap))
        texts = [s[2] for s in string_frames(data)]
        self.assertEqual(texts[0], 'Bed PID autotune')
        self.assertIn('Tuning...', texts)
        self.assertIn(' 42 /  60', texts)

    def test_a_new_temperature_redraws_only_that_line(self):
        model = self.tuning()
        page, before = self.page(model, ui_snapshot(bed=42, bed_target=60))
        after = make_view(page, ui_snapshot(bed=43, bed_target=60), model=model)
        data = change_view(page, after, before)
        # The dashboard's bed number and the page's line, nothing else.
        self.assertEqual(sorted(s[2] for s in string_frames(data)), [' 43', ' 43 /  60'])
        self.assertEqual(change_view(page, before, before), b'')

    def test_the_mpc_page_follows_the_hotend(self):
        model = tune_ui(mpc=True)
        start_tune(model)
        page, view = self.page(model, ui_snapshot(hotend=180, hotend_target=200))
        self.assertEqual(view['title'], 'MPC autotune')
        self.assertIn('180 / 200', [s[2] for s in string_frames(draw_view(page, view))])

    def test_the_result_lists_the_values_and_asks(self):
        model = self.tuning()
        model.wizard_done(menu.BED_TUNE, (('Kp', '22.865'), ('Ki', '1.2'), ('Kd', '300')))
        data = draw_view(*self.page(model))
        frames = string_frames(data)
        self.assertEqual(frames[0][2], 'Bed PID')
        # A caption sits two pixels below its value's larger type.
        self.assertEqual([f[2] for f in frames if f[1] in (54, 56, 88, 90, 122, 124)],
                         ['Kp', '22.865', 'Ki', '1.2', 'Kd', '300'])
        self.assertIn('Save and restart?', [f[2] for f in frames])
        self.assertIn((1, ui.IDLE_FILL, 26, 268, 125, 305), rects(data))

    def test_the_result_values_end_at_the_same_column(self):
        model = self.tuning()
        model.wizard_done(menu.BED_TUNE, (('Kp', '22.865'), ('Ki', '1.2')))
        frames = string_frames(draw_view(*self.page(model)))
        ends = [f[0] + 10 * len(f[2]) for f in frames if f[2] in ('22.865', '1.2')]
        self.assertEqual(ends, [252, 252])

    def test_the_mpc_values_start_after_their_captions(self):
        pending = {'extruder': {
            'block_heat_capacity': '12.3456', 'sensor_responsiveness': '0.182740',
            'ambient_transfer': '1.23456e-05',
            'fan_ambient_transfer': '0.101830, 0.150000, 0.200000'}}
        model = self.tuning()
        model.wizard_done(menu.BED_TUNE, tune.results(tune.MPC, pending))
        frames = string_frames(draw_view(*self.page(model)))
        for caption, text in model.top.result:
            left = next(f for f in frames if f[2] == caption)
            right = next(f for f in frames if f[2] == text and f[1] == left[1] - 2)
            self.assertGreaterEqual(right[0], left[0] + 8 * len(caption))

    def test_the_selected_button_follows_the_knob(self):
        model = self.tuning()
        model.wizard_done(menu.BED_TUNE, (('Kp', '1'),))
        page, before = self.page(model)
        model.turn(-1, next_time(model))
        after = make_view(page, ui_snapshot(), model=model)
        self.assertTrue(rects(change_view(page, after, before)))

    def test_the_failure_page_shows_the_message(self):
        model = self.tuning()
        model.wizard_failed(menu.BED_TUNE, 'Heater heater_bed not heating at expected rate')
        frames = string_frames(draw_view(*self.page(model)))
        texts = [f[2] for f in frames]
        self.assertEqual(texts[:2], ['Bed PID autotune', 'Autotune failed'])
        self.assertIn('Heater heater_bed not heating at', ' '.join(texts))
        self.assertIn('Back', texts)


class ControlDisplayTests(KnobCase):
    """The knob, the runner and the screen together."""

    def down(self, n):
        self.spin((3,) + CLOCKWISE * n)

    def up(self, n):
        self.spin((3,) + COUNTER_CLOCKWISE * n)

    def to_bed_pid_settings(self):
        self.down(2)
        self.press()                        # Control
        self.down(1)
        self.press()                        # Temperature
        self.down(5)
        self.press()                        # Bed PID Settings
        self.assertEqual(self.display._page, 'bedpid')

    def start_autotune(self):
        self.to_bed_pid_settings()
        self.down(1)
        self.press()                        # Bed PID Autotune
        self.up(1)
        self.press()                        # Confirm
        self.assertEqual(self.display._page, 'tune_running')

    def set_pending(self, **options):
        self.printer.objects['configfile'] = FakeObject(
            save_config_pending_items={'heater_bed': options})

    def test_control_opens_from_the_main_page(self):
        self.down(2)
        self.press()
        self.assertEqual(self.display._page, 'control')

    def test_the_autotune_runs_off_the_knob_and_its_values_are_drawn(self):
        self.set_pending(pid_kp='22.865', pid_ki='1.2', pid_kd='300')
        self.start_autotune()
        self.assertEqual(self.gcode.scripts, [])
        mark = len(self.mcu.screen_bytes)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['PID_CALIBRATE HEATER=heater_bed TARGET=60'])
        self.assertEqual(self.display._page, 'tune_result')
        self.assertIn('22.865', [s[2] for s in string_frames(self.sent_since(mark))])

    def test_the_result_names_what_else_confirm_saves(self):
        # A mesh cancelled earlier is still pending.
        self.printer.objects['configfile'] = FakeObject(save_config_pending_items={
            'heater_bed': {'pid_kp': '22.865'}, 'bed_mesh default': {}})
        self.start_autotune()
        mark = len(self.mcu.screen_bytes)
        self.printer.reactor.run_callbacks()
        self.assertIn(
            'Also saves: bed mesh', [s[2] for s in string_frames(self.sent_since(mark))])

    def test_confirm_on_the_result_saves(self):
        self.set_pending(pid_kp='22.865')
        self.start_autotune()
        self.printer.reactor.run_callbacks()
        self.up(1)
        self.press()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts[-1], 'SAVE_CONFIG')
        self.assertEqual(self.display._page, 'bedpid')

    def test_a_failed_run_shows_the_message(self):
        self.gcode.fail['PID_CALIBRATE HEATER=heater_bed TARGET=60'] = CommandError('Too cold')
        self.start_autotune()
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, 'tune_failed')
        self.assertEqual(self.display._ui.top.message, 'Too cold')

    def test_a_print_starting_during_the_run_drops_the_page_and_its_late_report(self):
        self.set_pending(pid_kp='22.865')
        self.start_autotune()
        self.set_status('print_stats', state='printing')
        self.tick()
        self.assertEqual(self.display._page, screens.PRINT)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertIsNone(self.display._ui.top)

    def test_a_print_over_before_the_next_tick_leaves_no_running_page(self):
        self.start_autotune()
        self.set_status('print_stats', state='printing')
        with self.assertLogs(level='INFO'):
            self.printer.reactor.run_callbacks()
        self.set_status('print_stats', state='complete')
        self.tick()
        self.assertEqual(self.display._page, screens.MAIN)
        self.assertIsNone(self.display._ui.top)

    def test_the_result_lights_a_dark_screen(self):
        self.options = dict(KNOB, screen_timeout=1)
        KnobCase.setUp(self)
        self.set_pending(pid_kp='22.865')
        self.start_autotune()
        self.display._dark = True
        self.printer.reactor.run_callbacks()
        self.assertFalse(self.display._dark)

    def test_the_running_page_follows_the_bed_temperature(self):
        self.start_autotune()
        mark = len(self.mcu.screen_bytes)
        self.set_status('heater_bed', temperature=41.2, target=60.0)
        self.tick()
        self.assertIn(' 41 /  60', [s[2] for s in string_frames(self.sent_since(mark))])

    def test_restart_printer_runs_firmware_restart_after_confirm(self):
        self.down(2)
        self.press()                        # Control
        self.down(3)
        self.press()                        # Restart Printer
        self.assertEqual(self.display._page, 'confirm_restart')
        self.press()                        # Cancel
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])
        self.press()                        # Restart Printer, still selected
        self.up(1)
        self.press()                        # Confirm
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['FIRMWARE_RESTART'])

    def test_a_click_on_a_read_only_row_makes_no_beep(self):
        self.to_bed_pid_settings()
        self.down(3)
        calls = len(self.pins.pin.calls)
        self.press()                        # Kp
        self.assertEqual(len(self.pins.pin.calls), calls)
        self.up(1)
        self.press()                        # Temperature row opens an edit, and beeps
        self.assertEqual(len(self.pins.pin.calls), calls + 2)


def switch_rects(data):
    """The rectangles of the checkboxes' switches: their tracks and knobs."""
    return [r[1:] for r in rects(data)
            if r[2] in (ui.SWITCH_X, ui.SWITCH_X + 2, ui.SWITCH_X + 18)]


class ToggleRowTests(unittest.TestCase):
    def test_the_advanced_menu_holds_the_four_settings(self):
        model = control_ui()
        go(model, idle_snapshot(), 2)
        self.assertEqual(model.top.name, 'adv')
        self.assertEqual(model.top.title, 'Advanced Settings')
        self.assertEqual(
            [(item.caption, item.kind, item.icon) for item in model.top.items[1:]],
            [('Screen Timeout', menu.VALUE, 16), ('Brightness', menu.VALUE, 205),
             ('Enable Sound', menu.TOGGLE, 94), ('Reverse Encoder', menu.TOGGLE, 41)])

    def test_a_click_flips_and_returns_the_setting_to_save(self):
        model = control_ui()
        go(model, idle_snapshot(), 2)
        go(model, idle_snapshot())
        for _ in range(3):
            model.turn(1, next_time(model))
        self.assertEqual(
            model.click(idle_snapshot()), menu.Effect('save_setting', ('sound', False)))
        self.assertIs(model.settings['sound'], False)
        self.assertIsNone(model.editing)
        self.assertEqual(
            model.click(idle_snapshot()), menu.Effect('save_setting', ('sound', True)))

    def test_the_save_script(self):
        for arg, expected in (
            (('brightness', 200), 'SAVE_VARIABLE VARIABLE=dwin_brightness VALUE=200'),
            (('sound', False), 'SAVE_VARIABLE VARIABLE=dwin_sound VALUE=False'),
        ):
            self.assertEqual(actions.script(menu.Effect('save_setting', arg)), expected)


class ScreenSettingsTests(KnobCase):
    """Advanced Settings: the knob, the screen and what gets saved."""

    saved_variables = {}
    TIMEOUT, BRIGHTNESS, SOUND, REVERSE = 1, 2, 3, 4

    def down(self, n):
        self.spin((3,) + CLOCKWISE * n)

    def detent(self, states=CLOCKWISE):
        """One detent, slow enough to earn no multiplier."""
        self.now += 1.0
        self.spin((3,) + states)

    def to_row(self, row):
        self.down(2)
        self.press()                        # Control
        self.down(2)
        self.press()                        # Advanced Settings
        self.assertEqual(self.display._page, 'adv')
        self.down(row)

    def scripts(self):
        self.printer.reactor.run_callbacks()
        return self.gcode.scripts

    def values(self):
        return [row[3] for row in self.display._view['rows'][1:]]

    def test_the_rows_show_the_settings(self):
        self.to_row(0)
        self.assertEqual(self.values(), ['10', '127', True, False])

    def test_the_checkboxes_are_drawn_on_or_off(self):
        self.down(2)
        self.press()
        self.down(2)
        mark = len(self.mcu.screen_bytes)
        self.press()
        self.assertEqual(switch_rects(self.sent_since(mark)), [
            (ui.ACCENT, 226, 163, 259, 180),        # Sound: on
            (ui.BACKGROUND, 244, 165, 257, 178),
            (ui.LINE, 226, 203, 259, 220),          # Reverse: off
            (ui.DIM, 228, 205, 241, 218),
        ])

    def test_a_click_redraws_the_box_alone_and_saves(self):
        self.to_row(self.SOUND)
        mark = len(self.mcu.screen_bytes)
        self.press()
        sent = self.sent_since(mark)
        self.assertEqual(
            switch_rects(sent), [(ui.LINE, 226, 163, 259, 180), (ui.DIM, 228, 165, 241, 178)])
        self.assertEqual(strings(sent), [])
        self.assertEqual(self.scripts(), ['SAVE_VARIABLE VARIABLE=dwin_sound VALUE=False'])

    def test_a_print_starting_before_the_save_runs_does_not_lose_it(self):
        self.to_row(self.SOUND)
        self.press()
        self.set_status('print_stats', state='printing')
        self.tick()
        self.assertEqual(self.display._page, screens.PRINT)
        self.assertEqual(self.scripts(), ['SAVE_VARIABLE VARIABLE=dwin_sound VALUE=False'])

    def test_sound_off_stops_the_beep(self):
        self.to_row(self.SOUND)
        self.press()                        # off: this click still beeps
        beeps = len(self.pins.pin.calls)
        self.press()                        # on: clicked while it was off
        self.assertEqual(len(self.pins.pin.calls), beeps)
        self.press()                        # off again, and beeps
        self.assertEqual(len(self.pins.pin.calls), beeps + 2)

    def test_reverse_flips_a_turn(self):
        self.to_row(self.REVERSE)
        self.press()
        self.detent()
        self.assertEqual(self.display._ui.top.selected, self.REVERSE - 1)
        self.detent(COUNTER_CLOCKWISE)
        self.assertEqual(self.display._ui.top.selected, self.REVERSE)

    def test_brightness_follows_each_detent_and_is_saved_on_the_click(self):
        self.to_row(self.BRIGHTNESS)
        self.press()
        for level in (128, 129, 130):
            mark = len(self.mcu.screen_bytes)
            self.detent()
            self.assertEqual(
                brightness_frames(self.sent_since(mark)), [bytes([0xaa, 0x30, level])])
        self.assertEqual(self.scripts(), [])
        self.press()
        self.assertEqual(self.scripts(), ['SAVE_VARIABLE VARIABLE=dwin_brightness VALUE=130'])

    def test_the_timeout_applies_and_saves_on_the_click(self):
        self.to_row(self.TIMEOUT)
        self.press()
        self.detent()
        self.assertEqual(self.display._ui.settings['screen_timeout'], 10)
        self.assertEqual(self.scripts(), [])
        self.press()
        self.assertEqual(self.display._ui.settings['screen_timeout'], 11)
        self.assertEqual(self.scripts(), ['SAVE_VARIABLE VARIABLE=dwin_screen_timeout VALUE=11'])

    def test_an_edit_closed_unchanged_saves_nothing(self):
        self.to_row(self.BRIGHTNESS)
        self.press()
        self.detent()
        self.detent(COUNTER_CLOCKWISE)
        self.press()
        self.assertEqual(self.scripts(), [])

    def set_timeout(self, start, states):
        self.options = dict(KNOB, screen_timeout=start)
        KnobCase.setUp(self)
        self.to_row(self.TIMEOUT)
        self.press()
        self.detent(states)
        self.press()
        return self.now

    def dark_at(self, now):
        self.now = now - dwin_display.TICK
        self.tick()
        return self.display._dark

    def test_a_longer_timeout_counts_from_the_click_that_set_it(self):
        clicked = self.set_timeout(1, CLOCKWISE)
        self.assertFalse(self.dark_at(clicked + 119))
        self.assertTrue(self.dark_at(clicked + 121))

    def test_a_timeout_set_from_never_goes_dark(self):
        clicked = self.set_timeout(0, CLOCKWISE)
        self.assertTrue(self.dark_at(clicked + 61))

    def test_a_timeout_set_to_never_stays_lit(self):
        clicked = self.set_timeout(1, COUNTER_CLOCKWISE)
        self.assertFalse(self.dark_at(clicked + 6000))


class SavedSettingsTests(KnobCase):
    options = dict(KNOB, screen_timeout=5, brightness=60, sound=False, reverse_encoder=True)

    def test_the_options_are_the_defaults(self):
        self.assertEqual(self.display._ui.settings, {
            'screen_timeout': 5, 'brightness': 60, 'sound': False, 'reverse_encoder': True})

    def test_saved_variables_replace_the_options(self):
        self.saved_variables = {
            'dwin_screen_timeout': 0, 'dwin_brightness': 200, 'dwin_sound': True,
            'dwin_reverse_encoder': 0}
        KnobCase.setUp(self)
        self.assertEqual(self.display._ui.settings, {
            'screen_timeout': 0, 'brightness': 200, 'sound': True, 'reverse_encoder': False})
        self.assertIs(self.display._ui.settings['reverse_encoder'], False)
        self.assertEqual(brightness_frames(self.mcu.screen_bytes), [bytes.fromhex('aa30c8')])

    def test_out_of_range_variables_are_ignored_and_logged(self):
        self.saved_variables = {
            'dwin_screen_timeout': 100, 'dwin_brightness': 0, 'dwin_sound': 'yes',
            'dwin_reverse_encoder': 2}
        with self.assertLogs(level='WARNING') as logs:
            KnobCase.setUp(self)
        self.assertEqual(len(logs.records), 4)
        self.assertEqual(self.display._ui.settings, {
            'screen_timeout': 5, 'brightness': 60, 'sound': False, 'reverse_encoder': True})


class UnsavedSettingsTests(KnobCase):
    """No [save_variables]: the settings hold for the session, said once."""

    def test_the_first_change_says_so_and_runs_nothing(self):
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                        # Control
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                        # Advanced Settings
        self.spin((3,) + CLOCKWISE * 3)
        self.press()                        # Enable Sound off
        self.assertEqual(self.display._view['message'], menu.NOT_SAVED)
        self.assertIs(self.display._ui.settings['sound'], False)
        self.press()                        # on again
        self.assertEqual(self.display._view['message'], '')
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])


class InfoCase(unittest.TestCase):
    """The Info page's sources: a marker file and a fake socket."""

    MARKER = 'klipper-abc_beamext-7_addons-24_octoeverywhere-none_beam-1.0'

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.marker = os.path.join(folder.name, '.bundle_installed_version')
        with open(self.marker, 'w') as f:
            f.write(self.MARKER)
        self.socket = FakeSocket('192.168.1.20')
        for patcher in (mock.patch.object(info, 'BUNDLE_MARKER', self.marker),
                        mock.patch.object(info.socket, 'socket', self.socket)):
            patcher.start()
            self.addCleanup(patcher.stop)


class InfoLinesTests(InfoCase):
    def setUp(self):
        super().setUp()
        self.printer = FakePrinter()
        self.printer.objects.update(idle_objects())
        self.mcu = FakeMcu(self.printer.reactor)

    def lines(self):
        return ['%s %s' % line for line in info.lines(self.printer, self.mcu, 0.0)]

    def test_the_lines_from_the_printer(self):
        self.assertEqual(self.lines(), [
            'Firmware v2026.01.00-12-g1a2b3c4d', 'MCU v2026.01.00-12-g1a2b3c4d',
            'KlipPocket 24', 'Bed 220 x 220 x 250', 'Link srtt 2 ms', 'Retransmit 9',
            'Invalid 0', 'Address 192.168.1.20', 'Dashboard :4400', 'Mainsail :4409'])
        self.assertEqual(self.socket.connected, [info.ROUTE_PROBE])

    def test_no_link_figures_before_the_first_statistics(self):
        del self.mcu.status['last_stats']
        self.assertEqual(self.lines()[4:7], ['Link srtt ---', 'Retransmit ---', 'Invalid ---'])

    def test_no_network_shows_dashes(self):
        self.socket.address = OSError(101, 'Network is unreachable')
        self.assertEqual(self.lines()[7], 'Address ---')

    def test_no_marker_or_no_number_in_it_shows_dashes(self):
        with open(self.marker, 'w') as f:
            f.write('something else')
        self.assertEqual(self.lines()[2], 'KlipPocket ---')
        os.remove(self.marker)
        self.assertEqual(self.lines()[2], 'KlipPocket ---')


class InfoMarkerTests(unittest.TestCase):
    def test_the_marker_is_looked_for_in_the_apps_files_folder(self):
        # The app unpacks the module to <files>/<engine>/klippy/extras.
        marker = os.path.relpath(info.BUNDLE_MARKER, os.path.dirname(info.__file__))
        installed = '/data/files/kalico/klippy/extras/dwin_display'
        self.assertEqual(os.path.normpath(os.path.join(installed, marker)),
                         '/data/files/.bundle_installed_version')


class InfoPageTests(InfoCase):
    def test_info_opens_from_control_with_only_back(self):
        model = control_ui()
        go(model, ui_snapshot(), 4)
        self.assertEqual((screens.page_for(model), captions(model.top), model.top.title),
                         ('info', ['Back'], 'Info'))
        model.turn(1, next_time(model))
        self.assertEqual(model.top.selected, 0)
        self.assertIsNone(model.click(ui_snapshot()))
        self.assertEqual(screens.page_for(model), 'control')

    def test_the_lines_fit_above_the_status_line(self):
        printer = FakePrinter()
        printer.objects.update(idle_objects())
        lines = info.lines(printer, FakeMcu(printer.reactor), 0.0)
        height = screen.FONT_SIZE[ui.MENU_FONT][1]
        self.assertGreater(screens.INFO_Y, ui.row_y(1))
        self.assertLessEqual(
            screens.INFO_Y + screens.INFO_STEP * (len(lines) - 1) + height, ui.STATUS_Y)

    def test_a_value_ends_where_a_rows_does_and_is_cut_at_its_end(self):
        model = control_ui()
        go(model, ui_snapshot(), 4)
        view = screens.view('info', ui_snapshot(), model, (('MCU', 'v' * 25 + 'xyz'),))
        drawn = {f[2]: f for f in string_frames(draw_view('info', view))}
        value = drawn['v' * 25 + 'x']
        self.assertEqual(value[0] + 8 * len(value[2]), ui.VALUE_END_X)
        self.assertEqual((drawn['MCU'][0], drawn['MCU'][3]), (screens.INFO_X, ui.DIM))

    def test_only_a_changed_line_is_redrawn(self):
        model = control_ui()
        go(model, ui_snapshot(), 4)
        before = screens.view('info', ui_snapshot(), model, (('one', '1'), ('two', '2')))
        after = screens.view('info', ui_snapshot(), model, (('one', '1'), ('two', '22')))
        drawn = string_frames(change_view('info', after, before))
        self.assertEqual([(f[1], f[2].strip()) for f in drawn],
                         [(screens.INFO_Y + screens.INFO_STEP, '22')])
        self.assertEqual(change_view('info', after, after), b'')


class InfoDisplayTests(InfoCase, KnobCase):
    """The knob, the printer and the screen together."""

    def open_info(self):
        self.spin((3,) + CLOCKWISE * 2)
        self.press()                        # Control
        self.spin((3,) + CLOCKWISE * 4)
        self.press()                        # Info
        self.assertEqual(self.display._page, 'info')

    def test_the_page_is_drawn_and_its_link_figures_follow(self):
        mark = len(self.mcu.screen_bytes)
        self.open_info()
        texts = [f[2].strip() for f in string_frames(self.sent_since(mark))]
        for text in ('Address', '192.168.1.20', 'Link srtt', '2 ms'):
            self.assertIn(text, texts)
        mark = len(self.mcu.screen_bytes)
        self.mcu.status['last_stats'] = dict(self.mcu.status['last_stats'], srtt=0.007)
        self.tick()
        self.assertEqual(
            [f[2].strip() for f in string_frames(self.sent_since(mark))], ['7 ms'])

    def test_the_address_is_looked_up_only_on_the_page(self):
        self.tick()
        self.assertEqual(self.socket.connected, [])
        self.open_info()
        self.assertTrue(self.socket.connected)
        self.press()                        # Back
        del self.socket.connected[:]
        self.tick()
        self.assertEqual(self.socket.connected, [])


class ShutdownCase(KnobCase):
    """A shutdown, then the knob as the firmware counts it."""

    def shut_down(self):
        self.printer.shutdown = True
        self.printer.handlers['klippy:shutdown']()
        self.tick()

    def poll(self, steps=0, clicks=0):
        """The knob turned by `steps` quadrature steps and `clicks` presses,
        then the next reading; returns when the reader wants to run again."""
        self.mcu.knob_counts[0] += steps
        self.mcu.knob_counts[1] += clicks
        self.now += 0.05
        self.printer.reactor.now = self.now
        return self.printer.reactor.timers[1][0](self.now)

    def halted(self):
        """Shut down, with the reader's first reading taken."""
        self.shut_down()
        self.poll()

    def texts(self, mark):
        return [s[2] for s in string_frames(self.sent_since(mark))]


class HaltedPageTests(ShutdownCase):
    def test_a_shutdown_brings_up_the_page_with_the_reason_and_the_way_out(self):
        self.printer.state_message = 'Shutdown due to M112 command\nOnce the fault is fixed'
        mark = len(self.mcu.screen_bytes)
        self.shut_down()
        self.assertEqual(self.display._page, screens.HALTED)
        for text in ('Printer halted', 'Shutdown due to M112 command', 'Click to restart',
                     state.SHUTDOWN_MESSAGE):
            self.assertIn(text, self.texts(mark))
        self.assertNotIn('Once the fault is fixed', self.texts(mark))

    def test_a_long_reason_is_wrapped_and_cut_to_five_lines(self):
        self.printer.state_message = ' '.join(['word%02d' % n for n in range(60)])
        mark = len(self.mcu.screen_bytes)
        self.shut_down()
        lines = [text for text in self.texts(mark) if text.startswith('word')]
        self.assertEqual(len(lines), screens.HALT_REASON_LINES)
        self.assertTrue(all(len(line) <= screens.MESSAGE_CHARS for line in lines))
        self.assertTrue(lines[-1].endswith('...'))

    def test_it_closes_what_was_open(self):
        self.press()                                  # Print
        self.shut_down()
        self.assertEqual(self.display._page, screens.HALTED)
        self.assertIsNone(self.display._ui.top)

    def test_it_wakes_a_dark_screen(self):
        self.options = dict(KNOB, screen_timeout=1)
        KnobCase.setUp(self)
        self.display._dark = True
        self.shut_down()
        self.assertFalse(self.display._dark)

    def test_the_reason_is_read_only_in_shutdown(self):
        self.assertEqual(idle_snapshot()['halt_reason'], '')
        self.assertFalse(idle_snapshot()['halted'])


class ShutdownKnobTests(ShutdownCase):
    def test_the_firmware_is_told_the_pins(self):
        self.assertIn(
            'config_dwin_knob oid=0 a_pin=PB12 b_pin=PB15 click_pin=PB14 pull_up=7 invert=4',
            self.mcu.config_cmds)

    def test_the_reader_stops_at_once_while_the_printer_runs(self):
        callback, waketime = self.printer.reactor.timers[1]
        self.assertEqual(waketime, self.printer.reactor.NOW)
        self.assertEqual(callback(self.now), self.printer.reactor.NEVER)

    def test_a_shutdown_starts_it_and_it_runs_again_in_50_ms(self):
        handle = 1
        self.printer.reactor.update_timer(handle, self.printer.reactor.NEVER)
        self.shut_down()
        self.assertEqual(self.printer.reactor.timers[handle][1], self.printer.reactor.NOW)
        self.assertEqual(self.poll(), self.now + dwin_display.KNOB_POLL)

    def test_a_click_offers_the_restart_and_confirm_runs_it_with_no_beep(self):
        self.halted()
        calls = len(self.pins.pin.calls)
        self.poll(clicks=1)
        self.assertEqual(self.display._page, 'confirm_restart')
        self.poll(steps=-4)                           # to Confirm
        self.poll(clicks=1)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, ['FIRMWARE_RESTART'])
        self.assertEqual(len(self.pins.pin.calls), calls)

    def test_cancel_returns_to_the_halted_page(self):
        self.halted()
        self.poll(clicks=1)
        self.poll(clicks=1)                           # Cancel is selected
        self.assertEqual(self.display._page, screens.HALTED)
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])

    def test_steps_short_of_a_detent_are_kept(self):
        self.halted()
        self.poll(clicks=1)
        self.poll(steps=-2)
        self.assertFalse(self.display._ui.top.yes)
        self.poll(steps=-2)
        self.assertTrue(self.display._ui.top.yes)
        self.poll(steps=3)
        self.assertTrue(self.display._ui.top.yes)
        self.poll(steps=1)
        self.assertFalse(self.display._ui.top.yes)

    def test_two_steps_to_a_detent_where_the_config_says_so(self):
        self.options = dict(KNOB, encoder_steps_per_detent=2)
        with mock.patch.object(FakeButtons, 'register_rotary_encoder'):
            KnobCase.setUp(self)
        self.halted()
        self.poll(clicks=1)
        self.poll(steps=-2)
        self.assertTrue(self.display._ui.top.yes)

    def test_reverse_encoder_applies(self):
        self.display._ui.settings['reverse_encoder'] = True
        self.halted()
        self.poll(clicks=1)
        self.poll(steps=4)
        self.assertTrue(self.display._ui.top.yes)

    def test_the_first_reading_is_only_where_the_counts_stand(self):
        self.mcu.knob_counts = [40, 3]
        self.shut_down()
        self.poll()
        self.assertEqual(self.display._page, screens.HALTED)

    def test_the_counts_wrap(self):
        self.mcu.knob_counts = [-0x7FFE, 255]
        self.halted()
        self.poll(clicks=1)                           # 255 -> 0
        self.assertEqual(self.display._page, 'confirm_restart')
        self.poll(steps=-4)                           # -32766 -> 32766
        self.assertTrue(self.display._ui.top.yes)

    def test_a_dark_screen_only_wakes(self):
        self.options = dict(KNOB, screen_timeout=1)
        KnobCase.setUp(self)
        self.halted()
        self.display._dark = True
        self.poll(clicks=1)
        self.assertFalse(self.display._dark)
        self.assertEqual(self.display._page, screens.HALTED)

    def test_the_buttons_module_is_still_ignored(self):
        self.halted()
        self.press()
        self.assertEqual(self.display._page, screens.HALTED)

    def test_a_read_that_fails_ends_the_polling(self):
        self.halted()
        with mock.patch.object(self.display.link, 'read_knob', side_effect=CommandError), \
                self.assertLogs(level='ERROR'):
            self.assertEqual(self.poll(), self.printer.reactor.NEVER)

    def test_a_job_queued_before_the_shutdown_is_dropped(self):
        self.display._actions.run(menu.Effect('home'))
        self.shut_down()
        self.printer.reactor.run_callbacks()
        self.assertEqual(self.gcode.scripts, [])


class OldFirmwareTests(ShutdownCase):
    knob_firmware = False

    def test_no_config_command_and_no_reader(self):
        self.assertFalse([c for c in self.mcu.config_cmds if c.startswith('config_dwin_knob')])
        self.assertIsNone(self.display._knob_timer)

    def test_the_page_points_to_mainsail(self):
        mark = len(self.mcu.screen_bytes)
        self.shut_down()
        self.assertIn('FIRMWARE_RESTART from Mainsail', self.texts(mark))
        self.assertNotIn('Click to restart', self.texts(mark))


class NoClickPinShutdownTests(ShutdownCase):
    options = dict(encoder_pins='^PB12, ^PB15')

    def test_the_knob_reader_needs_both_the_encoder_and_the_click(self):
        self.assertFalse([c for c in self.mcu.config_cmds if c.startswith('config_dwin_knob')])
        self.assertIsNone(self.display._knob_timer)


class KnobChipTests(KnobCase):
    def test_a_knob_on_another_mcu_is_a_config_error(self):
        parser = load_klippy('kalico', 'pins.py').PrinterPins()
        parser.register_chip('mcu', self.mcu)
        parser.register_chip('other', object())
        self.pins.parse_pin = parser.parse_pin
        with self.assertRaises(ConfigError):
            self.display._setup_shutdown_knob(
                types.SimpleNamespace(error=ConfigError), ['^PB12', '^PB15', '^!other:PB14'])
