# Generated recovery, identity, and tracking interface reference

Signatures, annotated fields and docstrings from the source. API.md explains units and exact REST fields. Includes private helpers for debugging.

## peekabot/recovery/__init__.py

Known-map recovery interfaces.

## peekabot/recovery/contracts.py

Immutable, validated data shared by modules. World coordinates use metres.

### `Point`

```python
x: float
y: float
```

Input: finite x/y metres. Output: immutable world-plane position.

### `Point.__post_init__`

```python
def Point.__post_init__(self)
```

Reject NaN/infinity before geometry or grid indexing.

### `Rect`

```python
xmin: float
ymin: float
xmax: float
ymax: float
```

Input: ordered min/max bounds. Output: closed obstacle footprint.

### `Rect.__post_init__`

```python
def Rect.__post_init__(self)
```

Reject degenerate or nonfinite obstacles.

### `Scene`

```python
width: float = 4.0
height: float = 3.0
obstacles: tuple[Rect, ...] = (Rect(1.6, 1.1, 2.4, 1.7),)
target: Point = Point(2.0, 2.4)
camera: Point = Point(2.0, 0.5)
clearance: float = 0.12
resolution: float = 0.1
budget: float = 4.0
```

Known workspace, obstacles, fixed target, supplied camera, and clearance.

### `Scene.__post_init__`

```python
def Scene.__post_init__(self)
```

Validate bounded workload and all geometry before accepting a map.

## peekabot/recovery/controller.py

Compose recovery modules through public interfaces; no detector dependency.

### `RecoveryController`

Single-operator recovery session, using supplied metric geometry.

Args:
    scene: Immutable known map; default starts at a visible scan position.
    mode: 'simulation' uses map LOS as evidence; 'external' accepts evidence.
    clock: Monotonic seconds, injectable for deterministic tests.
    supervisor: Optional configured lifecycle instance.

Threading: caller must serialize all methods. The REST service owns a lock.
This controller never interprets a detection score or track ID as identity.

### `RecoveryController.__init__`

```python
def RecoveryController.__init__(self, scene: Scene | None=None, mode: str='simulation', clock: Callable[[], float]=perf_counter, supervisor: Supervisor | None=None, episode_log=None) -> None
```

Validate the supplied scene/mode and initialize an unselected session.

### `RecoveryController.select_target`

```python
def RecoveryController.select_target(self, target_id: str='target') -> dict
```

Start explicit selection; return a snapshot in VERIFY.

target_id is an upstream identifier/label, not a biometric identity.
New selection replaces evidence history and invalidates the old route.

### `RecoveryController.observe`

```python
def RecoveryController.observe(self, target_confirmed: bool, sequence: int, source_id: str) -> dict
```

Accept fresh external selected-target evidence and return state.

Args:
    target_confirmed: Explicit verifier/operator decision, not 'any person'.
    sequence: Strictly increasing nonnegative frame number per selection.
    source_id: Stable camera/video source within the selection.

Missing, mismatched or ambiguous target evidence is False. Unavailable
detector results should call tick() instead. Invalid input consumes no
sequence. Server clock owns deadlines; caller supplies no timestamps.

### `RecoveryController.tick`

```python
def RecoveryController.tick(self) -> dict
```

Advance simulation or external silence/deadlines; return snapshot.

Simulation is a LOS oracle, not camera inference. Repeated ticks at an
identical fake-clock timestamp cannot count as additional observations.

### `RecoveryController.set_camera`

```python
def RecoveryController.set_camera(self, position: Point) -> dict
```

Supply a measured pose, invalidate the route, and replan during loss.

This is not continuous localization or proof of travel. Validate the
position before changing state. Retain the supervisor's loss deadline.

### `RecoveryController.acknowledge`

```python
def RecoveryController.acknowledge(self, plan_id: int, waypoint_index: int) -> dict
```

Acknowledge one physical arrival; reject duplicates or obsolete plans.

Args:
    plan_id: Version from current snapshot.
    waypoint_index: Current next_waypoint; index zero is route start.

Returns:
    Snapshot with operator-supplied camera advanced to that waypoint.

### `RecoveryController._maybe_plan`

```python
def RecoveryController._maybe_plan(self) -> None
```

Resolve PLAN synchronously and check the deadline at completion.

### `RecoveryController.snapshot`

```python
def RecoveryController.snapshot(self) -> dict
```

Return JSON-ready scene, desired orientation, route and permissions.

All world distances are metres; yaw is radians counterclockwise from +x.
Scene.camera is configured start; camera is the current supplied pose.
Snapshot is read-only and never contributes confirmation evidence.

## peekabot/recovery/episode.py

Append-only shared system-decision log; outcome labels live elsewhere.

### `json_value`

```python
def json_value(value)
```

Convert module dataclasses and enums without serializing image arrays.

### `EpisodeLog`

Write one flushed JSON event per line with a shared episode identifier.

### `EpisodeLog.__init__`

```python
def EpisodeLog.__init__(self, path)
```

Create a new log exclusively so a repeated trial cannot overwrite it.

### `EpisodeLog.write`

```python
def EpisodeLog.write(self, kind, *, t_capture_ns=None, frame_id=None, **payload)
```

Record a JSONL event; use current frame context for nested operations.

Callers serialize writes: the native loop or browser session control
lock owns ordering. No images/embeddings are accepted by the serializer;
human outcome labels use a sidecar.

### `EpisodeLog.close`

```python
def EpisodeLog.close(self)
```

Flush and close the episode stream.

## peekabot/recovery/floor.py

Source-scoped planar measurements; no metric output without measured calibration.

World points are user-measured floor coordinates, not recovered 3D structure.
The camera ground origin must use that same coordinate frame. Person centers
are never projected; optional bbox-bottom proxies require a feet-visible declaration.

### `hull`

```python
def hull(points)
```

Counterclockwise convex hull, excluding collinear interior points.

### `hull.cross`

```python
def hull.cross(a, b, c)
```

Signed planar turn.

### `inside`

```python
def inside(p, polygon)
```

Closed convex-polygon containment.

### `clip`

```python
def clip(subject, boundary)
```

Intersect convex polygons; no extrapolation outside calibrated floor.

### `segment_range`

```python
def segment_range(origin, a, b)
```

Horizontal distance from a supplied origin to a marked floor segment.

### `FloorCalibration`

Normalized DLT mapping, restricted to the convex calibration footprint.

### `FloorCalibration.__init__`

```python
def FloorCalibration.__init__(self, points, image_size, camera_origin)
```

Fit >=4 measured [image x,y, floor x,y] pairs; reject degeneracy.

### `FloorCalibration.__init__.normalize`

```python
def FloorCalibration.__init__.normalize(p)
```

Center/scale coordinates before solving the homogeneous system.

### `FloorCalibration._project`

```python
def FloorCalibration._project(self, p)
```

Project a validated point with a finite homogeneous denominator.

### `FloorCalibration.project`

```python
def FloorCalibration.project(self, p)
```

Return metres only inside the measured image hull; otherwise None.

### `FloorCalibration.describe`

```python
def FloorCalibration.describe(self)
```

Fit residual is training consistency, never held-out range accuracy.

### `SpatialSession`

Calibrated obstacle measurements and explicitly conditional loss regions.

### `SpatialSession.__init__`

```python
def SpatialSession.__init__(self)
```

Start unavailable; never synthesize a default metric calibration.

### `SpatialSession.invalidate`

```python
def SpatialSession.invalidate(self, reason)
```

Camera/source changes invalidate measurements and all spatial history.

### `SpatialSession.calibrate`

```python
def SpatialSession.calibrate(self, points, image_size, camera_origin)
```

Replace calibration only after validation succeeds.

### `SpatialSession.mark_obstacle`

```python
def SpatialSession.mark_obstacle(self, pixels, measurement_id)
```

Manual floor-contact point/visible base endpoints, not obstacle detection.

### `SpatialSession.view`

```python
def SpatialSession.view(self)
```

Static scene state; dynamic hypotheses are recomputed per frame.

### `SpatialSession.update`

```python
def SpatialSession.update(self, frame, accepted, stationary, stamp)
```

Publish a separate spatial event; never alter pixel evidence or planner target.

## peekabot/recovery/geometry.py

Pure 2D collision and visibility functions; no API or perception dependency.

### `distance`

```python
def distance(a: Point, b: Point) -> float
```

Input: two world points. Output: Euclidean distance in metres.

### `inflate`

```python
def inflate(rect: Rect, margin: float) -> Rect
```

Input: footprint and nonnegative margin. Output: conservative AABB.

### `contains`

```python
def contains(rect: Rect, p: Point) -> bool
```

Return whether a point lies on or inside the closed rectangle.

### `intersects`

```python
def intersects(a: Point, b: Point, rect: Rect) -> bool
```

Input: segment and rectangle. Output: intersection, including touching.

Slab clipping keeps the overlapping parameter interval t in [0,1].
Parallel segments are rejected only when outside that axis's slab.

### `free`

```python
def free(scene: Scene, p: Point) -> bool
```

Check observer clearance from obstacles and workspace boundaries.

### `traversable`

```python
def traversable(scene: Scene, a: Point, b: Point) -> bool
```

Return whether the complete observer segment has footprint clearance.

### `visible`

```python
def visible(scene: Scene, observer: Point) -> bool
```

Check target sightline against raw footprints, not robot inflation.

Assumes fixed viewing height, tall opaque obstacles, and target-facing
camera orientation; this is a supplied-map visibility model, not depth.

## peekabot/recovery/identity_bridge.py

Connect the branch identity verifier to recovery without track-ID proxies.

### `IdentityRecoveryBridge`

Consume actual identity results; only approved binding updates history.

### `IdentityRecoveryBridge.__init__`

```python
def IdentityRecoveryBridge.__init__(self, controller, verifier, log)
```

Require external recovery and share one episode log with the client.

### `IdentityRecoveryBridge.enroll`

```python
def IdentityRecoveryBridge.enroll(self, frame, selected)
```

Enroll an operator-selected current crop before starting recovery.

### `IdentityRecoveryBridge.update`

```python
def IdentityRecoveryBridge.update(self, frame, tracks, *, upstream_available=True)
```

Return (identity result, accepted track or None, recovery snapshot).

MATCH drives supervisor confirmation. Motion history has an additional
binding gate: the verifier must approve which tracker ID owns the UID.
Reject reordered frames/source changes before calling the verifier.

## peekabot/recovery/motion_bridge.py

Feed identity-approved observations into Colin's stationary-image predictor.

### `MotionObservationBridge`

Keep original-image pixels separate from supplied world-map metres.

### `MotionObservationBridge.__init__`

```python
def MotionObservationBridge.__init__(self, log, *, stationary=False, policy='gap_tolerant')
```

Disable prediction unless the operator declares a stationary camera.

### `MotionObservationBridge.set_stationary`

```python
def MotionObservationBridge.set_stationary(self, stationary)
```

Reset motion history whenever the camera-motion declaration changes.

### `MotionObservationBridge.update`

```python
def MotionObservationBridge.update(self, frame, accepted, *, motion_t_ns=None)
```

Accept observed identity evidence; extrapolate gaps for at most 1.5s.

motion_t_ns may be deterministic video presentation time. Capture time
retains its monotonic decode/acquisition clock for verifier freshness.
Predictions never become observations or world-map target updates.

## peekabot/recovery/planning.py

Deterministic four-neighbour A* over known free space.

### `path_length`

```python
def path_length(path: tuple[Point, ...]) -> float
```

Input: ordered waypoints. Output: total segment length in metres.

### `plan_path`

```python
def plan_path(scene: Scene, start: Point, goal: Point) -> tuple[Point, ...] | None
```

Input: map, exact start/goal. Output: safe polyline or None.

Exact endpoints connect only to visible nearby grid vertices. Each grid
edge is collision checked; a free endpoint alone is never sufficient.
Search is finite and bounded by Scene's grid limits. Four neighbours
avoid diagonal corner-cutting. Collinear points are compressed afterward.

### `plan_path.point`

```python
def plan_path.point(node)
```

Convert a discrete (x,y) grid index into world metres.

### `plan_path.links`

```python
def plan_path.links(p)
```

Connect exact point to nearby grid nodes without crossing obstacles.

## peekabot/recovery/tracker_bridge.py

Adapter for the existing detector/PersonTracker/TargetMemory contracts.

### `TrackerRecoveryBridge`

Forward selected-track evidence plus explicit identity approval.

Args:
    controller: External-mode RecoveryController; simulation is rejected.
    memory: Optional existing TargetMemory, otherwise created here.

No Ultralytics import is needed by this adapter. The caller still runs
PersonTracker.update and supplies its observations. Matching a track ID is
necessary for this adapter but is not an independent identity verifier.

### `TrackerRecoveryBridge.__init__`

```python
def TrackerRecoveryBridge.__init__(self, controller: RecoveryController, memory: TargetMemory | None=None)
```

Initialize the external adapter; reject simulation controllers.

### `TrackerRecoveryBridge.select`

```python
def TrackerRecoveryBridge.select(self, track: dict) -> dict
```

Input: clicked current observed track. Output: new VERIFY snapshot.

### `TrackerRecoveryBridge.update`

```python
def TrackerRecoveryBridge.update(self, result, tracks: list[dict] | None, identity_approved: bool=False) -> dict
```

Input: DetectionFrameResult, tracker output and verifier/operator bool.

Output: controller snapshot. STALE/ERROR or None tracker output is
unknown availability: tick the watchdog, not a negative observation.
An OK result with no selected track is a negative observation.
Never turn 'any person detected' into identity-confirmed evidence.

### `TrackerRecoveryBridge._validate_track`

```python
def TrackerRecoveryBridge._validate_track(track: dict) -> None
```

Validate fields consumed by TargetMemory before any session mutation.

## peekabot/recovery/video.py

Real video/identity/motion client. No synthetic inference fallback.

### `draw_prediction`

```python
def draw_prediction(bgr, prediction)
```

Draw original-image pixel predictions directly on an unscaled video.

### `load_scene`

```python
def load_scene(path)
```

Load supplied map/target unchanged; do not interpret pixels as metres.

### `run`

```python
def run(args, log)
```

Run the native pipeline; fail visibly on model/source/output errors.

This owns an in-process external-mode controller, not the browser service.
Read in order: setup -> clocks -> enrollment callbacks -> per-frame loop
-> operator actions -> cleanup. All modules share the supplied episode log.

### `main`

```python
def main()
```

Expose recorded playback and native webcam with the same real pipeline.

## peekabot/recovery/viewpoints.py

Rank reachable, target-facing viewpoints by travel distance.

### `Candidate`

```python
position: Point
reason: str
cost: float | None = None
path: tuple[Point, ...] = ()
```

Output: sampled position, rejection reason or travel cost and safe path.

### `RecoveryPlan`

```python
selected: Candidate | None
candidates: tuple[Candidate, ...]
yaw: float | None
```

Output: selected candidate, all evaluations, and target-facing yaw radians.

### `choose_viewpoint`

```python
def choose_viewpoint(scene: Scene, camera: Point, radius: float=1.0, samples: int=16) -> RecoveryPlan
```

Input: scene, current pose, target ring radius and sample count.

Output: shortest feasible recovery route within path-length budget.
Every candidate is aimed at the target, which puts it in the image centre.
Equal costs resolve in ring order. No claim of learned visibility scoring.

## peekabot/state_machine/__init__.py

Public recovery lifecycle interfaces.

## peekabot/state_machine/machine.py

Recovery lifecycle; no detector, geometry, UI, or network dependencies.

### `State`

Use .value when exposing a state in JSON.

### `Supervisor`

Consume selected-target evidence and return recovery states.

target_confirmed must come from an identity verifier or operator.
Repeated evidence debounces a match; this class cannot identify people.

Only MOVE permits movement guidance. VERIFY pauses guidance.
Call tick regularly even when the camera provides no frames.
Run all methods sequentially on one controller thread/event loop.

### `Supervisor.__init__`

```python
def Supervisor.__init__(self, coast_seconds: float=0.5, deadline_seconds: float=30.0, confirmations: int=3, max_frame_gap: float=1.0) -> None
```

Configure timing and consecutive confirmation requirements.

Args:
    coast_seconds: Missing-evidence tolerance before requesting a plan.
    deadline_seconds: Maximum initial acquisition or recovery duration.
    confirmations: Consecutive identity-approved observations required.
    max_frame_gap: Seconds before webcam silence becomes missing evidence.

### `Supervisor.reset`

```python
def Supervisor.reset(self) -> State
```

Clear selection, counters and clocks; return IDLE.

### `Supervisor.select_target`

```python
def Supervisor.select_target(self, now: float) -> State
```

Start a fresh selected-target episode; return VERIFY.

Args:
    now: Monotonic time in seconds.

The controller separately stores the selected ID/reference images.
Selecting again intentionally replaces the previous episode.

### `Supervisor.observe`

```python
def Supervisor.observe(self, target_confirmed: bool, now: float) -> State
```

Consume one fresh observation; return the updated state.

Args:
    target_confirmed: Whether the selected person's identity is approved.
        False includes missing detections, mismatches and ambiguity.
    now: Monotonic observation time in seconds.

Observation times must increase strictly. All method times must be
finite and nondecreasing. Duplicate observations cannot add matches.
A deadline takes precedence over evidence arriving at that deadline.

### `Supervisor.planned`

```python
def Supervisor.planned(self, success: bool, now: float) -> State
```

Accept a current planning result; return MOVE or LOST.

Args:
    success: Whether the planner found a feasible recovery route.
    now: Monotonic time when the result is accepted.

The controller stores the route. Reject results outside PLAN.
Expired results become LOST even when a route was found.

### `Supervisor.tick`

```python
def Supervisor.tick(self, now: float) -> State
```

Advance silence and deadlines without a new frame.

Args:
    now: Monotonic time in seconds.

Returns:
    Updated state.

### `Supervisor.can_replan`

```python
def Supervisor.can_replan(self) -> bool
```

Whether an active recovery episode can accept a new route request.

Initial acquisition VERIFY is excluded: no tracked target has been
lost yet. This read-only property avoids controller access to counters.

### `Supervisor.request_replan`

```python
def Supervisor.request_replan(self, now: float) -> State
```

Invalidate recovery guidance after a supplied pose changes.

Args:
    now: Monotonic seconds on the same clock as observe/tick.

Returns:
    PLAN, or LOST if the original episode deadline has elapsed.

Raises:
    ValueError: No active recovery, or invalid/backward time.

Reset the confirmation streak, but retain the original loss start.
The controller owns and discards the previous route itself.

### `Supervisor._check_time`

```python
def Supervisor._check_time(self, now: float) -> None
```

Validate monotonic seconds before changing the clock.

### `Supervisor._missing`

```python
def Supervisor._missing(self, now: float) -> None
```

Break verification; begin loss if tracking was active.

### `Supervisor._advance`

```python
def Supervisor._advance(self, now: float) -> None
```

Apply stale-evidence, deadline and coast transitions in order.

## peekabot/web/__init__.py

Optional REST/map adapter; install the 'web' extra to run it.

## peekabot/web/app.py

One local operator, one in-memory session, one Uvicorn worker.

### `InputModel`

Reject unexpected fields and nonfinite numeric inputs.

### `PointInput`

```python
x: float
y: float
```

A world-plane position in metres.

### `RectInput`

```python
xmin: float
ymin: float
xmax: float
ymax: float
```

A supplied closed rectangular obstacle footprint in metres.

### `SessionInput`

```python
mode: Literal['simulation', 'external'] = 'simulation'
width: float = 4.0
height: float = 3.0
obstacles: list[RectInput] = Field(default_factory=lambda: [RectInput(xmin=1.6, ymin=1.1, xmax=2.4, ymax=1.7)], max_length=30)
target: PointInput = Field(default_factory=lambda: PointInput(x=2, y=2.4))
camera: PointInput = Field(default_factory=lambda: PointInput(x=0.6, y=0.5))
clearance: float = 0.12
resolution: float = 0.1
budget: float = 4.0
```

New session configuration; unspecified fields use these defaults.

### `EpochInput`

```python
epoch: str
```

Session generation guard for all non-reset writes.

### `SelectionInput`

```python
target_id: str = Field(default='target', min_length=1, max_length=128)
```

Explicit selected target label; no image identity inference here.

### `PoseInput`

```python
position: PointInput
```

Operator-supplied camera position.

### `AckInput`

```python
plan_id: int = Field(ge=0, strict=True)
waypoint_index: int = Field(ge=1, strict=True)
```

Acknowledgment for exactly one route version and waypoint index.

### `EvidenceInput`

```python
target_confirmed: StrictBool
sequence: int = Field(ge=0, strict=True)
source_id: str = Field(min_length=1, max_length=128)
```

Explicit upstream identity decision; no image/model score accepted.

### `PipelineStartInput`

```python
source: Literal['webcam', 'video'] = 'webcam'
camera: int = Field(default=0, ge=0, le=20)
video_path: str = Field(default='', max_length=4096)
checkpoint: str = Field(default='.venv-runtime/models/osnet_x0_25_msmt17.pth', max_length=4096)
detector_config: str = 'configs/detector_baseline.yaml'
identity_config: str = 'configs/identity_baseline.yaml'
device: Literal['cpu', 'auto', 'mps'] = 'cpu'
stationary: StrictBool = False
motion_policy: Literal['baseline', 'gap_tolerant'] = 'gap_tolerant'
```

Explicitly start a server-side source with real inference and a fresh log.

### `PipelineCommandInput`

```python
run_id: str
```

Run and selection generation guards for browser pipeline mutations.

### `EnrollmentInput`

```python
frame_token: str
track_id: int = Field(ge=0)
```

Identify the exact frame/track shown when the user clicked.

### `StationaryInput`

```python
stationary: StrictBool
```

Operator declaration, not a camera-motion estimate.

### `FloorInput`

```python
points: list[list[float]] = Field(min_length=4, max_length=32)
image_size: list[int] = Field(min_length=2, max_length=2)
camera_origin: list[float] = Field(min_length=2, max_length=2)
```

Measured floor correspondences; never an expected obstacle distance.

### `ObstacleInput`

```python
calibration_id: str
pixels: list[list[float]] = Field(min_length=1, max_length=2)
measurement_id: str = Field(min_length=1, max_length=64)
```

One manual base point or two floor-contact endpoints.

### `SpatialAssumptionsInput`

```python
feet_visible: StrictBool = False
assume_behind: StrictBool = False
```

Conditional hypotheses; not ground truth or detector output.

### `DepthInput`

```python
enabled: StrictBool
source: str = Field(default='.depth-models/source', max_length=4096)
checkpoint: str = Field(default='.depth-models/depth_anything_v2_metric_hypersim_vits.pth', max_length=4096)
device: Literal['cpu', 'mps', 'cuda'] = 'cpu'
camera_path: str = Field(default='', max_length=4096)
camera_key: str = Field(default='', max_length=256)
max_age_s: float = Field(default=2.0, ge=0.1, le=10)
input_size: int = Field(default=518, ge=140, le=1036)
```

Optional full-frame metric model configuration; no truth or floor inputs.

### `DepthSelectionInput`

```python
frame_token: str
pixel: list[float] = Field(min_length=2, max_length=2)
radius: int = Field(default=5, ge=1, le=15)
```

Exact raw displayed-frame point; fixed-screen semantics, not tracking.

### `DepthRecordInput`

```python
placement_id: str = Field(min_length=1, max_length=128)
```

Independent placement ID for an attempted sample; no truth accepted.

### `create_app`

```python
def create_app(controller: RecoveryController | None=None, run_clock: bool=True, pipeline: PipelineSession | None=None) -> FastAPI
```

Build isolated service. Inject controller/disable clock for fake-time tests.

Input: optional session controller and clock switch. Output: FastAPI app.
HTTP mutations and clock ticks share a lock. No module accesses supervisor
internals. Never add multiple workers without externalizing session state.

### `create_app.snapshot`

```python
def create_app.snapshot() -> dict
```

Caller holds lock; output current JSON state plus session epoch.

### `create_app.guard`

```python
def create_app.guard(expected: str) -> None
```

Reject delayed commands from reset or previously selected targets.

### `create_app.advance`

```python
def create_app.advance() -> None
```

Advance simulation/watchdog without mutating GET semantics.

### `create_app.lifespan`

```python
async def create_app.lifespan(app)
```

Own and cleanly cancel the independent 10 Hz service clock.

### `create_app.lifespan.periodic`

```python
async def create_app.lifespan.periodic()
```

Run CPU planning in a worker thread and serialize with writes.

### `create_app.ui`

```python
def create_app.ui()
```

Output: real video/identity/recovery dashboard and separate map simulation.

### `create_app.health`

```python
def create_app.health()
```

Output: liveness only, not physical scene/model readiness.

### `create_app.state`

```python
def create_app.state()
```

Output: read-only snapshot; GET cannot add confirmation evidence.

### `create_app.reset`

```python
def create_app.reset(body: SessionInput)
```

Input: complete/partial configuration. Output: fresh IDLE/epoch.

Invalid replacement leaves the current session untouched. Reset is the
explicit global operation; other mutations require an epoch guard.

### `create_app.select`

```python
def create_app.select(body: SelectionInput)
```

Input: selected-target label/current epoch. Output: VERIFY/new epoch.

### `create_app.pose`

```python
def create_app.pose(body: PoseInput)
```

Input: measured position/epoch. Output: invalidated/replanned state.

### `create_app.acknowledge`

```python
def create_app.acknowledge(body: AckInput)
```

Input: epoch, plan ID, next index. Output: advanced supplied pose.

### `create_app.observe`

```python
def create_app.observe(body: EvidenceInput)
```

Input: fresh selected-target approval or missing evidence.

Output: snapshot. Upstream owns identity decisions; service never
infers identity from presence. HTTP 409 rejects wrong mode/order/source.

### `create_app.pipeline_call`

```python
def create_app.pipeline_call(operation)
```

Translate rejected lifecycle/selection commands to explicit HTTP 409.

### `create_app.pipeline_start`

```python
def create_app.pipeline_start(body: PipelineStartInput)
```

Start real models/camera asynchronously; subsequent polls show readiness/errors.

### `create_app.pipeline_stop`

```python
def create_app.pipeline_stop(body: PipelineCommandInput)
```

Request release of camera/models; STOPPING never permits another acquisition.

### `create_app.pipeline_enroll`

```python
def create_app.pipeline_enroll(body: EnrollmentInput)
```

Enroll the exact displayed current observation, not a guessed tracker ID.

### `create_app.pipeline_clear`

```python
def create_app.pipeline_clear(body: PipelineCommandInput)
```

Clear reference, identity, predictions, and guidance while keeping the map.

### `create_app.pipeline_stationary`

```python
def create_app.pipeline_stationary(body: StationaryInput)
```

Declare camera motion/stationarity and discard previous image velocity.

### `create_app.pipeline_floor`

```python
def create_app.pipeline_floor(body: FloorInput)
```

Calibrate a fixed floor from measured pairs; no invented metric scale.

### `create_app.pipeline_obstacle`

```python
def create_app.pipeline_obstacle(body: ObstacleInput)
```

Project manually marked floor contact under the current calibration.

### `create_app.pipeline_assumptions`

```python
def create_app.pipeline_assumptions(body: SpatialAssumptionsInput)
```

Declare optional floor proxy/occlusion assumptions explicitly.

### `create_app.pipeline_frame`

```python
def create_app.pipeline_frame(token: str, run_id: str)
```

Serve token-matched JPEG; no cache or substitution with a newer frame.

### `create_app.pipeline_reference`

```python
def create_app.pipeline_reference(token: str, run_id: str)
```

Serve only the current selected person's reference crop.

### `create_app.pipeline_episode`

```python
def create_app.pipeline_episode(run_id: str)
```

Download this run's flushed system metadata, not raw RGB or human labels.

### `create_app.configure_depth`

```python
def create_app.configure_depth(body: DepthInput)
```

Enable/disable asynchronous metric depth; returns live status or 409.

### `create_app.select_depth`

```python
def create_app.select_depth(body: DepthSelectionInput)
```

Select a fixed raw-screen point on a fresh frame; 409 on stale source.

### `create_app.record_depth`

```python
def create_app.record_depth(body: DepthRecordInput)
```

Record attempted sample and artifacts; independent labels stay separate.

### `create_app.export_depth`

```python
def create_app.export_depth(run_id: str)
```

Download current run's attempted sample JSONL; raw artifacts stay local.

### `create_app.depth_frame`

```python
def create_app.depth_frame(run_id: str, frame_id: int, selection_id: str)
```

Exact source image for range metadata; reject old run/frame/selection.

## peekabot/web/pipeline.py

One real acquisition worker, identity session, controller, and episode log.

Heavy detection runs on a worker, not the HTTP event loop. A control lock
serializes verifier/controller mutations; a separate view lock keeps status
reads responsive. JPEGs and metadata share immutable frame tokens, so browser
clicks cannot silently select a different frame. Models are loaded only on Start.

### `PipelineConfig`

```python
scene: Scene
source: str = 'webcam'
camera: int = 0
video_path: str = ''
checkpoint: str = '.venv-runtime/models/osnet_x0_25_msmt17.pth'
detector_config: str = 'configs/detector_baseline.yaml'
identity_config: str = 'configs/identity_baseline.yaml'
device: str = 'cpu'
stationary: bool = False
motion_policy: str = 'gap_tolerant'
```

Local source/model paths; supplied metric scene never comes from pixels.

### `RealPipelineRuntime`

Actual OpenCV/YOLO/ByteTrack/OSNet runtime; no simulated fallback.

### `RealPipelineRuntime.__init__`

```python
def RealPipelineRuntime.__init__(self, config)
```

Load real models and warm them before opening the requested source.

### `RealPipelineRuntime.read`

```python
def RealPipelineRuntime.read(self)
```

Return an acquired BGR frame, or None at EOF/camera failure.

### `RealPipelineRuntime.observations`

```python
def RealPipelineRuntime.observations(self, frame)
```

Run real detection and tracking against the original RGB frame.

### `RealPipelineRuntime.close`

```python
def RealPipelineRuntime.close(self)
```

Release partial initialization as well as normally running models.

### `PipelineSession`

Serialized local live session with bounded image retention and status cache.

### `PipelineSession.__init__`

```python
def PipelineSession.__init__(self, runtime_factory=RealPipelineRuntime, episode_dir='episodes', clock=time.perf_counter, selection_ttl=3.0, depth_factory=None)
```

Allow explicit runtime injection for synthetic tests, never HTTP users.

### `PipelineSession.alive`

```python
def PipelineSession.alive(self)
```

A stopping worker still owns its camera; refuse another Start.

### `PipelineSession.start`

```python
def PipelineSession.start(self, config)
```

Start asynchronously and return STARTING without blocking on model loads.

### `PipelineSession._publish`

```python
def PipelineSession._publish(self, **updates)
```

Caller holds control lock; publish a detached JSON-safe view atomically.

### `PipelineSession.snapshot`

```python
def PipelineSession.snapshot(self)
```

Read cached state without waiting for inference or adding evidence.

### `PipelineSession._run`

```python
def PipelineSession._run(self)
```

Own capture and cleanup; publish failures instead of substituting data.

### `PipelineSession.stop`

```python
def PipelineSession.stop(self, run_id=None, epoch=None, timeout=5.0)
```

Request shutdown, bounded join; a blocked worker remains STOPPING.

### `PipelineSession.detach`

```python
def PipelineSession.detach(self)
```

Return UI ownership to simulation only after the worker has exited.

### `PipelineSession._guard_tokens`

```python
def PipelineSession._guard_tokens(self, run_id, epoch)
```

Reject commands from another run or a previous target selection.

### `PipelineSession._guard_running`

```python
def PipelineSession._guard_running(self, run_id, epoch)
```

Require a current session and actual running worker before mutation.

### `PipelineSession.enroll`

```python
def PipelineSession.enroll(self, run_id, epoch, frame_token, track_id)
```

Enroll only a bounded-age, exact displayed frame and observed track.

### `PipelineSession.clear`

```python
def PipelineSession.clear(self, run_id, epoch)
```

Clear verifier, histories and route together; preserve supplied map/pose.

### `PipelineSession.stationary`

```python
def PipelineSession.stationary(self, run_id, epoch, value)
```

Log operator stationarity; reset prediction history on either declaration.

### `PipelineSession.pose`

```python
def PipelineSession.pose(self, epoch, position)
```

Accept supplied metric pose; image history cannot survive camera travel.

### `PipelineSession.acknowledge`

```python
def PipelineSession.acknowledge(self, epoch, plan_id, waypoint_index)
```

Acknowledge physical arrival once, then invalidate image-motion history.

### `PipelineSession.tick`

```python
def PipelineSession.tick(self)
```

Advance live silence even while detection is busy; never block a poll.

### `PipelineSession.jpeg`

```python
def PipelineSession.jpeg(self, run_id, token, reference=False)
```

Return only a retained frame/reference from the current run.

### `PipelineSession.episode_data`

```python
def PipelineSession.episode_data(self, run_id)
```

Freeze flushed JSONL under the writer lock before HTTP sends it.

Streaming the actively growing file directly could race Content-Length
or return a partially appended event. Only metadata is copied here.

### `PipelineSession.calibrate_floor`

```python
def PipelineSession.calibrate_floor(self, run_id, epoch, points, image_size, camera_origin)
```

Fit measured correspondences only on a fresh, stationary source.

### `PipelineSession.mark_obstacle`

```python
def PipelineSession.mark_obstacle(self, run_id, epoch, calibration_id, pixels, measurement_id)
```

Measure marked floor contact; independent tape truth is not an input.

### `PipelineSession.spatial_assumptions`

```python
def PipelineSession.spatial_assumptions(self, run_id, epoch, feet_visible, assume_behind)
```

Explicit operator assumptions, never an identity or hidden-position label.

### `PipelineSession.configure_depth`

```python
def PipelineSession.configure_depth(self, run_id, epoch, enabled, source, checkpoint, device, camera_path, camera_key, max_age_s, input_size)
```

Start/disable optional depth worker; backend/calibration load runs off HTTP.

Requires the current running capture, never target enrollment or floor
calibration. Refuse overlapping workers even after a bounded disable.
Camera key is explicit recording/hardware identity, not inferred geometry.

### `PipelineSession.select_depth`

```python
def PipelineSession.select_depth(self, run_id, epoch, frame_token, pixel, radius)
```

Bind a raw fixed-screen patch to a fresh exact displayed frame.

Old-frame results cannot satisfy a new selection. The point is not
tracked as an object; changing source/resolution clears it automatically.

### `PipelineSession.depth_image`

```python
def PipelineSession.depth_image(self, run_id, frame_id, selection_id)
```

Return exact source-image JPEG for a depth result, never substitute frames.

### `PipelineSession.record_depth`

```python
def PipelineSession.record_depth(self, run_id, epoch, placement_id)
```

Save one attempted surface sample with exact RGB/raw depth and system metadata.

Rejected measurements remain explicit. Independent ground truth is never
accepted here. Output files are local under ignored depth_runs/<run_id>.

### `PipelineSession.depth_data`

```python
def PipelineSession.depth_data(self, run_id)
```

Read a complete flushed attempted-sample JSONL snapshot for export.

Serialize with recording so a growing file cannot break HTTP content
length or expose a partially appended JSON record. Old runs are refused.
No camera/model inference or evidence update occurs.

## peekabot/identity/__init__.py

Public interfaces for selected-person identity verification.

## peekabot/identity/backend.py

Embedding backend contract and deterministic test implementation.

### `IdentityBackend`

### `IdentityBackend.model_id`

```python
def IdentityBackend.model_id(self) -> str
```

### `IdentityBackend.resolved_device`

```python
def IdentityBackend.resolved_device(self) -> str
```

### `IdentityBackend.embedding_dimension`

```python
def IdentityBackend.embedding_dimension(self) -> int
```

### `IdentityBackend.warmup`

```python
def IdentityBackend.warmup(self) -> None
```

### `IdentityBackend.embed`

```python
def IdentityBackend.embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray
```

### `IdentityBackend.close`

```python
def IdentityBackend.close(self) -> None
```

### `FakeIdentityBackend`

Create predictable embeddings without loading a ReID model.

### `FakeIdentityBackend.__init__`

```python
def FakeIdentityBackend.__init__(self, embedding_function: EmbeddingFunction | None=None, embedding_dimension: int=3, model_id: str='fake-mean-rgb') -> None
```

### `FakeIdentityBackend.model_id`

```python
def FakeIdentityBackend.model_id(self) -> str
```

### `FakeIdentityBackend.resolved_device`

```python
def FakeIdentityBackend.resolved_device(self) -> str
```

### `FakeIdentityBackend.embedding_dimension`

```python
def FakeIdentityBackend.embedding_dimension(self) -> int
```

### `FakeIdentityBackend.warmup`

```python
def FakeIdentityBackend.warmup(self) -> None
```

### `FakeIdentityBackend.embed`

```python
def FakeIdentityBackend.embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray
```

### `FakeIdentityBackend.close`

```python
def FakeIdentityBackend.close(self) -> None
```

### `FakeIdentityBackend._ensure_open`

```python
def FakeIdentityBackend._ensure_open(self) -> None
```

### `_mean_rgb_embedding`

```python
def _mean_rgb_embedding(rgb_crop: np.ndarray) -> np.ndarray
```

Simple color descriptor for tests; not a production identity model.

## peekabot/identity/config.py

Configuration for the identity verification pipeline.

### `BackendSettings`

```python
provider: str = 'osnet'
model_id: str = 'osnet_x0_25'
weights_id: str = 'osnet_x0_25_msmt17'
device: str = 'auto'
batch_size: int = 8
```

### `CropSettings`

```python
horizontal_padding_fraction: float = 0.05
vertical_padding_fraction: float = 0.02
minimum_width_px: int = 24
minimum_height_px: int = 48
minimum_area_px: int = 2304
minimum_detector_score: float = 0.25
maximum_border_clip_fraction: float = 0.35
```

### `MatchingSettings`

```python
similarity: str = 'cosine'
match_threshold: float = 0.65
ambiguity_margin: float = 0.05
reacquisition_confirmations: int = 3
bound_track_confirmations: int = 1
```

### `GallerySettings`

```python
initial_target_size: int = 5
maximum_size: int = 12
update_threshold: float = 0.8
update_minimum_margin: float = 0.1
minimum_update_interval_frames: int = 5
```

### `RuntimeSettings`

```python
stale_after_s_from_capture: float = 0.3
warmup_batches: int = 1
fail_fast_on_invalid_config: bool = True
```

### `IdentityConfig`

```python
contract_version: str = CONTRACT_VERSION
backend: BackendSettings = BackendSettings()
crop: CropSettings = CropSettings()
matching: MatchingSettings = MatchingSettings()
gallery: GallerySettings = GallerySettings()
runtime: RuntimeSettings = RuntimeSettings()
```

### `IdentityConfig.__post_init__`

```python
def IdentityConfig.__post_init__(self) -> None
```

### `IdentityConfig.from_mapping`

```python
def IdentityConfig.from_mapping(cls, value: Mapping[str, Any]) -> 'IdentityConfig'
```

### `IdentityConfig.from_yaml`

```python
def IdentityConfig.from_yaml(cls, path: str | Path) -> 'IdentityConfig'
```

### `IdentityConfig.config_id`

```python
def IdentityConfig.config_id(self, resolved_device: str) -> str
```

### `_section`

```python
def _section(root: Mapping[str, Any], name: str, target: type[Any]) -> Mapping[str, Any]
```

### `_reject_unknown`

```python
def _reject_unknown(value: Mapping[str, Any], target: type[Any], name: str) -> None
```

### `_require_positive_int`

```python
def _require_positive_int(value: int, name: str) -> None
```

### `_require_fraction`

```python
def _require_fraction(value: float, name: str) -> None
```

### `_require_similarity`

```python
def _require_similarity(value: float, name: str) -> None
```

## peekabot/identity/crop.py

Person crop extraction and geometric quality checks.

### `PersonCrop`

```python
rgb: np.ndarray
bbox_xyxy: tuple[int, int, int, int]
border_clip_fraction: float
quality: float
```

### `extract_person_crop`

```python
def extract_person_crop(frame: IdentityFrame, observation: TrackObservation, settings: CropSettings) -> PersonCrop | None
```

Return an embedding-ready crop, or None when evidence is unusable.

## peekabot/identity/models.py

Public data contracts for selected-person identity verification.

### `VerificationStatus`

### `UnknownReason`

### `IdentityFrame`

```python
source_id: str
frame_id: int
t_capture_ns: int
rgb: np.ndarray
```

Original RGB frame used to crop current person observations.

### `IdentityFrame.__post_init__`

```python
def IdentityFrame.__post_init__(self) -> None
```

### `TrackObservation`

```python
track_id: int
detection_id: str
frame_id: int
t_capture_ns: int
bbox_xyxy: tuple[float, float, float, float]
center: tuple[float, float]
score: float
observed: bool = True
```

Current-frame person evidence produced by the tracker.

### `TrackObservation.__post_init__`

```python
def TrackObservation.__post_init__(self) -> None
```

### `TrackObservation.from_mapping`

```python
def TrackObservation.from_mapping(cls, value: Mapping[str, Any]) -> 'TrackObservation'
```

Adapt the dictionaries currently emitted by PersonTracker.

### `CandidateIdentityScore`

```python
track_id: int
detection_id: str
similarity: float
valid_gallery_comparisons: int
crop_quality: float
```

### `ReferenceEmbedding`

```python
embedding: np.ndarray
source_id: str
frame_id: int
track_id: int
detector_score: float
crop_quality: float
```

One accepted target embedding and its provenance.

### `EnrollmentResult`

```python
target_uid: str
bound_track_id: int
gallery_size: int
```

### `IdentityFrameResult`

```python
contract_version: str
config_id: str
model_id: str
resolved_device: str
target_uid: str | None
source_id: str
frame_id: int
t_capture_ns: int
t_start_ns: int
t_finish_ns: int
status: VerificationStatus
candidate_track_id: int | None
bound_track_id: int | None
best_similarity: float | None
second_best_similarity: float | None
candidate_scores: tuple[CandidateIdentityScore, ...]
gallery_size: int
rebind_approved: bool
unknown_reason: UnknownReason | None
error_code: str | None
error_message: str | None
embedding_ms: float
matching_ms: float
total_ms: float
```

### `IdentityFrameResult.__post_init__`

```python
def IdentityFrameResult.__post_init__(self) -> None
```

### `IdentityFrameResult.target_confirmed`

```python
def IdentityFrameResult.target_confirmed(self) -> bool
```

Boolean adapter for the current Supervisor interface.

## peekabot/identity/osnet_backend.py

Torchreid OSNet embedding backend.

### `TorchreidOSNetBackend`

Extract body-appearance features with a local OSNet checkpoint.

### `TorchreidOSNetBackend.__init__`

```python
def TorchreidOSNetBackend.__init__(self, model_path: str | Path, model_id: str='osnet_x0_25', device: str='auto', batch_size: int=8, extractor_factory: ExtractorFactory | None=None) -> None
```

### `TorchreidOSNetBackend.model_id`

```python
def TorchreidOSNetBackend.model_id(self) -> str
```

### `TorchreidOSNetBackend.resolved_device`

```python
def TorchreidOSNetBackend.resolved_device(self) -> str
```

### `TorchreidOSNetBackend.embedding_dimension`

```python
def TorchreidOSNetBackend.embedding_dimension(self) -> int
```

### `TorchreidOSNetBackend.checkpoint_sha256`

```python
def TorchreidOSNetBackend.checkpoint_sha256(self) -> str
```

### `TorchreidOSNetBackend.warmup`

```python
def TorchreidOSNetBackend.warmup(self) -> None
```

### `TorchreidOSNetBackend.embed`

```python
def TorchreidOSNetBackend.embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray
```

### `TorchreidOSNetBackend.close`

```python
def TorchreidOSNetBackend.close(self) -> None
```

### `TorchreidOSNetBackend._ensure_open`

```python
def TorchreidOSNetBackend._ensure_open(self) -> None
```

### `_resolve_device`

```python
def _resolve_device(requested: str) -> str
```

### `_sha256`

```python
def _sha256(path: Path) -> str
```

## peekabot/identity/serialization.py

JSON and JSONL serialization for identity verification results.

### `result_to_dict`

```python
def result_to_dict(result: IdentityFrameResult) -> dict[str, Any]
```

Serialize the complete public result without private gallery data.

### `identity_event`

```python
def identity_event(result: IdentityFrameResult, versions: Mapping[str, str] | None=None) -> dict[str, Any]
```

Return the compact diagnostic event used by normal JSONL logs.

### `write_jsonl`

```python
def write_jsonl(handle: TextIO, result: IdentityFrameResult, *, include_candidate_scores: bool=False) -> None
```

### `append_jsonl`

```python
def append_jsonl(path: str | Path, result: IdentityFrameResult, *, include_candidate_scores: bool=False) -> None
```

## peekabot/identity/similarity.py

Embedding normalization and cosine-similarity helpers.

### `normalize_embeddings`

```python
def normalize_embeddings(embeddings: np.ndarray) -> np.ndarray
```

Return row-wise L2-normalized float32 embeddings.

### `cosine_similarity_matrix`

```python
def cosine_similarity_matrix(candidates: np.ndarray, references: np.ndarray) -> np.ndarray
```

Compare every candidate row with every reference row.

### `maximum_gallery_scores`

```python
def maximum_gallery_scores(candidates: np.ndarray, references: np.ndarray) -> np.ndarray
```

Return each candidate's best cosine similarity to the gallery.

## peekabot/identity/verifier.py

Selected-person enrollment, verification, and reacquisition.

### `IdentityVerifier`

Verify current person crops against one selected target gallery.

### `IdentityVerifier.__init__`

```python
def IdentityVerifier.__init__(self, config: IdentityConfig, backend: IdentityBackend, target_uid_factory: Callable[[], str] | None=None) -> None
```

### `IdentityVerifier.target_uid`

```python
def IdentityVerifier.target_uid(self) -> str | None
```

### `IdentityVerifier.bound_track_id`

```python
def IdentityVerifier.bound_track_id(self) -> int | None
```

### `IdentityVerifier.gallery_size`

```python
def IdentityVerifier.gallery_size(self) -> int
```

### `IdentityVerifier.warmup`

```python
def IdentityVerifier.warmup(self) -> None
```

### `IdentityVerifier.enroll`

```python
def IdentityVerifier.enroll(self, frame: IdentityFrame, selected: TrackInput) -> EnrollmentResult
```

Replace the selected target after a reference is embedded successfully.

### `IdentityVerifier.verify`

```python
def IdentityVerifier.verify(self, frame: IdentityFrame, observations: Sequence[TrackInput], *, upstream_available: bool=True) -> IdentityFrameResult
```

Evaluate all current person observations against the target gallery.

### `IdentityVerifier.clear_target`

```python
def IdentityVerifier.clear_target(self) -> None
```

### `IdentityVerifier.close`

```python
def IdentityVerifier.close(self) -> None
```

### `IdentityVerifier._update_binding`

```python
def IdentityVerifier._update_binding(self, candidate_track_id: int) -> bool
```

### `IdentityVerifier._maybe_update_gallery`

```python
def IdentityVerifier._maybe_update_gallery(self, frame: IdentityFrame, observation: TrackObservation, crop: PersonCrop, embedding: np.ndarray, similarity: float, margin: float) -> None
```

### `IdentityVerifier._unknown`

```python
def IdentityVerifier._unknown(self, frame: IdentityFrame, start_ns: int, reason: UnknownReason, **values: Any) -> IdentityFrameResult
```

### `IdentityVerifier._result`

```python
def IdentityVerifier._result(self, frame: IdentityFrame, start_ns: int, *, status: VerificationStatus, candidate_track_id: int | None=None, best_similarity: float | None=None, second_best_similarity: float | None=None, candidate_scores: tuple[CandidateIdentityScore, ...]=(), rebind_approved: bool=False, unknown_reason: UnknownReason | None=None, error_code: str | None=None, error_message: str | None=None, embedding_ms: float=0.0, matching_ms: float=0.0) -> IdentityFrameResult
```

### `IdentityVerifier._observation`

```python
def IdentityVerifier._observation(value: TrackInput) -> TrackObservation
```

### `IdentityVerifier._require_same_frame`

```python
def IdentityVerifier._require_same_frame(frame: IdentityFrame, observation: TrackObservation) -> None
```

### `IdentityVerifier._reset_pending`

```python
def IdentityVerifier._reset_pending(self) -> None
```

### `IdentityVerifier._ensure_open`

```python
def IdentityVerifier._ensure_open(self) -> None
```

### `_elapsed_ms`

```python
def _elapsed_ms(start_ns: int, finish_ns: int) -> float
```

## peekabot/tracker/__init__.py



## peekabot/tracker/byte_tracker.py



### `PersonTracker`

### `PersonTracker.__init__`

```python
def PersonTracker.__init__(self)
```

### `PersonTracker.update`

```python
def PersonTracker.update(self, result)
```

## peekabot/tracker/motion.py

Short-horizon target prediction in stationary-camera image coordinates.

### `MotionPrediction`

```python
center: tuple[float, float]
velocity_px_s: tuple[float, float]
seconds_missing: float
search_radius_px: float
```

### `predict_motion`

```python
def predict_motion(history, t_capture_ns: int, policy: str='baseline') -> MotionPrediction | None
```

Predict from accepted history (oldest first) using the selected gap policy.

### `fit_samples`

```python
def fit_samples(history, policy='baseline')
```

Newest-first samples, bounded by time and a maximum observation gap.

Gap-tolerant mode accepts skipped frame IDs, never a gap longer than 0.3s.
Its 1s window supports sparse accepted observations; the baseline uses 0.5s
and consecutive IDs exactly as before. No prediction becomes a sample.

## peekabot/tracker/target_memory.py



### `TargetMemory`

### `TargetMemory.__init__`

```python
def TargetMemory.__init__(self)
```

### `TargetMemory.select`

```python
def TargetMemory.select(self, track, target_uid=None)
```

### `TargetMemory.clear`

```python
def TargetMemory.clear(self)
```

### `TargetMemory.rebind`

```python
def TargetMemory.rebind(self, track_id)
```

Bind the selected target to a newly verified tracker ID.

### `TargetMemory.update_verified`

```python
def TargetMemory.update_verified(self, track)
```

Record one current observation already approved by identity verification.

### `TargetMemory.update`

```python
def TargetMemory.update(self, tracks)
```

Legacy tracker-only update retained for the existing webcam demo.

### `TargetMemory._remember`

```python
def TargetMemory._remember(self, track)
```

## peekabot/depth/__init__.py

Monocular camera-axis depth and selected visible-surface range in metres.

## peekabot/depth/__main__.py

Saved-frame inference, checkerboard intrinsics and independent range scoring.

### `calibrate`

```python
def calibrate(args)
```

Fit OpenCV intrinsics from >=10 diverse checkerboard images, never floor truth.

Board dimensions are internal corner counts; square_size is metres. All images
must share raw resolution. Reprojection RMS is training fit, not range accuracy.
Writes opencv distortion/K with named camera, dimensions and a unique ID.

### `infer`

```python
def infer(args)
```

Run the real metric model on full saved frames and record every requested sample.

Selection JSON never contains truth. It binds sample/placement IDs to frame
IDs and raw pixel points. Optional K undistorts the entire frame and point
consistently. Raw axis-depth NPY and exact input PNG support later review.

### `main`

```python
def main()
```

CLI dispatch; scoring loads no model. Invalid inputs exit with an actionable error.

## peekabot/depth/backend.py

Pinned official indoor metric DAV2 Small backend; no relative-depth imports.

### `Backend`

Replaceable single-worker backend; one full-frame inference returns aligned metres.

### `Backend.infer`

```python
def Backend.infer(self, frame: Frame, camera: Camera | None) -> DepthResult
```

Infer axis Z; raise actionable errors rather than synthesize depth.

### `checkpoint_hash`

```python
def checkpoint_hash(path)
```

SHA256 a checkpoint in bounded blocks; missing file raises FileNotFoundError.

### `MetricBackend`

Load strict metric Small weights once; call only from one inference worker.

source must be the pinned clean official Git checkout, not its relative-depth
package. Checkpoint SHA must match the official pinned Hugging Face artifact.
CPU/MPS/CUDA use float32. Unsupported devices fail explicitly. No calibration
or ground truth rescales predictions. Dependencies are loaded lazily.

### `MetricBackend.__init__`

```python
def MetricBackend.__init__(self, source='.depth-models/source', checkpoint='.depth-models/' + WEIGHT_NAME, device='cpu', input_size=518)
```

Validate source/weights/device, import private metric namespace, load strictly.

Raises ValueError for source/config/device mismatch; missing dependencies
and files retain their actionable exceptions. No network access occurs.

### `MetricBackend.infer`

```python
def MetricBackend.infer(self, frame, camera=None)
```

Full RGB frame -> immutable aligned axis-Z metres and explicit validity.

Uses official aspect-preserving cubic lower-bound resize/multiple-of-14,
ImageNet normalization, float32 forward and bilinear align_corners=True
restoration. RGB is already RGB (unlike upstream's BGR file helper).
Undistortion uses the same K as point conversion; padded edges are invalid.
No crop or per-image depth normalization is performed.

## peekabot/depth/contracts.py

Owned immutable frame/depth arrays and explicit pinhole camera geometry.

RGB is H×W×3 uint8; depth is H×W float32 metres along camera +Z, not ray range.
Arrays are copied and made read-only. Timestamps use host perf_counter_ns.
Image coordinates have top-left origin, +u right, +v down; camera axes +X right,
+Y down, +Z forward. No floor/world coordinates enter this package.

### `Camera`

```python
camera_key: str
calibration_id: str
width: int
height: int
K: tuple
distortion: tuple = (0.0, 0.0, 0.0, 0.0, 0.0)
distortion_model: str = 'opencv'
```

Intrinsic calibration tied to a named camera and exact raw dimensions.

K is row-major 3×3; distortion is OpenCV radial/tangential (4/5/8 values).
Invalid/nonfinite or ambiguous matrices raise ValueError. No focal fallback.

### `Camera.__post_init__`

```python
def Camera.__post_init__(self)
```

Validate geometry once; immutable tuple storage prevents later mutation.

### `Camera.load`

```python
def Camera.load(cls, path)
```

Read explicit JSON calibration; invalid schema/fields raise ValueError/TypeError.

### `Camera.transformed`

```python
def Camera.transformed(self, crop, size)
```

Return K after raw crop (x,y,w,h), then resize to (width,height).

Pixel-centre convention matches OpenCV resize. Distortion coefficients
are unchanged; calibration ID records the derived image transform.
Caller must apply this exact crop/resize to images, not only metadata.

### `Camera.undistort`

```python
def Camera.undistort(self, rgb)
```

Return full-frame undistorted RGB using unchanged K and dimensions.

No cropping/new-camera-matrix optimization occurs. Edge validity must be
tracked independently by the backend. Original input is never modified.

### `Camera.pixel`

```python
def Camera.pixel(self, u, v)
```

Map raw pixel to undistorted pixel with the matching unchanged K.

### `Camera.raw_pixels`

```python
def Camera.raw_pixels(self, points)
```

Reproject undistorted patch corners to raw distorted image pixels.

Returns a JSON-ready Nx2 list using this calibration's K/distortion.
Used only to show the sampled patch on its exact original RGB image.

### `Camera.range`

```python
def Camera.range(self, z, u, v)
```

Compute ray range for undistorted pixel and camera-axis Z; metres.

Nonpositive/nonfinite Z or coordinates raise ValueError. No uncertainty
calibration is implied by this deterministic geometric conversion.

### `Frame`

```python
run_id: str
source_id: str
frame_id: int
t_capture_ns: int
camera_key: str
rgb: np.ndarray
```

Owned original RGB frame; source/run/frame IDs identify exact acquisition.

camera_key is hardware/recording identity, distinct from run-scoped source_id.
Capture timestamps are host monotonic ns, not sensor-provided exposure times.

### `Frame.__post_init__`

```python
def Frame.__post_init__(self)
```

Copy uint8 RGB; invalid dimensions/types/identifiers raise ValueError.

### `DepthResult`

```python
frame: Frame
z_m: np.ndarray
valid: np.ndarray
t_complete_ns: int
model_id: str
checkpoint_id: str
calibration_id: str | None
device: str
precision: str = 'float32'
input_size: int | None = None
```

Aligned full-frame axis-depth and validity, never colorized display data.

z_m: owned read-only H×W float32; valid: owned read-only H×W bool.
With calibration_id, pixels are undistorted using that K; otherwise raw.
NaN/invalid values are allowed only where valid is false. Errors are exposed
by the worker rather than fabricated arrays. Completion uses host ns.

### `DepthResult.__post_init__`

```python
def DepthResult.__post_init__(self)
```

Validate exact image alignment, timestamp order and numeric validity.

## peekabot/depth/evaluation.py

Offline independent range scoring: every labeled attempt stays in coverage.

### `score_measurements`

```python
def score_measurements(measurements, truth)
```

Join sample IDs to independent range labels; aggregate by placement.

Inputs are decoded metadata dictionaries and peekabot-depth-truth/1 labels.
Each sample has one placement_id, sample_id, split (development/held_out),
and finite positive optical-centre-to-selected-surface range_m. Different
splits are never pooled. Missing predictions count as rejected attempts.
Duplicate/unknown IDs, mixed placement splits and malformed values raise
ValueError. No label is passed to backend or runtime inference.

### `score_files`

```python
def score_files(measurements_path, truth_path, output_path)
```

Read separate JSONL predictions/JSON truth and write JSON report; no model load.

Refuse overwriting either input. Missing files and malformed JSON propagate
actionable errors. No adjacent frames are counted as independent placements.

## peekabot/depth/measurement.py

Robust local surface measurement; heuristic quality is not confidence.

### `Selection`

```python
run_id: str
source_id: str
frame_id: int
u: float
v: float
selection_id: str
radius: int = 5
```

Exact depth-frame undistorted pixel, square patch radius and selection ID.

u/v use the depth result's coordinate grid (raw only without intrinsics).
Runtime rebinds a declared fixed-screen point to each exact frame; this is
not object tracking. radius is in original-resolution pixels.

### `Policy`

```python
min_count: int = 25
min_coverage: float = 0.8
max_relative_spread: float = 0.25
max_center_difference: float = 0.15
```

Engineering rejection thresholds, not calibrated probability limits.

### `Policy.__post_init__`

```python
def Policy.__post_init__(self)
```

Refuse impossible policies rather than silently accepting all samples.

### `SurfaceMeasurement`

```python
run_id: str
source_id: str
frame_id: int
t_capture_ns: int
t_complete_ns: int
selection_id: str
pixel: tuple
patch_xyxy: tuple
valid: bool
reason: str
forward_depth_m: float | None
range_m: float | None
sample_count: int
coverage: float
spread_m: float | None
calibration_id: str | None
model_id: str
checkpoint_id: str
device: str
precision: str
coordinate_frame: str
units: str = 'metres'
axis_depth_convention: str = 'camera_Z_forward'
```

Compact exact-frame result; forward Z and ray range are separate metres.

valid means patch depth passed. range_m additionally needs matching K.
patch_xyxy is half-open in the depth grid. spread_m is q90-q10, a heuristic
mixture diagnostic, not a confidence interval or whole-obstacle clearance.

### `SurfaceMeasurement.json`

```python
def SurfaceMeasurement.json(self)
```

JSON-ready metadata only; never serialize image/depth arrays into logs.

### `measure_surface`

```python
def measure_surface(depth: DepthResult, selection: Selection, camera: Camera | None=None, policy: Policy=Policy()) -> SurfaceMeasurement
```

Measure a small approximately uniform visible surface patch.

Representative axis Z is the median of valid pixels; ray range uses this Z
at the selected centre with inverse(K). Reject broad mixtures and a centre
inconsistent with its patch median, but semantic obstacle identity is not
established. All mismatches/invalid selections return an invalid result;
no heuristic is presented as calibrated confidence. No input is mutated.

## peekabot/depth/recording.py

Explicit sample recording; exact RGB/depth artifacts stay out of Git.

### `save_sample`

```python
def save_sample(folder, depth, measurement, sample_id, placement_id, raw_pixel, camera=None)
```

Write one immutable attempted sample and append compact JSONL metadata.

Called under the session lock or offline sequentially. PNG is the exact RGB
input; NPY is raw float32 camera-axis metres in the declared alignment.
Reject unsafe/duplicate filenames and empty placement IDs. No truth accepted.
Returned paths are relative to folder; all attempts, including rejections,
remain in measurements.jsonl. Adjacent samples are not distinct placements.

## peekabot/depth/worker.py

One latest-frame depth worker; never opens capture or confirms identity.

### `DepthWorker`

Own one backend and one pending frame; model work stays outside locks.

submit replaces queued work, never waits for inference. Completed results
publish only if run/source/dimensions still match. Stop is bounded; a model
call cannot be forcibly interrupted, so alive prevents overlapping workers.
Selection is explicitly a fixed raw-screen point, not object tracking.

### `DepthWorker.__init__`

```python
def DepthWorker.__init__(self, run_id, camera_key, factory=MetricBackend, camera=None, max_age_s=2.0)
```

Create stopped worker; factory runs on start's thread, not the REST caller.

camera may be None for forward-only results. Raises ValueError for an
invalid freshness limit; no inference/calibration occurs on construction.

### `DepthWorker.alive`

```python
def DepthWorker.alive(self)
```

True until model initialization/inference and worker cleanup have exited.

### `DepthWorker.start`

```python
def DepthWorker.start(self)
```

Launch one daemon inference thread; refuse overlapping start.

### `DepthWorker.submit`

```python
def DepthWorker.submit(self, frame)
```

Offer owned RGB without blocking; ignore obsolete/wrong-run frame IDs.

A source/resolution change invalidates selection, old results and in-flight
publication. Calibrated source mismatch becomes a visible backend error.

### `DepthWorker.select`

```python
def DepthWorker.select(self, raw_pixel, frame_id, radius=5)
```

Replace screen-point selection, anchored to the clicked frame ID.

Old depth frames predating that click cannot satisfy the new selection.
No enrollment, floor calibration or stationary-camera declaration needed.

### `DepthWorker._measurement`

```python
def DepthWorker._measurement(self)
```

Under cv: derive metadata from exactly one result and current selection.

### `DepthWorker.snapshot`

```python
def DepthWorker.snapshot(self)
```

Read bounded metadata; stale results retain age/reason but hide numeric values.

### `DepthWorker.image`

```python
def DepthWorker.image(self, frame_id, selection_id)
```

Return exact result RGB; reject mismatched/stale selection or frame token.

### `DepthWorker.record`

```python
def DepthWorker.record(self, folder, placement_id)
```

Record one current attempted measurement including quality rejections.

Stale results are recorded as rejected attempts, never quietly discarded.
Raises ValueError when no result corresponds to the current selection.

### `DepthWorker.stop`

```python
def DepthWorker.stop(self, timeout=0.0)
```

Signal cancellation immediately and join for at most timeout seconds.

A blocked model keeps status stopping; results are discarded. No new
worker should start until alive is false. Shutdown never waits for cv
while model computation executes (the model owns no cv lock).

### `DepthWorker._run`

```python
def DepthWorker._run(self)
```

Initialize once, consume latest pending frames, discard canceled work.

## examples/run_recovery_tracking_webcam.py

Native Mac webcam client for the Docker/host REST recovery map.

Run the map service first. Installs with .[yolo,video]; no webcam passthrough
into Docker is needed. 'v' is explicit operator approval, not learned ReID.
This legacy approval client has not been validated for physical recovery.

### `call`

```python
def call(base: str, path: str, body: dict | None=None) -> dict
```

Input: service address/route/optional JSON. Output: REST snapshot.

Calls are sequential and bounded. HTTP errors fail visibly; do not silently
continue with an epoch, scene or plan that the service has rejected.

### `main`

```python
def main() -> None
```

Input: camera, scene, detector config and API URL CLI flags.

Output: local video overlay and live updates to map service. Click a person
to select. Press v to approve visible selected identity for a short burst;
continued same-ID tracking is a demo proxy. After loss, v is needed again.
Space acknowledges the next waypoint only after physically reaching it.

### `main.on_click`

```python
def main.on_click(event, x, y, flags, param)
```

Input: native click. Output: selected local track/new remote episode.
