"""Measure detector speed on a video."""

from __future__ import annotations

import argparse
import statistics
import time

import cv2

from peekabot.detector import DetectorConfig, FramePacket, YoloDetector


def percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, round((len(ordered) - 1) * fraction))]


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("video")
    parser.add_argument("--config", default="configs/detector_baseline.yaml")
    args = parser.parse_args()
    capture = cv2.VideoCapture(args.video)
    if not capture.isOpened():
        raise SystemExit(f"could not open video: {args.video}")
    detector = YoloDetector(DetectorConfig.from_yaml(args.config))
    latencies: list[float] = []
    statuses: dict[str, int] = {}
    try:
        detector.warmup()
        frame_id = 0
        while True:
            ok, bgr = capture.read()
            if not ok:
                break
            rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
            result = detector.detect(FramePacket(frame_id, args.video, time.perf_counter_ns(), rgb))
            latencies.append(result.total_ms)
            statuses[result.status.value] = statuses.get(result.status.value, 0) + 1
            frame_id += 1
    finally:
        detector.close()
        capture.release()
    if not latencies:
        raise SystemExit("video contained no readable frames")
    print(f"frames={len(latencies)} status_counts={statuses}")
    print(f"mean_ms={statistics.fmean(latencies):.3f}")
    print(f"p50_ms={percentile(latencies, 0.50):.3f}")
    print(f"p95_ms={percentile(latencies, 0.95):.3f}")
    print(f"processed_fps={1000.0 / statistics.fmean(latencies):.3f}")


if __name__ == "__main__":
    main()

