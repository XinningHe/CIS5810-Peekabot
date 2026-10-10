"""Create example JSONL results for each detector status."""

from __future__ import annotations

import argparse
import time

import numpy as np

from peekabot.detector import DetectorConfig, FramePacket, RawDetection, YoloDetector
from peekabot.detector.serialization import write_jsonl


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", default="examples/sample_detection_results.jsonl")
    args = parser.parse_args()
    now = time.perf_counter_ns()
    image = np.zeros((80, 120, 3), dtype=np.uint8)
    cases = (
        (DetectorConfig(), lambda _: (RawDetection((10, 10, 50, 70), 0.9, 0, "person"),), FramePacket(0, "sample-normal", now, image)),
        (DetectorConfig(), lambda _: (), FramePacket(0, "sample-empty", now, image)),
        (DetectorConfig(), lambda _: (), FramePacket(0, "sample-stale", now - 1_000_000_000, image)),
        (DetectorConfig(), lambda _: (_ for _ in ()).throw(RuntimeError("sample failure")), FramePacket(0, "sample-error", now, image)),
    )
    with open(args.output, "w", encoding="utf-8") as handle:
        for config, predictor, frame in cases:
            detector = YoloDetector(config, predictor=predictor)
            try:
                write_jsonl(handle, detector.detect(frame), include_detections=True)
            finally:
                detector.close()


if __name__ == "__main__":
    main()

