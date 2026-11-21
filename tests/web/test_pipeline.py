"""Synthetic source/backend tests of real session, predictor, supervisor and REST.

The injected runtime emits constructed observations and uses the upstream
FakeIdentityBackend. These tests validate wiring/lifecycle, not ReID accuracy.
No fake runtime can be selected through the production HTTP interface.
"""

import json
import os
import time
from pathlib import Path
from queue import Empty, Queue
from threading import Event
from types import SimpleNamespace

import numpy as np
import pytest
from fastapi.testclient import TestClient

pytest.importorskip("cv2")

from peekabot.detector import DetectorStatus
from peekabot.identity import (
    FakeIdentityBackend,
    IdentityConfig,
    IdentityVerifier,
    RuntimeSettings,
)
from peekabot.recovery import Point, Scene
from peekabot.web.app import create_app
from peekabot.web.pipeline import PipelineConfig, PipelineSession


class SyntheticRuntime:
    """Deliberately synthetic acquisition/embedding fixture for repeatable tests."""

    def __init__(self, config):
        """Expose the same resource contract as real inference without model downloads."""
        self.verifier = IdentityVerifier(
            IdentityConfig(runtime=RuntimeSettings(stale_after_s_from_capture=10)),
            FakeIdentityBackend(),
        )
        self.metadata = {
            "test_fixture": "synthetic",
            "identity_backend": "fake-mean-rgb",
        }
        self.fps = 10.0
        self.frames = Queue()
        self.color = (0, 0, 255)  # BGR red; RGB crops feed the actual verifier.
        self.track_id = 1
        self.observed = True
        self.status = DetectorStatus.OK
        self.closed = False

    def read(self):
        """Pace frames to leave a bounded UI selection window; allow explicit EOF."""
        try:
            return self.frames.get(timeout=0.1)
        except Empty:
            return np.full((160, 240, 3), self.color, dtype=np.uint8)

    def observations(self, frame):
        """Construct current contracts; do not pretend they came from a detector."""
        track = dict(
            track_id=self.track_id,
            detection_id=f"test:{frame.frame_id}",
            frame_id=frame.frame_id,
            t_capture_ns=frame.t_capture_ns,
            bbox_xyxy=(20, 20, 100, 140),
            center=(60, 80),
            score=0.95,
            observed=True,
        )
        return SimpleNamespace(status=self.status), [track] if self.observed else []

    def close(self):
        """Track resource release and close the fake embedding backend."""
        self.closed = True
        self.verifier.close()


def wait_for(read, predicate, timeout=4):
    """Bound waits by observable state, not guesses about worker scheduling."""
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        state = read()
        if predicate(state):
            return state
        time.sleep(0.01)
    raise AssertionError(f"Timed out waiting for pipeline state: {state}")


@pytest.fixture
def setup(tmp_path):
    runtimes = []

    def factory(config):
        """Retain each synthetic instance so tests can inspect cleanup and inputs."""
        runtime = SyntheticRuntime(config)
        runtimes.append(runtime)
        return runtime

    session = PipelineSession(factory, tmp_path)
    with TestClient(create_app(pipeline=session)) as client:
        yield client, session, runtimes


def read(client):
    """Read the same snapshot the browser polls."""
    return client.get("/api/v1/state").json()


def start(client, **options):
    """Start a guarded source and wait until an encoded frame is available."""
    response = client.post(
        "/api/v1/pipeline/start", json={"epoch": read(client)["epoch"], **options}
    )
    assert response.status_code == 200, response.text
    return wait_for(
        lambda: read(client), lambda s: bool(s.get("pipeline", {}).get("frame_token"))
    )


def tokens(state):
    """Current run and target-selection generation for a pipeline mutation."""
    return {"epoch": state["epoch"], "run_id": state["pipeline"]["run_id"]}


def enroll(client, state):
    """Select exactly the observed track on the metadata-matched image."""
    return client.post(
        "/api/v1/pipeline/enroll",
        json={
            **tokens(state),
            "frame_token": state["pipeline"]["frame_token"],
            "track_id": 1,
        },
    )


def test_browser_identity_prediction_map_and_shared_log(setup):
    client, session, runtimes = setup
    state = start(client, stationary=True)
    scene = state["scene"]
    info = state["pipeline"]
    frame = client.get(
        f"/api/v1/pipeline/frames/{info['frame_token']}.jpg",
        params={"run_id": info["run_id"]},
    )
    assert frame.status_code == 200 and frame.content.startswith(b"\xff\xd8")
    assert frame.headers["cache-control"] == "no-store"
    selected = enroll(client, state)
    assert selected.status_code == 200, selected.text
    selected = selected.json()
    assert selected["state"] == "VERIFY" and selected["epoch"] != state["epoch"]
    reference = selected["pipeline"]["reference_token"]
    assert (
        client.get(
            f"/api/v1/pipeline/reference/{reference}.jpg",
            params={"run_id": info["run_id"]},
        ).status_code
        == 200
    )
    tracked = wait_for(lambda: read(client), lambda s: s["state"] == "TRACK")
    assert tracked["pipeline"]["identity"]["status"] == "MATCH"
    assert (
        tracked["pipeline"]["prediction"]["coordinate_frame"] == "original_image_pixels"
    )
    assert tracked["pipeline"]["prediction"]["value"] is not None
    assert tracked["scene"] == scene
    runtimes[0].observed = False
    moving = wait_for(lambda: read(client), lambda s: s["state"] == "MOVE")
    assert moving["plan"] is not None and moving["scene"] == scene
    assert moving["pipeline"]["identity"]["unknown_reason"] == "NO_CANDIDATES"
    assert (
        client.post(
            "/api/v1/waypoints/ack",
            json={
                "epoch": moving["epoch"],
                "plan_id": moving["plan_id"],
                "waypoint_index": moving["next_waypoint"],
            },
        ).status_code
        == 200
    )
    assert not read(client)["pipeline"]["stationary"]
    downloaded = client.get(
        "/api/v1/pipeline/episode", params={"run_id": info["run_id"]}
    )
    events = [json.loads(line) for line in downloaded.text.splitlines()]
    kinds = {e["kind"] for e in events}
    assert {
        "capture",
        "identity",
        "prediction",
        "operator_action",
        "plan",
        "supervisor_transition",
    } <= kinds
    assert len({e["episode_id"] for e in events}) == 1
    assert not {"outcome", "ground_truth", "annotation"} & kinds


def test_guards_clear_stop_restart_and_simulation(setup):
    client, session, runtimes = setup
    state = start(client, motion_policy="baseline")
    assert state["pipeline"]["motion_policy"] == "baseline"
    original = tokens(state)
    assert (
        client.post(
            "/api/v1/pipeline/start", json={"epoch": state["epoch"]}
        ).status_code
        == 409
    )
    assert client.post("/api/v1/reset", json={"mode": "simulation"}).status_code == 409
    assert (
        client.post("/api/v1/select", json={"epoch": state["epoch"]}).status_code == 409
    )
    assert (
        client.post(
            "/api/v1/observations",
            json={
                "epoch": state["epoch"],
                "target_confirmed": True,
                "sequence": 0,
                "source_id": "injected",
            },
        ).status_code
        == 409
    )
    bad = {**original, "frame_token": "expired", "track_id": 1}
    assert client.post("/api/v1/pipeline/enroll", json=bad).status_code == 409
    bad["frame_token"] = state["pipeline"]["frame_token"]
    bad["track_id"] = 77
    assert client.post("/api/v1/pipeline/enroll", json=bad).status_code == 409
    selected = enroll(client, state).json()
    assert client.post("/api/v1/pipeline/clear", json=original).status_code == 409
    reference = selected["pipeline"]["reference_token"]
    cleared = client.post("/api/v1/pipeline/clear", json=tokens(selected)).json()
    assert cleared["target_id"] is None and cleared["state"] == "IDLE"
    assert session.motion.policy == "baseline"
    assert cleared["pipeline"]["prediction"] is None
    assert (
        client.get(
            f"/api/v1/pipeline/reference/{reference}.jpg",
            params={"run_id": original["run_id"]},
        ).status_code
        == 404
    )
    stopped = client.post("/api/v1/pipeline/stop", json=tokens(cleared)).json()
    assert stopped["pipeline"]["status"] == "stopped" and runtimes[0].closed
    assert not stopped["movement_allowed"] and not stopped["ack_allowed"]
    assert (
        client.post(
            "/api/v1/pipeline/stationary", json={**tokens(stopped), "stationary": True}
        ).status_code
        == 409
    )
    again = start(client)
    assert again["pipeline"]["run_id"] != original["run_id"]
    assert client.post("/api/v1/pipeline/stop", json=original).status_code == 409
    client.post("/api/v1/pipeline/stop", json=tokens(again))
    sim = client.post("/api/v1/reset", json={"mode": "simulation"}).json()
    assert "pipeline" not in sim and sim["mode"] == "simulation"


def test_selection_age_and_stationarity_are_enforced(setup):
    client, session, runtimes = setup
    state = start(client)
    session.selection_ttl = -1  # Explicitly expire every cached frame.
    assert enroll(client, state).status_code == 409
    assert read(client)["target_id"] is None
    changed = client.post(
        "/api/v1/pipeline/stationary", json={**tokens(state), "stationary": True}
    )
    assert changed.status_code == 200 and changed.json()["pipeline"]["stationary"]
    state = client.post(
        "/api/v1/pose", json={"epoch": state["epoch"], "position": {"x": 1.0, "y": 0.5}}
    ).json()
    assert not state["pipeline"]["stationary"]
    assert state["scene"]["target"] == {"x": 2.0, "y": 2.4}


def test_failure_eof_and_shutdown_cleanup(tmp_path):
    def broken(config):
        """Simulate a missing production dependency, never pretend to run."""
        raise ModuleNotFoundError("required model dependency missing")

    session = PipelineSession(broken, tmp_path)
    session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5))))
    failed = wait_for(session.snapshot, lambda s: s["pipeline"]["status"] == "error")
    assert "ModuleNotFoundError" in failed["pipeline"]["error"]
    assert not failed["ack_allowed"] and session.log.file.closed

    runtime = SyntheticRuntime(None)
    runtime.frames.put(None)
    session = PipelineSession(lambda config: runtime, tmp_path)
    session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5)), source="video"))
    ended = wait_for(session.snapshot, lambda s: s["pipeline"]["status"] == "ended")
    assert ended["pipeline"]["frame_token"] is None and runtime.closed
    assert not ended["movement_allowed"]


def test_recorded_timebase_and_camera_read_failure_are_distinct(tmp_path):
    """Synthetic replay uses media time without faking acquisition freshness."""
    runtime = SyntheticRuntime(None)
    session = PipelineSession(lambda config: runtime, tmp_path)
    try:
        session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5)), source="video"))
        state = wait_for(
            session.snapshot, lambda s: s["pipeline"].get("frame_id", -1) >= 2
        )
        info = state["pipeline"]
        assert info["prediction"]["motion_t_ns"] == round(
            info["frame_id"] / runtime.fps * 1e9
        )
        assert info["t_capture_ns"] != info["prediction"]["motion_t_ns"]
        assert len(session._frames) <= 8
    finally:
        session.stop()

    failed_camera = SyntheticRuntime(None)
    failed_camera.frames.put(None)
    session = PipelineSession(lambda config: failed_camera, tmp_path)
    session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5)), source="webcam"))
    failed = wait_for(session.snapshot, lambda s: s["pipeline"]["status"] == "error")
    session.stop()
    assert "Camera stopped providing frames" in failed["pipeline"]["error"]
    assert failed_camera.closed and not failed["ack_allowed"]


def test_blocked_initialization_stays_stopping_and_prevents_double_open(tmp_path):
    gate = Event()
    runtime = SyntheticRuntime(None)

    def slow(config):
        """Hold startup until the test releases it, modeling slow model loading."""
        gate.wait(3)
        return runtime

    session = PipelineSession(slow, tmp_path)
    session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5))))
    state = session.stop(timeout=0.01)
    assert state["pipeline"]["status"] == "stopping"
    with pytest.raises(ValueError, match="owns the camera"):
        session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5))))
    gate.set()
    wait_for(session.snapshot, lambda s: s["pipeline"]["status"] == "stopped")
    assert runtime.closed


def test_lifespan_releases_active_worker(tmp_path):
    runtime = SyntheticRuntime(None)
    session = PipelineSession(lambda config: runtime, tmp_path)
    with TestClient(create_app(pipeline=session)) as client:
        start(client)
    assert runtime.closed and not session.alive


def test_input_types_and_resource_run_guards(setup):
    client, session, runtimes = setup
    epoch = read(client)["epoch"]
    for invalid in (
        {"camera": True},
        {"camera": -1},
        {"stationary": "true"},
        {"device": "fake"},
    ):
        assert (
            client.post(
                "/api/v1/pipeline/start", json={"epoch": epoch, **invalid}
            ).status_code
            == 422
        )
    state = start(client)
    token = state["pipeline"]["frame_token"]
    assert (
        client.get(
            f"/api/v1/pipeline/frames/{token}.jpg", params={"run_id": "old-run"}
        ).status_code
        == 409
    )


def test_calibration_obstacle_api_keeps_supplied_planner_target(setup, tmp_path):
    client, session, runtimes = setup
    state = start(client, stationary=True)
    assert not state["pipeline"]["spatial"]["available"]
    points = [
        [0.0, 0.0, 0.0, 0.0],
        [240.0, 0.0, 4.0, 0.0],
        [240.0, 160.0, 4.0, 4.0],
        [0.0, 160.0, 0.0, 4.0],
    ]
    response = client.post(
        "/api/v1/pipeline/floor",
        json={
            **tokens(state),
            "points": points,
            "image_size": [240, 160],
            "camera_origin": [2.0, 0.0],
        },
    )
    assert response.status_code == 200, response.text
    state = response.json()
    cal = state["pipeline"]["spatial"]["calibration"]["id"]
    marked = client.post(
        "/api/v1/pipeline/obstacle",
        json={
            **tokens(state),
            "calibration_id": cal,
            "pixels": [[120.0, 40.0]],
            "measurement_id": "test-base",
        },
    )
    assert marked.status_code == 200, marked.text
    value = marked.json()
    assert value["pipeline"]["spatial"]["obstacle"][
        "horizontal_range_m"
    ] == pytest.approx(1.0)
    assert value["scene"]["target"] == {"x": 2.0, "y": 2.4}
    from peekabot_metrics_toolkit.scene_metrics import score_scene

    truth = tmp_path / "independent-tape.json"
    truth.write_text(
        json.dumps(
            dict(
                schema="peekabot-scene-truth/1",
                episode_id=state["pipeline"]["episode_id"],
                annotator="synthetic test",
                independent_source="independent known geometry fixture",
                measurements=[
                    dict(
                        measurement_id="test-base",
                        calibration_id=cal,
                        horizontal_range_m=1.0,
                    )
                ],
            )
        )
    )
    with session._control:
        rows, summary = score_scene(session.log.path, truth)
    assert len(rows) == 1 and summary["range_mae_m"] == pytest.approx(0)
    assert (
        client.post(
            "/api/v1/pipeline/floor",
            json={
                **tokens(state),
                "points": points,
                "image_size": [100, 100],
                "camera_origin": [2.0, 0.0],
            },
        ).status_code
        == 409
    )
    moved = client.post(
        "/api/v1/pipeline/stationary", json={**tokens(state), "stationary": False}
    ).json()
    assert not moved["pipeline"]["spatial"]["available"]
    assert (
        client.get("/api/v1/pipeline/episode", params={"run_id": "old-run"}).status_code
        == 409
    )


def test_busy_detection_does_not_block_status_or_stop(tmp_path):
    entered, release = Event(), Event()

    class BusyRuntime(SyntheticRuntime):
        """Hold a detector call to exercise the worker/control-lock boundary."""

        def observations(self, frame):
            """Detection work deliberately waits outside the session control lock."""
            entered.set()
            release.wait(3)
            return super().observations(frame)

    runtime = BusyRuntime(None)
    session = PipelineSession(lambda config: runtime, tmp_path)
    try:
        session.start(PipelineConfig(Scene(camera=Point(0.6, 0.5))))
        assert entered.wait(2)
        assert session.snapshot()["pipeline"]["status"] == "running"
        stopped = session.stop(timeout=0.01)
        assert stopped["pipeline"]["status"] == "stopping"
        assert not stopped["ack_allowed"]
    finally:
        release.set()
        session.stop()
    assert runtime.closed


def test_rebinding_and_mismatch_use_actual_verifier_decisions(setup):
    client, session, runtimes = setup
    state = start(client, stationary=True)
    assert enroll(client, state).status_code == 200
    wait_for(lambda: read(client), lambda s: s["state"] == "TRACK")
    runtimes[0].color = (0, 255, 0)
    mismatched = wait_for(
        lambda: read(client),
        lambda s: s["pipeline"].get("identity", {}).get("status") == "MISMATCH",
    )
    assert mismatched["state"] != "TRACK"
    # Matching appearances with a changed ID cannot enter history before the
    # real verifier's consecutive rebinding policy approves the new binding.
    runtimes[0].track_id = 7
    runtimes[0].color = (0, 0, 255)
    rebound = wait_for(
        lambda: read(client),
        lambda s: s["pipeline"].get("identity", {}).get("bound_track_id") == 7,
    )
    assert rebound["pipeline"]["identity"]["bound_track_id"] == 7
    assert session.identity.memory.track_id == 7
    # JPEG publication is slower than raw observations; the one-frame approval
    # event must remain in the shared log even if that exact frame was not drawn.
    with session._control:
        events = [
            json.loads(line) for line in session.log.path.read_text().splitlines()
        ]
    assert any(
        e["kind"] == "identity" and e["payload"]["evidence"]["rebind_approved"]
        for e in events
    )


@pytest.mark.skipif(
    os.environ.get("PEEKABOT_BROWSER_TESTS") != "1",
    reason="Opt-in real Chromium test; requires Playwright browser installation",
)
def test_real_browser_pipeline(tmp_path):
    """Actual Chromium/HTTP/rendering with an explicitly synthetic runtime."""
    import socket
    from threading import Thread

    import uvicorn
    from playwright.sync_api import sync_playwright

    session = PipelineSession(SyntheticRuntime, tmp_path)
    server = uvicorn.Server(
        uvicorn.Config(create_app(pipeline=session), log_level="error")
    )
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    port = sock.getsockname()[1]
    thread = Thread(target=lambda: server.run(sockets=[sock]), daemon=True)
    thread.start()
    try:
        wait_for(lambda: server.started, bool)
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(headless=True)
            try:
                page = browser.new_page(viewport={"width": 1440, "height": 1200})
                errors = []
                page.on("pageerror", lambda exc: errors.append(str(exc)))
                page.goto(f"http://127.0.0.1:{port}")
                page.locator("#pipeline-start").click()
                page.wait_for_function(
                    "document.querySelector('#pipeline-status').textContent === 'RUNNING'"
                )
                video = page.locator("#video")
                video.wait_for(state="visible")
                size = video.bounding_box()
                video.click(
                    position={
                        "x": size["width"] * 60 / 240,
                        "y": size["height"] * 80 / 160,
                    }
                )
                page.wait_for_function(
                    "document.querySelector('#state').textContent === 'TRACK'"
                )
                page.locator("#reference").wait_for(state="visible")
                page.wait_for_function(
                    "document.querySelector('#reference').naturalWidth > 0"
                )
                page.locator("#camera-stationary").click()
                page.wait_for_function(
                    "document.querySelector('#prediction-summary').textContent.includes('px/s')"
                )
                assert (
                    "Selected person enrolled"
                    in page.locator("#target-summary").inner_text()
                )
                assert "unavailable" in page.locator("#spatial-summary").text_content()
                assert not page.locator("#advanced-floor").evaluate("el => el.open")
                assert page.locator("#floor-points").is_hidden()
                assert page.locator("#depth-enable").is_visible()
                page.locator("#advanced-floor > summary").click()
                page.locator("#floor-calibration-settings > summary").click()
                page.locator("#collect-floor").click()
                page.locator("#advanced-floor > summary").click()
                assert page.locator("#floor-points").is_hidden()
                with page.expect_response("**/api/v1/pipeline/enroll") as response:
                    video.click(position={"x": size["width"] * 60 / 240,
                                          "y": size["height"] * 80 / 160})
                assert response.value.status == 200
                page.locator("#advanced-floor > summary").click()
                page.locator("#floor-points").fill(
                    "[[0,0,0,0],[240,0,4,0],[240,160,4,4],[0,160,0,4]]"
                )
                page.locator("#floor-origin").fill("[2,0]")
                page.locator("#apply-floor").click()
                page.wait_for_function(
                    "document.querySelector('#spatial-status').textContent === 'CALIBRATED FLOOR'"
                )
                page.locator("#collect-base").click()
                video.click(position={"x": size["width"] / 2, "y": size["height"] / 4})
                page.locator("#measurement-id").fill("synthetic-held-out")
                page.locator("#save-base").click()
                page.wait_for_function(
                    "document.querySelector('#obstacle-summary').textContent.includes('synthetic-held-out')"
                )
                # Browser pointer coordinates are quantized to CSS pixels.
                value = session.spatial.obstacle["horizontal_range_m"]
                assert value == pytest.approx(1, abs=0.02)
                assert (
                    f"{value:.3f} m" in page.locator("#obstacle-summary").inner_text()
                )
                assert (
                    "No hidden-person range claim"
                    in page.locator("#spatial-hypothesis").inner_text()
                )
                Path("validation").mkdir(exist_ok=True)
                page.screenshot(path="validation/browser-pipeline.png", full_page=True)
                page.locator("#camera-moving").click()
                page.wait_for_function(
                    "document.querySelector('#stationary-summary').textContent.includes('disabled')"
                )
                assert "unavailable" in page.locator("#spatial-summary").inner_text()
                assert page.locator("#floor-view").is_hidden()
                page.locator("#pipeline-clear").click()
                page.wait_for_function(
                    "document.querySelector('#state').textContent === 'IDLE'"
                )
                page.locator("#reference").wait_for(state="hidden")
                page.locator("#pipeline-stop").click()
                page.wait_for_function(
                    "document.querySelector('#pipeline-status').textContent === 'STOPPED'"
                )
                page.locator("#reset").click()
                page.wait_for_function(
                    "document.querySelector('#pipeline-status').textContent === 'NOT STARTED'"
                )
                assert not errors, errors
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(8)
        session.stop()
        sock.close()
