# Architecture

Peekabot verifies one selected person's appearance, predicts short-term motion
in the image, and plans observer movement using a supplied 2D scene.

## Runtime ownership

The recommended browser service runs `peekabot.web.app:app`.
`PipelineSession` owns a capture worker, models, verifier, motion bridge,
controller, frame cache, and episode log. HTTP reads use a detached view;
commands serialize state changes. Inference does not run on the HTTP event loop.
[Browser lifecycle and guards](BROWSER_UI_INTEGRATION.md) detail the implementation.

The native client (`python -m peekabot.recovery.video`) owns a separate session
using the same bridges. The metrics recorder instruments this client.
The standard-library patch-matching demo is an independent legacy prototype.

## Module contracts

| Module | Inputs | Outputs / responsibility |
| --- | --- | --- |
| Detector and tracker | RGB frame, source/frame IDs, capture time | Current observed boxes/temporary IDs or unavailable status |
| Identity verifier | Original RGB and observed tracks; operator enrollment | Appearance evidence, scores, selected UID, approved/pending binding |
| Identity bridge | Verifier result and external controller | Supervisor evidence; accepted observation only on approved binding |
| Motion bridge/predictor | Accepted centers, timebase, stationary declaration | Nullable pixel center, velocity, missing age, and search radius |
| Supervisor | Selection, confirmation evidence, clock, planning result | Lifecycle state and replanning eligibility |
| Controller | Supervisor, scene, evidence, supplied pose/actions | Snapshot, route version, movement permissions |
| Geometry/planner | Scene, start, goal, viewpoint settings | Visibility/clearance predicates, candidate reasons, route and desired yaw |
| Browser worker/service | Source settings and guarded commands | Frame-matched video/evidence, shared controller/map, log download |
| Episode log | System evidence/actions and frame context | Ordered JSONL events; no outcome ground truth |

The detector score and tracker ID do not independently confirm identity.
MATCH supports supervisor confirmation; motion history also requires the approved
tracker binding. Predictions never become new observations.
Unavailable/stale inference advances the watchdog, while valid missing or
rejected target evidence is unconfirmed.

## Coordinates and geometry

- **Video:** original-image pixels, origin top-left, x right/y down; velocity
  in px/s. Prediction assumes a stationary camera and expires after 1.5 s.
- **Map:** supplied metres, x right/y up. Camera position is entered manually;
  target position remains supplied and stationary.
- **Yaw:** desired counterclockwise radians from +x toward the target, not
  measured camera orientation.
- **Time:** supervisor calls use monotonic seconds; frame contracts use ns.
  Replay supervisor/motion time is frame index/FPS; freshness uses host decode time.

There is no pixel-to-world conversion, camera localization, depth reconstruction,
or moving-target world estimate. A supplied map route does not follow the
predicted pixel position.

The scene is a known bounded workspace with opaque rectangular footprints.
Paths use clearance-inflated obstacles; sightlines use raw footprints. The model
assumes target/observer heights and viewing direction make those footprints
relevant. Unknown space is not inferred from RGB.

Default planning samples 16 target-facing viewpoints on a 1 m ring. It rejects
occupied/outside, occluded, unreachable, and over-budget candidates, then chooses
the shortest feasible grid route. Four-neighbour A* checks full segments,
connects exact endpoints, and compresses collinear waypoints. This is shortest
within sampled candidates/grid, not a continuous-space optimum.

## Recovery lifecycle

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> VERIFY: Select
    VERIFY --> TRACK: Confirmation streak
    TRACK --> COAST: Target unconfirmed or silence
    COAST --> VERIFY: Confirmation returns
    COAST --> PLAN: Coast expires
    PLAN --> MOVE: Feasible plan before deadline
    PLAN --> LOST: No route or timeout
    MOVE --> VERIFY: Confirmation returns
    VERIFY --> MOVE: Interrupted recovery verification
    MOVE --> PLAN: Supplied pose requires replanning
    LOST --> VERIFY: New selection
    LOST --> IDLE: Reset
```

The diagram shows the main transitions. Interrupted VERIFY restores its saved
state (COAST, PLAN, or MOVE); initial VERIFY remains unconfirmed until timeout.
Any active acquisition/recovery can reach LOST when its deadline expires.

Defaults: three confirmations, 0.5 s coast, 1 s observation silence, 30 s
acquisition/recovery deadline. Recovery timing begins at first loss; replanning
and verification do not extend it. Planning results are checked at completion.
Only MOVE permits guidance. Arrival acknowledgment never establishes identity.

## Modes and decisions

Simulation supplies observations from map line of sight. External mode consumes
identity evidence; the live browser owns this evidence and blocks manual
observation injection while engaged. The legacy approval adapter remains
available outside live mode.

Epochs/run IDs reject old-session commands; plan IDs/indices reject repeated
arrival acknowledgments. Stop/error/EOF disable movement even if a previous
controller state remains visible. One local operator and one Uvicorn worker
share in-memory state.

Core geometry/planning/supervisor use the standard library. NumPy/PyYAML support
perception contracts; YOLO/torch/torchreid/OpenCV provide inference; FastAPI,
Pydantic, and Uvicorn serve the API; vanilla JavaScript renders video and map.

[API](API.md) lists inputs/outputs and errors. [Validation](VALIDATION.md) records
check scope. [Debugging](DEBUGGING.md) explains failures at these boundaries.
