# Peekabot

Open http://localhost:8000/peekabot. The only served workspace shows the live
camera, source point cloud and exact Atlas planning map. Both / and
/active-perception redirect here. Retired frontend assets are not exposed.
The backend APIs remain available for experiments and tests.

## External scene contract

Import a prepared Peekabot scene ZIP (e.g. peekabot_demo_scene.zip), with
`scene_external.npz` and `voxels_demo.npz` at its root or inside `peekabot_demo_scene/`.
The exact array shapes, metadata and validation rules are in
[`external_scene.py`](../../peekabot/web/external_scene.py) and its
[contract tests](../../tests/web/test_external_scene.py). A bare GLB is not accepted. The frontend
adapter expects POST /api/v1/atlas/import-scene with the original ZIP as the
request body (Content-Type: application/zip), with the current run ID in the
query string (empty if no session). Maximum 64 MiB. The server checks the active
scene before and after staging; validates versioned NPZ artifacts, geometry,
proper rotations and estimated occupancy; then atomically creates a new saved
scene. The UI uses the existing status and cloud endpoints and the completed
import_scene stage. Legacy completed reconstruction previews also work.
Imported scene geometry is estimated, read-only in the surveyed workflow,
and does not establish a measured webcam pose or physical safety.

The viewport renders the server's RGB point-cloud preview, not a GLB mesh.
It preserves actual geometry coordinates. A scale is labeled validated only
when the backend returns metric=true. Z view is model Z, not an inferred floor.
The live webcam uses the native-resolution independent JPEG stream; synchronized
analysis and target selection replace it in the same camera viewport. Stop before importing
or opening another scene. No target or planned path is fabricated.

## Extension points

core.js: API, state store, revision gating. scene.js: GPU display and overlay
layers; evidence.js: independent live camera and exact analyzed frame.
workspaces.js: composable feature modules (id, label, render(ctx)), returning
actions/notes, registered in main.js. Localization, belief and planner modules
can contribute controls and scene.setLayer(...) without navigation or replacing
the viewports. Keep estimated/assumed poses distinct from measured evidence.
The extension points remain independent of backend inference and geometry.

Run node validation/studio-unit.mjs and node validation/studio-browser.cjs
(with Playwright and server running). The browser test mocks the implemented
import contract; physical camera and actual package import need integration tests.

## Current estimated demonstration workflow

Import a scene. Studio displays a sampled source point cloud independently
of the Atlas planning map. The latter is exported by Atlas from the exact
clearance grid used in path search, with map/grid identity binding and no
browser-side classification. The original 3D voxel map remains the visibility
model. Optional coarse 3D obstacle context is display-only. Unknown and
insufficient footprint clearance are not traversable. A highlighted voxel is
the first mapped occupied cell on the hypothetical camera-to-belief-mean ray;
unknown space before an occupied cell prevents attribution. This is not a
semantic obstacle detector or proof of why a person disappeared.

Start the camera, place camera, drag heading arrow, adjust height/tilt/FOV,
confirm the assumed pose, confirm the feet proxy and enroll a target. Self-enroll
uses a five-second countdown and three distinct fresh samples of a sole
observed track. Analysis and target selection replace the native feed in the
same viewport. Voice cues are optional. Spatial tracking uses the existing
Atlas filter with estimated pose/intrinsics and identity-approved footpoints.
Declare moving before moving the Mac; tracking stops and a new pose must be
confirmed. Review the historical estimate separately from live belief.
Historical proposals are not current navigation commands. Repositioning
starts a fresh estimated belief (no cross-pose checkpoint restoration).

Record screen + data requires browser screen-sharing permission; the browser
exports screen video and UI snapshots on Stop recording. Full inference and
spatial belief JSONL are separate backend downloads; the UI sample stream is
not full-rate. Recording is bounded and browser-local until downloaded.

Spatial tracking auto-starts after a fixed pose and enrollment in either order. Confirming a fixed pose while the webcam runs also declares it stationary. The visible full-body ground proxy toggle is enabled for the estimated demo; show complete feet and wait for the explicit readiness cue. A near-face portrait alone cannot initialize ground belief. The map renders exposed faces of the exact occupied voxels above the floor grid; default cutaway selects whole original voxels by center height 0.12–1.50 m, and Layers offers full height. Existing saved scene previews are upgraded by the planning-map worker without reconstructing the scene. The planning/visibility inputs are unchanged.

### Estimated next-best-view policy
Atlas estimates target support on known reachable floor cells, separately from robot clearance. The displayed 95% region is conditional on the imported estimated map; the supported prior mass exposes the excluded mass. The filter itself still emits its unconditioned covariance for diagnostics. After 1.5 s, the search model stops constant-velocity extrapolation and diffuses from the short-term forecast. The advisory planner evaluates spatially separated reachable viewpoints (six-second travel budget) including in-place rotation, comparing each against the current view at the same forecast time. Visibility gain is a proxy, not calibrated recovery probability. Plans expire with live evidence; review retains the historical proposal. Raw projected measurements and innovation statistics are logged for later calibration. No autonomous physical control.

### Walking demo and diagnostic export
The estimated demo now assumes target and camera share the same clearance mask; camera advisory speed is 1.2 m/s with a 2 m/s target speed bound. No physical actuation. Expand map keeps the live camera and existing map canvas while hiding the source preview; Escape restores the workspace. After a trial use Download diagnostic bundle: exact voxel NPZ, preview/grid, up to eight recent belief episodes, immutable pose/policy/source-hash manifests, and job diagnostics. Per-frame evidence includes measurement acceptance, raw UV and covariance, map support, latency and plan publication decisions. Each replanning event includes all evaluated viewpoints, visibility rejection counts, forecast samples and scores; these detailed records are disk-only. Export after stopping for a stable snapshot. Full inference log and optional screen capture remain separate.

### Height-assisted demo and proposal pin
Target height defaults to 184 cm (edit before starting spatial tracking). No pose model is loaded. Atlas projects the bottom center of the current identity-approved full-body box to the estimated floor, reprojects the expected head using standing height and camera geometry, and rejects inconsistent or clipped boxes. The full-body feet proxy must be enabled. During partial or complete occlusion, unsupported measurements are rejected and the existing belief is propagated; internal occlusion can still fool a bounding-box heuristic. The height tolerance is provisional, not calibrated accuracy. Fixed camera may be above any in-bounds XY; a separate explicitly chosen clear walking start enables translation if camera XY is not walkable. The unmodeled pickup movement to that walking start is not a planned route. Pin demo proposal retains the first displayed positive proposal and search region as a frontend snapshot, with optional teal live belief. Declare moving, wait for spatial worker to stop, use proposed viewpoint, physically reposition and confirm; confirmation releases the pin. No posterior is carried across the new pose; same identity must be observed anew. No physical navigation validation.

### Live motion demonstration
While identity-approved world observations are accepted, the planning map displays a height-scaled position locator, segmented filtered trail, raw projected landmark and 0.5/1/1.5-second constant-velocity forecasts. A later accepted measurement within 120 ms after a forecast target time is used for a residual (not ground-truth error); the 1-second rolling mean is shown with sample count. Forecasts are issued for evaluation at most four times per second and never scored against predicted frames. The map hides the live person locator on lost observations and switches to map-conditioned search; pinned recovery remains presentation-only. Spatial status is polled at 4 Hz, inference is independent. Trial JSONL includes forecast origins, target timestamps, later measurements, stationary baseline residual and rolling statistics.

### Automatic recording
UI data capture follows camera startup and shutdown, including enrollment, pose confirmation and recovery events. Temporary connection loss does not stop recording. Stop recording pauses capture for that camera session; Resume data starts it again. Data rotates into downloadable JSONL parts at 2,500 events or 8 MiB, with a 96 MiB retained-data cap. Previous links remain until Clear downloads or page close. Screen capture remains explicit, with no microphone audio; stopping or declining screen capture does not stop UI data. Browser downloads are not durable until saved. Backend logs are unchanged.

### Lightweight demo startup
Open the scene, place the actual camera, then click Start demo (confirm pose & track if previewing). The camera starts, sole-person enrollment runs automatically once per confirmed camera run, and fresh identity evidence arms spatial tracking. A retry is available if enrollment is ambiguous or times out. No pose-model inference is enabled. The default apparent body width is 45 cm, editable in Settings, and the optional strict full-box fallback does not gate startup. Vertically clipped boxes may provide uncertain width-based XY; horizontal clipping and out-of-map estimates are rejected. This is a demo approximation, not calibrated ground truth. Camera placement remains operator-confirmed.

### Floor-mounted camera recovery
The estimated demo planner automatically resolves a clearance-margin-only walking origin within 10 cm to a clear cell, provided the intervening sampled floor band is known free. It never changes the physical camera pose or treats unknown/occupied origins as traversable. The resolved offset is an unplanned manual pickup, not a certified path; its nominal time is added to candidate arrival. Paths begin in clear space. Configured target height is used to sample 20/40/60/80/95% body heights, with equal weights, fixed camera pitch, existing angular FOV gates, and blocked unknown/occupied rays. Expected body-height visibility is only a proxy for reacquisition. Replay of the Dec 5 floor-camera trial (17 planning timestamps) reproduced zero original proposals; origin-only yielded eight, and origin plus multi-height visibility yielded 16, including 15 with a translational option. No camera models, dependencies, tracker or belief-estimator changes.

### Planning overlay presentation
The planning pane opens in a top-down view of the same 3D voxel map (Orbit remains available). Semantic lines use screen-space triangle strokes rather than hardware-dependent WebGL line widths. Amber translucent fill covers exactly the reported conditional region cells, violet dashes mark the server forecast, and a thick cyan route connects the resolved walking origin to a circled destination with heading arrow. Live overlays remain teal and distinct from the pinned snapshot. Semantic overlays respect voxel depth in orbit mode; use Top to inspect hidden floor regions. No planner or measurement changes.

### Live-only recovery and automatic trial replay
The planning map always follows the current published belief; no pin, historical-review toggle or live-overlay mode is exposed. On Declare moving only, a currently valid proposal can be retained as a destination for explicit pose placement; it is not drawn as a current belief. Reacquisition clears recovery overlays. Camera startup automatically records a 1280×720, 8 fps local composite of the displayed camera viewport and actual rendered map with elapsed/UTC time, belief frame and state text. It uses canvas.captureStream and MediaRecorder, not a second camera, extra inference, screen-share permission or a full desktop capture. The native preview and map are asynchronous, so this is a UI replay, not exact frame alignment. After stopping, play the newest video in the UI and download it alongside JSONL and the diagnostic bundle. Missing capture/unsupported browser conditions are reported; recordings remain browser-local until downloaded. The composite has 64 MiB per-trial and 128 MiB retained limits (chunk-sized overshoot possible). Optional full-screen capture is separate. No Atlas changes.

### Heading-conditioned and negative-evidence search
Estimated demo search uses the average of recent identity-approved Kalman velocities (one second of history), preserves initial covariance, narrows additional lateral growth when motion is consistent, and favors forward motion without deleting reversal hypotheses. Stationary or inconsistent motion keeps the unconstrained prior. After 750 ms of consecutive fresh identity misses, cells with several clear body-height rays comfortably inside the assumed camera image and sufficient apparent width are conditionally excluded from the current search region; ambiguous visibility receives a softer penalty. This is a geometric heuristic and may exclude the true target if detection or the estimated map is wrong. No consistent support is reported rather than fabricated. Future viewpoint scoring fades the current negative-evidence penalty with time; it does not assume new future misses. Spatial measurement rejection while identity remains visible is not an occlusion. No extra models or changes to the underlying Kalman estimator. Thresholds are provisional and require held-out scene validation.

### Recursive search and 30-second demo recovery
The estimated demo now maintains a discrete probability distribution on known traversable cells. It is initialized from the last accepted spatial posterior and propagated along clear adjacent cells, with blocked transitions retaining mass. The recent one-second heading is used as a decaying bias; stopping, lateral motion and reversal remain possible. Sustained fresh identity misses update the soft posterior at most every 250 ms; the primary search excludes sufficiently observable torso hypotheses. Arrival forecasts propagate this same conditioned primary belief without assuming future misses, and the planner ranks candidate detectability gain against travel cost. The motion-forecast horizon remains 1.5 s; the estimated-demo search expires after 30 s, and proposals must fit within the remaining window (maximum six-second travel budget). Identity-approved measurements after a long gap reinitialize the estimated spatial filter. Camera movement still invalidates the old pose, and repositioning remains manual. The probabilities are heuristic, not calibrated; the soft fallback is retained internally for detection/map errors. No extra neural network. Surveyed recovery policy unchanged.

### One trial ZIP and cleanup
Stop camera and spatial tracking; the automatic replay finalizes, then Download trial ZIP combines retained browser recordings and matching camera-run inference logs and spatial trial logs/manifests, plus scene snapshots and map. ZIP construction is disk-backed; the old 128 MiB aggregate diagnostic cap is replaced by a 2 GiB source guard and 512 MiB browser upload guard. Video is stored without redundant compression. Missing items are listed in bundle.json. After saving the ZIP, Clear downloads + exported logs asks for confirmation, removes only unchanged, completely exported inference/belief logs and corresponding trial manifests, and releases all retained browser URLs, video, blobs and storage counters. Scene geometry, unexported or changed logs, and files already saved to Downloads are untouched. No extra dependencies or tracking changes.

### Manual recovery execution (demo branch)
Once a positive recovery proposal appears, click Declare moving before lifting the camera. The server revalidates the current proposal and enrolled target, suspends spatial tracking, and retains only the accepted route/heading as a green execution instruction (not a live prediction). Identity verification and recording remain active; enrollment is blocked during execution. At the destination, click Place at proposed viewpoint, adjust actual placement and confirm. The route disappears on arrival and a fresh spatial worker starts. The server records departure, arrival and fresh identity-verified reacquisition in manual_recovery events; identity reacquisition does not itself certify spatial accuracy. Cancel recovery execution or stop the camera to end an unfinished attempt. The 30-second hidden-target search deadline is separate from manual execution; there is no arbitrary operator travel timeout. The frozen server instruction can survive a browser disconnect, but is hidden while offline. No measured localization or physical route following is claimed.

### Occluder-aware candidate coverage
Atlas retains all global and rotational proposals and adds at most twelve reachable flank routes around occupied ray hits, with the same arrival-time visibility score and clearance constraints. No extra routes are generated without a mapped blocker. Candidate source is recorded in planner diagnostics. This is a sampling improvement, not proof of higher physical reacquisition rates.

### Reproducible demo release
Use Peekabot's demo branch and its pinned vendor/robotics submodule. The launcher synchronizes the gitlink and uses its Atlas source even when an older sibling Robotics checkout exists. Do not edit the submodule during a demonstration.
