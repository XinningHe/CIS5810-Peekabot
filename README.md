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

