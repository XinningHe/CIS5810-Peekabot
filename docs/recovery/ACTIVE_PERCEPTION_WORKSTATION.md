# Atlas × Peekabot active-perception workstation

Experimental branch: feature/active-perception-e2e in both repositories.
The UI is served by Peekabot; Atlas owns scene geometry, voxel evidence, Kalman
estimation and viewpoint planning. No copy of Atlas algorithms is embedded in
JavaScript. The UI renders bounded previews of real artifacts and state.

## One-time environment setup

Complete the existing [Peekabot runtime setup](IDENTITY_MOTION_STARTUP.md)
(including the OSNet checkpoint and YOLO weights). In the sibling
Robotics/Atlas repository, use the matching active-perception branch and install
its editable package plus OpenCV in a separate native Python environment:
```sh
cd ../Robotics/Atlas
python3.11 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]' 'opencv-python==4.11.0.86'
.venv/bin/python -m pytest -ra
```

Install MapAnything separately with its upstream native macOS instructions and
a local checkpoint snapshot. Install the Atlas package into that environment
too. The upstream source and checkpoint directory must exist; the reconstruction
adapter checks the Git revision and records checkpoint hashes. Neither an
upstream installer nor a successful MPS benchmark is supplied by this UI.
See the Atlas branch's docs/ACTIVE_PERCEPTION_E2E.md for the adapter contract.

From the Peekabot repository root, set the actual paths (adjust if needed):
```sh
export ATLAS_PYTHON="$PWD/../Robotics/Atlas/.venv/bin/python"
export MAPANYTHING_SOURCE="$PWD/../map-anything"
export MAPANYTHING_PYTHON="$MAPANYTHING_SOURCE/.venv/bin/python"
export MAPANYTHING_MODEL="$MAPANYTHING_SOURCE/checkpoints/map-anything-apache"
export MAPANYTHING_REVISION="$(git -C "$MAPANYTHING_SOURCE" rev-parse HEAD)"
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```
Open http://localhost:8000/active-perception. The existing dashboard remains at
http://localhost:8000. Do not expose this local one-operator service publicly.
No second Atlas web server is necessary.

## Workflow

1. Stop other camera clients. Create a new scene session. Supply measured
   checkerboard square size and internal corner counts. Allow camera access in
   macOS. Capture calibration while moving/tilting the board around the image.
   The automated capture requires diverse frames and an acceptable training
   reprojection RMS; it does not independently certify metric accuracy.
2. Print marker sheet (ArUco DICT_4X4_50 IDs 0–8). Place markers flat on static
   surfaces with their white margins visible. Six fit centers must be
   noncoplanar (use multiple walls/depths/heights), with three distinct held-out
   centers. Arrange all nine within the intended stationary camera view and
   keep them visible in the scan at sufficient resolution. Survey their centers
   once in a common right-handed world frame with floor z=0. Markers must stay
   fixed. This is an intentionally controlled first experiment, not markerless
   mapping. Confirm empty/static room, move slowly with translational parallax
   until the scan completes. The scan preview shows the latest accepted keyframe.
3. Reconstruct with the selected device. Inspect the unvalidated point cloud.
   No camera/model process runs concurrently with the heavy reconstruction job.
4. Enter surveyed marker center coordinates and measured voxel bounds. Align
   and build occupancy. Tag detections are extracted from reconstructed RGB
   views, and only valid corresponding 3D pixels are used. Separate held-out
   landmarks must pass Atlas alignment gates. A missing/small/unreliable tag
   may require a new scan. Grid occupancy from learned depth is not safety
   certified. Unknown space is not navigable.
5. Start live Peekabot in the embedded dashboard, set the same calibrated
   camera index and declare the camera stationary. Point it at all nine tags.
   Localize current frame using automatic tag detection and Atlas PnP-RANSAC
   with held-out reprojection checks. Supplied pose/pixel sigmas are experimental
   settings, not calibrated covariance. Do not physically move the camera.
   A declared camera move, changed session or stale capture invalidates/stops
   Atlas tracking. Undeclared motion is not detected automatically.
6. Enroll the intended person in the embedded live video. Start Atlas tracking.
   Explicitly enable the bbox-bottom proxy only while feet are visible. This
   flag is separate from the legacy manual floor homography; no repeated
   floor calibration is required. Turn it off when feet are hidden or ambiguous.
7. Supply a valid simulated robot XY and yaw, enable recovery planning, then
   occlude the target. Inspect the observed-filter trail, Gaussian ellipse,
   candidate viewpoints and geometric path. The plan is simulation guidance
   only; the UI does not execute robot dynamics or move the webcam. A short
   prediction horizon can legitimately produce no reachable candidates.
   Physical evidence must come from the actual camera.

Stop Atlas jobs using the stop button. All raw scans, map artifacts, job logs,
and belief JSONL recordings are local under active_perception_runs/ and ignored
by Git. Saved scene selection restores completed geometry stages, never an old
physical camera pose. Re-localize for every new session or moved webcam.
Stopping a scan early preserves its partial capture but does not certify it;
start a new scene to retry. The browser page is not a hardware test.

## Validation status

Synthetic API, marker-center and scene-state regression tests are included.
Run the full repository suite and JavaScript syntax check:
```sh
.venv-runtime/bin/python -m pytest -ra
node --check peekabot/web/static/active_perception.js
```
Actual camera capture, metric accuracy, reconstruction backend compatibility,
native MPS latency, real identity accuracy, physical recovery improvement and
covariance calibration require independent local experiments. The current
design does not implement markerless localization, automatic dynamic masking,
cross-session belief continuity or physical robot execution.
