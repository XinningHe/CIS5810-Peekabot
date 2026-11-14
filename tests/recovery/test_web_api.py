"""REST boundary validation using real controller/planner and a fake clock."""

from fastapi.testclient import TestClient

from peekabot.recovery.controller import RecoveryController
from peekabot.web.app import create_app


def client(mode="simulation"):
    clock = [0.0]
    controller = RecoveryController(mode=mode, clock=lambda: clock[0])
    return TestClient(create_app(controller, run_clock=False)), controller, clock


def select(c):
    epoch = c.get("/api/v1/state").json()["epoch"]
    r = c.post("/api/v1/select", json={"epoch": epoch, "target_id": "selected"})
    assert r.status_code == 200
    return r.json()["epoch"]


def test_reset_schema_and_epoch_guards():
    c, controller, clock = client()
    old = c.get("/api/v1/state").json()["epoch"]
    assert c.get("/healthz").status_code == 200
    assert c.get("/openapi.json").status_code == 200
    assert c.post("/api/v1/reset", json={"resolution": 0}).status_code == 422
    assert c.get("/api/v1/state").json()["epoch"] == old
    epoch = select(c)
    assert epoch != old
    assert (
        c.post(
            "/api/v1/pose", json={"epoch": old, "position": {"x": 1, "y": 1}}
        ).status_code
        == 409
    )
    assert (
        c.post(
            "/api/v1/pose", json={"epoch": epoch, "position": {"x": 2, "y": 1.4}}
        ).status_code
        == 422
    )


def test_external_rest_to_planner_and_duplicate_ack():
    c, controller, clock = client("external")
    epoch = select(c)

    def evidence(i, present):
        return c.post(
            "/api/v1/observations",
            json={
                "epoch": epoch,
                "sequence": i,
                "source_id": "camera",
                "target_confirmed": present,
            },
        )

    for i in range(3):
        clock[0] = (i + 1) * 0.1
        assert evidence(i, True).status_code == 200
    assert c.get("/api/v1/state").json()["state"] == "TRACK"
    assert evidence(2, True).status_code == 409
    c.post("/api/v1/pose", json={"epoch": epoch, "position": {"x": 2, "y": 0.5}})
    clock[0] = 0.4
    evidence(3, False)
    clock[0] = 1
    controller.tick()
    state = c.get("/api/v1/state").json()
    assert state["state"] == "MOVE"
    ack = {
        "epoch": epoch,
        "plan_id": state["plan_id"],
        "waypoint_index": state["next_waypoint"],
    }
    assert c.post("/api/v1/waypoints/ack", json=ack).status_code == 200
    assert c.post("/api/v1/waypoints/ack", json=ack).status_code == 409


def test_get_is_read_only_and_strict_evidence():
    c, controller, clock = client("external")
    epoch = select(c)
    for _ in range(10):
        assert c.get("/api/v1/state").json()["state"] == "VERIFY"
    assert (
        c.post(
            "/api/v1/observations",
            json={
                "epoch": epoch,
                "sequence": 0,
                "source_id": "camera",
                "target_confirmed": "true",
            },
        ).status_code
        == 422
    )
    assert controller.last_sequence == -1
    for bad in (True, -1, 0.5):
        assert (
            c.post(
                "/api/v1/observations",
                json={
                    "epoch": epoch,
                    "sequence": bad,
                    "source_id": "camera",
                    "target_confirmed": True,
                },
            ).status_code
            == 422
        )


def test_lifecycle_clock_and_simulation_rejects_external():
    with TestClient(create_app()) as c:
        epoch = select(c)
        assert (
            c.post(
                "/api/v1/observations",
                json={
                    "epoch": epoch,
                    "sequence": 0,
                    "source_id": "camera",
                    "target_confirmed": True,
                },
            ).status_code
            == 409
        )
