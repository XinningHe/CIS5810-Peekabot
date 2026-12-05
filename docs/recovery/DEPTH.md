> Historical research reference. For the current imported-scene workflow see [Studio](PEEKABOT_STUDIO.md) and the [README](../../README.md). Retired UI and commands are available in the [pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7).

# Visible-surface metric depth — iteration 3

**Purpose:** click a visible surface, estimate its camera-axis depth, and compute
optical-centre-to-surface range when matching intrinsics are available. This is
independent of target enrollment, floor homography and motion stationarity.
Existing floor measurements remain available under **Advanced / experimental floor
geometry**, collapsed below the recovery controls. Depth does not require opening it.

| Value | Meaning |
| --- | --- |
| Surface range | `norm(Z * inverse(K) * [u,v,1])`, metres along the selected ray |
| Forward depth | Camera-axis Z, metres; not horizontal floor distance |
| Patch spread | q90−q10 of valid Z, a heuristic mixture diagnostic |
| Valid coverage | Valid patch pixels / all patch pixels; not confidence |
| Age | Host acquisition/decode to current read, not a sensor exposure timestamp |

A small patch assumes one locally uniform surface. Median Z is assigned to the
selected centre ray. Mixed patches, an inconsistent/invalid centre, insufficient
coverage and frame/calibration mismatches are rejected. This does not segment an
obstacle or measure its nearest point, collision clearance or a hidden person.

For hands-on checks and draft/merge criteria, use the [manual test plan](DEPTH_MANUAL_TEST_PLAN.md).

## Setup

From the existing Python 3.11 inference environment:

```sh
.venv-runtime/bin/python -m pip install 'numpy==1.26.4' 'torch==2.2.2' 'torchvision==0.17.2' 'opencv-python>=4.8,<4.12' -e '.[depth,web,test]'
```

Download source and weights explicitly; runtime never downloads them:

```sh
mkdir -p .depth-models
```

```sh
git clone https://github.com/DepthAnything/Depth-Anything-V2.git .depth-models/source
```

```sh
git -C .depth-models/source checkout a561b849ebae10a6f5ef49e26c83cbbcd36c71bf
```

```sh
curl -L --fail --output .depth-models/depth_anything_v2_metric_hypersim_vits.pth 'https://huggingface.co/depth-anything/Depth-Anything-V2-Metric-Hypersim-Small/resolve/3bc65d4e14a6786a61acec16453c50e12bf5f338/depth_anything_v2_metric_hypersim_vits.pth'
```

Expected checkpoint SHA256:
`b782898d8a3e8be1f639de33837ed85e9b4b73e40f8f5e5cd99067588d722545`.

The [official metric implementation](https://github.com/DepthAnything/Depth-Anything-V2/tree/a561b849ebae10a6f5ef49e26c83cbbcd36c71bf/metric_depth)
uses **vits, features 64, channels [48,96,192,384], max_depth 20 m** for indoor
Hypersim Small. Weights load strictly and must match the pinned hash. The metric
source loads under a private namespace to avoid the relative-depth namesake.
Small weights are Apache-2.0; retain upstream code/dependency notices. Base/Large
have different licensing and are not implemented here. The source/weights and
personal data stay ignored by Git and Docker build context.

Preprocessing uses the entire frame: RGB uint8 → float [0,1], official cubic
aspect-preserving lower-bound resize (518 by default, multiples of 14), ImageNet
normalization, float32 inference, then bilinear restoration with align_corners=True.
Z stays raw floating-point metres. There is no obstacle crop, display normalization,
truth rescaling or max_depth change. CPU is supported. MPS/CUDA require availability
and device-specific validation; unavailable devices fail instead of falling back.

## One-time camera intrinsics

No existing intrinsic calibration was found. Use at least ten checkerboard images
with visible corners, diverse board tilts/positions and the exact camera settings
and resolution used for inference. Stop other capture clients while collecting
those images. A checkerboard's internal corner counts and square size are needed;
no obstacle distance or floor coordinates are used.

```sh
.venv-runtime/bin/python -m peekabot.depth calibrate --images 'camera_calibrations/boards/*.png' --columns 9 --rows 6 --square-size 0.025 --camera-key webcam:0 --output camera_calibrations/webcam0.json
```

The board dimensions and 25 mm squares above are examples: enter your actual board.
The command refuses <10 detected views, mixed resolutions or training RMS >1 px.
It stores schema `peekabot-intrinsics/1`, camera_key, calibration_id, width/height,
zero-skew 3×3 K (flat row-major), OpenCV distortion coefficients and distortion model.
RMS is training fit, not held-out range accuracy. Inspect the calibration and
validate on held-out images; automatic pose-diversity/identifiability checks are limited.

Lock camera framing, zoom/crop and resolution; lock focus where practical. A
same-resolution digital crop or changed lens/focus can invalidate K without being
observable from metadata. Recalibrate after such changes. `Camera.transformed`
implements an explicitly applied raw crop/resize with pixel-centre-correct K;
the live pipeline does not silently infer transforms or invent focal length.

Calibrated inference undistorts the full frame using the original K and no crop.
It undistorts the selected raw pixel with that same K; padded edges are invalid.
Patch corners are reprojected to raw pixels for exact-frame display. Without K,
forward depth may appear, but surface range remains unavailable.

## Stationary-object readings and performance

The browser defaults to input size **364**; select **518** to reproduce the original
model-input baseline. Smaller input may improve CPU latency but must be evaluated
for accuracy; it is not a demonstrated speed or accuracy improvement. Disable depth
before changing input size. Recordings retain the actual model input size.

When an otherwise valid result exceeds the 2-second freshness limit, the UI shows
**Last frame estimate (STALE)** with its age and exact source image. Keep the camera
and mug fixed when inspecting it. This is historical evidence, not a valid live
reading: live API numeric fields stay null and recording/scoring still rejects
stale attempts. Changing selection, restarting, or stopping clears old evidence.
The additive `pipeline.depth.historical_measurement` snapshot contains the original
quality-valid estimate, frame/selection identifiers and age only while running. Its
`valid` flag describes patch quality, not freshness; consumers must use
`pipeline.depth.measurement` for live decisions. Stopped/reselected sessions expose
no old historical measurement.
No intrinsics are needed for forward Z; ray range still requires matching intrinsics.

## Native Mac dashboard

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

1. Open http://localhost:8000 and start the existing webcam or recorded-video pipeline.
2. In **Surface distance**, set depth model/device and optional intrinsic JSON.
   For calibrated video replay, explicitly enter the original camera identity;
   otherwise the default is `webcam:<index>` or a recording-path identity.
3. Enable depth, wait for RUNNING, choose **Select surface**, then click an interior
   point in the live video. No person selection or floor setup is required.
4. Read range/forward depth, frame ID, age and quality. The orange patch is drawn
   on a separate exact source image, not silently over a newer video frame.
5. Enter a placement ID and **Record attempted measurement**. Rejections/stale
   attempts remain recorded. Export JSONL and retain its local PNG/NPZ artifacts.

The point stays fixed in screen coordinates; it is not object tracking. Reselect
after motion changes which surface occupies it. A new selection cannot use a
result captured before the clicked frame. Source/resolution changes reset it.
Stale results (>2 s by default) hide numeric values and their preview. This is a
freshness threshold, not a claim that an estimate is accurate within two seconds.

## Saved-frame inference and independent scoring

Create `selections.json` without truth:

```json
{"schema":"peekabot-depth-selections/1","samples":[
  {"sample_id":"p01-a","placement_id":"p01","frame_id":30,"pixel":[320,240],"radius":5}
]}
```

```sh
.venv-runtime/bin/python -m peekabot.depth infer --video recordings/trial.mp4 --selections selections.json --camera camera_calibrations/webcam0.json --camera-key webcam:0 --output depth_runs/trial-01
```

For one image use `--image recording.png`, frame_id 0. Omit `--camera` for forward-only
output; it cannot be scored as valid primary range. `--device cpu|mps|cuda` selects
the actual device. Every requested sample, including a frame missing from the
recording, remains an attempted row. RGB PNG and raw Z/valid NPZ preserve review data. Recorded samples also include
the frozen intrinsic K/distortion metadata and actual model input size.
JSONL includes model/checkpoint/calibration IDs, timestamps, alignment and patch.
Use a fresh output directory; the command refuses to overwrite a previous trial.

Keep separate development placements and **at least 12 distinct held-out physical
placements**, spanning 1–3 m and viewing angles inside the image. Use multiple
frames at each static placement for temporal variation, not as independent trials.
Mark the exact visible surface point and measure straight-line distance from the
camera optical centre to that point (for example with a tape/laser referenced to
a documented optical-centre offset). Measure that reference offset independently;
the front of a laptop or the camera's floor projection is a different origin.
If the reference cannot be established, report the resulting uncertainty rather
than treating the tape value as exact. Board/floor measurements are not obstacle truth.

Truth file, written only after independent measurement/review:

```json
{"schema":"peekabot-depth-truth/1","annotator":"your-name",
 "procedure":"Independent optical-centre-to-marked-surface measurement; describe instrument and offset",
 "samples":[{"sample_id":"p01-a","placement_id":"p01","split":"held_out","range_m":1.5}]}
```

```sh
.venv-runtime/bin/python -m peekabot.depth score --measurements depth_runs/trial-01/measurements.jsonl --truth truth.json --output depth_runs/trial-01/report.json
```

The report retains all attempts/rejection reasons, per-placement bias/MAE/MSE,
relative error and static temporal standard deviation, plus equal-placement
aggregate bias/MAE/RMSE, coverage, and median/p95 recorded latency/age. Missing
predictions count as rejected attempts. Split/placement mismatches and duplicate
sample IDs are refused. Coverage includes missing-intrinsics range attempts.

Engineering targets: held-out range MAE ≤0.25 m and valid coverage ≥90%, with at
least 12 placements. They are **not validated model performance**. Never fit model
scaling or thresholds to held-out truth, weaken the target after seeing results,
or omit difficult placements. A low patch spread does not establish depth accuracy.

## Performance and deployment

Budget before live integration: no inference wait on capture/identity, one pending
frame maximum, and numeric output hidden after 2 s. A backend can still contend
for CPU; a background thread does not guarantee preserved tracking throughput.

Replay the same clip in separate processes:

```sh
.venv-runtime/bin/python scripts/profile_depth_pipeline.py --video recordings/trial.mp4 --output depth_runs/depth-off.json
```

```sh
.venv-runtime/bin/python scripts/profile_depth_pipeline.py --video recordings/trial.mp4 --depth --output depth_runs/depth-on.json
```

The profiler records throughput/observation gaps, depth frequency, capture-to-worker
publication latency/age, peak process RSS, dimensions, device and precision. It
loads real models but does not enroll a person; selected-person verification
contention and photon-to-browser display latency need a separate experiment.

CPU replay target in the existing Dockerfile (no new host/container service):

```sh
docker build -f docker/recovery.Dockerfile --target depth-replay -t peekabot-depth-cpu .
```

```sh
docker run --rm --user "$(id -u):$(id -g)" -v "$PWD/.depth-models:/app/.depth-models:ro" -v "$PWD/recordings:/recordings:ro" -v "$PWD/camera_calibrations:/calibration:ro" -v "$PWD/depth_runs:/output" peekabot-depth-cpu infer --video /recordings/trial.mp4 --selections /output/selections.json --camera /calibration/webcam0.json --camera-key webcam:0 --device cpu --output /output/container-trial
```

Mounts contain personal data and model source; they are not built into the image.
The source mount retains its pinned Git metadata for verification. Linux containers
provide neither Apple MPS nor assumed webcam/GPU access. Docker daemon was unavailable
locally, so build/runtime and CPU-container inference remain pending.

## Implementation and evidence

| File | Responsibility |
| --- | --- |
| `peekabot/depth/contracts.py` | Owned RGB/depth arrays, K/distortion and range geometry |
| `backend.py` | Pinned metric architecture/checkpoint and full-frame preprocessing |
| `measurement.py` | Exact-frame patch selection, quality refusals and range |
| `worker.py` | One backend, bounded pending work, freshness and lifecycle |
| `recording.py`, `evaluation.py`, `__main__.py` | Exact artifacts, independent truth scoring, calibration and CLI |
| `web/pipeline.py`, `web/app.py`, `static/depth.js` | Existing capture owner, guarded endpoints and UI |

Verified: actual strict checkpoint inference on a real upstream photograph; exact
RGB/raw depth recording; synthetic geometry/rejection/scoring/lifecycle tests;
actual Chromium selecting and recording a surface without person enrollment.
The photograph is an outdoor software smoke for an indoor model, not an indoor
accuracy evaluation. No intrinsic file or independent physical dataset was provided.

Measured 90-frame static real-image replay at 640×426, CPU float32, input 518:

| Metric | Depth off | Depth on |
| --- | ---: | ---: |
| Detection/unselected-identity throughput | 13.58 FPS | 4.88 FPS |
| Observation gap median / p95 | 69.45 / 93.25 ms | 181.51 / 372.01 ms |
| Depth frequency | — | 0.55 Hz |
| Depth age median / p95 at publication | — | 1756.90 / 2068.49 ms |
| Peak process RSS | 746.91 MiB | 1321.49 MiB |

CPU did **not** meet the 2 s p95 freshness budget; stale values are hidden rather
than advertised as current. MPS was unavailable in the installed runtime; CUDA
was not exercised. Profiles are ignored local artifacts, not physical accuracy
results. Held-out distance targets, selected-person combined performance, intrinsic
calibration quality, real-camera depth UI and Docker remain to be validated.

## REST contract

All writes use the existing `run_id` and current target-generation `epoch`.
State reads never run model inference; `pipeline.depth` is separately synchronized
metadata. REST handlers never open another camera.

| Method/path | Purpose / input | Response / failures |
| --- | --- | --- |
| POST `/api/v1/pipeline/depth` | Enable/disable; source/checkpoint/device, optional camera_path/camera_key, max_age_s, input_size | State with starting/running/error/stopping; model errors appear asynchronously; 409 current lifecycle/calibration conflict, 422 invalid schema |
| POST `/api/v1/pipeline/depth/select` | Fresh frame_token, raw pixel pair, radius 1–15 | New selection ID in state; 409 expired run/frame or invalid point |
| POST `/api/v1/pipeline/depth/record` | placement_id, no ground truth | State with last_depth_record sample ID/folder; 409 no matching result |
| GET `/api/v1/pipeline/depth/frame.jpg` | run_id, frame_id, selection_id | Exact result RGB JPEG; 409 if replaced, never a newer substitute |
| GET `/api/v1/pipeline/depth/export` | run_id | Attempted measurements JSONL; 409 before recording or for an old run |

Example enable (other fields have documented local defaults):

```json
{"run_id":"CURRENT_RUN","epoch":"CURRENT_EPOCH","enabled":true,"device":"cpu","camera_path":"camera_calibrations/webcam0.json","camera_key":"webcam:0","max_age_s":2.0,"input_size":518}
```

Example selection:

```json
{"run_id":"CURRENT_RUN","epoch":"CURRENT_EPOCH","frame_token":"EXACT_DISPLAYED_TOKEN","pixel":[320.0,240.0],"radius":5}
```

Example record:

```json
{"run_id":"CURRENT_RUN","epoch":"CURRENT_EPOCH","placement_id":"held-out-p01"}
```

Without K, measurement.valid can be true for forward depth while range_m stays
null with reason forward_only_missing_intrinsics. Only finite primary range can
count as a valid range attempt in scoring. Staleness clears both numbers.
System events `depth_result` and `depth_measurement` contain compact values,
IDs, timing and optional artifact references; raw arrays stay in local NPZ files.

Threading: one existing capture owner offers owned read-only RGB to one pending
slot. A dedicated thread loads once and infers outside session/queue locks.
Source/dimensions generation changes discard in-flight results; selection IDs and
minimum frame IDs prevent previous selections from appearing current. Stop hides
results immediately. A blocked native model call can keep a worker STOPPING;
restart is refused until it exits. Recording releases the queue lock before disk I/O.

A real 1920×1080 webcam/CPU worker smoke also produced an exact-frame result.
Its centre-patch age was about 2.91 s, so the software correctly hid both numeric
values as stale. No person was enrolled and no intrinsics or tape truth were
invented. This exercises acquisition/model/worker wiring, not physical range
accuracy or human-selected real-camera browser interaction.

Tested host versions: Python 3.11.13, torch 2.2.2, OpenCV 4.11.0, NumPy 1.26.4.

## Reproduce software checks

```sh
.venv-runtime/bin/python -m pytest
```

```sh
PEEKABOT_DEPTH_MODEL_TESTS=1 PEEKABOT_DEPTH_TEST_IMAGE=.depth-models/source/assets/examples/demo01.jpg .venv-runtime/bin/python -m pytest tests/depth/test_backend.py -k actual
```

```sh
PEEKABOT_BROWSER_TESTS=1 .venv-runtime/bin/python -m pytest tests/depth/test_http.py tests/web/test_pipeline.py -k 'actual_browser or real_browser'
```

```sh
# Retired UI check: use the pre-cleanup snapshot for this historical test.
```

The browser tests use injected depth/perception and validate wiring only. The
separate model smoke uses real weights and a real photo, not a fabricated map.
Neither is a held-out physical distance experiment. Default tests skip optional
real-model/browser checks rather than downloading models or invoking hardware.
