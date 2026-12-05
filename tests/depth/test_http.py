"""Actual session/API with injected depth, never physical-accuracy evidence."""

import os
import time
from threading import Event

import numpy as np
import pytest
from fastapi.testclient import TestClient

from peekabot.depth.contracts import DepthResult
from peekabot.web.app import create_app
from peekabot.web.pipeline import PipelineSession
from tests.web.test_pipeline import SyntheticRuntime, tokens, wait_for


def test_depth_without_enrollment_capture_continues_and_guards(tmp_path):
    gate = Event()
    entered = Event()

    class Slow:
        def infer(self, f, c):
            entered.set()
            gate.wait(2)
            return DepthResult(
                f,
                np.full(f.rgb.shape[:2], 2),
                np.ones(f.rgb.shape[:2], bool),
                time.perf_counter_ns(),
                "injected",
                "injected",
                None,
                "cpu",
            )

    session = PipelineSession(SyntheticRuntime, tmp_path, depth_factory=Slow)
    with TestClient(create_app(pipeline=session)) as client:

        def read():
            return client.get("/api/v1/state").json()

        client.post("/api/v1/pipeline/start", json={"epoch": read()["epoch"]}).json()
        state = wait_for(read, lambda s: bool(s["pipeline"].get("frame_token")))
        assert not state["target_id"] and not state["pipeline"]["stationary"]
        response = client.post(
            "/api/v1/pipeline/depth", json={**tokens(state), "enabled": True}
        )
        assert response.status_code == 200, response.text
        assert entered.wait(2)
        old = read()["pipeline"]["frame_id"]
        # Model is blocked, but capture and identity observations advance.
        state = wait_for(read, lambda s: s["pipeline"]["frame_id"] > old)
        response = client.post(
            "/api/v1/pipeline/depth/select",
            json={
                **tokens(state),
                "frame_token": state["pipeline"]["frame_token"],
                "pixel": [120.0, 80.0],
            },
        )
        assert response.status_code == 200, response.text
        gate.set()
        state = wait_for(read, lambda s: bool(s["pipeline"]["depth"]["measurement"]))
        d = state["pipeline"]["depth"]["measurement"]
        assert d["forward_depth_m"] == 2 and d["range_m"] is None
        assert not state["target_id"] and not state["pipeline"]["stationary"]
        image = client.get(
            "/api/v1/pipeline/depth/frame.jpg",
            params={
                "run_id": state["pipeline"]["run_id"],
                "frame_id": d["frame_id"],
                "selection_id": d["selection_id"],
            },
        )
        # Exact result may have been replaced; a substitute image is never served.
        assert image.status_code in (200, 409)
        if image.status_code == 200:
            assert image.content.startswith(b"\xff\xd8")
        assert (
            client.post(
                "/api/v1/pipeline/depth/select",
                json={**tokens(state), "frame_token": "expired", "pixel": [10.0, 10.0]},
            ).status_code
            == 409
        )
        stopped = client.post("/api/v1/pipeline/stop", json=tokens(state))
        assert stopped.status_code == 200
        assert not stopped.json()["pipeline"]["depth"].get("measurement")
        again = client.post(
            "/api/v1/pipeline/start", json={"epoch": stopped.json()["epoch"]}
        ).json()
        again = wait_for(read, lambda s: bool(s["pipeline"].get("frame_token")))
        assert again["pipeline"].get("depth") is None
        assert (
            client.post(
                "/api/v1/pipeline/depth/select",
                json={
                    **tokens(state),
                    "frame_token": state["pipeline"]["frame_token"],
                    "pixel": [10.0, 10.0],
                },
            ).status_code
            == 409
        )


@pytest.mark.skipif(
    os.environ.get("PEEKABOT_BROWSER_TESTS") != "1",
    reason="Opt-in actual Chromium with injected depth, not physical accuracy",
)
def test_actual_browser_surface_workflow(tmp_path):
    """Exercise the real UI, exact image, recording and no-enrollment path."""
    import socket
    from threading import Thread

    import uvicorn
    from playwright.sync_api import sync_playwright

    class Depth:
        def infer(self, f, c):
            return DepthResult(
                f,
                np.full(f.rgb.shape[:2], 2),
                np.ones(f.rgb.shape[:2], bool),
                time.perf_counter_ns(),
                "injected",
                "injected",
                c.calibration_id if c else None,
                "cpu",
            )

    session = PipelineSession(SyntheticRuntime, tmp_path, depth_factory=Depth)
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
                page = browser.new_page()
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.goto(f"http://127.0.0.1:{port}")
                page.locator("#pipeline-start").click()
                page.wait_for_function(
                    "document.querySelector('#pipeline-status').textContent==='RUNNING'"
                )
                page.locator("#depth-enable").click()
                page.wait_for_function(
                    "document.querySelector('#depth-status').textContent==='RUNNING'"
                )
                page.locator("#depth-select").click()
                video = page.locator("#video")
                box = video.bounding_box()
                video.click(position={"x": box["width"] / 2, "y": box["height"] / 2})
                page.wait_for_function(
                    "document.querySelector('#depth-forward').textContent.includes('2.000 m')"
                )
                assert (
                    page.locator("#depth-range").inner_text()
                    == "Surface range: unavailable"
                )
                assert (
                    page.locator("#target-summary").inner_text() == "No person enrolled"
                )
                page.locator("#depth-frame").wait_for(state="visible")
                page.locator("#depth-placement").fill("synthetic-ui-placement")
                page.locator("#depth-record").click()
                page.wait_for_function(
                    "document.querySelector('#depth-recorded').textContent.includes('Saved')"
                )
                response = page.request.get(
                    f"http://127.0.0.1:{port}"
                    + page.locator("#depth-export").get_attribute("href")
                )
                assert response.ok and "synthetic-ui-placement" in response.text()
                page.locator("#depth-disable").click()
                page.wait_for_function(
                    "document.querySelector('#depth-status').textContent==='STOPPED'"
                )
                assert (
                    page.locator("#depth-range").inner_text()
                    == "Surface range: unavailable"
                )
                assert not errors, errors
                page.locator("#pipeline-stop").click()
            finally:
                browser.close()
    finally:
        server.should_exit = True
        thread.join(5)
        session.stop()
        sock.close()


def test_primary_range_with_matching_intrinsics_and_wrong_camera_refusal(tmp_path):
    """Known synthetic ray through actual API; not a real-camera calibration."""
    import json

    class Depth:
        def infer(self, f, c):
            return DepthResult(
                f,
                np.full(f.rgb.shape[:2], 2),
                np.ones(f.rgb.shape[:2], bool),
                time.perf_counter_ns(),
                "injected",
                "injected",
                c.calibration_id if c else None,
                "cpu",
            )

    camera = tmp_path / "synthetic-camera.json"
    data = dict(
        schema="peekabot-intrinsics/1",
        camera_key="webcam:0",
        calibration_id="synthetic-geometry-only",
        width=240,
        height=160,
        K=[240, 0, 120, 0, 240, 80, 0, 0, 1],
    )
    camera.write_text(json.dumps(data))
    session = PipelineSession(SyntheticRuntime, tmp_path, depth_factory=Depth)
    with TestClient(create_app(pipeline=session)) as client:

        def read():
            return client.get("/api/v1/state").json()

        client.post("/api/v1/pipeline/start", json={"epoch": read()["epoch"]})
        state = wait_for(read, lambda s: bool(s["pipeline"].get("frame_token")))
        assert (
            client.post(
                "/api/v1/pipeline/depth",
                json={
                    **tokens(state),
                    "enabled": True,
                    "camera_path": str(camera),
                    "camera_key": "wrong-camera",
                },
            ).status_code
            == 409
        )
        response = client.post(
            "/api/v1/pipeline/depth",
            json={**tokens(state), "enabled": True, "camera_path": str(camera)},
        )
        assert response.status_code == 200, response.text
        wait_for(read, lambda s: s["pipeline"].get("depth", {}).get("completed", 0) > 0)
        state = read()
        response = client.post(
            "/api/v1/pipeline/depth/select",
            json={
                **tokens(state),
                "frame_token": state["pipeline"]["frame_token"],
                "pixel": [180.0, 80.0],
            },
        )
        assert response.status_code == 200, response.text
        state = wait_for(read, lambda s: bool(s["pipeline"]["depth"]["measurement"]))
        m = state["pipeline"]["depth"]["measurement"]
        assert m["forward_depth_m"] == 2 and m["range_m"] == pytest.approx(
            np.linalg.norm([0.5, 0, 2])
        )
        assert m["calibration_id"] == "synthetic-geometry-only"
