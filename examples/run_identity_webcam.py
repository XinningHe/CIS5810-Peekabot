"""Run detector, tracker, ReID verification, and recovery state on a webcam."""

from __future__ import annotations

import argparse
import time

import cv2

from peekabot.detector import DetectorConfig, FramePacket, YoloDetector
from peekabot.identity import (
    IdentityConfig,
    IdentityFrame,
    IdentityVerifier,
    TorchreidOSNetBackend,
    VerificationStatus,
)
from peekabot.state_machine import Supervisor
from peekabot.tracker.byte_tracker import PersonTracker
from peekabot.tracker.target_memory import TargetMemory


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument(
        "--detector-config",
        default="configs/detector_baseline.yaml",
    )
    parser.add_argument(
        "--identity-config",
        default="configs/identity_baseline.yaml",
    )
    parser.add_argument(
        "--checkpoint",
        default=".venv/models/osnet_x0_25_msmt17.pth",
    )
    args = parser.parse_args()

    detector_config = DetectorConfig.from_yaml(args.detector_config)
    identity_config = IdentityConfig.from_yaml(args.identity_config)
    backend = TorchreidOSNetBackend(
        args.checkpoint,
        model_id=identity_config.backend.model_id,
        device=identity_config.backend.device,
        batch_size=identity_config.backend.batch_size,
    )
    verifier = IdentityVerifier(identity_config, backend)
    detector = YoloDetector(detector_config)
    tracker = PersonTracker()
    target = TargetMemory()
    supervisor = Supervisor(
        confirmations=identity_config.matching.reacquisition_confirmations
    )

    capture = cv2.VideoCapture(args.camera)
    window = "Peekabot identity verification"
    displayed_frame: IdentityFrame | None = None
    displayed_tracks: list[dict[str, object]] = []
    message = "click a person to enroll"

    def on_click(event: int, x: int, y: int, flags: int, param: object) -> None:
        del flags, param
        nonlocal message
        if event != cv2.EVENT_LBUTTONDOWN or displayed_frame is None:
            return

        candidates = []
        for track in displayed_tracks:
            x1, y1, x2, y2 = track["bbox_xyxy"]  # type: ignore[misc]
            if x1 <= x < x2 and y1 <= y < y2:
                candidates.append(track)
        if not candidates:
            message = "selection missed every current person box"
            return

        selected = min(
            candidates,
            key=lambda track: _box_area(track["bbox_xyxy"]),
        )
        try:
            enrollment = verifier.enroll(displayed_frame, selected)
        except (ValueError, RuntimeError) as exc:
            message = f"enrollment failed: {exc}"
            return

        target.select(selected, target_uid=enrollment.target_uid)
        supervisor.select_target(displayed_frame.t_capture_ns / 1_000_000_000)
        message = f"enrolled {enrollment.target_uid[-8:]} on ID {target.track_id}"

    try:
        if not capture.isOpened():
            raise RuntimeError(f"could not open camera: {args.camera}")

        detector.warmup()
        verifier.warmup()
        cv2.namedWindow(window)
        cv2.setMouseCallback(window, on_click)
        frame_id = 0

        while True:
            ok, bgr = capture.read()
            if not ok:
                break

            t_capture_ns = time.perf_counter_ns()
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            detector_result = detector.detect(
                FramePacket(
                    frame_id=frame_id,
                    source_id=f"webcam:{args.camera}",
                    t_capture_ns=t_capture_ns,
                    rgb=rgb,
                )
            )
            tracks = tracker.update(detector_result)
            identity_frame = IdentityFrame(
                source_id=detector_result.source_id,
                frame_id=frame_id,
                t_capture_ns=t_capture_ns,
                rgb=rgb,
            )
            displayed_frame = identity_frame
            displayed_tracks = tracks if tracks is not None else []

            identity_result = None
            if target.track_id is not None:
                identity_result = verifier.verify(
                    identity_frame,
                    displayed_tracks,
                    upstream_available=tracks is not None,
                )
                supervisor.observe(
                    identity_result.status is VerificationStatus.MATCH,
                    identity_result.t_capture_ns / 1_000_000_000,
                )

                if (
                    identity_result.rebind_approved
                    and identity_result.candidate_track_id is not None
                ):
                    old_track_id = target.track_id
                    target.rebind(identity_result.candidate_track_id)
                    message = (
                        f"rebound target ID {old_track_id}"
                        f" -> {identity_result.candidate_track_id}"
                    )

                verified = _find_track(
                    displayed_tracks,
                    identity_result.candidate_track_id,
                )
                if (
                    identity_result.status is VerificationStatus.MATCH
                    and verified is not None
                    and verified["track_id"] == target.track_id
                ):
                    target.update_verified(verified)
                elif identity_result.status is VerificationStatus.MISMATCH:
                    target.status = "mismatch"
                else:
                    target.status = "unknown"

            for track in displayed_tracks:
                track_id = track["track_id"]
                is_target = track_id == target.track_id
                is_candidate = (
                    identity_result is not None
                    and track_id == identity_result.candidate_track_id
                )
                color = (0, 255, 255) if is_target else (0, 255, 0)
                if is_candidate and not is_target:
                    color = (255, 200, 0)

                x1, y1, x2, y2 = [
                    round(value) for value in track["bbox_xyxy"]
                ]
                cv2.rectangle(bgr, (x1, y1), (x2, y2), color, 2)
                label = f"ID {track_id}"
                if is_target:
                    label += " TARGET"
                if is_candidate and identity_result.best_similarity is not None:
                    label += f" sim={identity_result.best_similarity:.2f}"
                cv2.putText(
                    bgr,
                    label,
                    (x1, max(65, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    color,
                    2,
                )

            identity_text = (
                "not enrolled"
                if identity_result is None
                else identity_result.status.value
            )
            cv2.putText(
                bgr,
                f"identity: {identity_text} | state: {supervisor.state.value}",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                bgr,
                f"target: {target.status} | detector: {detector_result.status.value}",
                (10, 48),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                bgr,
                message,
                (10, 71),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1,
            )
            cv2.putText(
                bgr,
                "click: enroll | r: reset | q: quit",
                (10, 94),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1,
            )

            cv2.imshow(window, bgr)
            frame_id += 1
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):
                break
            if key == ord("r"):
                verifier.clear_target()
                target.clear()
                supervisor.reset()
                message = "target cleared"
    finally:
        capture.release()
        detector.close()
        verifier.close()
        cv2.destroyAllWindows()


def _box_area(box: object) -> float:
    x1, y1, x2, y2 = box  # type: ignore[misc]
    return (x2 - x1) * (y2 - y1)


def _find_track(
    tracks: list[dict[str, object]],
    track_id: int | None,
) -> dict[str, object] | None:
    for track in tracks:
        if track["track_id"] == track_id:
            return track
    return None


if __name__ == "__main__":
    main()
