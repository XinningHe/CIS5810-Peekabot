# Peekabot

Peekabot combines current-frame person detection, ByteTrack association,
selected-target memory, and body-appearance identity verification. The module
contracts are documented in:

- `Document/Peekabot_M1A_Detector_Technical_Spec.md`
- `Document/Peekabot_M2_Identity_Verification_Technical_Spec.md`

M1A emits current-frame visual evidence only. M2 consumes original RGB crops
and current tracker observations to verify or reacquire the user-selected
person; it does not perform face recognition or determine a person's name.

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
.venv/bin/python -m unittest discover -s tests/identity -p 'test_*.py'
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

## Identity verification setup

The real identity backend uses the official Torchreid OSNet implementation.
Torchreid's setup script imports several dependencies while generating package
metadata, so install the runtime prerequisites before the locked source commit:

```bash
.venv/bin/pip install -e '.[identity]'
.venv/bin/pip install --no-deps --no-build-isolation 'git+https://github.com/KaiyangZhou/deep-person-reid.git@f8cd150fdf77e8d9e1ed143b7f308c2c609ded50'
```

Download the author's OSNet-x0.25 checkpoint trained for person ReID on
MSMT17. Keep model weights under `.venv/models/` so they are not committed:

```bash
mkdir -p .venv/models
curl -L --fail --output .venv/models/osnet_x0_25_msmt17.pth 'https://huggingface.co/kaiyangzhou/osnet/resolve/main/osnet_x0_25_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_softmax_labelsmooth_flip_jitter.pth'
shasum -a 256 .venv/models/osnet_x0_25_msmt17.pth
```

Expected SHA-256:

```text
cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18
```

Minimal backend smoke check:

```bash
.venv/bin/python -c "from peekabot.identity import TorchreidOSNetBackend; backend = TorchreidOSNetBackend('.venv/models/osnet_x0_25_msmt17.pth'); backend.warmup(); print(backend.model_id, backend.resolved_device, backend.embedding_dimension); backend.close()"
```

`device="auto"` uses MPS only when PyTorch reports it available, then CUDA if
available, otherwise CPU. Similarity thresholds in
`configs/identity_baseline.yaml` are starting values and must be calibrated
with project evaluation videos.

