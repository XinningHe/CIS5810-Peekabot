"""Live HTTP boundary tests; server and client share one process network."""
import json
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from peekabot.demo.server import DemoServer


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = DemoServer(("127.0.0.1", 0))
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.thread.join(timeout=2)
        self.server.server_close()

    def request(self, path, body=None, raw=None, content_type="application/json"):
        data = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        request = Request(self.base + path, data=data, headers={"Content-Type": content_type})
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, response.read()
        except HTTPError as exc:
            return exc.code, exc.read()

    def state(self):
        return json.loads(self.request("/api/v1/state")[1])

    def wait_for(self, expected):
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            state = self.state()
            if state["state"] == expected:
                return state
            time.sleep(.05)
        self.fail(f"Did not reach {expected}; last state was {state['state']}")

    def test_health_static_allowlist_and_docs(self):
        for path in ("/", "/docs", "/assets/ui.js", "/assets/style.css", "/healthz"):
            self.assertEqual(self.request(path)[0], 200)
        self.assertEqual(self.request("/../peekabot/state_machine/machine.py")[0], 404)

    def test_full_live_recovery(self):
        session = self.state()["epoch"]
        self.assertEqual(self.request("/api/v1/select", {"session": session})[0], 200)
        session = self.state()["epoch"]
        self.wait_for("TRACK")
        camera = self.state()["camera"]
        self.assertEqual(self.request("/api/v1/occlude", {"session": session})[0], 200)
        state = self.wait_for("MOVE")
        self.assertEqual(state["camera"], camera)
        self.assertIsNotNone(state["plan"]["selected"])
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = self.state()
            if state["state"] == "TRACK":
                break
            if state["state"] == "MOVE" and state["next_position"]:
                self.assertEqual(self.request("/api/v1/waypoints/ack", {"session": session})[0], 200)
            time.sleep(.15)
        self.assertEqual(state["state"], "TRACK")
        self.assertFalse(state["movement_enabled"])

    def test_old_session_commands_are_rejected(self):
        epoch = self.state()["epoch"]
        self.assertEqual(self.request("/api/v1/reset", {})[0], 200)
        self.assertEqual(self.request("/api/v1/select", {"session": epoch})[0], 409)

    def test_invalid_reset_preserves_current_session(self):
        epoch = self.state()["epoch"]
        self.assertEqual(self.request("/api/v1/reset", {"scene": {"width": 0}})[0], 422)
        self.assertEqual(self.state()["epoch"], epoch)

    def test_malformed_oversized_and_wrong_type_requests(self):
        self.assertEqual(self.request("/api/v1/reset", raw=b"{")[0], 422)
        self.assertEqual(self.request("/api/v1/reset", raw=b"[]")[0], 422)
        self.assertEqual(self.request("/api/v1/reset", raw=b"x" * 32769)[0], 413)
        self.assertEqual(self.request("/api/v1/reset", raw=b"{}", content_type="text/plain")[0], 415)

    def test_bad_pose_and_unknown_fields(self):
        session = self.state()["epoch"]
        body = {"session": session, "position": {"x": True, "y": .5}}
        self.assertEqual(self.request("/api/v1/pose", body)[0], 422)
        self.assertEqual(self.request("/api/v1/reset", {"scene": {"widht": 4}})[0], 422)

    def test_webcam_observations_and_stale_sequence(self):
        status, raw = self.request("/api/v1/reset", {"mode": "webcam"})
        self.assertEqual(status, 200)
        session = json.loads(raw)["epoch"]
        self.request("/api/v1/select", {"session": session})
        session = self.state()["epoch"]
        for sequence in range(3):
            body = {"session": session, "sequence": sequence, "target_confirmed": True}
            self.assertEqual(self.request("/api/v1/observations", body)[0], 200)
        self.assertEqual(self.state()["state"], "TRACK")
        self.assertEqual(self.request("/api/v1/observations", body)[0], 422)
        self.assertEqual(self.request("/api/v1/occlude", {"session": session})[0], 422)

    def test_reselection_invalidates_old_match_evidence(self):
        self.request("/api/v1/reset", {"mode": "webcam"})
        epoch = self.state()["epoch"]
        self.request("/api/v1/select", {"session": epoch})
        body = {"session": epoch, "sequence": 0, "target_confirmed": True}
        self.assertEqual(self.request("/api/v1/observations", body)[0], 409)


if __name__ == "__main__":
    unittest.main()
