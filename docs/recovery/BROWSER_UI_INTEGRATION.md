> Historical research reference. For the current imported-scene workflow see [Studio](PEEKABOT_STUDIO.md) and the [README](../../README.md). Retired UI and commands are available in the [pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7).

# Shared browser pipeline

The browser now displays the real detection → tracking → identity → motion →
recovery pipeline, with one controller, supplied map, and episode log.
Standalone native video and legacy map simulation remain available.

**Current branches:** `feature/iteration2` adds short-gap forecasts;
`feature/iteration3` adds surface depth and optional measured-floor tools.
The original browser integration was based on `541b450`. See [iteration gates](ITERATIONS.md).

## Start here

Stop any old Uvicorn server with **Ctrl+C**. From the repository root, copy this
single command into Terminal and press Enter:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open **http://localhost:8000**. Use this inference environment rather than the
web/test-only `.venv` for real camera operation. No model or camera is opened
until **Start real pipeline**. CPU and the locally verified OSNet checkpoint
are defaults; settings are editable under **Real model settings**. Missing
packages, weights, source files, and camera errors appear explicitly.

| Task | Browser action |
| --- | --- |
| Start real perception | Choose Mac webcam/camera index, then Start real pipeline |
| Enroll a person | Click their current video box; a reference crop appears |
| Inspect evidence | Read MATCH/MISMATCH/UNKNOWN, reason, similarity, gallery size, approved tracker binding and pending rebinding |
| Enable image prediction | Keep the camera still; click Camera stationary |
| Move the camera | Click Camera moving before moving; history is discarded |
| Change selected target | Click another current box or Clear selected person |
| Supply measured geometry | Stop the source, edit Scene configuration, Apply and reset, then restart |
| Supply a measured camera pose | Click the map; coordinates are supplied metres, not localization |
| Acknowledge arrival | Use the current waypoint button only after physical arrival; prediction is disabled until a new stationary declaration |
| Stop | Stop camera; models and capture are released by their owning worker |
| Return to simulation | After Stop completes, Use / reset map simulation |
| Inspect episode metadata | Download system JSONL; human outcomes use the separate annotation script |

The camera is attached to the **server Mac**. This is not browser webcam
capture and does not request `getUserMedia` permission. Mac OS camera permission
must allow the Python host. Use one Uvicorn worker and one acquisition client;
do not run the native webcam client at the same time. This is a loopback local
operator service, not an authenticated multiuser deployment.

## What changed, and where to read it

| File | Logic / reason |
| --- | --- |
| [web/pipeline.py](../../peekabot/web/pipeline.py) | `RealPipelineRuntime` loads actual OpenCV/YOLO/ByteTrack/OSNet; `PipelineSession` owns lifecycle, evidence, controller, frame cache, and log |
| [web/app.py](../../peekabot/web/app.py) | New guarded source/enrollment/control/JPEG endpoints; existing state/map routes use the same live controller |
| [pipeline.js](../../peekabot/web/static/pipeline.js) | Frame-matched video, pixel overlays, reference/evidence cards, guarded click selection and controls |
| [spatial.js](../../peekabot/web/static/spatial.js), [floor.py](../../peekabot/recovery/floor.py) | Explicit measured floor calibration, manual base range and conditional regions in a separate view |
| [map.js](../../peekabot/web/static/map.js) | Shared recovery map/state; simulation controls disabled while capture owns the session |
| [index.html](../../peekabot/web/static/index.html), [style.css](../../peekabot/web/static/style.css) | Responsive video/evidence/dashboard layout and explicit coordinate boundary |
| [test_pipeline.py](../../tests/web/test_pipeline.py) | Synthetic session/HTTP tests plus opt-in actual Chromium integration |
| [historical pipeline test](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7/scripts/test_pipeline_ui.cjs) | Delayed image races, click scaling, pending binding display, invalid coordinate dimensions, prediction clearing and stop guards |
| [smoke_browser_pipeline.py](../../scripts/smoke_browser_pipeline.py) | Isolated real-model/camera HTTP/JPEG startup and shutdown check; no auto-selection |

Start with `PipelineSession.start`, `_run`, `enroll`, `snapshot`, and `stop`, then
read the route definitions and `renderPipeline` / `drawPipelineFrame`.
The existing identity and motion bridges and predictor are reused. The planner,
identity algorithm, detector, tracker, and native CLI are not replaced.

## Data flow and ownership

```mermaid
flowchart LR
    CAP[Server camera or recorded file] --> DET[Real detector and tracker]
    DET --> ID[Identity verifier]
    ID --> BR[Existing identity bridge]
    BR --> CTRL[Shared recovery controller]
    BR -->|Accepted observed center| MOT[Existing motion bridge and predictor]
    GEO[Supplied metric map and target] --> CTRL
    DET -->|Token-matched JPEG and boxes| UI[Browser video and evidence]
    ID --> UI
    MOT -->|Pixels only| UI
    CTRL -->|State and metric route| UI
    UI -->|Frame/run/epoch guarded click| ID
    CTRL --> LOG[One system episode JSONL]
    ID --> LOG
    MOT --> LOG
    UI -->|Operator actions| LOG
```

| Concern | Implementation |
| --- | --- |
| Models/camera ownership | One background thread owns acquisition and cleanup. HTTP Start returns `starting` while models load. |
| Status responsiveness | A detached view cache has its own lock; polls never run inference or contribute confirmation evidence. |
| Serialized decisions | A control lock serializes verifier, controller, histories, and log writes. Detection/tracking run outside it. |
| Watchdog | The service clock can tick live recovery while detection is busy; it never manufactures positive evidence. |
| Exact selection | JPEG, tracks, predictions and click use one immutable frame token. At most 8 published RGB/JPEG frames are retained; enrollment expires 3 seconds after acquisition. |
| Selection generation | Enrollment and Clear rotate `epoch`. Every pipeline command includes `run_id` and latest epoch. Stale frames, absent IDs, old runs and old selections return 409. |
| Stop/restart | Stop signals the worker and joins for up to 5 seconds. If blocked in a driver/model it stays `stopping`, disables guidance, and refuses another Start until the worker exits. |
| Shutdown/error/EOF | Cleanup closes models/capture/log; terminal state clears retained images/references/current identity and prediction. Last controller state may remain visible, but movement permissions are false. |
| Stationarity | Default off. Either motion declaration clears history; a supplied pose/waypoint arrival also disables it. |
| Simulation | Mutually exclusive with a running/stopping pipeline. External observations and generic target selection cannot bypass the real verifier. |

JPEG publication and browser polling are capped around 5 Hz; inference and
evidence still process each acquired frame. Eight published frames are retained
to allow human selection without caching an unbounded video. Reference encoding
uses the retained RGB crop, avoiding a second full BGR copy per retained image.
The controller/watchdog can advance between displayed frames; the displayed
image evidence retains its own frame/timestamp.

Images are decoded at original dimensions. JavaScript scales click positions
back into original pixels before hit-testing the displayed boxes. Delayed
JPEG loads cannot repaint a different frame/run/selection. Prediction drawing
checks image dimensions and coordinate frame. A frame older than 1 second is
labeled STALE FRAME; its cached prediction is not drawn as current and stale
video clicks are disabled. This display flag retains the original verifier
evidence and does not invent a new identity result. The reference crop is transient
in memory, not silently written into the system log.

### What prediction currently means

The shared predictor returns center, velocity, missing seconds and a heuristic
radius. Iteration 2 draws green observed segments, blue constant-velocity future
positions and the magenta current estimate/search region. Forecast offsets
(+0.25/+0.5/+1 s) may not extend beyond 1.5 seconds from the last accepted observation.
`baseline` fits consecutive samples over 0.5 s; default `gap_tolerant` uses up to
1 second and timestamp gaps no larger than 0.3 s. Both need three samples spanning
0.05 s for nonzero velocity. Camera stationarity is required. State transitions
and recognition on reappearance do not establish forecast accuracy.

### Optional measured floor view

Open **Advanced / experimental floor geometry** below the recovery controls, then
**Calibrate and mark an obstacle**, after declaring stationarity. Closing the outer
section cancels floor/base point collection and clears draft base marks, while
saved measurements remain in the session. Floor overlays are hidden when closed.
Tracking, image prediction and surface depth need no floor calibration. Collect
4–32 image/floor correspondences, enter measured floor coordinates and camera
ground origin, then apply. No metric values appear before calibration. Mark
one floor-contact point or two base endpoints with a unique measurement ID.
The returned horizontal floor range/base width is not 3D depth or object height.

An optional bbox-bottom proxy requires visible feet at the last observation.
The heuristic motion ring must lie within the measured footprint; outside
geometry is unavailable. An explicit behind-base assumption can intersect the
ring with a floor shadow beyond the marked base. A conditional minimum range
is not proof of presence, and missing geometry is not a contradiction. Movement,
source/dimensions changes and restart invalidate calibration. Disabling the feet
proxy removes its history. The supplied planner map/target are never changed.

### Coordinates and time

- Video centers/boxes/search radius: original-image pixels, top-left origin,
  x right / y down. Velocity is px/s. Prediction is never fed back as evidence.
- Map/target/camera/route: supplied world metres. World target remains stationary;
  the separate calibrated floor-contact view does not localize the camera or
  update the moving-target planner. The example map is not a measurement of the room.
- Webcam freshness uses host monotonic acquisition nanoseconds; live recovery
  deadlines use a running monotonic seconds clock.
- Recorded playback uses frame index/FPS for supervisor/motion timing and is
  paced for browser interaction. Use constant-frame-rate footage. Freshness
  retains host decode timestamps. No evaluation footage exists yet.

## HTTP contract

`GET /api/v1/state` returns the existing controller snapshot plus, in pipeline
mode, a `pipeline` object: status, run ID, frame token/ID/capture timestamp,
image size, detector status, current observed tracks, full identity result,
prediction metadata, stationarity, reference token, model provenance, error,
frame acquisition age, `frame_stale` display flag, episode filename/UUID,
`motion_policy`, and separate `spatial` state. The top-level `epoch` guards
selection generation. No JPEG bytes or raw RGB arrays are included in JSON.

| Method / route | Fields / response |
| --- | --- |
| POST `/api/v1/pipeline/start` | `epoch`; optional `source` (`webcam`/`video`), `camera` (0–20), `video_path`, checkpoint/config paths, `device` (default CPU), `stationary` (default false), `motion_policy` (`baseline`/`gap_tolerant`, default latter). Uses current supplied scene/pose; returns fresh external controller/epoch and starting status. |
| POST `/api/v1/pipeline/enroll` | `run_id`, `epoch`, `frame_token`, `track_id`. Successful reference enrollment returns VERIFY and rotates epoch. |
| POST `/api/v1/pipeline/clear` | `run_id`, `epoch`. Clear reference/UID/history/route, preserve map/current supplied pose, rotate epoch. |
| POST `/api/v1/pipeline/stationary` | `run_id`, `epoch`, strict boolean `stationary`. Clear prior image-motion fit. |
| POST `/api/v1/pipeline/floor` | `run_id`, `epoch`, `points` rows `[u,v,x_m,y_m]`, `image_size` `[width,height]`, `camera_origin` `[x_m,y_m]`. Requires fresh stationary same-size source. |
| POST `/api/v1/pipeline/obstacle` | `run_id`, `epoch`, current `calibration_id`, `pixels` (1–2 base points), unique `measurement_id`. No ground-truth range input. |
| POST `/api/v1/pipeline/spatial-assumptions` | `run_id`, `epoch`, strict booleans `feet_visible`, `assume_behind`. Assumptions only, never labels/evidence. |
| POST `/api/v1/pipeline/stop` | `run_id`, `epoch`. Return stopped or still-stopping snapshot; no new run while worker alive. |
| GET `/api/v1/pipeline/frames/{token}.jpg?run_id=...` | Exact retained original-size JPEG; no newer-frame substitution. |
| GET `/api/v1/pipeline/reference/{token}.jpg?run_id=...` | Current selected-person crop only. |
| GET `/api/v1/pipeline/episode?run_id=...` | Shared flushed system metadata JSONL download. |
| POST `/api/v1/pose` | Existing epoch + supplied position; operates on the live controller when engaged. |
| POST `/api/v1/waypoints/ack` | Existing epoch/plan ID/waypoint index; operates on the same live controller. |
| POST `/api/v1/reset` | Stop must complete first; reset to explicit map simulation/external REST session. |

Malformed fields/types return 422. Lifecycle/selection/run conflicts return 409;
expired frame/reference resources return 404. JPEGs have `Cache-Control: no-store`.
The browser reports rejected selections and asks for a fresh click; it never
blindly retries an old command against a new epoch.

Actual JSON schemas are at `/docs` and `/openapi.json`; checked-in schema and
generated signatures (run `python scripts/build_recovery_reference.py`) are refreshed from current source.

## Logs and validation

Each Start creates `episodes/browser-<run-id>.system.jsonl` (ignored by Git).
The same log contains source/model configuration, capture stamps/observed
tracks, identity results, predictions with coordinate metadata, transitions,
plans, reference selection, stationarity, pose/arrival, Clear, Start/Stop, and
failure/end events. Iteration 3 adds `spatial` frame events and manual
`scene_measurement` events; held-out tape truth remains in a separate file. JPEG/frame/reference buffers are memory-only. No video is
recorded automatically. Human outcome labels remain separate and are never
loaded by runtime; use [the annotation command](../../scripts/annotate_recovery_episode.py).

Run checks from the repository root:

```sh
.venv-runtime/bin/python -m pytest
# Retired UI check: use the pre-cleanup snapshot for this historical test.
.venv-runtime/bin/python scripts/run_integration_checks.py
```

For an opt-in real Chromium test with an **explicit synthetic test runtime**:

```sh
.venv-runtime/bin/python -m pip install nodejs-wheel playwright
.venv-runtime/bin/python -m playwright install chromium
PEEKABOT_BROWSER_TESTS=1 .venv-runtime/bin/python -m pytest tests/web/test_pipeline.py -k real_browser
```

That test server labels itself **SYNTHETIC TEST FIXTURE**. It is not a selectable
production mode. The local screenshot `validation/browser-pipeline.png` is an
ignored synthetic-source test artifact, not a real recognition demonstration.

Actual hardware/model/transport smoke, with **no automatic target enrollment**:

```sh
.venv-runtime/bin/python scripts/smoke_browser_pipeline.py --camera 0 --frames 3
```

Historical browser integration validation: **161 tests passed**, one opt-in Chromium test skipped in
the default suite; the opt-in Chromium test passed separately. JavaScript unit
and syntax checks passed. The real HTTP camera smoke acquired **three real
1920×1080 frames**, detector OK, fetched their exact JPEGs, and released capture
on Stop. Identity stayed NOT_ENROLLED and prediction values were null.

Still unvalidated: real selected-person recognition/occlusion recovery in the
browser, real recorded-video evaluation, physical route execution, Docker
image build/runtime, physical floor-range accuracy and camera localization. Synthetic browser tests
establish browser controls/rendering, not real ReID accuracy or physical success.
CPU is the validated startup choice; earlier automatic MPS NMS failed.

Current iteration-specific checks and commands are in [ITERATIONS.md](ITERATIONS.md).
