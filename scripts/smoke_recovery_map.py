"""Live REST smoke test; intentionally resets the single active session."""

import json
import sys
import time
from urllib.request import Request, urlopen


def call(base: str, route: str, body: dict | None = None) -> dict:
    """Input: service URL/route/optional JSON. Output: successful parsed body."""
    request = Request(
        base + route,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def wait(base: str, expected: str, seconds: float = 4) -> dict:
    """Wait for expected state with a bounded deadline; assert on timeout."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        s = call(base, "/api/v1/state")
        if s["state"] == expected:
            return s
        time.sleep(0.1)
    raise AssertionError(f"Expected {expected}; received {s['state']}")


def main() -> None:
    """Input: optional base URL. Output: assertion for complete recovery loop."""
    base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8000"
    assert call(base, "/healthz")["status"] == "ok"
    s = call(base, "/api/v1/reset", {"mode": "simulation"})
    s = call(base, "/api/v1/select", {"epoch": s["epoch"], "target_id": "smoke-target"})
    s = wait(base, "TRACK")
    call(base, "/api/v1/pose", {"epoch": s["epoch"], "position": {"x": 2, "y": 0.5}})
    s = wait(base, "MOVE")
    assert s["plan"]["selected"]["cost"] <= s["scene"]["budget"]
    for _ in range(40):
        if s["state"] == "TRACK":
            break
        if s["ack_allowed"]:
            call(
                base,
                "/api/v1/waypoints/ack",
                {
                    "epoch": s["epoch"],
                    "plan_id": s["plan_id"],
                    "waypoint_index": s["next_waypoint"],
                },
            )
        time.sleep(0.15)
        s = call(base, "/api/v1/state")
    assert s["state"] == "TRACK", s
    print(
        "PASS: live HTTP selection -> tracking -> loss -> path -> movement -> recovery"
    )


if __name__ == "__main__":
    main()
