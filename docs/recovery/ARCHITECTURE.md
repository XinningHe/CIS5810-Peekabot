> Historical research reference. For the current imported-scene workflow see [Studio](PEEKABOT_STUDIO.md) and the [README](../../README.md). Retired UI and commands are available in the [pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7).

# Recovery architecture

Peekabot now includes real OSNet selected-person verification and Colin's
stationary-camera image-motion predictor alongside the supplied-map recovery
prototype. Recovery generates an observer path to a revealing view of a
supplied stationary world target. Image predictions do not update that target:
camera localization is not implemented. Iteration 3 has a separate calibrated
floor-contact projection, with metric output unavailable before measured
calibration. Its UI is optional and collapsed under **Advanced / experimental
floor geometry**. Surface depth is a separate optional worker and needs no floor
calibration. Neither measurement feature feeds the planner. No robot control is executed.

## Shared browser identity and motion runtime

The recommended dashboard starts `peekabot.web.app:app` under the inference
Python environment. `PipelineSession` owns one background acquisition worker,
actual models, verifier, controller, motion bridge, and episode log. State and
JPEGs share immutable frame tokens; HTTP clicks enroll only the exact displayed
current observed crop. Capture, reference, evidence, predictions and recovery
map are now shown together. Planner positions stay supplied. A separate manual
floor view displays calibrated base measurements and conditional regions. See [browser architecture and lifecycle](BROWSER_UI_INTEGRATION.md).

The existing external-evidence/map API remains available when real capture is
not engaged. Simulation is explicit and cannot inject evidence into an active
real pipeline. Status reads use a separate detached cache; model inference does
not run on the HTTP event loop. Stop/error/EOF disable movement guidance and
release retained images. The standalone client below is an independent option.

## Native identity and motion runtime

`python -m peekabot.recovery.video` owns an external-mode controller in-process.
It runs detector → tracker → identity verification, forwards confirmation to
the supervisor, and feeds only identity-accepted observations on the approved
binding into motion history. Predictions are drawn on the original video in
pixels. All modules share one episode log; human outcome labels use a separate
sidecar that runtime never reads.

The native runtime is separate from the browser REST session below. It does
not stream predictions to that browser. See the [README architecture](../../README.md#architecture)
for the combined data flow and [startup guide](IDENTITY_MOTION_STARTUP.md) for
exact interfaces, commands, source revisions, and validation limits.

## Browser map and legacy approval bridge

The following diagram describes the browser-service path and the earlier
operator-approval bridge, which remain available independently:

```mermaid
flowchart TD
    D["Detector and tracker"] -->|Current observations| B["Tracker recovery bridge"]
    I["Operator or identity verifier"] -->|Explicit approval| B
    B --> C["Recovery controller"]
    C <--> S["Supervisor"]
    C --> V["Viewpoint selector"]
    G["Supplied scene geometry"] --> V
    V --> P["A star path planner"]
    G --> P
    C --> A["REST service"]
    A --> U["Recovery map"]
    U -->|Pose and waypoint acknowledgments| A
    A --> C
```

## Modules and ownership

| Module | Input | Output | Owns |
|---|---|---|---|
| `recovery/contracts.py` | Coordinates, rectangles, scene settings | Immutable validated Point/Rect/Scene | Units, map bounds, grid workload limits |
| `recovery/geometry.py` | Scene and points | Visibility and clearance predicates | Exact closed-segment collision checks |
| `recovery/planning.py` | Scene, start and goal | Waypoint tuple or None | Four-neighbour A*, endpoint connectors, path compression |
| `recovery/viewpoints.py` | Scene, observer position, ring settings | Candidates, selected route, desired yaw | Feasible-view filtering and travel ranking |
| `state_machine/machine.py` | Selection, approved evidence, clock and planner status | State and can_replan | Confirmation, silence, acquisition/recovery deadlines |
| `recovery/controller.py` | Map, supervisor, evidence and operator actions | JSON-ready snapshot | Orchestration, route version, current supplied pose |
| `recovery/tracker_bridge.py` | Existing detector result, tracker output and approval | Controller updates | Selected-track evidence translation; unknown vs missing |
| `web/app.py` | REST requests | JSON/JPEG/static assets/OpenAPI | Shared live-session endpoints, validation, epoch guards, service clock |
| `web/pipeline.py` | Actual source/model runtime, observed tracks, commands | Coherent frame/identity/prediction/controller view | One worker, bounded images, exact-frame enrollment, model/camera cleanup |
| `web/static/` | Snapshot and clicks | Map and REST commands | Drawing only; no duplicate planner |
| `identity/verifier.py` | Original RGB and current observed tracks | MATCH/MISMATCH/UNKNOWN and approved binding | Selected appearance gallery and reacquisition policy |
| `recovery/identity_bridge.py` | Verifier, external controller, current frames/tracks | Supervisor evidence and accepted observation | Unknown availability handling and binding gate |
| `recovery/motion_bridge.py` | Accepted centers, timebase, stationary declaration | Pixel-frame prediction metadata | Observation-only history and motion resets |
| `tracker/motion.py` | Recent accepted history, selectable baseline/short-gap fit | Nullable image center/velocity/search radius | Short-horizon stationary-camera extrapolation |
| `recovery/floor.py` | Measured correspondences, camera ground origin, marked base, optional foot proxy | Separate horizontal metric estimates/conditional regions | Source-scoped calibration; never writes planner target |
| `recovery/video.py` | Webcam/recording, scene, real models, operator input | Native overlay and logged controller guidance | Acquisition, orchestration, cleanup |
| `recovery/episode.py` | System events and capture context | Shared episode JSONL | Event ordering and correlation; no outcome annotations |

The bridge imports the existing TargetMemory but does not change the detector or tracker. It requires identity_approved in addition to a currently observed matching track. STALE/ERROR detector status and unavailable tracker output advance the watchdog rather than asserting absence. An OK empty observation is missing evidence.

## Coordinate and geometry contract

All world distances are metres. x increases right; y increases upward. Desired yaw is counterclockwise radians from +x, pointing toward the stationary target. Yaw is not a measured camera orientation. The canvas inverts y only for display.

The scene is a complete supplied 2D workspace, with opaque rectangular footprints and an observer clearance margin. Visibility assumes target/observer heights make these footprints relevant and that the observer aims toward the target. Path checks use inflated footprints and boundary clearance; sightline checks use raw footprints. Unknown real-world regions must be mapped conservatively before being called free. The source does not estimate unknown space from RGB.

Default ring: 16 viewpoints, radius 1 m. Reject a candidate if it is occupied/outside, occluded, unreachable, or over the path-length budget. Choose the shortest remaining route, with deterministic tie order. This is shortest within the sampled candidates and grid graph, not a continuous-space optimality claim. The grid uses exact start/goal connectors and checks complete segments; endpoint clearance alone is insufficient. Scene limits cap workload to about 10,000 vertices and 30 obstacles.

## Lifecycle

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> VERIFY: Explicit target selection
    VERIFY --> TRACK: Three approved observations
    TRACK --> COAST: Missing or rejected target evidence
    COAST --> VERIFY: Approved observation returns
    COAST --> PLAN: Loss age reaches 0.5 seconds
    PLAN --> MOVE: Feasible route before deadline
    PLAN --> LOST: No route or expired result
    MOVE --> VERIFY: Approved candidate appears
    VERIFY --> MOVE: Interrupted confirmation from MOVE
    MOVE --> PLAN: Supplied pose invalidates route
    LOST --> VERIFY: Explicit new selection
    LOST --> IDLE: Reset
```

Interrupted VERIFY restores its saved prior state; that can also be COAST or PLAN. Initial VERIFY stays unconfirmed on missing evidence. The initial selection starts a 30 s acquisition deadline. First missing evidence after TRACK starts a separate 30 s recovery deadline. Planning/replanning/verification never extend that deadline. tick() expires silence at last observation +1 s, even if called late; it does not invent visible observations. Deadline wins over positive evidence or a late successful plan. Only MOVE permits movement guidance; only a matching version/index permits an acknowledgment. Arriving at the destination never proves recovery.

The recovered Engine was retired from this integration: it depended on obsolete public fields and methods. RecoveryController uses select_target(), observe(), tick(), planned(), and the added can_replan/request_replan public interface. It does not mutate supervisor counters or the loss clock.

## Runtime and modes

**Simulation:** explicit selection, then a 10 Hz map-sightline oracle supplies observations. No detector is running. This is for reproducible controller/planner/map tests.

**External:** upstream verifier/operator sends approved or missing selected-target evidence. The service clock only handles silence/deadlines. A Python TrackerRecoveryBridge supports in-process integration; the native webcam example uses the same REST evidence boundary so the Docker service never needs the Mac camera device.

The legacy `examples/run_recovery_tracking_webcam.py` is an operator-assisted
demo: v opens a short approval window for the selected track. Continued TRACK
uses same-ID association as a proxy. After loss, explicit operator approval is
required again. It is not an independent appearance verifier, and a new track
ID cannot be rebound as the same target automatically. Clicking a new ID starts
a new episode. The newer `peekabot.recovery.video` runtime uses OSNet and approved
rebinding instead; it does not connect to this REST session.

One local operator and one Uvicorn worker share in-memory state. REST writes and background ticks hold one lock. CPU planning runs outside the async event loop but stays serialized. GET state is read-only. Reset and selection rotate an epoch; old writes return 409. Route IDs and expected waypoint indexes reject duplicated/obsolete acknowledgments. The browser serializes commands and discards reads that raced its local writes. Multiuser deployment would require a different session model.

## API and dependencies

Core geometry/planning/supervisor use the Python standard library. The repository retains NumPy/PyYAML for detector contracts. FastAPI/Pydantic supply typed REST boundaries, Uvicorn serves ASGI, and vanilla canvas/fetch displays the map. The optional YOLO/OpenCV native client keeps the repository's existing model dependencies. No Astra or paid API is called.

See [API.md](API.md) for every public interface and the locally generated `API_REFERENCE.md` for generated signatures including internal helpers. See [VALIDATION.md](VALIDATION.md) for what actually ran and what remains unverified.

## Local metric-depth path

The existing capture owner also offers owned RGB to an optional depth worker.
One backend loads the pinned indoor metric model; one pending slot replaces old
work. Aligned raw axis-Z is sampled only after full-frame inference. Matching
intrinsics enable ray range; they do not require floor or obstacle truth.
A separate exact-frame preview and metadata/API/log path expose the result.
Nothing feeds identity, motion history or the supplied-map planner. Ground truth
enters only offline scoring. [Depth architecture and workflow](DEPTH.md) documents
array ownership, locks, generation/freshness guards and the CPU performance limit.
