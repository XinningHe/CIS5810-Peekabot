# Browser pipeline

The dashboard runs detection, tracking, appearance verification, pixel prediction,
and supplied-map recovery in one server-owned session.
[Setup](IDENTITY_MOTION_STARTUP.md) covers dependencies and weights.
For step-by-step operation, use the [UI and trial walkthrough](USER_GUIDE.md).

## Start and operate

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. The camera is attached to the server machine; this
path does not use browser `getUserMedia`. Run one worker and one acquisition
client. The service is intended for one local operator.

| Task | Action |
| --- | --- |
| Start | Choose camera index or a server-side video file; click Start real pipeline |
| Select target | Click a current person box; the reference crop appears |
| Inspect identity | Read status, reason, similarity, approved binding, and pending rebinding |
| Enable prediction | Declare Camera stationary while the camera is fixed |
| Move camera | Declare Camera moving first; history is cleared |
| Change geometry | Stop, edit Scene configuration, apply/reset, then restart |
| Update pose | Click the map to supply a measured camera position |
| Acknowledge arrival | Click the current waypoint control after reaching it; prediction is disabled |
| Clear target | Clear selected person resets identity/history/route |
| Stop | Stop camera releases resources; wait until stopping completes |
| Simulate | After Stop, use/reset map simulation |
| Inspect log | Download system JSONL; annotate outcomes separately |

The predictor draws one center and search circle, not a future path. It uses
verified observations from a stationary camera and expires after 1.5 seconds
without one. Map target/pose are supplied metres; they are not inferred from
the image. Use a constant-frame-rate file for playback.

## Ownership and guards

| Concern | Implementation |
| --- | --- |
| Acquisition and models | One worker owns loading, capture, inference, and cleanup; Start returns asynchronously |
| Status | A detached view cache keeps reads responsive; polling adds no identity evidence |
| Decisions | A control lock serializes verifier, controller, motion history, and log changes |
| Selection | JPEG/tracks/click share one frame token; eight published frames retained, enrollment expires after 3 s |
| Display freshness | Frames older than 1 s are marked stale; cached predictions and selection are disabled |
| Commands | Run ID and current epoch guard actions; enrollment/Clear rotate the epoch |
| Routes | Plan ID and expected waypoint index reject old or repeated acknowledgments |
| Stop | Signals the worker and joins for up to 5 s; blocked cleanup stays stopping and prevents another Start |
| Error/EOF | Clear images/current evidence and disable movement; last controller state may remain visible |
| Simulation | Mutually exclusive with an active/stopping real pipeline |
| Stationarity | Default off; declarations, pose changes, and arrival acknowledgments clear history |

JPEG publication and polling are capped around 5 Hz; inference processes each
acquired frame. Clicks scale back to original pixels. Delayed image loads cannot
replace a different run/frame/selection. Reference crops remain in memory.

Webcam timestamps are host monotonic acquisition times. Live deadlines use
monotonic seconds. Replay uses frame index/FPS for supervisor/motion timing
and host decode timestamps for inference freshness.

## HTTP contract

`GET /api/v1/state` returns the controller snapshot and, in pipeline mode, a
`pipeline` object: status, run ID, frame token/ID/capture time, image size,
detector status, tracks, identity result, pixel prediction, stationarity,
reference token, model provenance, error, frame age/staleness, and episode
filename. JPEG bytes are fetched separately.

| Method / route | Request or response |
| --- | --- |
| POST `/api/v1/pipeline/start` | `epoch`; optional source (webcam/video), camera (0–20), video_path, checkpoint/config paths, device (CPU default), stationary (false default); returns starting state/new epoch |
| POST `/api/v1/pipeline/enroll` | run_id, epoch, frame_token, track_id; returns VERIFY/new epoch |
| POST `/api/v1/pipeline/clear` | run_id, epoch; clears selection/history/route and rotates epoch |
| POST `/api/v1/pipeline/stationary` | run_id, epoch, strict boolean stationary |
| POST `/api/v1/pipeline/stop` | run_id, epoch; returns stopped or stopping |
| GET `/api/v1/pipeline/frames/{token}.jpg?run_id=...` | Exact retained original-size JPEG; no newer-frame substitution |
| GET `/api/v1/pipeline/reference/{token}.jpg?run_id=...` | Current reference crop |
| GET `/api/v1/pipeline/episode?run_id=...` | Flushed metadata log snapshot |
| POST `/api/v1/pose` | epoch and supplied position; updates the live controller |
| POST `/api/v1/waypoints/ack` | epoch, plan_id, waypoint_index; acknowledges the live route |
| POST `/api/v1/reset` | Stop must complete first; resets map simulation/external session |

Malformed inputs return 422, lifecycle/run/selection conflicts 409, and expired
image resources 404. JPEG responses use `Cache-Control: no-store`. Do not retry
a rejected command with a substituted new epoch.

Interactive schemas are at /docs and /openapi.json. See [API](API.md) for
external-evidence endpoints and snapshot fields, and [generated signatures](API_REFERENCE.md)
for Python interfaces.

## Source and tests

Read `PipelineSession.start`, `_run`, `enroll`, `snapshot`, and `stop` in
[web/pipeline.py](../../peekabot/web/pipeline.py), then routes in
[web/app.py](../../peekabot/web/app.py) and rendering in
[pipeline.js](../../peekabot/web/static/pipeline.js).

Each Start creates `episodes/browser-<run-id>.system.jsonl`, shared by the
modules and controls. Video and reference images are not automatically saved.
For scored recordings use the separate [native metrics recorder](../../peekabot_metrics_toolkit/README.md).
Do not run it concurrently with browser capture.

[Test commands and evidence limits](VALIDATION.md) distinguish synthetic browser
checks, camera acquisition, and unvalidated physical recognition/recovery.
