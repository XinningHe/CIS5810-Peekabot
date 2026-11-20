# Identity, motion, and recovery integration

## Browser startup (recommended)

The real pipeline is now integrated into the browser. Start the server with
`.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1`,
open http://localhost:8000, click Start real pipeline, and click a current person
box to enroll. Video, identity/reference, prediction, supervisor, supplied map,
and episode log share one backend session. See [BROWSER_UI_INTEGRATION.md](BROWSER_UI_INTEGRATION.md)
for the complete browser contract and current validation. The native CLI below
remains a standalone alternative; do not run both camera clients together.

## Source inspection

`git fetch origin` refreshed the remote references without changing branches.
Neither identity verification nor motion prediction was initially in the
working tree. Integrated the actual source and tests from:

| Module | Remote branch | Latest inspected commit |
| --- | --- | --- |
| Requested identity work (Git author XinningHe) | origin/feature/identity-verification | 1343c261458b0b484ed44eb76685f5888c429b53 |
| Colin's predictor | origin/colin/motion-prediction | 10be0ba161bf661dab4ae6a6951b1dd88a158965 |

No missing module was recreated. The original predictor fit is retained as
`baseline`; iteration 2 adds a selectable `gap_tolerant` fit (the bridge default).
The identity source has one compatibility adjustment: explicit CPU device
resolution returns before importing torch. Actual OSNet extraction still
requires torch and torchreid. This lets the upstream injected-extractor CPU
tests run without installing torch in the lightweight test environment.
The compatible TargetMemory changes retain its legacy methods.

## Actual interfaces and connections

1. `PersonTracker.update(DetectionFrameResult)` returns current observation
   dictionaries or `None` when upstream is unavailable. `IdentityFrame` wraps
   the same original RGB image, frame ID, source ID, and capture timestamp.
   `IdentityVerifier.enroll(frame, selected_track)` creates the selected UID;
   `verify(frame, tracks, upstream_available=...)` returns `IdentityFrameResult`.
   `target_confirmed` is true for MATCH. MISMATCH, ambiguity, and no candidates
   are unconfirmed; unavailable/error/stale results advance the recovery
   watchdog without manufacturing a negative detection. Duplicate frames and
   source changes are rejected at the bridge. The recovery supervisor receives
   verifier evidence, never a detector confidence or same-ID approval proxy.
2. Identity-accepted observations update `TargetMemory.update_verified` only
   on the verifier's approved binding. A new tracker ID cannot update motion
   history while rebinding is pending. `predict_motion(history, t_capture_ns)`
   consumes dictionaries containing frame ID, timestamp, and center. Its
   `MotionPrediction` contains center, velocity_px_s, seconds_missing, and
   search_radius_px. `baseline` fits consecutive observations over 0.5 seconds;
   `gap_tolerant` fits up to 1 second while rejecting timestamp gaps over 0.3 s.
   Both expire after 1.5 seconds. Additive forecast offsets share that lifetime.
   Predictions never become new observations.
3. `draw_prediction` draws directly on the unscaled original video. Metadata
   explicitly identifies original-image pixels, top-left origin, x right,
   y down, image dimensions, source, and timebase. The overlay rejects a
   dimension mismatch. Predictions outside the image retain their numeric
   value; rendering does not clamp or convert them into map positions.

The native video client owns its own external-mode RecoveryController, verifier,
predictor adapter, and log. The browser now has an equivalent shared session
using these same bridges; it displays its own worker's video/predictions and
controller state. It does not attach to a separately running native client.
The older operator-approval example remains a separate legacy entry point.

Prediction requires an explicitly declared stationary camera. Default is off.
Press `m` before moving the camera; press `s` only once it is stationary again.
Both operations clear the motion history. A waypoint acknowledgment also
disables prediction and clears history. Camera stationarity is an operator
declaration, not estimated visual odometry.

## Startup in this working tree

**Local setup example:** run from `/Users/viru/Desktop/CIS5810-Peekabot`. `.venv` is the Python 3.13
web/test/video environment. `.venv-runtime` is Python 3.11, created using
`/usr/local/Caskroom/miniconda/base/envs/cis5810-p7/bin/python -m venv --system-site-packages .venv-runtime`.
It inherits torch 2.2.2, torchvision 0.17.2, NumPy 1.26.4, and OpenCV 4.11.0.
The optional yolo/video/identity/web/test dependencies were installed into it.
It is a local runtime environment, not a portable locked environment.

Installed Torchreid using the identity branch's exact source revision:

```sh
.venv-runtime/bin/python -m pip install -e '.[yolo,video,identity,web,test]'
.venv-runtime/bin/python -m pip install --no-deps --no-build-isolation 'git+https://github.com/KaiyangZhou/deep-person-reid.git@f8cd150fdf77e8d9e1ed143b7f308c2c609ded50'
```

The OSNet checkpoint is already downloaded to
`.venv-runtime/models/osnet_x0_25_msmt17.pth`. Its verified SHA-256 is
`cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18`.
YOLO's configured `yolo11n.pt` was downloaded to the repository root and is
ignored by Git. Both inference backends are real; there is no fake-backend
option in this client. Source/config/model metadata are included in the log.

Interactive webcam startup (choose a fresh log filename for every trial):

```sh
.venv-runtime/bin/python -m peekabot.recovery.video --camera 0 --device cpu --scene configs/recovery_demo.json --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --episode-log episodes/webcam-001.system.jsonl --stationary-camera
```

Click a current person box to enroll that person. `q` quits. Space acknowledges
the current waypoint only after the operator has physically reached it. No
robot control is executed. Do not declare stationarity while moving.
Without `--stationary-camera`, predictions remain disabled until `s`.
Use CPU here: automatic MPS selection failed on torchvision NMS on this machine.

The scene command above uses the existing supplied demo configuration unchanged.
Its dimensions are not certified measurements. Use `--scene /absolute/path/to/your-measured-scene.json`
for the actual measured map, with the same schema. The stationary world target
and map are never replaced by image predictions. Iteration 3 adds only a separate
browser floor-contact projection after measured calibration; no moving-target
planner integration or camera localization. See [iteration startup](ITERATIONS.md).

## Recorded video validation, when a recording exists

No real recording was available; the user confirmed none exists yet. A short
stationary-camera recording with target selection, occlusion, distractors, and
reappearance is needed to validate real recognition and recovery. Do that
before relying on this pipeline's physical recovery behavior.

Interactive review, replacing `/absolute/path/to/recording.mp4` with the real file:

```sh
.venv-runtime/bin/python -m peekabot.recovery.video --video /absolute/path/to/recording.mp4 --device cpu --scene configs/recovery_demo.json --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --episode-log episodes/review-001.system.jsonl --stationary-camera
```

For repeatable selection after identifying a suitable frame and track ID in
that recording, use `--headless --select-frame 30 --select-track-id 1 --output-video episodes/replay-001.avi`
in the same command, with a fresh episode-log path. The numbers are examples;
the command fails explicitly if the chosen track is absent or the frame is
beyond EOF. Output files and episode logs are never silently overwritten.

Recorded playback uses `frame_index / FPS` as its supervisor and motion clock:
use a constant-frame-rate recording. Detector/verifier freshness still uses
host monotonic decode timestamps, not video times masquerading as live capture.
Logs distinguish those timestamps. Webcam timestamps are host acquisition
timestamps after read, not sensor-provided hardware timestamps. The configured
freshness thresholds and identity similarity thresholds require real-video
evaluation; synthetic tests do not calibrate them.

## Shared episode log and separate outcomes

`peekabot-episode/1` JSONL events share an episode UUID, event index, capture
timestamp, frame ID, and monotonic logging timestamp. They include capture
status/tracks, full identity evidence/reasons/scores/binding, predictions and
coordinate metadata, supervisor snapshots/transitions (including PLAN before
synchronous planning completes), world-map plans, and operator actions.
Raw RGB images and embeddings are not written to this metadata log.

Ground-truth labels are written only by a separate annotation command, and are
never loaded by the runtime:

```sh
.venv/bin/python scripts/annotate_recovery_episode.py --system-log episodes/webcam-001.system.jsonl --annotations episodes/webcam-001.ground-truth.jsonl --start-frame 30 --end-frame 120 --outcome recovered-correct-person --annotator operator
```

The annotation file has its own schema and links to the episode UUID. The
command rejects the system log as an annotation destination. System logs do
not label their own recovery decisions as ground-truth success.

## Validation and remaining blockers

- Stage 1: 35 identity/bridge tests passed before connecting motion.
- Stage 2: 4 predictor/adapter tests passed before connecting the overlay.
- Stage 3: 8 bridge/predictor/overlay tests passed, including map invariance
  and explicit PLAN/MOVE logging. These use explicitly synthetic fixtures and
  the branch's FakeIdentityBackend, not simulated results in the real client.
- Full merged lightweight suite: 150 passed before the additional annotation
  separation test. Final runtime suite results are recorded in LOCAL_INTEGRATION.md.
- Existing live HTTP recovery integration check passed.
- Actual OSNet CPU warmup passed with the verified checkpoint, output dimension 512.
- First physical acquisition probe failed OS authorization. Automatic-device
  pipeline startup then failed on MPS NMS. The explicit CPU retry acquired
  **three real 1920×1080 frames**, all with detector status OK; see
  local `validation/webcam-cpu-attempt.jsonl` (ignored; not included in the commit).
  No person was selected, so identity was
  NOT_ENROLLED and predictions were null. This is an acquisition/inference smoke
  check, not validated person recognition or physical recovery.
- Real recorded-video recognition, selected-target webcam recovery, and visual
  inspection of the standalone native window remain unvalidated. The newer
  browser dashboard passed an actual Chromium test with a synthetic source. No recording was
  manufactured to stand in for the missing evaluation video.
- Physical floor calibration accuracy remains unvalidated. Planner world positions
  stay supplied; the separate browser floor view requires measured calibration.
- Docker runtime remains unvalidated. Node and the new actual-Chromium
  synthetic-source dashboard test now pass; see the browser integration guide.

Rerun tests with `.venv-runtime/bin/python -m pytest`. Tests serving local HTTP
need local socket access. Pytest uses importlib mode because upstream identity
and detector tests have overlapping filenames. The historical integration gates
above precede iterations 2/3; current branch gates are in [ITERATIONS.md](ITERATIONS.md).
