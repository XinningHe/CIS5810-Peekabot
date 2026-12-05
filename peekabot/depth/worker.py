"""One latest-frame depth worker; never opens capture or confirms identity."""

import time
from collections import deque
from dataclasses import asdict, replace
from threading import Condition, Thread
from uuid import uuid4

import numpy as np

from .backend import MetricBackend
from .measurement import Selection, measure_surface
from .recording import save_sample


class DepthWorker:
    """Own one backend and one pending frame; model work stays outside locks.

    submit replaces queued work, never waits for inference. Completed results
    publish only if run/source/dimensions still match. Stop is bounded; a model
    call cannot be forcibly interrupted, so alive prevents overlapping workers.
    Selection is explicitly a fixed raw-screen point, not object tracking.
    """

    def __init__(
        self, run_id, camera_key, factory=MetricBackend, camera=None, max_age_s=2.0
    ):
        """Create stopped worker; factory runs on start's thread, not the REST caller.

        camera may be None for forward-only results. Raises ValueError for an
        invalid freshness limit; no inference/calibration occurs on construction.
        """
        if not np.isfinite(max_age_s) or not 0.1 <= max_age_s <= 10:
            raise ValueError("Invalid depth freshness budget")
        self.run_id, self.camera_key, self.factory, self.camera = (
            run_id,
            camera_key,
            factory,
            camera,
        )
        self.max_age_s = max_age_s
        self.cv = Condition()
        self.thread = None
        self.stopping = False
        self.pending = self.result = self.selection = None
        self.signature = None
        self.generation = 0
        self.status = "disabled"
        self.error = None
        self.submitted = -1
        self.dropped = 0
        self.completed = 0
        self.ages = deque(maxlen=256)
        self.latencies = deque(maxlen=256)

    @property
    def alive(self):
        """True until model initialization/inference and worker cleanup have exited."""
        return bool(self.thread and self.thread.is_alive())

    def start(self):
        """Launch one daemon inference thread; refuse overlapping start."""
        with self.cv:
            if self.thread is not None:
                raise ValueError("Create a new depth worker after stop")
            self.status = "starting"
            self.thread = Thread(target=self._run, name="peekabot-depth", daemon=True)
            self.thread.start()

    def submit(self, frame):
        """Offer owned RGB without blocking; ignore obsolete/wrong-run frame IDs.

        A source/resolution change invalidates selection, old results and in-flight
        publication. Calibrated source mismatch becomes a visible backend error.
        """
        with self.cv:
            if (
                self.stopping
                or self.status in ("error", "stopped")
                or frame.run_id != self.run_id
                or frame.camera_key != self.camera_key
                or frame.frame_id <= self.submitted
            ):
                return
            sig = (frame.source_id, frame.rgb.shape)
            if sig != self.signature:
                self.generation += 1
                self.result = self.selection = None
                self.signature = sig
            self.submitted = frame.frame_id
            if self.pending is not None:
                self.dropped += 1
            self.pending = frame
            self.cv.notify()

    def select(self, raw_pixel, frame_id, radius=5):
        """Replace screen-point selection, anchored to the clicked frame ID.

        Old depth frames predating that click cannot satisfy the new selection.
        No enrollment, floor calibration or stationary-camera declaration needed.
        """
        u, v = raw_pixel
        with self.cv:
            if self.stopping or not self.signature:
                raise ValueError("Await an available depth-source frame")
            h, w = self.signature[1][:2]
            if (
                not np.isfinite([u, v]).all()
                or not 0 <= u < w
                or not 0 <= v < h
                or type(radius) is not int
                or not 1 <= radius <= 15
            ):
                raise ValueError("Invalid screen point/patch")
            self.selection = dict(
                id=str(uuid4()), pixel=(u, v), min_frame_id=frame_id, radius=radius
            )
            return self.selection["id"]

    def _measurement(self):
        """Under cv: derive metadata from exactly one result and current selection."""
        d, s = self.result, self.selection
        if d is None or s is None or d.frame.frame_id < s["min_frame_id"]:
            return None
        try:
            uv = self.camera.pixel(*s["pixel"]) if self.camera else s["pixel"]
        except ValueError as exc:
            self.error = "Surface geometry unavailable: " + str(exc)
            return None
        sel = Selection(
            d.frame.run_id,
            d.frame.source_id,
            d.frame.frame_id,
            *uv,
            s["id"],
            s["radius"],
        )
        return measure_surface(d, sel, self.camera)

    def snapshot(self):
        """Keep live values freshness-gated and expose valid stale results as history."""
        with self.cv:
            m = self._measurement()
            value = m.json() if m else None
            age = (
                (time.perf_counter_ns() - self.result.frame.t_capture_ns) / 1e9
                if self.result
                else None
            )
            stale = age is not None and age > self.max_age_s
            historical = None
            if value:
                value["age_s"] = age
                value["raw_pixel"] = list(self.selection["pixel"])
                # Convert small undistorted patch corners back to raw image pixels.
                if m.patch_xyxy:
                    x1, y1, x2, y2 = m.patch_xyxy
                    corners = [(x1, y1), (x2, y1), (x2, y2), (x1, y2)]
                    value["raw_patch"] = (
                        self.camera.raw_pixels(corners) if self.camera else corners
                    )
                # Historical values describe this exact frame, never current geometry.
                if stale and self.status == "running" and m.valid:
                    historical = dict(value)
                if stale or self.status != "running":
                    value.update(
                        valid=False,
                        reason="stale" if stale else self.status,
                        range_m=None,
                        forward_depth_m=None,
                    )
            return dict(
                status=self.status,
                error=self.error,
                measurement=value,
                historical_measurement=historical,
                selection=self.selection,
                age_s=age,
                stale=stale,
                max_age_s=self.max_age_s,
                pending=int(self.pending is not None),
                completed=self.completed,
                dropped=self.dropped,
                camera_key=self.camera_key,
                calibration_id=self.camera.calibration_id if self.camera else None,
                semantics="fixed screen point; not object tracking",
                performance=dict(
                    result_age_ms=list(self.ages), latency_ms=list(self.latencies)
                ),
            )

    def image(self, frame_id, selection_id):
        """Return exact result RGB; reject mismatched/stale selection or frame token."""
        with self.cv:
            m = self._measurement()
            if (
                not m
                or m.frame_id != frame_id
                or m.selection_id != selection_id
                or self.stopping
            ):
                raise ValueError("Depth frame or selection expired")
            return self.result.frame.rgb

    def record(self, folder, placement_id):
        """Record one current attempted measurement including quality rejections.

        Stale results are recorded as rejected attempts, never quietly discarded.
        Raises ValueError when no result corresponds to the current selection.
        """
        with self.cv:
            m = self._measurement()
            if m is None:
                raise ValueError("No matching depth result to record")
            if (
                self.status != "running"
                or (time.perf_counter_ns() - m.t_capture_ns) / 1e9 > self.max_age_s
            ):
                m = replace(
                    m,
                    valid=False,
                    reason="stale_or_unavailable",
                    range_m=None,
                    forward_depth_m=None,
                )
            depth, pixel = self.result, self.selection["pixel"]
        # Artifact I/O must not hold the queue lock used by capture.submit.
        return save_sample(
            folder,
            depth,
            m,
            str(uuid4()),
            placement_id,
            pixel,
            asdict(self.camera) if self.camera else None,
        )

    def stop(self, timeout=0.0):
        """Signal cancellation immediately and join for at most timeout seconds.

        A blocked model keeps status stopping; results are discarded. No new
        worker should start until alive is false. Shutdown never waits for cv
        while model computation executes (the model owns no cv lock).
        """
        with self.cv:
            self.stopping = True
            self.status = "stopping" if self.alive else "stopped"
            self.result = self.pending = self.selection = None
            self.cv.notify_all()
        if self.thread:
            self.thread.join(timeout)

    def _run(self):
        """Initialize once, consume latest pending frames, discard canceled work."""
        try:
            backend = self.factory()
            with self.cv:
                if self.stopping:
                    return
                self.status = "running"
            while True:
                with self.cv:
                    while self.pending is None and not self.stopping:
                        self.cv.wait()
                    if self.stopping:
                        return
                    frame = self.pending
                    gen = self.generation
                    self.pending = None
                result = backend.infer(frame, self.camera)
                with self.cv:
                    if self.stopping:
                        return
                    if gen != self.generation or result.frame is not frame:
                        continue
                    if (
                        self.result
                        and result.frame.frame_id <= self.result.frame.frame_id
                    ):
                        continue
                    self.result = result
                    self.completed += 1
                    self.ages.append(
                        (time.perf_counter_ns() - frame.t_capture_ns) / 1e6
                    )
                    self.latencies.append(
                        (result.t_complete_ns - frame.t_capture_ns) / 1e6
                    )
        except Exception as exc:
            with self.cv:
                self.status = "error"
                self.error = f"{type(exc).__name__}: {exc}"
                self.result = self.pending = None
        finally:
            with self.cv:
                if self.stopping:
                    self.status = "stopped"
