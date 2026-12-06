"""One real acquisition worker, identity session, controller, and episode log.

Heavy detection runs on a worker, not the HTTP event loop. A control lock
serializes verifier/controller mutations; a separate view lock keeps status
reads responsive. JPEGs and metadata share immutable frame tokens, so browser
clicks cannot silently select a different frame. Models are loaded only on Start.
"""

import json
import time
from collections import OrderedDict
from copy import deepcopy
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from threading import Event, Lock, RLock, Thread
from uuid import uuid4

from peekabot.detector import DetectorStatus, FramePacket
from peekabot.identity import IdentityFrame
from peekabot.recovery import Scene
from peekabot.recovery.controller import RecoveryController
from peekabot.recovery.episode import EpisodeLog, json_value
from peekabot.recovery.floor import SpatialSession
from peekabot.web.manual_recovery import ManualRecovery
from peekabot.web.rate_meter import RateMeter
import math
from peekabot.recovery.identity_bridge import IdentityRecoveryBridge
from peekabot.recovery.motion_bridge import MotionObservationBridge


@dataclass(frozen=True)
class PipelineConfig:
    """Local source/model paths; supplied metric scene never comes from pixels."""

    scene: Scene
    source: str = "webcam"
    camera: int = 0
    video_path: str = ""
    checkpoint: str = ".venv-runtime/models/osnet_x0_25_msmt17.pth"
    detector_config: str = "configs/detector_baseline.yaml"
    identity_config: str = "configs/identity_baseline.yaml"
    device: str = "auto"
    stationary: bool = False
    motion_policy: str = "gap_tolerant"
    independent_preview: bool = False
    camera_fps: int = 0


class RealPipelineRuntime:
    """Actual OpenCV/YOLO/ByteTrack/OSNet runtime; no simulated fallback."""

    def __init__(self, config):
        """Load real models and warm them before opening the requested source."""
        import cv2

        from peekabot.detector import DetectorConfig, YoloDetector
        from peekabot.identity import (
            IdentityConfig,
            IdentityVerifier,
            TorchreidOSNetBackend,
        )
        from peekabot.tracker.byte_tracker import PersonTracker

        self.capture = self.detector = self.verifier = None
        self.preview = None
        self.preview_sequence = 0
        self.capture_stamp_ns = None
        try:
            if config.source == "video" and not Path(config.video_path).is_file():
                raise FileNotFoundError("Recorded video does not exist")
            identity = IdentityConfig.from_yaml(config.identity_config)
            identity = replace(
                identity, backend=replace(identity.backend, device=config.device)
            )
            detector = DetectorConfig.from_yaml(config.detector_config)
            detector = replace(
                detector, detector=replace(detector.detector, device=config.device)
            )
            backend = TorchreidOSNetBackend(
                config.checkpoint,
                model_id=identity.backend.model_id,
                device=config.device,
                batch_size=identity.backend.batch_size,
            )
            self.verifier = IdentityVerifier(identity, backend)
            self.detector = YoloDetector(detector)
            self.tracker = PersonTracker()
            self.capture = cv2.VideoCapture(
                config.video_path if config.source == "video" else config.camera
            )
            if not self.capture.isOpened():
                raise RuntimeError(
                    "Camera/video could not open; check source and OS camera permission"
                )
            fps_set = None
            if config.source == "webcam" and config.camera_fps:
                fps_set = bool(self.capture.set(cv2.CAP_PROP_FPS, config.camera_fps))
            self.fps = self.capture.get(cv2.CAP_PROP_FPS)
            if config.source == "video" and not 0 < self.fps < 1000:
                raise ValueError(
                    "Recorded playback needs valid constant-frame-rate FPS"
                )
            height = self.capture.get(cv2.CAP_PROP_FRAME_HEIGHT)
            width = self.capture.get(cv2.CAP_PROP_FRAME_WIDTH)
            # Compile the source's letterbox shape before reporting readiness.
            # Missing capture metadata keeps the detector's ordinary square warmup.
            frame_shape = (
                (int(height), int(width))
                if all(1 <= dimension <= 8192 for dimension in (height, width))
                else None
            )
            self.detector.warmup(frame_shape)
            self.verifier.warmup()
            if config.source == "webcam" and config.independent_preview:
                from .live_preview import LatestCamera

                self.preview = LatestCamera(self.capture)
            self.metadata = dict(
                detector_config_id=self.detector.config_id,
                detector_versions=dict(self.detector.runtime_versions),
                identity_config_id=self.verifier.config_id,
                identity_device=backend.resolved_device,
                detector_device=self.detector.resolved_device,
                requested_device=config.device,
                requested_camera_fps=config.camera_fps,
                reported_camera_fps=self.fps if math.isfinite(self.fps) else None,
                camera_fps_set_accepted=fps_set,
                identity_checkpoint_sha256=backend.checkpoint_sha256,
            )
        except BaseException:
            self.close()
            raise

    def read(self):
        """Return an acquired BGR frame, or None at EOF/camera failure."""
        if self.preview is not None:
            sample = self.preview.read_after(self.preview_sequence)
            if sample is None:
                return None
            self.preview_sequence, self.capture_stamp_ns, bgr = sample
            return bgr
        ok, bgr = self.capture.read()
        return bgr if ok else None

    def observations(self, frame):
        """Run real detection and tracking against the original RGB frame."""
        result = self.detector.detect(
            FramePacket(frame.frame_id, frame.source_id, frame.t_capture_ns, frame.rgb)
        )
        return result, self.tracker.update(result)

    def close(self):
        """Release partial initialization as well as normally running models."""
        failure = None
        if self.preview is not None:
            self.preview.close()
            self.preview = None
        for name in ("capture", "detector", "verifier"):
            resource = getattr(self, name, None)
            if resource is not None:
                try:
                    resource.release() if name == "capture" else resource.close()
                except Exception as exc:
                    failure = failure or exc
                finally:
                    setattr(self, name, None)
        if failure:
            raise failure


class PipelineSession:
    """Serialized local live session with bounded image retention and status cache."""

    def __init__(
        self,
        runtime_factory=RealPipelineRuntime,
        episode_dir="episodes",
        clock=time.perf_counter,
        selection_ttl=3.0,
        depth_factory=None,
    ):
        """Allow explicit runtime injection for synthetic tests, never HTTP users."""
        self.runtime_factory, self.episode_dir = runtime_factory, Path(episode_dir)
        self.clock, self.selection_ttl = clock, selection_ttl
        self._control, self._view_lock, self._lifecycle = RLock(), Lock(), Lock()
        self._depth = None
        self.depth_factory = depth_factory
        self._last_depth_logged = None
        self._thread = None
        self._stop = Event()
        self.engaged = False
        self.manual_recovery = ManualRecovery()
        self.atlas_pose_generation = 0
        self.atlas_feet_proxy = None
        self.atlas_height_enabled = False
        self.run_id = self.epoch = ""
        self._frames = OrderedDict()
        self._reference = None
        self._view = {}
        self._media_time = 0.0

    @property
    def alive(self):
        """A stopping worker still owns its camera; refuse another Start."""
        return bool(
            (self._thread is not None and self._thread.is_alive())
            or (self._depth is not None and self._depth.alive)
        )

    def start(self, config):
        """Start asynchronously and return STARTING without blocking on model loads."""
        with self._lifecycle:
            if self.alive:
                raise ValueError(
                    "Pipeline already owns the camera; stop it before restarting"
                )
            # Reject invalid geometry or unwritable log storage before changing
            # the currently published run/session identifiers.
            RecoveryController(config.scene, mode="external")
            next_run = str(uuid4())
            next_log = EpisodeLog(self.episode_dir / f"browser-{next_run}.system.jsonl")
            with self._control:
                self._depth = None
                self._last_depth_logged = None
                self.config = config
                self.run_id, self.epoch = next_run, str(uuid4())
                self._stop = Event()
                self._frames.clear()
                self._reference = None
                self.manual_recovery = ManualRecovery()
                self.spatial = SpatialSession()
                self.atlas_pose_generation += 1
                self.atlas_feet_proxy = None
                self.atlas_height_enabled = False
                self._media_time = 0.0
                self._last_published = None
                self.log = next_log
                self.runtime = self.identity = self.motion = None
                self._controller_clock = (
                    (lambda: self._media_time)
                    if config.source == "video"
                    else self.clock
                )
                self.controller = RecoveryController(
                    config.scene,
                    mode="external",
                    clock=self._controller_clock,
                    episode_log=self.log,
                )
                self.engaged = True
                with self._view_lock:
                    self._view = {}
                self._publish(
                    status="starting",
                    error=None,
                    frame_token=None,
                    tracks=[],
                    identity=None,
                    prediction=None,
                    reference_token=None,
                    source=config.source,
                    preview_enabled=config.source == "webcam" and config.independent_preview,
                    camera=config.camera,
                    motion_policy=config.motion_policy,
                    stationary=config.stationary,
                    episode_file=self.log.path.name,
                    episode_id=self.log.episode_id,
                    spatial=self.spatial.view(),
                )
                self.log.write(
                    "configuration",
                    run_id=self.run_id,
                    config=asdict(config),
                    capture_owner="server",
                    annotations="separate sidecar",
                )
                self.log.write(
                    "operator_action", action="start_pipeline", source=config.source
                )
                self._thread = Thread(
                    target=self._run, name="peekabot-pipeline", daemon=True
                )
                self._thread.start()
            return self.snapshot()

    def _publish(self, **updates):
        """Caller holds control lock; publish a detached JSON-safe view atomically."""
        state = self.controller.snapshot()
        if self._depth is not None:
            depth_view = self._depth.snapshot()
            updates["depth"] = depth_view
            measurement = depth_view.get("measurement")
            key = (
                (measurement["frame_id"], measurement["selection_id"])
                if measurement
                else None
            )
            if key and key != self._last_depth_logged and not self.log.file.closed:
                self.log.write("depth_result", **measurement)
                self._last_depth_logged = key
        with self._view_lock:
            pipeline = {
                **self._view.get("pipeline", {}),
                **updates,
                "run_id": self.run_id,
                "atlas_pose_generation": self.atlas_pose_generation,
                "manual_recovery": self.manual_recovery.snapshot(),
                "atlas_feet_proxy": self.atlas_feet_proxy,
                "stationary": self.motion.stationary
                if self.motion
                else self.config.stationary,
            }
            self._view = dict(state, epoch=self.epoch, pipeline=pipeline)

    def snapshot(self):
        """Read cached state without waiting for inference or adding evidence."""
        with self._view_lock:
            view = deepcopy(self._view)
        info = view.get("pipeline", {})
        runtime = getattr(self, "runtime", None)
        preview = getattr(runtime, "preview", None)
        if info.get("preview_enabled") and preview is not None and info.get("run_id") == self.run_id:
            info["preview"] = preview.info()
        if self._depth is not None:
            info["depth"] = self._depth.snapshot()
            if (
                info.get("status") in ("stopped", "ended", "error")
                and self._depth.alive
                and info["depth"]["status"] == "stopping"
            ):
                info["status"] = "stopping"
        if "captured_at" in info:
            info["frame_age_s"] = max(0.0, self.clock() - info["captured_at"])
        # This is a display freshness flag, not a manufactured verifier result.
        # Keep original evidence intact but do not present an old MATCH or
        # cached prediction as current while a camera/model call is stalled.
        info["frame_stale"] = bool(
            info.get("frame_token") and info.get("frame_age_s", 0) > 1.0
        )
        if (info.get("frame_stale") or info.get("status") != "running") and info.get(
            "spatial"
        ):
            info["spatial"].update(
                person_proxy_m=None, possible_region_m=None, conditional_occlusion=None
            )
        if info.get("status") != "running":
            view.update(
                movement_allowed=False,
                ack_allowed=False,
                instruction="Pipeline is not running; movement guidance paused",
            )
        return view

    def _run(self):
        """Own capture and cleanup; publish failures instead of substituting data."""
        terminal, error = "stopped", None
        try:
            runtime = self.runtime_factory(self.config)
            with self._control:
                self.runtime = runtime
                if self._stop.is_set():
                    # A model load cannot always be interrupted, but completing
                    # it after Stop must go straight to cleanup, never RUNNING.
                    return
                self.identity = IdentityRecoveryBridge(
                    self.controller, runtime.verifier, self.log
                )
                self.motion = MotionObservationBridge(
                    self.log,
                    stationary=self.config.stationary,
                    policy=self.config.motion_policy,
                )
                self.log.write("models_ready", **runtime.metadata)
                self._publish(status="running", model_metadata=runtime.metadata)
            index = 0
            meter = RateMeter()
            while not self._stop.is_set():
                began = self.clock()
                bgr = runtime.read()
                stamp = getattr(runtime, "capture_stamp_ns", None) or time.perf_counter_ns()
                captured_at = self.clock()
                if getattr(runtime, "capture_stamp_ns", None) is not None:
                    captured_at -= max(0., (time.perf_counter_ns()-stamp)/1e9)
                if self._stop.is_set():
                    break
                if bgr is None:
                    if self.config.source == "webcam":
                        raise RuntimeError("Camera stopped providing frames")
                    terminal = "ended"
                    break
                import cv2

                frame = IdentityFrame(
                    f"{self.config.source}:{self.run_id}",
                    index,
                    stamp,
                    cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
                )
                # Detection/tracking do not mutate identity or recovery. Keep
                # their expensive work outside the control lock so the live
                # watchdog and status/Stop requests remain responsive.
                depth_worker = self._depth
                if depth_worker is not None:
                    from peekabot.depth.contracts import Frame as DepthFrame

                    depth_worker.submit(
                        DepthFrame(
                            self.run_id,
                            frame.source_id,
                            index,
                            stamp,
                            depth_worker.camera_key,
                            frame.rgb,
                        )
                    )
                detect_start = time.perf_counter_ns()
                result, tracks = runtime.observations(frame)
                detect_ms = (time.perf_counter_ns()-detect_start)/1e6
                with self._control:
                    if self._stop.is_set():
                        break
                    motion_stamp = (
                        round(index / runtime.fps * 1e9)
                        if self.config.source == "video"
                        else stamp
                    )
                    self._media_time = motion_stamp / 1e9
                    self.log.context = dict(t_capture_ns=stamp, frame_id=index)
                    self.log.write(
                        "capture",
                        source_id=frame.source_id,
                        timestamp_origin="host_decode"
                        if self.config.source == "video"
                        else "host_acquisition",
                        detector_status=result.status,
                        tracks=tracks,
                        media_t_ns=motion_stamp
                        if self.config.source == "video"
                        else None,
                    )
                    identity_start = time.perf_counter_ns()
                    evidence, accepted, _ = self.identity.update(
                        frame,
                        tracks,
                        upstream_available=result.status is DetectorStatus.OK,
                    )
                    identity_ms = (time.perf_counter_ns()-identity_start)/1e6
                    self.manual_recovery.observe(self.log, stamp, index, accepted, self.identity.memory.target_uid)
                    spatial_accepted = accepted if self.manual_recovery.spatial_frame_allowed(stamp) else None
                    # Export every analyzed frame, not the independent raw preview.
                    # Bounding-box bottom is a proxy, never a verified foot location.
                    from peekabot.recovery.atlas_evidence import frame_evidence

                    self.log.write("atlas_frame", **frame_evidence(
                        frame, spatial_accepted, self.identity.memory.target_uid,
                        stationary=self.motion.stationary and self.manual_recovery.spatial_frame_allowed(stamp),
                        feet_proxy_enabled=(self.spatial.feet_visible if self.atlas_feet_proxy is None else self.atlas_feet_proxy),
                        motion_ns=motion_stamp, source_kind=self.config.source,
                    ))
                    prediction = self.motion.update(
                        frame, spatial_accepted, motion_t_ns=motion_stamp
                    )
                    spatial = self.spatial.update(
                        frame, spatial_accepted, self.motion.stationary, motion_stamp
                    )
                    self.log.write("spatial", **spatial)
                    rates = meter.observe(stamp,time.perf_counter_ns(),
                        runtime.preview_sequence if getattr(runtime,"preview",None) is not None else None,
                        detect_ms,identity_ms)
                    if rates is not None:
                        self.log.write("performance", **rates)
                        self._publish(performance=rates)
                    # Publish at the browser's 5 Hz cadence. Retaining only
                    # every raw camera frame would evict a clicked image before
                    # a human could react on fast cameras. Inference/evidence
                    # still process every acquired frame, independently of JPEGs.
                    now = self.clock()
                    if (
                        self._last_published is None
                        or now - self._last_published >= 0.2
                    ):
                        self._last_published = now
                        token = str(uuid4())
                        encoded, jpeg = cv2.imencode(
                            ".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, 80]
                        )
                        if not encoded:
                            raise RuntimeError("Could not encode pipeline frame")
                        self._frames[token] = dict(
                            frame=frame,
                            tracks=deepcopy(tracks or []),
                            jpeg=jpeg.tobytes(),
                            captured_at=captured_at,
                            epoch=self.epoch,
                        )
                        while len(self._frames) > 8:
                            self._frames.popitem(last=False)
                        identity_json = json.loads(
                            json.dumps(evidence, default=json_value)
                        )
                        self._publish(
                            frame_token=token,
                            frame_id=index,
                            t_capture_ns=stamp,
                            image_size=[bgr.shape[1], bgr.shape[0]],
                            tracks=tracks or [],
                            detector_status=result.status.value,
                            identity=identity_json,
                            prediction=prediction,
                            spatial=spatial,
                            captured_at=captured_at,
                            published_at=now,
                        )
                        self.log.write(
                            "browser_frame",
                            frame_token=token,
                            coordinate_frame="original_image_pixels",
                            prediction=prediction,
                        )
                    else:
                        # Current controller/watchdog state can advance between
                        # displayed frames. Image evidence retains its own IDs.
                        self._publish()
                index += 1
                if self.config.source == "video":
                    self._stop.wait(max(0, 1 / runtime.fps - (self.clock() - began)))
        except Exception as exc:
            terminal, error = "error", f"{type(exc).__name__}: {exc}"
        finally:
            if self._depth is not None:
                self._depth.stop(timeout=0)
            with self._control:
                if self.runtime is not None:
                    try:
                        self.runtime.close()
                    except Exception as exc:
                        terminal, error = (
                            "error",
                            f"Cleanup failed: {type(exc).__name__}: {exc}",
                        )
                if self._stop.is_set():
                    self.log.write("operator_action", action="stop_pipeline")
                self.manual_recovery.fail(self.log, "pipeline_ended")
                self.log.write(
                    "pipeline_end",
                    status=terminal,
                    error=error,
                    action="stop" if self._stop.is_set() else "source_end",
                )
                self._frames.clear()
                self._reference = None
                self.spatial.invalidate("pipeline_ended")
                self._publish(
                    spatial=self.spatial.view(),
                    status=terminal,
                    error=error,
                    frame_token=None,
                    tracks=[],
                    identity=None,
                    prediction=None,
                    reference_token=None,
                )
                self.log.close()

    def stop(self, run_id=None, epoch=None, timeout=5.0):
        """Request shutdown, bounded join; a blocked worker remains STOPPING."""
        began = time.perf_counter()
        with self._lifecycle:
            if run_id is not None:
                self._guard_tokens(run_id, epoch)
            self._stop.set()
            if self._depth is not None:
                self._depth.stop(timeout=0)
            # Never wait for the inference lock before setting the stop event.
            with self._view_lock:
                if self.alive:
                    self._view["pipeline"]["status"] = "stopping"
            if self._thread is not None:
                self._thread.join(timeout)
            if self._depth is not None:
                self._depth.stop(
                    timeout=max(0.0, timeout - (time.perf_counter() - began))
                )
        return self.snapshot()

    def detach(self):
        """Return UI ownership to simulation only after the worker has exited."""
        with self._lifecycle:
            if self.alive:
                raise ValueError("Stop the camera before switching to simulation")
            self.engaged = False

    def _guard_tokens(self, run_id, epoch):
        """Reject commands from another run or a previous target selection."""
        view = self.snapshot()
        if run_id != self.run_id or epoch != view.get("epoch"):
            raise ValueError(
                "Pipeline or selection changed; refresh before sending commands"
            )

    def _guard_running(self, run_id, epoch):
        """Require a current session and actual running worker before mutation."""
        self._guard_tokens(run_id, epoch)
        if self._stop.is_set() or self.snapshot()["pipeline"]["status"] != "running":
            raise ValueError("Pipeline is not running")

    def enroll(self, run_id, epoch, frame_token, track_id):
        """Enroll only a bounded-age, exact displayed frame and observed track."""
        import cv2

        with self._control:
            self._guard_running(run_id, epoch)
            if self.manual_recovery.active:
                raise ValueError("Finish or clear the current recovery before enrolling another target")
            cached = self._frames.get(frame_token)
            if (
                cached is None
                or cached["epoch"] != self.epoch
                or self.clock() - cached["captured_at"] > self.selection_ttl
            ):
                raise ValueError(
                    "Displayed frame expired; click a person in the current video"
                )
            track = next(
                (t for t in cached["tracks"] if t["track_id"] == track_id), None
            )
            if track is None:
                raise ValueError("Selected track is absent from the displayed frame")
            x1, y1, x2, y2 = track["bbox_xyxy"]
            h, w = cached["frame"].rgb.shape[:2]
            crop = cached["frame"].rgb[
                max(0, int(y1)) : min(h, int(y2)), max(0, int(x1)) : min(w, int(x2))
            ]
            if crop.size == 0:
                raise ValueError("Selected reference crop is empty")
            ok, reference = cv2.imencode(".jpg", cv2.cvtColor(crop, cv2.COLOR_RGB2BGR))
            if not ok:
                raise ValueError("Could not encode selected reference")
            self.identity.enroll(cached["frame"], track)
            self.motion.history.clear()
            self.spatial.history.clear()
            self.spatial.feet_visible = self.spatial.assume_behind = False
            if self.atlas_feet_proxy is not None:
                self.atlas_feet_proxy = False
            self.epoch = str(uuid4())
            token = str(uuid4())
            self._reference = (token, reference.tobytes())
            self._frames.clear()
            self._publish(
                spatial=self.spatial.view(),
                frame_token=None,
                tracks=[],
                identity=None,
                prediction=None,
                reference_token=token,
            )
            return self.snapshot()

    def clear(self, run_id, epoch):
        """Clear verifier, histories and route together; preserve supplied map/pose."""
        with self._control:
            self._guard_running(run_id, epoch)
            scene = replace(self.controller.scene, camera=self.controller.camera)
            self.manual_recovery.fail(self.log, "target_cleared")
            self.log.write("operator_action", action="clear_target")
            self.runtime.verifier.clear_target()
            self.controller = RecoveryController(
                scene,
                mode="external",
                clock=self._controller_clock,
                episode_log=self.log,
            )
            self.identity = IdentityRecoveryBridge(
                self.controller, self.runtime.verifier, self.log
            )
            self.motion = MotionObservationBridge(
                self.log,
                stationary=self.motion.stationary,
                policy=self.config.motion_policy,
            )
            self.spatial.history.clear()
            self.spatial.feet_visible = self.spatial.assume_behind = False
            if self.atlas_feet_proxy is not None:
                self.atlas_feet_proxy = False
            self.epoch = str(uuid4())
            self._reference = None
            self._frames.clear()
            self._publish(
                spatial=self.spatial.view(),
                frame_token=None,
                tracks=[],
                identity=None,
                prediction=None,
                reference_token=None,
            )
            return self.snapshot()

    def begin_manual_recovery(self, run_id, epoch, scene_run, map_id, grid_id, candidate):
        with self._control:
            self._guard_running(run_id, epoch)
            if not self.motion.stationary or not self.identity.memory.target_uid:
                raise ValueError("Require a stationary camera and enrolled target")
            pipeline = self.snapshot().get("pipeline", {})
            identity = pipeline.get("identity") or {}
            if (identity.get("status") == "MATCH" and not pipeline.get("frame_stale")
                    and identity.get("frame_id") == pipeline.get("frame_id")):
                raise ValueError("Target already matched; wait for a fresh recovery proposal")
            self.manual_recovery.begin(self.log, run_id, epoch, scene_run, map_id, grid_id,
                                       self.identity.memory.target_uid, candidate)
            self.stationary(run_id, epoch, False)
            return self.snapshot()

    def confirm_manual_arrival(self, run_id, epoch, recovery_id, pose):
        with self._control:
            self._guard_running(run_id, epoch)
            self.manual_recovery.arrive(self.log, recovery_id, pose)
            self.motion.set_stationary(True)
            self.spatial.history.clear()
            changed_ns = self.manual_recovery.cutoff_ns
            self.log.write("operator_action", action="stationarity", stationary=True,
                           stationarity_changed_ns=changed_ns, atlas_pose_generation=self.atlas_pose_generation)
            self._publish(prediction=None, spatial=self.spatial.view(), stationarity_changed_ns=changed_ns)

    def cancel_manual_recovery(self, run_id, epoch, recovery_id):
        with self._control:
            self._guard_running(run_id, epoch)
            current = self.manual_recovery.current or {}
            if not self.manual_recovery.active or current.get("id") != recovery_id:
                raise ValueError("Recovery episode changed")
            self.manual_recovery.fail(self.log, "operator_cancelled")
            self._publish()
            return self.snapshot()

    def stationary(self, run_id, epoch, value):
        """Log operator stationarity; reset prediction history on either declaration."""
        with self._control:
            self._guard_running(run_id, epoch)
            if value and self.manual_recovery.moving:
                raise ValueError("Confirm actual camera pose to finish recovery movement")
            if not value and not self.motion.stationary:
                return self.snapshot()
            if not value and self.manual_recovery.active and not self.manual_recovery.moving:
                self.manual_recovery.fail(self.log, "camera_moved_again")
            self.motion.set_stationary(value)
            changed_ns = time.perf_counter_ns()
            self.spatial.history.clear()
            if not value:
                self.atlas_pose_generation += 1
                self.atlas_feet_proxy = False
                self.atlas_height_enabled = False
                self.spatial.invalidate("camera_moving")
            self.log.write("operator_action", action="stationarity", stationary=value,
                           stationarity_changed_ns=changed_ns, atlas_pose_generation=self.atlas_pose_generation)
            self._publish(prediction=None, spatial=self.spatial.view(), stationarity_changed_ns=changed_ns)
            return self.snapshot()

    def pose(self, epoch, position):
        """Accept supplied metric pose; image history cannot survive camera travel."""
        with self._control:
            self._guard_running(self.run_id, epoch)
            self.controller.set_camera(position)
            self.motion.set_stationary(False)
            self.atlas_pose_generation += 1
            self.atlas_feet_proxy = False
            self.spatial.invalidate("camera_pose_changed")
            self._publish(prediction=None, spatial=self.spatial.view())
            return self.snapshot()

    def acknowledge(self, epoch, plan_id, waypoint_index):
        """Acknowledge physical arrival once, then invalidate image-motion history."""
        with self._control:
            self._guard_running(self.run_id, epoch)
            self.controller.acknowledge(plan_id, waypoint_index)
            self.motion.set_stationary(False)
            self.atlas_pose_generation += 1
            self.atlas_feet_proxy = False
            self.spatial.invalidate("camera_pose_changed")
            self._publish(prediction=None, spatial=self.spatial.view())
            return self.snapshot()

    def tick(self):
        """Advance live silence even while detection is busy; never block a poll."""
        if not self._control.acquire(blocking=False):
            return
        try:
            if self.snapshot().get("pipeline", {}).get("status") == "running":
                self.controller.tick()
                self._publish()
        finally:
            self._control.release()

    def atlas_localization_frame(self, *, allow_moving=False):
        """Copy the exact fresh frame of the declared stationary physical camera."""
        with self._control:
            state = self.snapshot()
            p = state.get("pipeline", {})
            self._guard_running(self.run_id, state["epoch"])
            if p.get("source") != "webcam" or (not self.motion.stationary and not allow_moving) or p.get("frame_stale"):
                raise ValueError("Require fresh stationary physical webcam")
            frame = self._frames.get(p.get("frame_token"))
            if not frame or self.clock()-frame["captured_at"] > 1.0:
                raise ValueError("No fresh localization frame")
            return frame["jpeg"], self.run_id, self.config.camera, self.atlas_pose_generation

    def atlas_set_proxy(self, run_id, generation, enabled, *, height_assisted=False):
        """Separate explicit proxy assertion; no duplicate floor homography needed."""
        with self._control:
            self._guard_running(run_id, self.epoch)
            if generation != self.atlas_pose_generation or not self.motion.stationary:
                raise ValueError("Camera pose invalidated; localize again")
            self.atlas_feet_proxy = bool(enabled)
            self.atlas_height_enabled = bool(height_assisted)
            self.log.write("operator_action", action="atlas_feet_proxy", value=bool(enabled),height_assisted=self.atlas_height_enabled)
            self._publish()

    def preview_feed(self, run_id):
        """Return a run-scoped latest raw JPEG without taking the inference lock."""
        if run_id != self.run_id or self._stop.is_set():
            return False, None
        runtime = getattr(self, "runtime", None)
        preview = getattr(runtime, "preview", None)
        if preview is None:
            return False, None
        packet = preview.packet()
        if run_id != self.run_id or self._stop.is_set() or runtime is not self.runtime:
            return False, None
        return True, packet

    def jpeg(self, run_id, token, reference=False):
        """Return only a retained frame/reference from the current run."""
        with self._control:
            if run_id != self.run_id:
                raise ValueError("Pipeline changed; refresh video")
            if reference:
                if self._reference and self._reference[0] == token:
                    return self._reference[1]
            elif token in self._frames:
                return self._frames[token]["jpeg"]
            raise KeyError("Frame/reference is no longer retained")

    def episode_data(self, run_id):
        """Freeze flushed JSONL under the writer lock before HTTP sends it.

        Streaming the actively growing file directly could race Content-Length
        or return a partially appended event. Only metadata is copied here.
        """
        with self._control:
            if not self.engaged or run_id != self.run_id:
                raise ValueError("Pipeline changed; refresh state")
            return self.log.path.name, self.log.path.read_bytes()

    def calibrate_floor(self, run_id, epoch, points, image_size, camera_origin):
        """Fit measured correspondences only on a fresh, stationary source."""
        with self._control:
            self._guard_running(run_id, epoch)
            info = self.snapshot()["pipeline"]
            if (
                not self.motion.stationary
                or info.get("frame_stale")
                or info.get("image_size") != image_size
            ):
                raise ValueError("Need a fresh stationary frame of the same dimensions")
            result = self.spatial.calibrate(points, image_size, camera_origin)
            self.log.write(
                "operator_action",
                action="calibrate_floor",
                points=points,
                calibration=result,
            )
            self._publish(spatial=self.spatial.view())
            return self.snapshot()

    def mark_obstacle(self, run_id, epoch, calibration_id, pixels, measurement_id):
        """Measure marked floor contact; independent tape truth is not an input."""
        with self._control:
            self._guard_running(run_id, epoch)
            if (
                not self.spatial.calibration
                or self.spatial.calibration.id != calibration_id
            ):
                raise ValueError("Calibration changed or is unavailable")
            result = self.spatial.mark_obstacle(pixels, measurement_id)
            self.log.write("scene_measurement", **result)
            self._publish(spatial=self.spatial.view())
            return self.snapshot()

    def spatial_assumptions(self, run_id, epoch, feet_visible, assume_behind):
        """Explicit operator assumptions, never an identity or hidden-position label."""
        with self._control:
            self._guard_running(run_id, epoch)
            if not self.spatial.calibration:
                raise ValueError("Calibrate first")
            if not feet_visible:
                self.spatial.history.clear()
            self.spatial.feet_visible = feet_visible
            self.spatial.assume_behind = assume_behind
            self.log.write(
                "operator_action",
                action="spatial_assumptions",
                feet_visible=feet_visible,
                assume_behind=assume_behind,
            )
            self._publish(spatial=self.spatial.view())
            return self.snapshot()

    def configure_depth(
        self,
        run_id,
        epoch,
        enabled,
        source,
        checkpoint,
        device,
        camera_path,
        camera_key,
        max_age_s,
        input_size,
    ):
        """Start/disable optional depth worker; backend/calibration load runs off HTTP.

        Requires the current running capture, never target enrollment or floor
        calibration. Refuse overlapping workers even after a bounded disable.
        Camera key is explicit recording/hardware identity, not inferred geometry.
        """
        from peekabot.depth.backend import MetricBackend
        from peekabot.depth.contracts import Camera
        from peekabot.depth.worker import DepthWorker

        with self._control:
            self._guard_running(run_id, epoch)
            if not enabled:
                if self._depth is not None:
                    self._depth.stop(timeout=0)
            else:
                if self._depth is not None and self._depth.alive:
                    raise ValueError(
                        "Depth worker already active/stopping; wait before enabling"
                    )
                key = camera_key or (
                    f"webcam:{self.config.camera}"
                    if self.config.source == "webcam"
                    else "video:" + str(Path(self.config.video_path).resolve())
                )
                # JSON loading is small; expensive model construction is deferred.
                camera = Camera.load(camera_path) if camera_path else None
                if camera and camera.camera_key != key:
                    raise ValueError(
                        "Calibration camera identity does not match declared source"
                    )
                factory = self.depth_factory or (
                    lambda: MetricBackend(source, checkpoint, device, input_size)
                )
                self._depth = DepthWorker(self.run_id, key, factory, camera, max_age_s)
                self._last_depth_logged = None
                self._depth.start()
            self.log.write(
                "operator_action",
                action="depth_enabled",
                calibration=asdict(self._depth.camera)
                if self._depth is not None and self._depth.camera is not None
                else None,
                enabled=enabled,
                source=source,
                checkpoint=checkpoint,
                device=device,
                camera_path=camera_path,
                camera_key=camera_key,
                max_age_s=max_age_s,
                input_size=input_size,
            )
            self._publish()
            return self.snapshot()

    def select_depth(self, run_id, epoch, frame_token, pixel, radius):
        """Bind a raw fixed-screen patch to a fresh exact displayed frame.

        Old-frame results cannot satisfy a new selection. The point is not
        tracked as an object; changing source/resolution clears it automatically.
        """
        with self._control:
            self._guard_running(run_id, epoch)
            item = self._frames.get(frame_token)
            if item is None or self.clock() - item["captured_at"] > self.selection_ttl:
                raise ValueError("Displayed frame expired; select again")
            if self._depth is None:
                raise ValueError("Enable depth first")
            selection_id = self._depth.select(pixel, item["frame"].frame_id, radius)
            self.log.write(
                "operator_action",
                action="select_depth_surface",
                selection_id=selection_id,
                pixel=pixel,
                frame_id=item["frame"].frame_id,
            )
            self._publish()
            return self.snapshot()

    def depth_image(self, run_id, frame_id, selection_id):
        """Return exact source-image JPEG for a depth result, never substitute frames."""
        import cv2

        with self._control:
            if run_id != self.run_id or self._depth is None:
                raise ValueError("Depth run changed")
            rgb = self._depth.image(frame_id, selection_id)
        ok, data = cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR))
        if not ok:
            raise ValueError("Depth image encoding failed")
        return data.tobytes()

    def record_depth(self, run_id, epoch, placement_id):
        """Save one attempted surface sample with exact RGB/raw depth and system metadata.

        Rejected measurements remain explicit. Independent ground truth is never
        accepted here. Output files are local under ignored depth_runs/<run_id>.
        """
        with self._control:
            self._guard_running(run_id, epoch)
            if self._depth is None:
                raise ValueError("Enable depth first")
            value = self._depth.record(Path("depth_runs") / self.run_id, placement_id)
            self.log.write("depth_measurement", **value)
            self._publish(
                last_depth_record=dict(
                    sample_id=value["sample_id"],
                    placement_id=placement_id,
                    folder="depth_runs/" + self.run_id,
                )
            )
            return self.snapshot()

    def depth_data(self, run_id):
        """Read a complete flushed attempted-sample JSONL snapshot for export.

        Serialize with recording so a growing file cannot break HTTP content
        length or expose a partially appended JSON record. Old runs are refused.
        No camera/model inference or evidence update occurs.
        """
        with self._control:
            if run_id != self.run_id:
                raise ValueError("Depth run changed")
            path = Path("depth_runs") / self.run_id / "measurements.jsonl"
            if not path.is_file():
                raise ValueError("No depth samples recorded")
            return path.read_bytes()
