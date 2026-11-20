"""Native Mac webcam client for the Docker/host REST recovery map.

Run the map service first. Installs with .[yolo,video]; no webcam passthrough
into Docker is needed. 'v' is explicit operator approval, not learned ReID.
This legacy approval client has not been validated for physical recovery.
"""

import argparse
import json
import time
from urllib.request import Request, urlopen

import cv2

from peekabot.detector import DetectorConfig, DetectorStatus, FramePacket, YoloDetector
from peekabot.tracker.byte_tracker import PersonTracker
from peekabot.tracker.target_memory import TargetMemory


def call(base: str, path: str, body: dict | None = None) -> dict:
    """Input: service address/route/optional JSON. Output: REST snapshot.

    Calls are sequential and bounded. HTTP errors fail visibly; do not silently
    continue with an epoch, scene or plan that the service has rejected.
    """
    request = Request(
        base.rstrip("/") + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
        method="GET" if body is None else "POST",
    )
    with urlopen(request, timeout=15) as response:
        return json.load(response)


def main() -> None:
    """Input: camera, scene, detector config and API URL CLI flags.

    Output: local video overlay and live updates to map service. Click a person
    to select. Press v to approve visible selected identity for a short burst;
    continued same-ID tracking is a demo proxy. After loss, v is needed again.
    Space acknowledges the next waypoint only after physically reaching it.
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8000")
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--scene", default="configs/recovery_demo.json")
    parser.add_argument("--detector-config", default="configs/detector_baseline.yaml")
    args = parser.parse_args()
    with open(args.scene) as file:
        config = json.load(file)
    config["mode"] = "external"
    state = call(args.url, "/api/v1/reset", config)
    memory = TargetMemory()
    displayed = []
    approved_until = 0.0
    window = "Peekabot recovery - operator identity approval"

    def on_click(event, x, y, flags, param):
        """Input: native click. Output: selected local track/new remote episode."""
        nonlocal state, approved_until
        if event != cv2.EVENT_LBUTTONDOWN:
            return
        candidates = [
            t
            for t in displayed
            if t["bbox_xyxy"][0] <= x < t["bbox_xyxy"][2]
            and t["bbox_xyxy"][1] <= y < t["bbox_xyxy"][3]
        ]
        if not candidates:
            return
        track = min(
            candidates,
            key=lambda t: (
                (t["bbox_xyxy"][2] - t["bbox_xyxy"][0])
                * (t["bbox_xyxy"][3] - t["bbox_xyxy"][1])
            ),
        )
        state = call(
            args.url,
            "/api/v1/select",
            {"epoch": state["epoch"], "target_id": f"track:{track['track_id']}"},
        )
        memory.select(track)
        approved_until = 0.0

    capture = cv2.VideoCapture(args.camera)
    detector = None
    try:
        if not capture.isOpened():
            raise RuntimeError(
                "Could not open external webcam; check camera index/permission"
            )
        detector = YoloDetector(DetectorConfig.from_yaml(args.detector_config))
        detector.warmup()
        tracker = PersonTracker()
        cv2.namedWindow(window)
        cv2.setMouseCallback(window, on_click)
        frame_id = 0
        while True:
            ok, bgr = capture.read()
            if not ok:
                break
            packet = FramePacket(
                frame_id=frame_id,
                source_id=f"webcam:{args.camera}",
                t_capture_ns=time.perf_counter_ns(),
                rgb=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
            )
            result = detector.detect(packet)
            tracks = tracker.update(result)
            displayed = tracks if tracks is not None else []
            selected = memory.update(tracks)
            if (
                memory.track_id is not None
                and result.status == DetectorStatus.OK
                and tracks is not None
            ):
                approved = selected is not None and (
                    state["state"] == "TRACK" or time.perf_counter() < approved_until
                )
                state = call(
                    args.url,
                    "/api/v1/observations",
                    {
                        "epoch": state["epoch"],
                        "target_confirmed": approved,
                        "sequence": frame_id,
                        "source_id": packet.source_id,
                    },
                )
            else:
                state = call(args.url, "/api/v1/state")
            for track in displayed:
                color = (
                    (0, 255, 255)
                    if track["track_id"] == memory.track_id
                    else (0, 255, 0)
                )
                x1, y1, x2, y2 = map(round, track["bbox_xyxy"])
                cv2.rectangle(bgr, (x1, y1), (x2, y2), color, 2)
                cv2.putText(
                    bgr,
                    f"ID {track['track_id']}",
                    (x1, max(75, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    color,
                    2,
                )
            cv2.putText(
                bgr,
                f"{state['state']} | {memory.status} | operator approval",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                1,
            )
            cv2.putText(
                bgr,
                "click: select | v: verify selected person | space: waypoint | q: quit",
                (10, 48),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.45,
                (255, 255, 255),
                1,
            )
            cv2.imshow(window, bgr)
            key = cv2.waitKey(1) & 0xFF
            if key in (27, ord("q")):
                break
            if key == ord("v") and selected is not None:
                approved_until = time.perf_counter() + 2.0
            if key == ord(" ") and state["ack_allowed"]:
                state = call(
                    args.url,
                    "/api/v1/waypoints/ack",
                    {
                        "epoch": state["epoch"],
                        "plan_id": state["plan_id"],
                        "waypoint_index": state["next_waypoint"],
                    },
                )
            frame_id += 1
    finally:
        capture.release()
        if detector is not None:
            detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
