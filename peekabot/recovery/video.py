"""Real video/identity/motion client. No synthetic inference fallback."""

import argparse
import json
import time
from dataclasses import asdict, replace
from pathlib import Path

from .contracts import Point, Rect, Scene
from .controller import RecoveryController
from .episode import EpisodeLog
from .identity_bridge import IdentityRecoveryBridge
from .motion_bridge import MotionObservationBridge


def draw_prediction(bgr, prediction):
    """Draw original-image pixel predictions directly on an unscaled video."""
    import cv2

    if prediction["coordinate_frame"] != "original_image_pixels":
        raise ValueError("Overlay requires original-image pixel coordinates")
    height, width = bgr.shape[:2]
    if prediction["image_size"] != [width, height]:
        raise ValueError("Prediction image dimensions differ from overlay")
    # Observed samples are connected only across short accepted gaps.
    trail = prediction.get("trail", [])
    for a, b in zip(trail, trail[1:]):
        if 0 < b["t_ns"] - a["t_ns"] <= 300_000_000:
            cv2.line(
                bgr,
                tuple(map(round, a["center"])),
                tuple(map(round, b["center"])),
                (100, 210, 100),
                2,
            )
    future = prediction.get("forecasts", [])
    if prediction["value"]:
        points = [prediction["value"]["center"]] + [f["center"] for f in future]
        for a, b in zip(points, points[1:]):
            cv2.line(bgr, tuple(map(round, a)), tuple(map(round, b)), (255, 180, 0), 2)
        for item in future:
            x, y = map(round, item["center"])
            cv2.circle(bgr, (x, y), 4, (255, 180, 0), -1)
            cv2.putText(
                bgr,
                f"+{item['offset_s']}s",
                (x + 5, y),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.4,
                (255, 180, 0),
                1,
            )
    value = prediction["value"]
    if value is None:
        return
    x, y = value["center"]
    # Leave the numeric prediction intact; clipping is a rendering operation only.
    if 0 <= x < width and 0 <= y < height:
        cv2.circle(
            bgr,
            (round(x), round(y)),
            round(value["search_radius_px"]),
            (255, 0, 255),
            2,
        )
        cv2.drawMarker(
            bgr, (round(x), round(y)), (255, 0, 255), cv2.MARKER_CROSS, 14, 2
        )
    cv2.putText(
        bgr,
        f"IMAGE px prediction ({x:.1f},{y:.1f}) gap={value['seconds_missing']:.2f}s",
        (8, height - 15),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.45,
        (255, 0, 255),
        1,
    )


def load_scene(path):
    """Load supplied map/target unchanged; do not interpret pixels as metres."""
    config = json.loads(Path(path).read_text())
    config.pop("mode", None)
    for key in ("target", "camera"):
        config[key] = Point(**config[key])
    config["obstacles"] = tuple(Rect(**r) for r in config["obstacles"])
    return Scene(**config)


def run(args, log):
    """Run the native pipeline; fail visibly on model/source/output errors.

    This owns an in-process external-mode controller, not the browser service.
    Read in order: setup -> clocks -> enrollment callbacks -> per-frame loop
    -> operator actions -> cleanup. All modules share the supplied episode log.
    """
    import cv2

    from peekabot.detector import (
        DetectorConfig,
        DetectorStatus,
        FramePacket,
        YoloDetector,
    )
    from peekabot.identity import (
        IdentityConfig,
        IdentityFrame,
        IdentityVerifier,
        TorchreidOSNetBackend,
    )
    from peekabot.tracker.byte_tracker import PersonTracker

    scene = load_scene(args.scene)
    if args.video and not Path(args.video).is_file():
        raise FileNotFoundError(f"Recording not found: {args.video}")
    if args.output_video and Path(args.output_video).exists():
        raise FileExistsError(args.output_video)
    identity_config = IdentityConfig.from_yaml(args.identity_config)
    detector_config = DetectorConfig.from_yaml(args.detector_config)
    if args.device:
        identity_config = replace(
            identity_config,
            backend=replace(identity_config.backend, device=args.device),
        )
        detector_config = replace(
            detector_config,
            detector=replace(detector_config.detector, device=args.device),
        )
    backend = TorchreidOSNetBackend(
        args.checkpoint,
        model_id=identity_config.backend.model_id,
        device=identity_config.backend.device,
        batch_size=identity_config.backend.batch_size,
    )
    verifier = IdentityVerifier(identity_config, backend)
    detector = writer = capture = None
    try:
        detector = YoloDetector(detector_config)
        tracker = PersonTracker()
        detector.warmup()
        verifier.warmup()
        log.write(
            "models_ready",
            detector_config_id=detector.config_id,
            detector_runtime_versions=dict(detector.runtime_versions),
            identity_config_id=verifier.config_id,
            identity_device=backend.resolved_device,
            identity_checkpoint_sha256=backend.checkpoint_sha256,
        )
        capture = cv2.VideoCapture(args.video if args.video else args.camera)
        if not capture.isOpened():
            raise RuntimeError(
                "Could not open recording/webcam; check source and camera permission"
            )
        fps = capture.get(cv2.CAP_PROP_FPS)
        if args.video and fps <= 0:
            raise ValueError(
                "Recording has no valid FPS; cannot establish a replay clock"
            )
        if fps <= 0:
            fps = 30.0  # Output encoder only; webcam evidence uses capture monotonic time.
        # Playback uses media time so processing speed cannot change recovery
        # deadlines. Live planning uses the running wall clock even mid-frame.
        timeline = [0.0] if args.video else [time.perf_counter()]
        controller_clock = (lambda: timeline[0]) if args.video else time.perf_counter
        controller = RecoveryController(
            scene, mode="external", clock=controller_clock, episode_log=log
        )
        identity = IdentityRecoveryBridge(controller, verifier, log)
        motion = MotionObservationBridge(
            log,
            stationary=args.stationary_camera,
            policy=getattr(args, "motion_policy", "gap_tolerant"),
        )
        log.write(
            "startup",
            scene=asdict(scene),
            scene_path=args.scene,
            source=args.video if args.video else f"camera:{args.camera}",
            identity_checkpoint_sha256=backend.checkpoint_sha256,
            identity_config_id=verifier.config_id,
            stationary=args.stationary_camera,
            video_timing="frame_index/fps (CFR required)"
            if args.video
            else "monotonic_acquisition",
            map_conversion="none; supplied map and target retained",
            motion_policy=motion.policy,
        )
        displayed = [None, []]

        def enroll(track):
            """Perform an explicit operator selection and clear the old motion history."""
            identity.enroll(displayed[0], track)
            # A new selected UID must not inherit the previous person's motion.
            motion.history.clear()

        def click(event, x, y, flags, param):
            """Enroll only a clicked current observed bounding box."""
            if event != cv2.EVENT_LBUTTONDOWN or displayed[0] is None:
                return
            tracks = [
                t
                for t in displayed[1]
                if t["bbox_xyxy"][0] <= x < t["bbox_xyxy"][2]
                and t["bbox_xyxy"][1] <= y < t["bbox_xyxy"][3]
            ]
            if tracks:
                try:
                    enroll(
                        min(
                            tracks,
                            key=lambda t: (
                                (t["bbox_xyxy"][2] - t["bbox_xyxy"][0])
                                * (t["bbox_xyxy"][3] - t["bbox_xyxy"][1])
                            ),
                        )
                    )
                except ValueError as exc:
                    log.write(
                        "operator_action_rejected", action="enroll", error=str(exc)
                    )

        window = "Peekabot identity and image motion"
        if not args.headless:
            cv2.namedWindow(window)
            cv2.setMouseCallback(window, click)
        count = 0
        while not args.max_frames or count < args.max_frames:
            ok, bgr = capture.read()
            stamp = time.perf_counter_ns()
            if not ok:
                log.write(
                    "capture_end",
                    frames=count,
                    reason="end_of_file" if args.video else "camera_read_failed",
                )
                if not args.video:
                    timeline[0] = time.perf_counter()
                    controller.tick()
                    raise RuntimeError("Webcam stopped providing frames")
                break
            media_ns = round(count / fps * 1e9) if args.video else stamp
            timeline[0] = media_ns / 1e9
            source = (
                str(Path(args.video).resolve())
                if args.video
                else f"webcam:{args.camera}"
            )
            log.context = dict(t_capture_ns=stamp, frame_id=count)
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            # Detection, tracking, and identity must describe this same RGB
            # frame. Capture freshness uses host time, never replay media time.
            frame = IdentityFrame(source, count, stamp, rgb)
            result = detector.detect(FramePacket(count, source, stamp, rgb))
            tracks = tracker.update(result)
            displayed[:] = [frame, tracks or []]
            log.write(
                "capture",
                source_id=source,
                image_size=[bgr.shape[1], bgr.shape[0]],
                media_t_ns=media_ns if args.video else None,
                timestamp_origin="host_decode" if args.video else "host_acquisition",
                detector_status=result.status,
                tracks=tracks,
            )
            accepted = None
            if count == args.select_frame:
                selected = next(
                    (t for t in tracks or () if t["track_id"] == args.select_track_id),
                    None,
                )
                if selected is None:
                    raise ValueError(
                        "Requested enrollment track is absent at selection frame"
                    )
                enroll(selected)
                # Enrollment consumes this frame in the verifier. Verification
                # starts on the next frame rather than counting it twice.
                state = controller.snapshot()
            else:
                _, accepted, state = identity.update(
                    frame, tracks, upstream_available=result.status is DetectorStatus.OK
                )
            # Predictions are display-only image coordinates. Neither this call
            # nor rendering changes the controller's supplied metric scene.
            prediction = motion.update(frame, accepted, motion_t_ns=media_ns)
            for track in tracks or ():
                x1, y1, x2, y2 = map(round, track["bbox_xyxy"])
                cv2.rectangle(bgr, (x1, y1), (x2, y2), (0, 255, 0), 1)
                cv2.putText(
                    bgr,
                    f"ID {track['track_id']}",
                    (x1, max(15, y1)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    (0, 255, 0),
                    1,
                )
            draw_prediction(bgr, prediction)
            cv2.putText(
                bgr,
                f"{state['state']} | ReID | click enroll | m moving | s stationary | space arrival",
                (8, 22),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255),
                1,
            )
            log.write("overlay", prediction=prediction, supervisor_state=state["state"])
            if args.output_video:
                if writer is None:
                    codec = (
                        "MJPG"
                        if Path(args.output_video).suffix.lower() == ".avi"
                        else "mp4v"
                    )
                    writer = cv2.VideoWriter(
                        args.output_video,
                        cv2.VideoWriter_fourcc(*codec),
                        fps,
                        (bgr.shape[1], bgr.shape[0]),
                    )
                    if not writer.isOpened():
                        raise RuntimeError("Could not create output video")
                writer.write(bgr)
            if not args.headless:
                cv2.imshow(window, bgr)
                key = cv2.waitKey(1) & 0xFF
                if key in (27, ord("q")):
                    log.write("operator_action", action="quit")
                    break
                if key in (ord("m"), ord("s")):
                    motion.set_stationary(key == ord("s"))
                if key == ord(" "):
                    try:
                        controller.acknowledge(state["plan_id"], state["next_waypoint"])
                        # Physical travel breaks the predictor's stationary-
                        # camera assumption; require a fresh declaration/history.
                        motion.set_stationary(False)
                    except ValueError as exc:
                        log.write(
                            "operator_action_rejected",
                            action="acknowledge_waypoint",
                            error=str(exc),
                        )
            count += 1
        if args.select_frame is not None and count <= args.select_frame:
            raise ValueError("Recording ended before the enrollment frame")
    finally:
        if capture is not None:
            capture.release()
        if writer is not None:
            writer.release()
        if detector is not None:
            detector.close()
        verifier.close()
        if not args.headless:
            cv2.destroyAllWindows()


def main():
    """Expose recorded playback and native webcam with the same real pipeline."""
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--video")
    source.add_argument("--camera", type=int)
    parser.add_argument("--scene", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--episode-log", required=True)
    parser.add_argument("--detector-config", default="configs/detector_baseline.yaml")
    parser.add_argument("--identity-config", default="configs/identity_baseline.yaml")
    parser.add_argument(
        "--device",
        choices=("cpu", "auto", "mps"),
        help="Explicit override for both real inference backends",
    )
    parser.add_argument(
        "--motion-policy", choices=("baseline", "gap_tolerant"), default="gap_tolerant"
    )
    parser.add_argument("--stationary-camera", action="store_true")
    parser.add_argument("--headless", action="store_true")
    parser.add_argument("--output-video")
    parser.add_argument("--max-frames", type=int, default=0)
    parser.add_argument("--select-frame", type=int)
    parser.add_argument("--select-track-id", type=int)
    args = parser.parse_args()
    if (args.select_frame is None) != (args.select_track_id is None):
        parser.error("--select-frame and --select-track-id must be supplied together")
    if args.max_frames < 0 or (args.select_frame is not None and args.select_frame < 0):
        parser.error("Frame limits and enrollment frame must be nonnegative")
    log = EpisodeLog(args.episode_log)
    try:
        log.write(
            "configuration",
            arguments=vars(args),
            annotations="separate sidecar; never read by runtime",
        )
        run(args, log)
    except Exception as exc:
        log.write("failure", error_type=type(exc).__name__, error=str(exc))
        raise
    finally:
        log.close()


if __name__ == "__main__":
    main()
