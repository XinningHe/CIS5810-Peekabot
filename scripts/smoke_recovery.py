"""Smoke-test an already running local or Docker recovery service."""
import argparse
import json
import time
from urllib.request import Request, urlopen


def run(base: str) -> None:
    """Reset simulation and verify an HTTP loss/recovery cycle (mutates demo)."""
    def request(path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        with urlopen(Request(base + path, data=data, headers={"Content-Type": "application/json"}), timeout=3) as response:
            return json.load(response)

    def wait(expected):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            state = request("/api/v1/state")
            if state["state"] == expected:
                return state
            time.sleep(.1)
        raise RuntimeError(f"Expected {expected}, got {state['state']}")

    state = request("/api/v1/reset", {})
    body = {"session": state["epoch"]}
    selected = request("/api/v1/select", body)
    body = {"session": selected["epoch"]}
    wait("TRACK")
    request("/api/v1/occlude", body)
    state = wait("MOVE")
    assert state["plan"]["selected"] is not None
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        state = request("/api/v1/state")
        if state["state"] == "TRACK":
            assert not state["movement_enabled"]
            print("PASS: TRACK → loss → MOVE route → VERIFY → TRACK")
            return
        if state["state"] == "MOVE" and state["next_position"]:
            request("/api/v1/waypoints/ack", body)
        time.sleep(.2)
    raise RuntimeError("Recovery did not finish")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    run(parser.parse_args().url.rstrip("/"))
