"""Run the detector on a webcam and draw the boxes."""

from __future__ import annotations

import argparse
import time

import cv2

from peekabot.detector import DetectorConfig, DetectorStatus, FramePacket, YoloDetector


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--camera", type=int, default=0)
    parser.add_argument("--config", default="configs/detector_baseline.yaml")
    args = parser.parse_args()
    capture = cv2.VideoCapture(args.camera)
    if not capture.isOpened():
        raise SystemExit(f"could not open camera: {args.camera}")
    detector = YoloDetector(DetectorConfig.from_yaml(args.config))
    try:
        detector.warmup()
        frame_id = 0
        while True:
            ok, bgr = capture.read()
            if not ok:
                break
            # OpenCV gives a BGR frame, so convert it before detection.
            packet = FramePacket(
                frame_id=frame_id,
                source_id=f"webcam:{args.camera}",
                t_capture_ns=time.perf_counter_ns(),
                rgb=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
            )
            result = detector.detect(packet)
            if result.status is DetectorStatus.OK:
                for detection in result.detections:
                    x1, y1, x2, y2 = (round(v) for v in detection.bbox_xyxy)
                    cv2.rectangle(bgr, (x1, y1), (x2, y2), (0, 255, 0), 2)
                    cv2.putText(
                        bgr,
                        f"{detection.class_name or detection.class_id} {detection.score:.2f}",
                        (x1, max(16, y1 - 4)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.5,
                        (0, 255, 0),
                        1,
                    )
            cv2.imshow("Peekabot M1A", bgr)
            frame_id += 1
            if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                break
    finally:
        detector.close()
        capture.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()

