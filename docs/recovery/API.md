> Historical research reference. For the current imported-scene workflow see [Studio](PEEKABOT_STUDIO.md) and the [README](../../README.md). Retired UI and commands are available in the [pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7).

# Recovery API contract

World distances: metres. Angles: radians. Service timestamps: monotonic seconds supplied by its own clock. Detector t_capture_ns remains nanoseconds in detector packets; do not send it as supervisor seconds. Pixel boxes never become metric target coordinates automatically.

## Python interfaces

| Interface | Inputs | Output / behavior |
|---|---|---|
| Point(x,y) | Finite world coordinates | Immutable position; ValueError for invalid values |
| Rect(xmin,ymin,xmax,ymax) | Finite ordered bounds | Closed obstacle footprint |
| Scene(...) | Workspace, footprints, target, start, clearance, resolution, budget | Validated immutable supplied map |
| distance(a,b) | Points | Euclidean metres |
| inflate(rect,margin) | Footprint, nonnegative metres | Expanded footprint |
| contains(rect,p) | Rectangle, point | Inside/on-boundary bool |
| intersects(a,b,rect) | Segment, footprint | Intersection bool; touching is blocked |
| free(scene,p) | Scene, observer position | Footprint/boundary clearance bool |
| traversable(scene,a,b) | Scene, complete segment | Collision-free segment bool |
| visible(scene,observer) | Scene, observer position | Raw-footprint target sightline bool |
| plan_path(scene,start,goal) | Scene and exact world endpoints | Ordered tuple of Point or None |
| path_length(path) | Ordered points | Total segment metres |
| choose_viewpoint(scene,camera,radius=1,samples=16) | Supplied scene, observer, ring settings | RecoveryPlan(selected, candidates, yaw) |
| Candidate | position, reason, cost, path | Immutable candidate result; cost nullable |
| RecoveryPlan | selected, candidates, yaw | Selected may be None; yaw nullable |
| Supervisor(...) | Coast/deadline/confirmation/silence settings | Independent lifecycle instance |
| Supervisor.reset() | None | IDLE; clears selection/evidence/clocks |
| Supervisor.select_target(now) | Monotonic seconds | New VERIFY episode |
| Supervisor.observe(target_confirmed,now) | Strict bool approval, fresh increasing seconds | Updated State |
| Supervisor.tick(now) | Nondecreasing seconds | Watchdog/deadline State; no positive evidence |
| Supervisor.planned(success,now) | Strict bool, completion time | MOVE or LOST; requires PLAN |
| Supervisor.can_replan | No input; read-only property | Whether an active loss episode can replan |
| Supervisor.request_replan(now) | Monotonic seconds | PLAN or expired LOST; preserves loss deadline |
| RecoveryController(scene=None,mode='simulation',clock=perf_counter,supervisor=None,episode_log=None) | Map, mode, clock, optional lifecycle and shared log | Single serialized session |
| controller.select_target(target_id='target') | Nonempty selected-target label | VERIFY snapshot; invalidates old route/evidence |
| controller.observe(target_confirmed,sequence,source_id) | External bool, increasing frame number, stable source | Snapshot; rejects wrong mode/order/source |
| controller.tick() | No input; calls injected clock | Snapshot after simulation/watchdog and possible planning |
| controller.set_camera(position) | Measured Point | Snapshot; invalidate/replan old route |
| controller.acknowledge(plan_id,waypoint_index) | Current route version, expected next index | Snapshot with supplied pose advanced once |
| controller.snapshot() | None | Read-only JSON-ready state |
| TrackerRecoveryBridge(controller,memory=None) | External controller and optional existing TargetMemory | Lightweight adapter; no Ultralytics import |
| bridge.select(track) | Current observed selected track dict | New selection/VERIFY snapshot |
| bridge.update(result,tracks,identity_approved=False) | Detector result, tracker output, explicit approval | Snapshot; unavailable results tick watchdog |
| create_app(controller=None,run_clock=True,pipeline=None) | Optional test controller and clock switch | FastAPI app, epoch and session lock |

Domain methods raise ValueError for invalid inputs. Core Scene permits dimensions <=20 m and resolution 0.05–1 m, bounds grid workload near 10,000 vertices, at most 30 obstacles, and budget (0,100] m. Camera clearance is checked by controller/planner. A coarse grid may reject physically narrow corridors. Source IDs and frame sequences are scoped to selection; timestamps in Supervisor must use one monotonic domain.

## Native identity, prediction, and episode APIs

These core interfaces are reused by the browser session and standalone native
client. The browser now wraps the same logic in its own shared live session;
it does not attach to a separately running native process. See the
[browser HTTP contract](BROWSER_UI_INTEGRATION.md#http-contract) for all source,
enrollment, stationarity, JPEG/reference, stop, and episode-download endpoints.

| Import / interface | Inputs | Output / behavior |
| --- | --- | --- |
| `peekabot.identity.IdentityFrame` | source_id, frame_id, t_capture_ns, original RGB | Validated frame contract for identity crops |
| `peekabot.identity.IdentityVerifier.enroll(frame, selected)` | Current frame and selected observed track | EnrollmentResult with UID, bound ID, gallery size |
| `IdentityVerifier.verify(frame, observations, upstream_available=True)` | Same-frame observed tracks and availability | IdentityFrameResult: status, candidate/bound IDs, scores, reason, rebind approval, timings |
| `IdentityFrameResult.target_confirmed` | No input | True exactly when status is MATCH |
| `peekabot.recovery.identity_bridge.IdentityRecoveryBridge(controller, verifier, log)` | External controller, actual verifier, shared EpisodeLog | Adapter with selected TargetMemory |
| `identity_bridge.enroll(frame, selected)` | Current operator-selected crop | VERIFY snapshot after successful enrollment |
| `identity_bridge.update(frame, tracks, upstream_available=True)` | Increasing frames from one source; nullable tracker output | `(identity_result, accepted_track_or_None, snapshot)` |
| `peekabot.recovery.motion_bridge.MotionObservationBridge(log, stationary=False, policy="gap_tolerant")` | Shared log and explicit stationarity declaration | Empty observed history; prediction disabled by default |
| `motion_bridge.set_stationary(stationary)` | Operator declaration | Clear history and log the action |
| `motion_bridge.update(frame, accepted, motion_t_ns=None)` | Accepted current observation or None; optional video time | Prediction metadata with image frame/units and nullable value |
| `peekabot.tracker.motion.predict_motion(history, t_capture_ns, policy="baseline")` | Oldest-first frame/timestamp/center dictionaries | MotionPrediction or None after 1.5 s/no history |
| `peekabot.recovery.video.draw_prediction(bgr, prediction)` | Original-size BGR frame and pixel prediction metadata | Draw in place; reject wrong coordinate frame or image dimensions |
| `peekabot.recovery.episode.EpisodeLog(path)` | New file path | Exclusively created system JSONL; cannot overwrite a prior trial |
| `log.write(kind, t_capture_ns=None, frame_id=None, **payload)` | System evidence/actions; current-frame context if omitted | Flushed UUID/index/timestamp event; outcome event kinds rejected |
| `log.close()` | None | Release the stream |

Motion coordinates use original-image pixels, top-left origin, x right/y down;
velocity uses px/s. The metadata includes `coordinate_frame`, `units`, `origin`,
`axes`, `source_id`, `image_size`, `motion_t_ns`, `stationary`, and `value`.
`value` is null or contains `center`, `velocity_px_s`, `seconds_missing`, and
`search_radius_px`. Additive fields: `policy`, `reason`, `sample_count`,
`sample_span_s`, `trail` (observed centers/timestamps), and `forecasts` (offset,
center, heuristic radius). Future offsets plus missing time must be <=1.5 s.
Image predictions never alter supplied metric scene fields.

### Iteration 3 floor APIs (browser session)

`FloorCalibration(points, image_size, camera_origin)` fits a planar mapping from
4–32 measured `[u,v,x_m,y_m]` rows. `project(pixel)` returns metres only inside
the measured convex footprint; otherwise None. `describe()` includes a UUID,
image/floor hulls, supplied camera ground origin and fit RMS. RMS describes
training consistency, not held-out accuracy. Collinear/duplicate, unstable,
horizon-crossing or inconsistent correspondences are rejected.

`SpatialSession` starts unavailable. Its browser wrapper exposes:

| POST route (all include run_id + epoch) | Additional JSON fields | Behavior |
| --- | --- | --- |
| `/api/v1/pipeline/floor` | `points`, `image_size: [width,height]`, `camera_origin: [x_m,y_m]` | Fresh stationary frame required; replace calibration, clear obstacle/history/assumptions |
| `/api/v1/pipeline/obstacle` | current `calibration_id`, `pixels` (1–2 pairs), unique `measurement_id` | Manual floor-contact range and optional base width; no tape truth input |
| `/api/v1/pipeline/spatial-assumptions` | strict `feet_visible`, `assume_behind` booleans | Enable approximate bbox-bottom proxy and optional conditional shadow intersection |

`pipeline.spatial` carries `available`, `reason`, `calibration`, `obstacle`,
`feet_proxy_enabled`, `behind_assumption`, nullable `person_proxy_m`,
`possible_region_m` and `conditional_occlusion`. Region uncertainty is heuristic,
not a calibrated probability. Conditional output contains `consistent` (null
when geometry is unavailable), `minimum_range_m`, `region_m` and the explicit
assumption. It does not establish hidden-person occupancy. Camera/source/size
changes, restart or supplied pose/arrival invalidate calibration. No floor result
feeds identity, supervisor decisions or supplied planner target. Native baseline
recording remains pixel-only; browser `scene_measurement` logs use offline,
independent `scene-score` labels. See [ITERATIONS.md](ITERATIONS.md).

Supervisor confirmation and motion history both require a MATCH on the approved
tracker binding. A pending match remains visible as appearance evidence. Source
changes and duplicate frames are rejected. Unavailable inference ticks the watchdog; missing,
mismatched, or ambiguous target evidence is unconfirmed.

The browser pipeline APIs are implemented by `peekabot.web.pipeline.PipelineSession`
and `RealPipelineRuntime`; all mutation methods serialize on the session control
lock. `snapshot()` reads a detached view, and `stop()` uses a bounded join.
The standalone video CLI is `python -m peekabot.recovery.video --help`. It uses real models,
supports webcam or constant-frame-rate recording, and owns one shared log.
Webcam supervisor timing uses running monotonic seconds. Replay supervisor and
motion timing use frame index/FPS; identity freshness retains host decode time.
Outcome labels are written separately using `scripts/annotate_recovery_episode.py`.
See [startup commands](IDENTITY_MOTION_STARTUP.md) and the [README](../../README.md).

## REST endpoints

Host browser: http://localhost:8000. Inside service container: http://127.0.0.1:8000. Interactive OpenAPI UI: /docs. Schema: /openapi.json. No authentication is provided; Compose exposes host loopback only.

| Method/path | Input | Output | Main errors |
|---|---|---|---|
| GET / | None | Map HTML | — |
| GET /assets/{path} | Static asset path | JS/CSS | 404 missing asset |
| GET /healthz | None | status/version | Liveness, not camera readiness |
| GET /api/v1/state | None | Snapshot + epoch | Read-only |
| POST /api/v1/reset | Scene/mode JSON; partial fields use defaults | IDLE + new epoch | 422 invalid map/mode |
| POST /api/v1/select | epoch, target_id | VERIFY + rotated epoch | 409 old epoch; 422 invalid ID |
| POST /api/v1/pose | epoch, position:{x,y} | Replanned/updated snapshot | 409 old epoch; 422 invalid pose |
| POST /api/v1/waypoints/ack | epoch, plan_id, waypoint_index | Pose advanced one segment | 409 obsolete/duplicate/no MOVE |
| POST /api/v1/observations | epoch, target_confirmed, sequence, source_id | Updated snapshot | 409 mode/order/source/selection; 422 invalid types |

Every non-reset API write uses the latest epoch. A successful selection rotates it again so a delayed image/evidence event from a previous selected target cannot count in the new episode. Invalid reset leaves current session intact. Boolean strings are rejected. Do not automatically retry an old observation under a new epoch.

Example external reset:

```json
{"mode":"external","target":{"x":2,"y":2.4},"camera":{"x":0.6,"y":0.5}}
```

Then select and retain its returned epoch:

```json
{"epoch":"CURRENT_EPOCH","target_id":"selected-object"}
```

One fresh approved observation:

```json
{"epoch":"SELECTED_EPOCH","target_confirmed":true,"sequence":0,"source_id":"webcam:0"}
```

Use false for an observed absence, mismatch or ambiguous selected target. If perception is unavailable, let the watchdog tick rather than fabricating a negative frame. Evidence uses server receipt/processing time, not client capture time. Sequence order does not guarantee freshness of arbitrarily delayed network packets; the shipped local client sends sequentially without a queue. Real distributed deployment requires a capture-age contract.

## Snapshot fields

| Field | Meaning |
|---|---|
| epoch | Service generation guard; absent from pure-controller snapshots |
| mode, state, target_id | Session mode, lifecycle string, selected label |
| scene | Supplied geometry; scene.camera remains the configured start |
| camera | Current operator-supplied position |
| plan.selected | Chosen Candidate or null |
| plan.candidates | All samples with reason, nullable cost and waypoint path |
| plan.yaw | Desired destination-facing yaw or null |
| plan_id | Increasing route version within a controller |
| next_waypoint | Next index to acknowledge; zero is start |
| movement_allowed | Controller: true only in MOVE; service also disables guidance on stopped/error/EOF pipeline |
| ack_allowed | MOVE and a remaining segment |
| yaw | Desired target-facing yaw at current supplied position |
| instruction | Operator action text |
| pose_source, target_location_source | Explicit supplied-geometry assumptions |
| last_evidence | none / simulated_map_sightline / external_identity_approved / external_missing_or_rejected |
| last_sequence | Last accepted external frame number; -1 initially |

Candidate rejection reasons: occupied_or_outside, occluded, unreachable, over_budget; success reason feasible. A plan may remain displayed after recovery for inspection, while movement controls are disabled.

## Browser and utility interfaces

| Function | Input → output |
|---|---|
| request(path,body) | Route/optional JSON → parsed response Promise or HTTP error |
| command(operation) | Async mutation → serialized render/error; blocks overlapping writes |
| toPixel(p) | World point → canvas point |
| marker(ctx,p,color,label,radius) | Draw one world marker; no data mutation |
| drawMap() | Snapshot → scene, candidate/route drawing and desired yaw |
| render(data) | Snapshot → status, controls and canvas |
| poll() | Read-only state fetch → render; discard reads raced by local writes |
| scripts/smoke_recovery_map.py | Optional base URL → complete real-HTTP simulation assertion |
| scripts/run_integration_checks.py | Optional --ui/--browser → isolated server + selected validation exit code |
| validation/studio-unit.mjs | Studio logic guards |
| scripts/validate_browser.cjs | BASE_URL + Playwright Chromium → browser assertions/screenshot |
| examples/run_recovery_tracking_webcam.py | --url, --camera, --scene, --detector-config → local video + REST evidence/map updates |

Browser select/reset/apply/map/ack handlers translate operator intent into the REST inputs above. The built-in occlusion shortcut supplies (2,0.5) for the default map only. For custom maps use measured click coordinates. JavaScript does not run inference; the server-owned worker does. Polling never adds evidence. The native webcam client resets the shared session on startup; use one acquisition client at a time.

## Local monocular metric-depth APIs

The optional `peekabot.depth` package and `/api/v1/pipeline/depth*` routes operate
independently of person enrollment, floor calibration and the motion predictor.
See [surface-distance contracts, requests, examples and error semantics](DEPTH.md#rest-contract).
The generated reference includes Camera/Frame/DepthResult, SurfaceMeasurement,
backend, worker and scorer signatures. Surface range requires matching intrinsics;
forward Z alone is not ray range. No depth result updates the supplied planner.
