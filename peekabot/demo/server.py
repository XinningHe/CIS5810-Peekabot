"""Dependency-free local REST service and static recovery UI.

Run: python -m peekabot.demo.server --host 127.0.0.1 --port 8000
The service owns one in-memory simulation, protected by one shared lock.
"""

import argparse
import json
import logging
from dataclasses import fields
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Event, RLock, Thread
from uuid import uuid4

from peekabot.recovery import Point, Rect, Scene
from .session import DemoSession

LOGGER = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
MAX_BODY_BYTES = 32_768


def scene_from_payload(payload: dict) -> Scene:
    """Input: supplied scene JSON. Output: validated immutable Scene.

    Reject unknown fields so configuration typos cannot silently change a demo.
    Missing camera defaults to the initially visible demonstration position.
    """
    if not isinstance(payload, dict):
        raise ValueError("scene must be a JSON object")
    allowed = {field.name for field in fields(Scene)}
    if set(payload) - allowed:
        raise ValueError("Unknown scene fields")
    values = dict(payload)
    for key in ("width", "height", "clearance", "resolution", "budget"):
        if key in values and type(values[key]) not in (int, float):
            raise ValueError(f"{key} must be numeric")
    values["camera"] = point_from_payload(values.get("camera", {"x": .6, "y": .5}))
    if "target" in values:
        values["target"] = point_from_payload(values["target"])
    if "obstacles" in values:
        if not isinstance(values["obstacles"], list):
            raise ValueError("obstacles must be a list")
        rectangles = []
        for item in values["obstacles"]:
            if not isinstance(item, dict) or set(item) != {"xmin", "ymin", "xmax", "ymax"}:
                raise ValueError("Each obstacle requires xmin, ymin, xmax, ymax")
            if any(type(value) not in (int, float) for value in item.values()):
                raise ValueError("Obstacle coordinates must be numeric")
            rectangles.append(Rect(**item))
        values["obstacles"] = tuple(rectangles)
    return Scene(**values)


def point_from_payload(payload: dict) -> Point:
    """Input: exactly x/y numeric coordinates. Output: finite world Point."""
    if not isinstance(payload, dict) or set(payload) != {"x", "y"}:
        raise ValueError("Position requires exactly x and y")
    if any(type(value) not in (int, float) for value in payload.values()):
        raise ValueError("Position coordinates must be numeric")
    return Point(**payload)


class DemoApplication:
    """Serialize the simulation and attach session IDs and snapshot revisions.

    Inputs: validated commands or scheduled advance calls.
    Outputs: JSON snapshots. A global revision orders responses across resets.
    """
    def __init__(self):
        self.lock = RLock()
        self.session = DemoSession()
        self.epoch = str(uuid4())
        self.revision = 0
        self.error = None

    def snapshot(self) -> dict:
        """Read state without manufacturing target evidence."""
        with self.lock:
            return {**self.session.snapshot(), "epoch": self.epoch,
                    "revision": self.revision, "service_error": self.error}

    def advance(self) -> None:
        """Apply one scheduled synthetic observation; retain diagnostics."""
        with self.lock:
            try:
                self.session.advance()
                self.error = None
            except Exception as exc:
                # Preserve a visible failure and log the traceback for debugging.
                LOGGER.exception("Simulation update failed")
                self.error = str(exc)
            self.revision += 1

    def command(self, path: str, body: dict) -> dict:
        """Apply one validated command atomically; reject old-session actions.

        Reset validates a replacement before changing the current session.
        Other commands require the epoch returned by GET /api/v1/state.
        """
        with self.lock:
            if path == "/api/v1/reset":
                if set(body) - {"scene", "mode"}:
                    raise ValueError("Reset accepts optional scene and mode")
                replacement = DemoSession(
                    scene_from_payload(body["scene"]) if "scene" in body else None,
                    mode=body.get("mode", "simulation"),
                )
                self.session = replacement
                self.epoch = str(uuid4())
                self.error = None
            else:
                if body.get("session") != self.epoch:
                    raise LookupError("Old or missing session; refresh the UI")
                allowed = (
                    {"session", "position"} if path == "/api/v1/pose" else
                    {"session", "sequence", "target_confirmed"} if path == "/api/v1/observations" else
                    {"session"}
                )
                if set(body) - allowed:
                    raise ValueError("Unknown command fields")
                if path == "/api/v1/select":
                    self.session.select()
                    # New reference selection invalidates any old in-flight match.
                    self.epoch = str(uuid4())
                elif path == "/api/v1/occlude":
                    self.session.occlude()
                elif path == "/api/v1/pose":
                    self.session.set_pose(point_from_payload(body.get("position")))
                elif path == "/api/v1/waypoints/ack":
                    self.session.acknowledge()
                elif path == "/api/v1/observations":
                    self.session.observe(body.get("target_confirmed"), body.get("sequence"))
                else:
                    raise KeyError("Unknown command")
            self.revision += 1
            return self.snapshot()


class DemoHandler(BaseHTTPRequestHandler):
    """Translate HTTP requests into the application interface.

    GET reads state. POST accepts bounded JSON commands. Static paths are an
    explicit allowlist; the handler never serves arbitrary repository files.
    """
    def do_GET(self):
        """Serve the browser UI, API reference, health or a state snapshot."""
        if self.path == "/api/v1/state":
            self._json(200, self.server.application.snapshot())
        elif self.path == "/healthz":
            error = self.server.application.snapshot()["service_error"]
            self._json(503 if error else 200, {"status": "error" if error else "ok"})
        else:
            routes = {
                "/": ("index.html", "text/html"),
                "/docs": ("api.html", "text/html"),
                "/assets/ui.js": ("ui.js", "text/javascript"),
                "/assets/tracker.js": ("tracker.js", "text/javascript"),
                "/assets/style.css": ("style.css", "text/css"),
            }
            if self.path not in routes:
                self._json(404, {"detail": "Unknown endpoint"})
                return
            name, mime = routes[self.path]
            self._send(200, (STATIC / name).read_bytes(), mime + "; charset=utf-8")

    def do_POST(self):
        """Parse one JSON command; respond with snapshot or actionable error."""
        routes = {"/api/v1/reset", "/api/v1/select", "/api/v1/occlude",
                  "/api/v1/pose", "/api/v1/waypoints/ack", "/api/v1/observations"}
        if self.path not in routes:
            self._json(404, {"detail": "Unknown endpoint"})
            return
        try:
            content_type = self.headers.get("Content-Type", "").split(";")[0]
            if content_type != "application/json":
                self._json(415, {"detail": "Content-Type must be application/json"})
                return
            size = int(self.headers.get("Content-Length", "0"))
            if size < 0 or size > MAX_BODY_BYTES:
                self._json(413, {"detail": "JSON body exceeds 32 KiB"})
                return
            body = json.loads(self.rfile.read(size) or b"{}")
            if not isinstance(body, dict):
                raise ValueError("Body must be a JSON object")
            self._json(200, self.server.application.command(self.path, body))
        except LookupError as exc:
            self._json(409, {"detail": str(exc)})
        except (ValueError, TypeError, UnicodeDecodeError) as exc:
            self._json(422, {"detail": str(exc)})

    def _json(self, status: int, payload: dict) -> None:
        """Output a JSON response; forbid nonfinite numbers in snapshots."""
        self._send(status, json.dumps(payload, allow_nan=False).encode(), "application/json")

    def _send(self, status: int, data: bytes, mime: str) -> None:
        """Write deterministic lengths and disable stale browser caches."""
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, format, *args):
        """Suppress routine poll noise; preserve command and error logs."""
        if self.path != "/api/v1/state":
            LOGGER.info(format, *args)


class DemoServer(ThreadingHTTPServer):
    """Own the application and its 10 Hz synthetic-observation worker."""
    daemon_threads = True
    def __init__(self, address):
        self.application = DemoApplication()
        self.stop_updates = Event()
        self.update_thread = None
        super().__init__(address, DemoHandler)

    def serve_forever(self, poll_interval=.1):
        """Start periodic updates independently of UI polling."""
        def update():
            while not self.stop_updates.wait(.1):
                self.application.advance()
        self.update_thread = Thread(target=update, daemon=True)
        self.update_thread.start()
        try:
            super().serve_forever(poll_interval)
        finally:
            self.stop_updates.set()

    def server_close(self):
        """Stop the observation worker and release the listening socket."""
        self.stop_updates.set()
        if self.update_thread:
            self.update_thread.join(timeout=2)
        super().server_close()


def main() -> None:
    """Parse host/port arguments and start one local simulation service."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    with DemoServer((args.host, args.port)) as server:
        print(f"Recovery UI: http://{args.host}:{server.server_port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    main()
