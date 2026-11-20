# Peekabot

Detect a person, verify the selected identity, track their image motion, and
plan how an observer could regain sight of them using a supplied map.

**Current integration:** YOLO → ByteTrack → OSNet identity → recovery supervisor,
with identity-approved observations feeding a short-horizon motion predictor
and a **shared browser dashboard**: live video, selected-person reference, identity
evidence, pixel predictions, recovery state, supplied map, and one episode log.
Iteration 2 adds short-gap forecasts; iteration 3 adds manually calibrated floor
measurements, conditional uncertainty regions and independent range scoring.

> **Coordinate boundary:** video predictions are **image pixels**. Recovery
> plans use **supplied world metres**. Iteration 3 adds a separate, manually
> calibrated floor view; it never replaces the planner's supplied target.
> **Without measured calibration, all floor estimates remain unavailable.**

[Run it](#run-it) · [Architecture](#architecture) · [Read the logic](#where-to-read-the-logic)
· [Python APIs](#python-api-map) · [REST API](#rest-api)
· [Validation](#validation-and-current-limits)

## What each part does

| Module | Responsibility | Main entry point |
| --- | --- | --- |
| [Detector](peekabot/detector/yolo_detector.py) | Detect current person boxes; report capture freshness and failures | `YoloDetector.detect(FramePacket)` |
| [Tracker](peekabot/tracker/byte_tracker.py) | Assign short-term IDs to current detections | `PersonTracker.update(result)` |
| [Identity](peekabot/identity/verifier.py) | Enroll the clicked person; compare current crops against their appearance gallery; approve rebinding to a new tracker ID | `IdentityVerifier.enroll / verify` |
| [Target memory](peekabot/tracker/target_memory.py) | Keep the selected identity, approved tracker binding, and observed center history | `TargetMemory.update_verified` |
| [Motion](peekabot/tracker/motion.py) | Estimate image velocity and extrapolate briefly during a gap; assumes a stationary camera | `predict_motion(history, timestamp_ns)` |
| [Floor measurements](peekabot/recovery/floor.py) | Project manually marked floor contact into metres after measured calibration; optional conditional loss regions | `FloorCalibration / SpatialSession` |
| [Supervisor](peekabot/state_machine/machine.py) | Decide whether to hold, verify, track, plan, move, or declare loss | `Supervisor.observe / tick` |
| [Recovery controller](peekabot/recovery/controller.py) | Connect supervisor, supplied camera pose, viewpoint planning, and waypoint acknowledgments | `RecoveryController` |
| [Planner](peekabot/recovery/viewpoints.py) | Rank visible, reachable viewpoints within a travel budget; use collision-checked A* routes | `choose_viewpoint(scene, camera)` |
| [Native video client](peekabot/recovery/video.py) | Run real inference, connect the modules, render predictions, and process operator input | `python -m peekabot.recovery.video` |
| [Episode log](peekabot/recovery/episode.py) | Correlate evidence, predictions, transitions, plans, and actions in JSONL | `EpisodeLog.write` |
| [Browser session](peekabot/web/pipeline.py) | Own one capture worker, actual models, verifier/controller, frame-token cache, and shared log | `PipelineSession` |
| [Browser service](peekabot/web/app.py) | Serve the live dashboard, guarded pipeline controls/JPEGs, and separate map simulation | `peekabot.web.app:app` |

For iteration objectives, module gates, branch choices and comparison commands,
see [Iterations 2 and 3](docs/recovery/ITERATIONS.md).

## Run it

### 1. Integrated browser pipeline — use this to test the real system

The existing **`.venv-runtime`** contains the real inference dependencies and
OSNet checkpoint. Stop any old server with **Ctrl+C**, then run this **single
command** from the repository root:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open **http://localhost:8000**. The page initially has no camera running.

| Step | Action / expected result |
| --- | --- |
| 1 | Click **Start real pipeline**. Python opens the Mac camera; the browser shows video and actual tracker boxes. Model/camera failures appear on the page. |
| 2 | Click the person you want to follow. The exact displayed frame/track is enrolled; a reference crop appears. |
| 3 | Remain visible. Identity evidence shows MATCH/MISMATCH/UNKNOWN and the supervisor advances VERIFY → TRACK after confirmations. |
| 4 | With the camera still, click **Camera stationary**. Verified centers feed motion prediction; magenta estimates remain in image pixels. |
| 5 | Briefly occlude/reveal the selected person. Watch identity evidence, rebinding status, prediction expiry, and recovery state. The map still uses the supplied stationary world target. |
| 6 | Click **Camera moving** before moving it. Only acknowledge a map waypoint after physically reaching it, using measured geometry. |
| 7 | Download the shared system log if needed. **Clear selected person** resets identity/history/route; **Stop camera** releases capture/models. |

Green boxes are observations; gold boxes indicate the approved binding, which
alone is not current identity confirmation. Magenta circles are predictions.
Iteration 2 adds a green observation trail and dashed blue future positions at
+0.25/+0.5/+1 seconds where the **1.5-second total horizon** permits. Magenta
marks the current estimate and heuristic search region, not a confidence interval.
The default `gap_tolerant` fit uses up to 1 second of accepted observations,
bridging gaps of at most 0.3 seconds. Select `baseline` in Real model settings to
use the original consecutive-frame fit. Both need three samples spanning 0.05 s
for velocity; otherwise they hold position. Longer fitting can lag turns:
accuracy must be measured against hold-last, not inferred from the display.

**Iteration 3 controls:** open **Calibrate and mark an obstacle**. Collect four
or more spread-out floor points, enter their measured X/Y metres and the
camera's ground X/Y, then apply. Mark one obstacle base point or two visible
base endpoints and save a unique measurement ID. A separate floor view shows
horizontal range and marked base width. No measured points are prefilled.
The optional feet proxy and behind-base hypothesis enable expiring heuristic
regions; disappearance alone never proves a hidden person's position.
See [the calibration and comparison walkthrough](docs/recovery/ITERATIONS.md).

A tracker ID never replaces OSNet verification. The server captures the camera;
this does not use browser `getUserMedia`. Keep **one Uvicorn worker** and one
acquisition client. Do not also start the standalone native camera client.

**Recorded playback:** choose **Recorded video** and enter a path on the server
Mac. Use a constant-frame-rate clip. No evaluation recording exists yet; real
recorded-video identity/recovery remains unvalidated. Scene JSON is editable
below the map while stopped; configure measured geometry before a physical trial.

The browser and backend now share the same controller and episode log. The
separate native CLI remains available below; it is not needed for the dashboard.
See [browser integration details](docs/recovery/BROWSER_UI_INTEGRATION.md) for
frame-selection guards, thread ownership, API fields, and source-reading order.

### 2. Map simulation — no camera or models

For a lightweight environment, run these commands **one at a time**:

```sh
python3 -m venv .venv
```

```sh
.venv/bin/python -m pip install -e '.[web,test]'
```

```sh
.venv/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

On the same dashboard, use **Use / reset map simulation**, **Select target**,
then **Move to occluded view** after TRACK. This uses a map-sightline oracle.
Starting real inference from this lightweight environment fails explicitly if
inference dependencies are missing. Stop the camera before switching to simulation.
Interactive API documentation: **http://localhost:8000/docs**.

<details>
<summary>Docker map-service alternative (real Mac camera is not passed into Docker)</summary>

```sh
docker compose -f compose.recovery.integration.yaml up --build
docker compose -f compose.recovery.integration.yaml exec recovery python scripts/smoke_recovery_map.py
```

Compose configuration is validated; Docker image build/runtime remains
unvalidated. This CPU web/test image runs the simulation; the real camera
pipeline requires the host inference environment and checkpoint.

</details>

<details>
<summary>Standalone native client alternative</summary>

```sh
.venv-runtime/bin/python -m peekabot.recovery.video --camera 0 --device cpu --scene configs/recovery_demo.json --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --episode-log episodes/native-001.system.jsonl --stationary-camera
```

This owns a separate native window/controller, not the browser's session.
Click a person to enroll; `m` declares motion, `s` stationarity, Space acknowledges
arrival, and `q` quits. Only declare stationarity when the camera is still.
Use a fresh log path for each run. The supplied example scene is not certified
measured geometry. Do not run this alongside the browser's camera worker.

For repeatable selection on real footage, replace `--camera 0` with
`--video /absolute/path/to/clip.mp4` and add
`--headless --select-frame 30 --select-track-id 1 --output-video episodes/replay-001.avi`.
Choose the frame/ID from the actual recording; absent selections fail explicitly.

</details>

<details>
<summary>Fresh inference environment and model setup</summary>

The validated local runtime uses Python 3.11 with torch 2.2.2, torchvision
0.17.2, NumPy 1.26.4, and OpenCV 4.11.0. The current `.venv-runtime` inherits
those packages from an existing environment; it is not a portable lock file.
For a fresh environment, install compatible torch/torchvision builds first.
The following pins match the locally exercised CPU versions:

```sh
python3.11 -m venv .venv-runtime
.venv-runtime/bin/python -m pip install wheel 'numpy==1.26.4' 'torch==2.2.2' 'torchvision==0.17.2'
.venv-runtime/bin/python -m pip install -e '.[yolo,video,identity,web,test]'
.venv-runtime/bin/python -m pip install --no-deps --no-build-isolation 'git+https://github.com/KaiyangZhou/deep-person-reid.git@f8cd150fdf77e8d9e1ed143b7f308c2c609ded50'
mkdir -p .venv-runtime/models
curl -L --fail --output .venv-runtime/models/osnet_x0_25_msmt17.pth 'https://huggingface.co/kaiyangzhou/osnet/resolve/main/osnet_x0_25_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_softmax_labelsmooth_flip_jitter.pth'
shasum -a 256 .venv-runtime/models/osnet_x0_25_msmt17.pth
```

Expected OSNet SHA-256:
`cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18`.
YOLO may download `yolo11n.pt` on first use. Torchreid's prerequisites must be
installed before its source package. The web/test environment alone cannot
run real inference. See [startup details](docs/recovery/IDENTITY_MOTION_STARTUP.md)
for environment provenance and remaining limitations.

</details>

## Architecture

```mermaid
flowchart TD
    F[Webcam or recorded RGB frame] --> D[YOLO detector]
    D --> T[ByteTrack current observations]
    F --> I[OSNet identity verifier]
    T --> I
    O[Operator selects person] --> I
    I -->|MATCH or unconfirmed evidence| B[IdentityRecoveryBridge]
    B --> S[Recovery supervisor]
    B -->|Approved binding and observed center| M[MotionObservationBridge]
    M --> P[Colin's image-pixel predictor]
    P --> V[Shared browser video and evidence]
    G[Supplied map, target and camera pose] --> C[RecoveryController and planner]
    S --> C
    C -->|State and guidance| V
    C -->|Metric route| L[Shared episode JSONL]
    I --> L
    P --> L
    S --> L
    O --> L
    C --> MAP[Browser map: supplied metres]
    F -->|Frame-token JPEG| V
    V -->|Guarded click / controls| O
```

The browser's **real pipeline mode** runs actual models in a server worker
and shares one verifier, predictor adapter, recovery controller, map guidance,
and episode log. `/api/v1/state` supplies a coherent view; each JPEG and click
uses its exact frame token. A separate lock keeps status reads responsive while
inference runs. Start is asynchronous; stop/error/EOF disable movement guidance.

**Map simulation** is explicit and mutually exclusive with live capture.
The old external-evidence REST contract remains available outside pipeline mode;
while the pipeline is active, browser users cannot inject identity approval.
The standalone native CLI is still an independent alternative.

### Why the integration works this way

| Decision | Logic and reason |
| --- | --- |
| Separate presence from identity | A detector box or unchanged tracker ID cannot prove it is the selected person. OSNet verification supplies confirmation. |
| Gate motion history on approved binding | A candidate can MATCH before new-ID rebinding is approved. Only observations on the approved binding update history. |
| Preserve unknown availability | Failed/stale inference calls the watchdog; it does not invent a negative visual observation. Missing or ambiguous target evidence is unconfirmed. |
| Keep predictions out of evidence | Extrapolated centers are never fed back into tracking history or supervisor confirmation. |
| Require a stationary camera | Colin's model estimates image motion. Camera movement invalidates that velocity, so movement declarations clear history. |
| Keep the planner target supplied | Optional calibrated floor-contact estimates appear in a separate view. Camera localization and moving-target map integration remain unavailable. |
| Separate replay and freshness clocks | Constant-rate replay uses frame index/FPS for motion and supervisor timing; detector/identity freshness uses host monotonic decode time. Live recovery uses a running monotonic clock. |
| Pair images with evidence | JPEGs and metadata share immutable tokens. Clicks include frame, run, and selection generation; cached selections expire after 3 seconds. |
| Version commands and routes | REST epochs reject old-session writes; plan IDs and waypoint indices reject obsolete or duplicate arrival acknowledgments. |
| Separate decisions from outcomes | System events record what the software did. Human ground truth goes into an independent sidecar that runtime never reads. |

### Recovery states

| State | Meaning |
| --- | --- |
| IDLE | No selected target |
| VERIFY | Hold guidance while collecting consecutive identity confirmations |
| TRACK | Selected target confirmed |
| COAST | Brief loss tolerance |
| PLAN | Choose a visible, reachable viewpoint and collision-checked route |
| MOVE | Present movement guidance; operator acknowledges each arrival |
| LOST | Deadline expired or no feasible route; explicit reselection/reset needed |

Default supervisor settings: **3 confirmations**, **0.5 s coast**, **1 s frame
silence**, and **30 s deadline**. Replanning preserves the original recovery
deadline. Only MOVE permits movement guidance; VERIFY pauses it.

## Where to read the logic

Start here rather than reading every file in the repository:

| Order | File / functions | What to look for |
| --- | --- | --- |
| 1 | [web/pipeline.py](peekabot/web/pipeline.py): `start`, `_run`, `enroll`, `stop` | Browser session ownership, real runtime, worker loop, bounded exact-frame enrollment, and cleanup |
| 1b | [web/app.py](peekabot/web/app.py), [pipeline.js](peekabot/web/static/pipeline.js) | Guarded HTTP endpoints → frame-matched browser rendering/clicks; [video.py](peekabot/recovery/video.py) remains the standalone alternative |
| 2 | [identity_bridge.py](peekabot/recovery/identity_bridge.py): `enroll`, `update` | How actual verifier results become supervisor evidence and approved motion samples |
| 3 | [motion_bridge.py](peekabot/recovery/motion_bridge.py): `update`, `set_stationary` | Observation-only history, expiry, stationarity reset, and explicit pixel metadata |
| 4 | [motion.py](peekabot/tracker/motion.py): `predict_motion` | Selectable baseline and short-gap line fits; forecasts share a 1.5 s lifetime |
| 4b | [floor.py](peekabot/recovery/floor.py), [spatial.js](peekabot/web/static/spatial.js) | Measured plane mapping, bounded footprint, manual base range, explicit assumptions, separate canvas |
| 5 | [controller.py](peekabot/recovery/controller.py): `_maybe_plan`, `acknowledge`, `set_camera` | Planning, route versions, measured pose changes, and operator arrival guards |
| 6 | [machine.py](peekabot/state_machine/machine.py): `observe`, `_advance`, `request_replan` | Confirmation streaks, silence/loss deadlines, and transitions |
| 7 | [viewpoints.py](peekabot/recovery/viewpoints.py), [planning.py](peekabot/recovery/planning.py), [geometry.py](peekabot/recovery/geometry.py) | Candidate ranking, four-neighbour A*, inflated-obstacle clearance, and line of sight |
| 8 | [episode.py](peekabot/recovery/episode.py), [annotation script](scripts/annotate_recovery_episode.py) | Correlated JSONL events and separate human labels |
| 9 | [scene_metrics.py](peekabot_metrics_toolkit/scene_metrics.py) | Join logged base measurements to independent tape labels; range/width MAE and RMSE |

**Implementation provenance:** the detector, baseline tracker, supervisor,
map geometry/planner, and local demo were retained. The recovery delivery added
the controller, REST map, and replanning extension. The follow-up integrated the
identity branch (`1343c26`) and Colin's predictor (`10be0ba`), and added the two
bridges, native orchestration/overlay, shared logging, annotation tool, and
connection tests. The browser follow-up adds a shared session worker, token-matched
JPEG transport, browser enrollment/reference/evidence/prediction controls, and
unit/HTTP/Chromium tests. The identity backend has a small explicit-CPU import fix;
Colin's original fit remains selectable; iteration 2 adds the bounded short-gap policy. Iteration 3 adds manual floor calibration without changing planner geometry. See [merge notes](docs/recovery/LOCAL_INTEGRATION.md).

## Python API map

Import paths identify the concrete interfaces to use in your own code:

| Import / interface | Input → output |
| --- | --- |
| `peekabot.detector.FramePacket`, `YoloDetector.detect(packet)` | RGB, source/frame IDs, capture ns → `DetectionFrameResult` |
| `peekabot.tracker.byte_tracker.PersonTracker.update(result)` | Detection result → current observed track dictionaries; `None` if unavailable |
| `peekabot.identity.IdentityVerifier.enroll(frame, selected)` | `IdentityFrame` + observed track → UID/binding enrollment result |
| `IdentityVerifier.verify(frame, tracks, upstream_available=True)` | Current crops → `IdentityFrameResult` with MATCH/MISMATCH/UNKNOWN, scores, reason, binding, `target_confirmed` |
| `peekabot.recovery.identity_bridge.IdentityRecoveryBridge(controller, verifier, log)` | External controller + verifier + log; `update` returns `(identity_result, accepted_track_or_None, snapshot)` |
| `peekabot.recovery.motion_bridge.MotionObservationBridge(log, stationary=False)` | `update(frame, accepted, motion_t_ns=...)` → pixel-frame prediction metadata and nullable prediction |
| `peekabot.tracker.motion.predict_motion(history, t_capture_ns)` | Observed center history → nullable `MotionPrediction(center, velocity_px_s, seconds_missing, search_radius_px)` |
| `peekabot.state_machine.Supervisor` | `select_target(now)`, `observe(bool, now)`, `tick(now)`, `planned(bool, now)`, `request_replan(now)` → State |
| `peekabot.recovery.RecoveryController(scene, mode='external', episode_log=log)` | `select_target`, `observe`, `tick`, `set_camera`, `acknowledge`, `snapshot` → JSON-ready snapshot |
| `peekabot.recovery.viewpoints.choose_viewpoint(scene, camera)` | Supplied metric scene/pose → `RecoveryPlan(selected, candidates, yaw)` |
| `peekabot.recovery.planning.plan_path(scene, start, goal)` | Metric endpoints → safe Point tuple or `None` |
| `peekabot.web.pipeline.PipelineSession(runtime_factory=RealPipelineRuntime, episode_dir="episodes")` | `start(config)`, `enroll`, `clear`, `stationary`, `pose`, `acknowledge`, `stop`, `snapshot` own one real browser episode |
| `peekabot.recovery.episode.EpisodeLog(path)` | `write(kind, ...)` → flushed JSONL event; `close()` releases file |

Tracks carry `track_id`, `detection_id`, `frame_id`, `t_capture_ns`, `bbox_xyxy`,
`center`, `score`, and `observed`. Source/frame/timestamp matching prevents
stale crops from becoming current identity evidence. Motion centers are pixels,
velocity is px/s, capture stamps are ns; supervisor direct calls use seconds.
A controller snapshot includes state, supplied scene/camera, selected target,
plan/version, next waypoint, guidance permissions, yaw, and evidence status.

## REST API

These endpoints belong to the shared browser service. See the [full browser contract](docs/recovery/BROWSER_UI_INTEGRATION.md#http-contract) for request fields.

| Method | Path | Request / purpose |
| --- | --- | --- |
| GET | `/healthz` | Service liveness; does not assert camera/model readiness |
| GET | `/api/v1/state` | Read snapshot and current `epoch` |
| POST | `/api/v1/reset` | Scene fields + `mode: simulation` or `external`; returns new epoch |
| POST | `/api/v1/select` | `epoch`, `target_id`; returns VERIFY and rotates epoch |
| POST | `/api/v1/observations` | `epoch`, `target_confirmed`, `sequence`, `source_id`; external evidence only |
| POST | `/api/v1/pose` | `epoch`, `position: {x, y}` in metres; invalidate/replan route |
| POST | `/api/v1/waypoints/ack` | `epoch`, `plan_id`, `waypoint_index`; acknowledge current arrival |
| POST | `/api/v1/pipeline/start` | Current `epoch`, source/model settings; asynchronous real source startup |
| POST | `/api/v1/pipeline/stop` | `run_id`, `epoch`; bounded camera/model shutdown |
| POST | `/api/v1/pipeline/enroll` | `run_id`, `epoch`, `frame_token`, `track_id`; exact displayed crop |
| POST | `/api/v1/pipeline/clear` | `run_id`, `epoch`; clear identity/history/route and rotate epoch |
| POST | `/api/v1/pipeline/stationary` | `run_id`, `epoch`, strict `stationary` bool; clear prior velocity |
| GET | `/api/v1/pipeline/frames/{token}.jpg` | `run_id` query; exact original-size JPEG, no cache |
| GET | `/api/v1/pipeline/reference/{token}.jpg` | `run_id` query; current reference crop only |
| GET | `/api/v1/pipeline/episode` | `run_id` query; flushed shared system JSONL download |

Use the **latest returned epoch** for every non-reset write, including after
selection. Evidence sequences must increase within a stable source. GET state
does not add confirmation evidence. Stale commands return 409; invalid fields
return 422. The legacy observations endpoint accepts identity decisions only outside real pipeline
mode; active pipeline evidence is owned by the verifier. Pixels never enter metric pose fields.
See [full request examples](docs/recovery/API.md), [live Swagger](http://localhost:8000/docs),
and [generated reference](docs/recovery/API_REFERENCE.md).

## Episode logs and human outcomes

The browser session and standalone native client each write one shared **system JSONL** stream with an episode UUID,
event sequence, frame/capture metadata, and logging time. Events cover model
configuration, capture/tracks, identity evidence, predictions, supervisor
transitions, metric plans, operator actions, and failures. It does not store
raw images or embedding vectors. The standalone CLI's `--output-video` stores
the overlay separately; browser capture is not automatically recorded.

Add human outcome labels to a **different file** after reviewing a trial:

```sh
.venv/bin/python scripts/annotate_recovery_episode.py \
  --system-log episodes/webcam-001.system.jsonl \
  --annotations episodes/webcam-001.ground-truth.jsonl \
  --start-frame 30 --end-frame 120 \
  --outcome recovered-correct-person --annotator operator
```

Those frame numbers and the outcome are human annotations, not automatic
success claims. The tool rejects the system log as its output destination.
The browser creates `episodes/browser-<run-id>.system.jsonl` automatically and
shares it across all live modules and operator actions. The native alternative
creates its own independent episode. Raw video is not recorded automatically.

## Baseline recording and metrics

The [metrics toolkit](peekabot_metrics_toolkit/README.md) records the **native**
pipeline's clean processed video, overlays, timestamped events, and code/config/model
fingerprints. It then combines those logs with **independent human labels** to
score recovery, wrong confirmations, coverage, prediction availability, latency,
and constant-velocity forecast error versus holding the last position.

Stop the browser camera first, then record one trial from the repository root:

```sh
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py record --condition short_occlusion --camera 0 --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --stationary-camera
```

Click your target once; `q` finishes and prints the trial folder. Replace
`TRIAL_FOLDER` below with that name, and run each command separately:

```sh
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py annotate baseline_runs/TRIAL_FOLDER --annotator your-name
```

```sh
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py score baseline_runs/TRIAL_FOLDER
```

```sh
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py summary --root baseline_runs
```

Recordings/results stay ignored under `baseline_runs/`. Scoring needs only the
standard library; recording/review need the inference/video environment. The
optional installed command is `peekabot-metrics` after reinstalling the project.
Do a **10-second webcam/review practice run** before collecting data. Automated
codec/annotation tests use synthetic inputs and do not establish real identity
accuracy. Forecast evaluation requires finalized continuous-visibility labels;
it evaluates logged velocity against future independent boxes and hold-last. Use
`--motion-policy baseline|gap_tolerant` to select the algorithm; `--policy` is only
a report label. Floor-range evaluation uses a separate `scene-score` command
and held-out tape labels; the native recorder does not collect browser calibration.

## Tests

```sh
# Full suite in the existing real-inference environment:
.venv-runtime/bin/python -m pytest

# Browser session unit/HTTP tests (explicit synthetic runtime):
.venv-runtime/bin/python -m pytest tests/web/test_pipeline.py

# JavaScript frame-pairing and click/control checks:
.venv-runtime/bin/node scripts/test_pipeline_ui.cjs

# Opt-in actual Chromium, synthetic source (install playwright + Chromium first):
PEEKABOT_BROWSER_TESTS=1 .venv-runtime/bin/python -m pytest tests/web/test_pipeline.py -k real_browser

# Actual camera/models through isolated HTTP; no auto-enrollment:
.venv-runtime/bin/python scripts/smoke_browser_pipeline.py --camera 0 --frames 3

# Live HTTP recovery check, with local socket access:
.venv/bin/python scripts/run_integration_checks.py
```

<details>
<summary>Optional UI checks and original detector/demo commands</summary>

```sh
# Node 20+ required for UI logic; Playwright/Chromium for a real browser:
.venv/bin/python scripts/run_integration_checks.py --ui
npm ci
npx playwright install chromium
.venv/bin/python scripts/run_integration_checks.py --browser

# Original detector entry points (inference extras required):
.venv-runtime/bin/python examples/run_detector_image.py path/to/image.jpg
.venv-runtime/bin/python examples/run_detector_video.py path/to/video.mp4
.venv-runtime/bin/python examples/run_detector_webcam.py --camera 0
```

The older standard-library demo is documented in
[README_Recovery_Demo.md](README_Recovery_Demo.md) and uses `compose.recovery.yaml`.
The separate [operator-approval REST client](examples/run_recovery_tracking_webcam.py)
uses `v` approval and a same-ID continuation proxy; it is not the OSNet pipeline.
Use one acquisition client at a time.

</details>

## Validation and current limits

| Verified | Still needs validation / implementation |
| --- | --- |
| **Iteration 3: 214 Python tests passed**, 1 opt-in browser test skipped by default; one TestClient deprecation warning. Iteration 2: 192 passed | Real recorded-video identity/occlusion recovery: no recording exists yet |
| Actual Chromium dashboard test passed with a synthetic source: enrollment/reference/predictions/clear/stop/simulation | Real selected-person recognition and physical recovery in the browser |
| Real OSNet CPU warmup and checkpoint checksum passed | Similarity/freshness calibration on project footage |
| Real HTTP camera smoke: **3 real 1920×1080 frames**, detector OK; token-matched JPEG and Stop cleanup passed | No target was enrolled in that smoke run: identity NOT_ENROLLED, predictions null |
| Synthetic calibrated-floor geometry and guarded browser controls passed | Real held-out floor-range accuracy, camera localization and moving-target planner integration |
| Node frame-pairing tests and JS syntax passed; Compose configuration validated | Docker runtime and real recorded-video/physical recovery remain unvalidated |

Synthetic contract tests use the explicitly declared `FakeIdentityBackend`.
The production video client has no simulated inference fallback. The planner
assumes a supplied stationary world target and known obstacle footprints;
its route is guidance, not proof that travel occurred. No performance benchmark
or end-to-end physical recovery claim is included.

**Next validation input:** a stationary-camera recording with a selected target,
occlusion, distractors, and reappearance.

Current iteration gates and final checks: [ITERATIONS.md](docs/recovery/ITERATIONS.md).

Further reading: [exact startup/provenance](docs/recovery/IDENTITY_MOTION_STARTUP.md)
· [recovery architecture](docs/recovery/ARCHITECTURE.md)
· [integration history](docs/recovery/LOCAL_INTEGRATION.md)
· [debugging](docs/recovery/DEBUGGING.md)
· [detector contract](Document/Peekabot_M1A_Detector_Technical_Spec.md)
· [identity contract](Document/Peekabot_M2_Identity_Verification_Technical_Spec.md)
