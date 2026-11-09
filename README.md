# Peekabot M1A detector

This package implements the detector-only contract in
`Document/Peekabot_M1A_Detector_Technical_Spec.md`. It emits current-frame
visual evidence only; it contains no tracker or persistent target state.

## Install

```bash
python -m venv .venv
.venv/bin/pip install -e '.[yolo,video,test]'
```

The YOLO checkpoint may be downloaded by Ultralytics the first time the real
backend is constructed. Contract tests use the injected vendor-neutral
predictor and do not download a model.

The optional YOLO dependency is pinned to Ultralytics 8.4.158. The adapter uses
the documented `Results.boxes.xyxy/conf/cls` and `Results.speed` APIs. When the
configured checkpoint is a local file, its SHA-256 checksum is included in the
runtime version metadata.

## Test

```bash
.venv/bin/pytest
```

## Run

```bash
.venv/bin/python examples/run_detector_image.py path/to/image.jpg
.venv/bin/python examples/run_detector_video.py path/to/video.mp4
.venv/bin/python examples/run_detector_webcam.py --camera 0
```

The baseline configuration is `configs/detector_baseline.yaml`. The examples
use `time.perf_counter_ns()` for the capture timestamp because the detector's
freshness comparison requires the same monotonic clock domain.

No benchmark claim is included: use `examples/benchmark_detector.py` with the
actual demo video and hardware, then record the resulting p50/p95 and FPS.


## Tracking and short occlusions

Run `python -m examples.run_tracking_webcam` from the repo root with the video
and yolo extras installed. Click a person, then have them walk behind an
obstacle while the camera stays fixed. The yellow trail shows observations;
a blue cross and circle show the estimated center and search region while
the selected track is missing. Press `r` to reset and `q` to quit.

For a solo test, select yourself and press `h` while visible. Keep moving in
the same direction for one second. The purple box and dot show the live
tracker reference, while the blue overlay predicts from observations made
before the keypress. This tests motion prediction with withheld observations;
the underlying tracker still receives detections.

The estimate fits constant velocity to up to 0.5 seconds of consecutive
observations. With too little history it holds the last position. The search
radius grows from 20 pixels at 80 pixels per second; this is a starting
heuristic, not a calibrated confidence interval. The prediction expires
after 1.5 seconds. It does not update the observed trail or verify identity.
