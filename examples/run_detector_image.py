"""Detect objects in one image and print the JSON result."""

from __future__ import annotations

import argparse
import json
import time

import cv2

from peekabot.detector import DetectorConfig, FramePacket, YoloDetector
from peekabot.detector.serialization import result_to_dict


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("image")
    parser.add_argument("--config", default="configs/detector_baseline.yaml")
    args = parser.parse_args()
    bgr = cv2.imread(args.image)
    if bgr is None:
        raise SystemExit(f"could not read image: {args.image}")
    # OpenCV reads BGR, but the detector expects RGB.
    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    detector = YoloDetector(DetectorConfig.from_yaml(args.config))
    try:
        detector.warmup()
        result = detector.detect(FramePacket(0, args.image, time.perf_counter_ns(), rgb))
        print(json.dumps(result_to_dict(result), indent=2))
    finally:
        detector.close()


if __name__ == "__main__":
    main()

