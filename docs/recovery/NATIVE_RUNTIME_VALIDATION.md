# Native perception validation

Commissioning used native arm64 Python 3.11.2, PyTorch 2.15.0, Torchvision
0.29.2, NumPy 1.26.4, OpenCV 4.11.0.86, Ultralytics 8.4.158, LAP 0.5.14,
and Torchreid 1.4.0. The isolated runtime passed `pip check`. Standard OpenCV
provided `ArucoDetector` and `generateImageMarker`.

The installed Xcode command-line tools had only an x86-64 compiler and a macOS
10.15 SDK. The native Torchreid build kept the pinned source and package
dependencies and omitted its optional Cython rank evaluator. Torchreid uses its
own Python evaluator in that configuration. OSNet appearance extraction loaded
the feature layers and discarded the training classifier parameters as expected.

## Checkpoints

| Model | Verified SHA-256 | Source |
| --- | --- | --- |
| YOLO11n | `0ebbc80d4a7680d14987a577cd21342b65ecfd94632bd9a8da63ae6417644ee1` | [Ultralytics v8.4.0 release asset](https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo11n.pt) |
| OSNet x0.25 MSMT17 | `cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18` | [Model author snapshot](https://huggingface.co/kaiyangzhou/osnet/tree/a5c5cc037c24235cda3b21085b93ad77c9616224) |
| Depth Anything V2 Hypersim Small | `b782898d8a3e8be1f639de33837ed85e9b4b73e40f8f5e5cd99067588d722545` | [Published checkpoint revision](https://huggingface.co/depth-anything/Depth-Anything-V2-Metric-Hypersim-Small/tree/3bc65d4e14a6786a61acec16453c50e12bf5f338) |

The YOLO and OSNet files matched independent downloads. The depth file matched the
published LFS SHA-256 at the pinned revision and loaded strictly with source
revision `a561b849ebae10a6f5ef49e26c83cbbcd36c71bf`.

## Native device checks

Strict MPS execution used `PYTORCH_ENABLE_MPS_FALLBACK=0`. On 12 identical
1920×1080 recorded frames, CPU and MPS matched all 13 person detections.
Minimum box IoU was 0.99999936 and maximum confidence delta was 0.00000052.
OSNet's minimum cross-device cosine similarity was 0.999999999997 on 12
identical real person crops. Depth Anything V2 had identical validity masks.
Its largest CPU/MPS absolute axis-depth difference was 0.000139 m, and the
largest per-frame 95th percentile was 0.0000105 m. These checks compare numerical
agreement. Physical accuracy requires separately measured ground truth.

Instrumentation observed Torchvision NMS's box tensor, score tensor, and result
on `mps:0` during actual YOLO inference. YOLO, OSNet, and Depth Anything V2 all
executed on MPS. OpenCV acquisition and image transforms, ByteTrack, and identity
gallery matching run on the CPU. YOLO copies detection outputs to the CPU before
tracking and explicitly synchronizes before reporting completion. OSNet transfers
the embedding vectors back after its forward pass. Depth Anything V2 resizes
its prediction on the model device and transfers the full aligned depth array
to the CPU. The Ultralytics model-phase timing omits an MPS fence. The detector's
total wall-clock timing includes synchronization.

The first MPS inference on a newly seen widescreen shape took 349 ms in a model
probe. The initial MPS HTTP smoke also rejected its first result as stale.
After warmup used the camera or recording's negotiated dimensions, the same HTTP smoke published fresh
frames 0, 4, and 7, served matching JPEGs, and released the source on Stop. The
separate physical camera check captured one 1920×1080 frame using AVFoundation
at a reported 15 FPS and released the camera. No image was saved by that probe.

The default execution sandbox did not expose the Metal device. The native tests
used local processes with macOS hardware access. A normal terminal launch on
the Mac should use `auto` or `mps` to select Metal when available.

## Reproduce with a local recording

Use the isolated environment and an existing constant-frame-rate clip. Use a
new output filename for each benchmark.

```bash
PYTORCH_ENABLE_MPS_FALLBACK=0 .venv-runtime/bin/python scripts/smoke_browser_pipeline.py \
  --video /path/to/local-recording.avi --device mps --frames 3

PYTORCH_ENABLE_MPS_FALLBACK=0 .venv-runtime/bin/python scripts/benchmark_workstation.py \
  --video /path/to/local-recording.avi --device mps --mode concurrent \
  --frames 20 --warmup 3 --depth-size 364 --output validation/runtime/mps-concurrent.json
```

The benchmark measures decoded video frames through the live model and tracker
components. `tracking` exercises YOLO, ByteTrack, and OSNet. `serial` adds the
depth model after tracking. `concurrent` requests depth on every frame from a
second thread and waits for both results before advancing. This is a load test
with no deliberate queue drops. The application's independent depth worker
can replace queued frames to keep live results current. Repeat with `--device cpu`
and each mode on the same source frames. Run profiles sequentially with
reconstruction stopped. The output includes wall-clock latency, process peak RSS,
per-frame MPS allocator readings, detections, tracks, and valid-depth fractions.
No private images or appearance embeddings are exported by the benchmark.

Device agreement, replay, and performance logs from commissioning remain under
`validation/runtime/`. The physical scan and geometry artifacts live under
`active_perception_runs/`. Both locations are Git-ignored.
