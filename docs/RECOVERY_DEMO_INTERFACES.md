# Recovery demo interfaces and choices

> **Scope: Legacy standard-library demo interfaces.** For current operation, use the [main README](../README.md).

## Units and ownership

World points and path costs are metres. Target-facing yaw is radians, measured
from +x toward +y. Image rectangles are pixels: the live/saved canvases are
640×360; matching uses a 160×90 canvas, so image coordinates differ by ×4.
Top-view projection uses equal x/y scale to preserve geometry.

The supervisor owns lifecycle state. The session owns scene, supplied camera
position, route and waypoint index. The browser owns target appearance and
the frozen reference image; no camera image is uploaded to the server.

## Pure recovery module

| API | Inputs | Outputs / failures |
| --- | --- | --- |
| `Point(x, y)` | Finite coordinates | Immutable 2D point; invalid values raise ValueError |
| `Rect(xmin, ymin, xmax, ymax)` | Finite increasing bounds | Closed axis-aligned footprint |
| `Scene(...)` | Bounds, obstacle tuple, target, camera, clearance, grid resolution, path budget | Validated static map; rejects unsupported size/workload |
| `distance(a, b)` | Two points | Euclidean metres |
| `inflate(rect, margin)` | Rectangle and nonnegative margin | Conservative clearance rectangle |
| `contains(rect, point)` | Rectangle and point | Boolean, boundaries included |
| `intersects(a, b, rect)` | Segment and rectangle | Boolean intersection, touching included |
| `free(scene, point)` | Scene and camera position | Whether footprint and workspace clearance hold |
| `traversable(scene, a, b)` | Scene and route segment | Whether the entire segment has clearance |
| `visible(scene, observer)` | Scene and observer | Unobstructed target sightline under fixed-height assumptions |
| `plan_path(scene, start, goal)` | Supplied map and exact endpoints | Collision-checked waypoint tuple or None |
| `path_length(path)` | Ordered waypoint tuple | Sum of segment lengths |
| `choose_viewpoint(scene, camera, radius=1, samples=16)` | Scene, supplied camera, ring settings | RecoveryPlan with selected candidate or None, all candidates and destination yaw |
| `Candidate(...)` | Position, reason, optional cost/path | Immutable evaluation |
| `RecoveryPlan(...)` | Selected candidate, all evaluations, yaw | Immutable selection output |

Why: geometry stays independently testable and does not depend on detection,
HTTP, browser APIs or CUDA. Visibility uses raw footprints; travel uses inflated
footprints. Four-neighbour A* avoids diagonal corner cutting, and each connector
and segment is collision checked. Collinear compression preserves safe edges.
Ranking uses actual planned distance rather than straight-line displacement.

## Session/controller module

| API | Inputs | Outputs |
| --- | --- | --- |
| `DemoSession(scene=None, clock=monotonic, mode='simulation')` | Known map, injectable clock, evidence mode | IDLE session; rejects camera clearance or unknown mode |
| `select()` | Operator selection | VERIFY; clears counters and old route |
| `advance()` | Scheduled call / monotonic clock | Synthetic LOS evidence in simulation; watchdog only in webcam; possible recovery route |
| `observe(target_confirmed, sequence)` | Appearance-approved Boolean, increasing integer | Webcam state/route; rejects wrong mode, duplicate sequence or bad types |
| `set_pose(position)` | Operator point | Updated camera in IDLE/TRACK; active recovery requires reset before setup edits |
| `occlude()` | Simulation action | Single box moves to sightline midpoint; camera stays fixed |
| `acknowledge()` | Operator arrival | Camera advances one validated segment, only during MOVE |
| `snapshot()` | None | Read-only JSON-compatible map, plan, guidance, evidence source and events |
| `_maybe_plan()` | Internal PLAN state | Synchronous selection and current-episode planner result |
| `_transition(previous)` | Previous state | Event-log entry when state changed |
| `_record(message)` | Human-readable event | Bounded 20-entry timeline |

Why: simulation and webcam evidence are separate. Webcam state cannot recover
merely because the map predicts visibility. tick() handles camera silence even
if browser polling stops. A injected monotonic clock makes timers testable
without sleeps. Synchronous planning plus locking prevents stale plan results
crossing episodes; plan processing time counts toward the deadline.

## REST adapter

| API / class | Inputs | Outputs |
| --- | --- | --- |
| `point_from_payload(payload)` | Exactly x/y numeric JSON | Validated Point |
| `scene_from_payload(payload)` | Scene JSON fields | Scene; rejects unknown fields and invalid types |
| `DemoApplication()` | None | Serialized session, UUID epoch, global revision |
| `snapshot()` | None | Snapshot with epoch, revision and service error |
| `advance()` | Scheduled call | State update; logged/visible worker diagnostics |
| `command(path, body)` | Known command and JSON body | Atomic mutation and snapshot |
| `DemoHandler.do_GET()` | HTTP path | Static allowlisted file, state, health or 404 |
| `DemoHandler.do_POST()` | HTTP path and ≤32 KiB JSON | Command snapshot or 404/409/413/415/422 |
| `DemoHandler._json/_send(...)` | Status and data | Sized, no-cache UTF-8 response |
| `DemoServer(address)` | Host/port | HTTP server and shared app |
| `serve_forever()` | None | REST serving plus independent 10 Hz update worker |
| `server_close()` | None | Worker/socket shutdown |
| `main()` | --host / --port CLI | One local server process |

GET /api/v1/state is read-only. POST /api/v1/reset accepts optional `mode` and
`scene`, returns a new epoch. POST /api/v1/select accepts `{session:epoch}`,
starts VERIFY and returns another fresh epoch for this reference. Use that
returned epoch for observations and later commands. An old epoch returns 409.
POST /api/v1/observations accepts `{session,sequence,target_confirmed}`; sequence
must increase strictly within the selected episode. POST /api/v1/pose accepts
`{session,position:{x,y}}`. POST /api/v1/occlude and /api/v1/waypoints/ack accept
`{session}`. Every command returns a current snapshot.

Why: Python's standard HTTP server avoids extra packages for this single-user
local baseline. This replaces the prior prototype's FastAPI adapter; /docs is
a static REST reference, not Swagger. A lock serializes timer and HTTP changes.
Global revision numbers let the UI discard reordered snapshots. Fresh epochs
on reset and selection prevent old evidence entering a new target reference.
Static files use an allowlist. Stop/restart loses the in-memory session.

## Browser patch tracker

| API | Inputs | Outputs |
| --- | --- | --- |
| `PatchTracker({threshold=.90, ambiguityMargin=.04, stride=2})` | Match settings | Uninitialized fixed-reference matcher |
| `initialize(image, box)` | RGBA ImageData ≤200×120 and ROI ≥8×8 | Immutable normalized 8×8 RGB reference; rejects weak texture |
| `match(image)` | Same-size RGBA image | `{matched,bbox,score,runnerUp,reason}` |
| `features(image, box)` | Image/ROI | 192 sampled RGB features |
| `overlap(a,b)` | Two image boxes | IoU used to find a separate competitor |
| `_validateImage(image)` | ImageData-like object | Rejects malformed dimensions/data and full-resolution workloads |

Scores are correlations, not calibrated probabilities. Search covers three
modest scales, and a separate competitor with IoU <0.2 must have a lower score
by at least 0.04. The frame gap and consecutive-match policies live in the
supervisor, not inside this matcher. No reference adaptation means a false
reappearance cannot gradually rewrite target identity.

## Browser UI functions and native APIs

| Function | Inputs | Outputs / responsibility |
| --- | --- | --- |
| `request(path,body)` | Endpoint and optional JSON | Parsed snapshot or HTTP error |
| `command(action)` | Async operator action | Serialized execution and visible errors |
| `startCamera()` | Camera dropdown | Host stream and backend webcam session |
| `stopCamera()` | None | Released stream and invalidated callbacks |
| `startTracking()` | Selected ROI and current frame | Frozen reference, new selected epoch and matching loop |
| `sendEvidence(token)` | Capture generation | One frame match/REST upload; backpressure and stale-response rejection |
| `drawLive()` | Live stream, selection/match | Current frame and box, separate from saved reference |
| `livePoint(event)` | Pointer event | Live-canvas pixel coordinates |
| `updateControls()` | Current state/camera/selection | State-dependent Track/arrival/occlude controls |
| `render(snapshot)` | Ordered REST snapshot | Status, metrics, map and event log |
| `toPixel(point)` | World point | Equal-scale map pixels |
| `marker(...)`, `drawMap()` | Scene/plan/pose | Obstacles, clearance, viewpoints, path and camera heading |
| `placeholder(canvas,title,subtitle)` | Missing-image state | Clearly labelled empty panel |
| `poll()` | None | Read-only REST snapshots every 200 ms |

Native APIs: getUserMedia captures the host camera (localhost or HTTPS);
enumerateDevices and MediaStreamTrack.getSettings select an external webcam;
track.stop releases it. Canvas.drawImage/getImageData provide frame features
and the frozen reference. Pointer events and pointer capture define the ROI.
fetch carries JSON REST requests; requestAnimationFrame renders video; timers
schedule inference and polling. No image leaves the browser. Generation tokens
handle reset/stop while permissions or requests are pending.

## Future integration

Replace PatchTracker's appearance approval with detector + selected-person
tracking + identity verification while retaining observe(Boolean, sequence).
Then replace supplied Scene/pose with validated estimation modules. Neither
upgrade requires changing pure recovery geometry or the supervisor interface.
