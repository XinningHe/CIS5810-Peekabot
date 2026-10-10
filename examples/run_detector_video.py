"""Run the detector on a video and save JSONL results."""

from __future__ import annotations

import argparse
import time

import cv2

from peekabot.detector import DetectorConfig, FramePacket, YoloDetector
from peekabot.detector.serialization import write_jsonl


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--config", default="configs/detector_baseline.yaml")
    parser.add_argument("--output", default="detector_results.jsonl")
    args = parser.parse_args()
    capture = cv2.VideoCapture(args.video)
    if not capture.isOpened():
        raise SystemExit(f"could not open video: {args.video}")
    detector = YoloDetector(DetectorConfig.from_yaml(args.config))
    try:
        detector.warmup()
        with open(args.output, "w", encoding="utf-8") as output:
            frame_id = 0
            while True:
                ok, bgr = capture.read()
                if not ok:
                    break
                # OpenCV reads BGR, but the detector expects RGB.
                rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
                packet = FramePacket(frame_id, args.video, time.perf_counter_ns(), rgb)
                write_jsonl(output, detector.detect(packet), include_detections=True)
                frame_id += 1
    finally:
        detector.close()
        capture.release()


if __name__ == "__main__":
    main()

