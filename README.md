# Peekabot

Detect a person, verify the selected identity, track their image motion, and
plan how an observer could regain sight of them using a supplied map.

**Current integration:** YOLO → ByteTrack → OSNet identity → recovery supervisor,
with identity-approved observations feeding a short-horizon motion predictor
and native video overlay. The browser map is a separate simulation/REST service.

> **Coordinate boundary:** video predictions are **image pixels**. Recovery
> plans use **supplied world metres**. There is no validated conversion between
> them, so predictions never replace the map's supplied target position.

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
| [Supervisor](peekabot/state_machine/machine.py) | Decide whether to hold, verify, track, plan, move, or declare loss | `Supervisor.observe / tick` |
| [Recovery controller](peekabot/recovery/controller.py) | Connect supervisor, supplied camera pose, viewpoint planning, and waypoint acknowledgments | `RecoveryController` |
| [Planner](peekabot/recovery/viewpoints.py) | Rank visible, reachable viewpoints within a travel budget; use collision-checked A* routes | `choose_viewpoint(scene, camera)` |
| [Native video client](peekabot/recovery/video.py) | Run real inference, connect the modules, render predictions, and process operator input | `python -m peekabot.recovery.video` |
| [Episode log](peekabot/recovery/episode.py) | Correlate evidence, predictions, transitions, plans, and actions in JSONL | `EpisodeLog.write` |
| [Browser service](peekabot/web/app.py) | Expose the supplied-map simulation and external-evidence REST contract | `peekabot.web.app:app` |

## Run it

Choose **one** runtime below. The native client owns its controller in-process;
it does **not** require Uvicorn or send its predictions to the browser map.

### 1. Browser map — fastest demo, no models or camera

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[web,test]'
.venv/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open **http://localhost:8000**. Select the target, wait for TRACK, move to an
occluded view, and acknowledge waypoints. This mode uses a supplied-map
sightline oracle, not camera identity inference.

Interactive API docs: **http://localhost:8000/docs**.
Use **one worker**: the service holds one in-memory session.

<details>
<summary>Docker alternative for the map service</summary>

```sh
docker compose -f compose.recovery.integration.yaml up --build
docker compose -f compose.recovery.integration.yaml exec recovery python scripts/smoke_recovery_map.py
```

Compose configuration was validated; image execution remains unverified because
the Docker daemon was unavailable. The image build gates startup on Python tests.

</details>

### 2. Real identity + motion + recovery — native video window

The existing **`.venv-runtime`** has the real inference dependencies and verified
OSNet checkpoint. From this repository root:

```sh
.venv-runtime/bin/python -m peekabot.recovery.video \
  --camera 0 --device cpu \
  --scene configs/recovery_demo.json \
  --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth \
  --episode-log episodes/webcam-001.system.jsonl \
  --stationary-camera
```

Use a **fresh log filename** for each trial. CPU is explicit because automatic
MPS selection failed on torchvision NMS on this machine. The supplied scene
above is a demo configuration, not certified measured geometry; replace its
path with your measured scene JSON for a physical trial.

| Control | Meaning |
| --- | --- |
| Click a person box | Enroll that person's current crop and start VERIFY |
| `m` | Declare camera motion; disable prediction and clear motion history |
| `s` | Declare the camera stationary again; begin a fresh motion history |
| Space | Acknowledge physical arrival at the next current-plan waypoint; also disable prediction |
| `q` / Escape | Quit and release resources |

Only pass `--stationary-camera` when that assumption holds. Without it,
predictions remain off until `s`. Green boxes are tracker observations;
magenta marks are image-space motion estimates. A tracker ID alone never
confirms identity in this client. Waypoints are operator guidance, not robot control.

**Recorded playback:** replace `--camera 0` with `--video /absolute/path/to/clip.mp4`.
For repeatable selection, add `--headless --select-frame 30 --select-track-id 1`
and optionally `--output-video episodes/replay-001.avi`. Choose the frame/ID
from the actual recording; the command fails if they are absent. Use a
constant-frame-rate clip and a new log path for each replay.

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
    P --> V[Native video overlay]
    G[Supplied map, target and camera pose] --> C[RecoveryController and planner]
    S --> C
    C -->|State and guidance| V
    C -->|Metric route| L[Shared episode JSONL]
    I --> L
    P --> L
    S --> L
    O --> L
```

The **browser service is a separate process/session** around the same recovery
controller. Its default simulation generates map-sightline evidence. Its
external mode accepts explicit identity decisions through REST; it does not
run YOLO, OSNet, or the predictor itself. The native client's live state,
predictions, and episode log are not automatically shared with that service.

### Why the integration works this way

| Decision | Logic and reason |
| --- | --- |
| Separate presence from identity | A detector box or unchanged tracker ID cannot prove it is the selected person. OSNet verification supplies confirmation. |
| Gate motion history on approved binding | A candidate can MATCH before new-ID rebinding is approved. Only observations on the approved binding update history. |
| Preserve unknown availability | Failed/stale inference calls the watchdog; it does not invent a negative visual observation. Missing or ambiguous target evidence is unconfirmed. |
| Keep predictions out of evidence | Extrapolated centers are never fed back into tracking history or supervisor confirmation. |
| Require a stationary camera | Colin's model estimates image motion. Camera movement invalidates that velocity, so movement declarations clear history. |
| Keep pixels and metres separate | There is no calibration/localization bridge. The planner retains the supplied stationary world target. |
| Separate replay and freshness clocks | Constant-rate replay uses frame index/FPS for motion and supervisor timing; detector/identity freshness uses host monotonic decode time. Live recovery uses a running monotonic clock. |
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
| 1 | [video.py](peekabot/recovery/video.py): `run`, `main` | The overall wiring: setup → clocks → capture → identity → motion → overlay → operator input → cleanup |
| 2 | [identity_bridge.py](peekabot/recovery/identity_bridge.py): `enroll`, `update` | How actual verifier results become supervisor evidence and approved motion samples |
| 3 | [motion_bridge.py](peekabot/recovery/motion_bridge.py): `update`, `set_stationary` | Observation-only history, expiry, stationarity reset, and explicit pixel metadata |
| 4 | [motion.py](peekabot/tracker/motion.py): `predict_motion` | Colin's line fit over up to 0.5 s of uninterrupted observations; prediction expires after 1.5 s |
| 5 | [controller.py](peekabot/recovery/controller.py): `_maybe_plan`, `acknowledge`, `set_camera` | Planning, route versions, measured pose changes, and operator arrival guards |
| 6 | [machine.py](peekabot/state_machine/machine.py): `observe`, `_advance`, `request_replan` | Confirmation streaks, silence/loss deadlines, and transitions |
| 7 | [viewpoints.py](peekabot/recovery/viewpoints.py), [planning.py](peekabot/recovery/planning.py), [geometry.py](peekabot/recovery/geometry.py) | Candidate ranking, four-neighbour A*, inflated-obstacle clearance, and line of sight |
| 8 | [episode.py](peekabot/recovery/episode.py), [annotation script](scripts/annotate_recovery_episode.py) | Correlated JSONL events and separate human labels |

**Implementation provenance:** the detector, baseline tracker, supervisor,
map geometry/planner, and local demo were retained. The recovery delivery added
the controller, REST map, and replanning extension. The follow-up integrated the
identity branch (`1343c26`) and Colin's predictor (`10be0ba`), and added the two
bridges, native orchestration/overlay, shared logging, annotation tool, and
connection tests. The identity backend has a small explicit-CPU import fix;
Colin's predictor remains unchanged. See [merge notes](docs/recovery/LOCAL_INTEGRATION.md).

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
| `peekabot.recovery.episode.EpisodeLog(path)` | `write(kind, ...)` → flushed JSONL event; `close()` releases file |

Tracks carry `track_id`, `detection_id`, `frame_id`, `t_capture_ns`, `bbox_xyxy`,
`center`, `score`, and `observed`. Source/frame/timestamp matching prevents
stale crops from becoming current identity evidence. Motion centers are pixels,
velocity is px/s, capture stamps are ns; supervisor direct calls use seconds.
A controller snapshot includes state, supplied scene/camera, selected target,
plan/version, next waypoint, guidance permissions, yaw, and evidence status.

## REST API

These endpoints belong to the separate browser map service.

| Method | Path | Request / purpose |
| --- | --- | --- |
| GET | `/healthz` | Service liveness; does not assert camera/model readiness |
| GET | `/api/v1/state` | Read snapshot and current `epoch` |
| POST | `/api/v1/reset` | Scene fields + `mode: simulation` or `external`; returns new epoch |
| POST | `/api/v1/select` | `epoch`, `target_id`; returns VERIFY and rotates epoch |
| POST | `/api/v1/observations` | `epoch`, `target_confirmed`, `sequence`, `source_id`; external evidence only |
| POST | `/api/v1/pose` | `epoch`, `position: {x, y}` in metres; invalidate/replan route |
| POST | `/api/v1/waypoints/ack` | `epoch`, `plan_id`, `waypoint_index`; acknowledge current arrival |

Use the **latest returned epoch** for every non-reset write, including after
selection. Evidence sequences must increase within a stable source. GET state
does not add confirmation evidence. Stale commands return 409; invalid fields
return 422. This API accepts identity decisions, not raw video or predictions.
See [full request examples](docs/recovery/API.md), [live Swagger](http://localhost:8000/docs),
and [generated reference](docs/recovery/API_REFERENCE.md).

## Episode logs and human outcomes

The native client writes one shared **system JSONL** stream with an episode UUID,
event sequence, frame/capture metadata, and logging time. Events cover model
configuration, capture/tracks, identity evidence, predictions, supervisor
transitions, metric plans, operator actions, and failures. It does not store
raw images or embedding vectors. `--output-video` stores the overlay separately.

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
Logging is wired into the native client; the separate browser service does
not automatically share that episode stream.

## Tests

```sh
# Full suite in the existing real-inference environment:
.venv-runtime/bin/python -m pytest

# Focus on the new connections (synthetic fixtures; no real ReID accuracy claim):
.venv-runtime/bin/python -m pytest tests/recovery/test_identity_bridge.py tests/recovery/test_motion_bridge.py tests/recovery/test_episode.py tests/tracker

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
| **151 Python tests passed**, one TestClient deprecation warning | Real recorded-video identity/occlusion recovery: no recording exists yet |
| Live HTTP recovery check passed | Selected-person recognition and physical recovery; interactive-window inspection |
| Real OSNet CPU warmup and checkpoint checksum passed | Similarity/freshness calibration on project footage |
| CPU webcam smoke: **3 real 1920×1080 frames**, detector OK | No target was enrolled in that smoke run: identity NOT_ENROLLED, predictions null |
| Prediction coordinate checks, map invariance, separate annotation tests passed | Pixel-to-world conversion, camera localization, moving-target world estimation |
| Compose configuration validated | Docker execution; Node/browser checks unavailable in the earlier environment |

Synthetic contract tests use the explicitly declared `FakeIdentityBackend`.
The production video client has no simulated inference fallback. The planner
assumes a supplied stationary world target and known obstacle footprints;
its route is guidance, not proof that travel occurred. No performance benchmark
or end-to-end physical recovery claim is included.

**Next validation input:** a stationary-camera recording with a selected target,
occlusion, distractors, and reappearance.

Further reading: [exact startup/provenance](docs/recovery/IDENTITY_MOTION_STARTUP.md)
· [recovery architecture](docs/recovery/ARCHITECTURE.md)
· [integration history](docs/recovery/LOCAL_INTEGRATION.md)
· [debugging](docs/recovery/DEBUGGING.md)
· [detector contract](Document/Peekabot_M1A_Detector_Technical_Spec.md)
· [identity contract](Document/Peekabot_M2_Identity_Verification_Technical_Spec.md)
