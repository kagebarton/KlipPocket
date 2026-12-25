#!/usr/bin/env python3
"""The virtual screen in a browser: the DWIN screen's module from this checkout,
against a pretend printer.

    python3 docs/dev/pc-harness/dwin-screen/serve.py

then open http://localhost:8272. Needs Pillow. The module is read at the start:
restart this after changing it. The G-code the screen sends is printed here.
"""
import argparse
import http.server
import io
import logging
import os
import queue
import threading
import time

import panel
import pretend

HERE = os.path.dirname(os.path.abspath(__file__))
CARD = os.path.normpath(os.path.join(HERE, "../../../../firmware/dwin-set/DWIN_SET"))
KNOB_INPUTS = ("cw", "ccw", "press", "release")
SCENES = ("idle", "printing", "paused", "halted", "probe-fails")
# Long enough for a new klippy run to greet the screen, before a scene is set.
STARTUP_SECONDS = 1.5


class App:
    """The printer runs on the main thread, as klippy's reactor does. The web
    server's threads only queue inputs and hand out the last picture."""

    def __init__(self, card):
        self.panel = panel.Panel(card)
        self.inputs = queue.Queue()
        self.world = None
        self.started = time.monotonic()
        # (version, PNG), replaced whole so a server thread never sees half.
        self.picture = 0, b""
        self.error = ""
        self._seen = None

    def clock(self):
        return time.monotonic() - self.started

    def publish(self):
        """Make the panel's picture the one served, if it changed."""
        try:
            self.world.paint()
        except Exception as e:
            logging.exception("the painter refused what the screen was sent")
            self.error = "Painter: %s" % e
        seen = self.panel.image().tobytes()
        if seen != self._seen:
            self._seen = seen
            png = io.BytesIO()
            self.panel.image().save(png, "PNG")
            self.picture = self.picture[0] + 1, png.getvalue()

    def handle(self, name):
        if name == "cw":
            self.world.turn(1)
        elif name == "ccw":
            self.world.turn(-1)
        elif name == "press":
            self.world.press()
        elif name == "release":
            self.world.release()
        else:
            self.world.scene(name)

    def run(self):
        saved_variables, scene = {}, None
        while True:
            reactor = LiveReactor(self)
            reactor.now = self.clock()
            self.world = pretend.World(self.panel, saved_variables, reactor=reactor)
            try:
                if scene:
                    self.world.run(STARTUP_SECONDS)
                    self.world.scene(scene)
                reactor.run_until(reactor.NEVER)
            except pretend.Restart as restart:
                logging.info("pretend: klippy restarts")
                scene = restart.scene


class LiveReactor(pretend.Reactor):
    """Waits in real time, taking the knob and the scene buttons meanwhile."""

    def __init__(self, app):
        super().__init__()
        self.app = app

    def wait(self, until):
        self.app.publish()
        left = until - self.app.clock()
        if left > 0:
            try:
                name = self.app.inputs.get(timeout=left)
            except queue.Empty:
                pass
            else:
                # The time it came in: the encoder's acceleration goes by it.
                self.now = max(self.now, self.app.clock())
                self.app.handle(name)
                self.app.publish()
                # It may have set a timer due before `until`.
                return
        self.now = max(self.now, until)


class Handler(http.server.BaseHTTPRequestHandler):
    app = None

    def do_GET(self):
        if self.path == "/":
            with open(os.path.join(HERE, "page.html"), "rb") as f:
                self._reply("text/html; charset=utf-8", f.read())
        elif self.path == "/screen.png":
            version, png = self.app.picture
            self._reply("image/png", png, {
                "ETag": str(version), "Cache-Control": "no-store",
                "X-Panel-Error": self.app.error.encode("ascii", "replace").decode(),
            })
        else:
            self.send_error(404)

    def do_POST(self):
        name = self.path.removeprefix("/input/")
        if name not in KNOB_INPUTS + SCENES:
            self.send_error(404)
            return
        self.app.inputs.put(name)
        self.send_response(204)
        self.end_headers()

    def _reply(self, kind, body, headers=None):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        """The page asks for the picture ten times a second: no access log."""


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--port", type=int, default=8272)
    parser.add_argument(
        "--card", default=CARD, help="folder holding 0T5UIC1.HZK and 9.ICO (default: %(default)s)")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for patcher in pretend.info_patches():
        patcher.start()
    Handler.app = app = App(args.card)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    logging.info("virtual screen: http://localhost:%d", args.port)
    try:
        app.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
