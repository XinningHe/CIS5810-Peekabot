> Historical research reference. For the current imported-scene workflow see [Studio](PEEKABOT_STUDIO.md) and the [README](../../README.md). Retired UI and commands are available in the [pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7).

# Atlas × Peekabot active-perception workstation

Use the `feature/active-perception-e2e` branch in both repositories. Peekabot
owns acquisition, detection, identity enrollment and acceptance. Atlas owns the
scene geometry, voxel evidence, world-frame belief and recovery planning. The
browser renders bounded previews of the resulting artifacts.

## One-time environment setup

From Peekabot, with native arm64 Python 3.11 and the sibling `Robotics` checkout:

```sh
bash scripts/workstation.sh setup --with-offline-models
bash scripts/workstation.sh launch
```

Setup uses three virtual environments. Peekabot uses `.venv-runtime`, while
Atlas and MapAnything use `.active-perception/atlas-venv` and
`.active-perception/map-venv`. The script pins native Torch/Torchvision, uses
the pinned Torchreid source and checks the downloaded model hashes. The
MapAnything checkpoint is approximately 5 GB. Set `ATLAS_ROOT` to the directory
containing the Atlas `pyproject.toml` if your checkout is elsewhere. Set
`PYTHON311` to an explicit native interpreter when needed.

Open [Active perception](http://localhost:8000/active-perception) or the
[standalone dashboard](http://localhost:8000). Both share the same local service
and live camera session. Only the process running the server needs camera
access. Grant it under **System Settings → Privacy & Security → Camera** when
macOS prompts, and restart it if directed.

## Unvalidated room preview

1. Stop other camera clients. Check **Room is static and empty of moving
   people**, select the camera and click **Scan room**. The app creates a
   session if needed. Move slowly with sideways translation and overlapping
   views. The last accepted keyframe appears as the count increases.
2. Click **Reconstruct scene**. Reconstruction runs offline and the UI shows
   the job log. The cloud is labeled unvalidated and can be orbited and zoomed.
3. Load the session later from **Saved scene**. Metric occupancy, camera
   localization and world-frame tracking require the surveyed experiment below.

An image-only scan carries source identity and image dimensions. MapAnything
estimates intrinsics, poses, point geometry and confidence. Scale requires an
independent validation measurement. See [reconstruction evaluation](RECONSTRUCTION_EVALUATION.md).

## Surveyed metric workflow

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
5. Start live Peekabot in the embedded dashboard with the same calibrated camera
   index. Fix the webcam with all nine tags visible, then declare it stationary
   and click **Localize current frame**. Atlas uses PnP-RANSAC with held-out
   reprojection checks. The supplied pose and pixel sigmas are experimental.
   Declare **Camera moving** before relocating the webcam. Resume after a fresh
   surveyed localization. Repeat the feet visibility declaration before adding
   new world measurements. Keep the same live enrollment to retain the recent
   posterior within its prediction horizon.
6. Enroll the intended person in the embedded live video. Start Atlas tracking.
   Explicitly enable the bbox-bottom proxy only while feet are visible. This
   flag is separate from the legacy manual floor homography; no repeated
   floor calibration is required. Turn it off when feet are hidden or ambiguous.
7. Enter a simulated robot XY and yaw in a clear cell and enable recovery
   planning. Occlude the target. Inspect the trail, predicted trajectory,
   ellipse, candidates and path. Click **Simulate best viewpoint** when a fresh
   reachable candidate is available. The simulated pose follows the planned
   turns and translations at the planner's configured rates. For physical
   reacquisition, move the webcam manually and relocalize it as in step 5.

Stop Atlas jobs using the stop button. All raw scans, map artifacts, job logs,
and belief JSONL recordings are local under active_perception_runs/ and ignored
by Git. Saved scene selection restores completed geometry stages, never an old
physical camera pose. Re-localize for every new session or moved webcam.
An interrupted or failed scan is archived locally when retried in the same scene.
Only completed reconstruction or validation stages become available after reload.

## Coordinate frames

| Data | Frame and provenance |
| --- | --- |
| Keyframes and detector pixels | Original camera pixels, with image size and capture timestamp. |
| Unvalidated reconstruction | Model world frame, with per-view optical poses and learned confidence. |
| Surveyed scene and grid | Right-handed world frame in metres, floor at Z=0 and +Z up. A fitted similarity transform maps reconstructed points and camera centres into this frame. |
| Physical webcam | OpenCV camera axes, +X right, +Y down, +Z forward. `T_WC` maps optical coordinates to the surveyed world. `K` and distortion refer to the actual incoming resolution. |
| Target state | `[x, y, vx, vy]` in the surveyed XY plane, with a covariance propagated from the last identity-approved measurement. |
| Simulated robot | Independent world XY and yaw in radians about +Z. Model predictions and simulated poses cannot generate accepted observations. |

Ground-plane measurements undistort the accepted pixel and intersect its
world-frame ray with Z=0. A fresh confirmed detection, a valid stationary
physical pose and an explicit feet-visible declaration are required. The
operator-supplied pixel and pose sigmas are experimental. An uncertainty ellipse
requires held-out coverage tests before it can be interpreted as calibrated.

## Validation status

Run the full repository suites and browser checks:
```sh
.venv-runtime/bin/python -m pytest -ra
PYTHONPATH=../Robotics/Atlas/src .active-perception/atlas-venv/bin/python -m pytest -ra ../Robotics/Atlas
node --check peekabot/web/static/active_perception.js
# Retired UI check: use the pre-cleanup snapshot for this historical test.
# Retired UI check: use the pre-cleanup snapshot for this historical test.
```
Record camera poses and target ground truth independently. Keep the runtime
JSONL, scan and recordings local. Separate held-out spatial truth and manual
identity labels from reconstruction and estimator inputs. Use repeated static,
walking, reversal, occlusion and distractor trials, and include failed
localization, incomplete maps and episodes with no reachable viewpoint.

## Remaining controlled physical trials

| Trial | Physical action and independent reference | Compare and report |
| --- | --- | --- |
| Geometry and reload | Scan the room, survey fit and held-out tags, and record additional check distances across the room. Reopen the same saved scene. | Reconstructed distances against the independent distances, fit and held-out residuals, missing surfaces and saved map identity. |
| Camera localization | Fix the MacBook at independently measured viewpoints. Capture repeated poses, including a moved-camera reacquisition and a frame with several tags obscured. | Translation and orientation error, held-out pixel error, accepted and rejected poses, and time to relocalize. |
| Target motion | Mark floor positions independently. Record stationary, straight walking and reversal trials. Use an independently timed reference recording or explicit annotated events. | Metre error and forecast displacement at fixed offsets for hold-last and world-frame constant velocity. Report image-space predictor error in pixels and empirical ellipse coverage in world XY. |
| Identity and occlusion | Enroll a person, then record short and long complete occlusions and an unenrolled distractor crossing or reappearing first. Label target visibility and identity frame-by-frame independently. | Identity switches, false reidentifications, recovery rate and latency. Include episodes with no recovery. |
| Viewpoint recovery | Repeat equivalent occlusions from the same start, alternating stationary observation, last-known-position recovery and Atlas viewpoint selection. Record obstacle geometry and follow each physical move with surveyed localization. | Reachability, path length, travel time, reacquisition success or failure, latency and improvement across matched trials. Keep simulated and physical arrival timestamps distinct. |

Use the [metrics toolkit](../../peekabot_metrics_toolkit/README.md) for existing
recording, independent annotation and scoring entry points. Report the unit and
timestamp source for each metric. Use trial-level summaries since adjacent
frames from one capture share motion, lighting and occlusion conditions.


## Reconstruction inspection (no additional inference)

After loading a completed saved scene, stop the live camera and click **Refresh
preview (no inference)**. This regenerates only the browser's bounded cloud
artifact; it does not change raw geometry, metric alignment, or occupancy.
Use Low / Normal / High point density and open **Reconstructed RGB views and
camera poses**. The preview uses deterministic per-view balanced random sampling
(up to 36,000 points), rather than a regular image grid. Selecting a processed
RGB thumbnail highlights its optical camera frustum. The displayed thumbnail is
not the original-resolution source image.

Check RGB association verification, total valid source pixels, per-view coverage,
predicted camera span and span relative to median sampled camera-to-point range.
These are diagnostics: the 2% relative span and 25% valid-pixel warnings are
heuristic flags, not acquisition rejection or metric certification. Older
bundles without RGB verification metadata explicitly report it as unverified.
If necessary, use **Reconstruct again** to run the corrected adapter on the same
saved scan. The RGB check alone does not prove 3D geometry accuracy.

For a new capture, translate through the room with overlapping views; include
floor, obstacles and side walls. Do not simply rotate in place. The existing
capture algorithm still uses apparent displacement, not verified translation.
No changes were made to surveyed calibration, pose validation, world-frame
tracking, occupancy safety gates, or planning. Markerless relocalization and
automatic floor/scale validation remain separate follow-up work.


## Simplified two-view workstation

The main screen now displays the actual webcam on the left and the reconstructed
scene on the right. Start/stop the live camera in the compact left view, or use
Scan room for exclusive Atlas capture. While scanning, the left pane updates a
bounded live JPEG from the capture process (approximately 5 Hz maximum);
the accepted keyframe count remains separate. Pull the matching Atlas branch
before scanning. After capture, use Reconstruct scene. The right pane switches
between the 3D cloud and metric top-down map. Camera calibration, surveyed
alignment, recovery configuration and logs are in Advanced settings. The full
legacy dashboard is still available there. No geometry or metric gates changed.


## Phone video reconstruction (no calibration required)

Record a static room in landscape at 1080p/30 FPS, fixed 1× lens, with sideways
translation and overlap. Use a 30–60 second clip. Transfer the original MOV or
MP4 to the Mac, stop the webcam, create a new scene, confirm the static-room
checkbox, then click **Import video**. Select 12 keyframes initially (Advanced
settings). When extraction finishes, click **Reconstruct scene**. No surveyed
markers or checkerboard are required to inspect the 3D reconstruction.

The file is streamed to the local server, capped at 512 MiB and retained under
the ignored active scene directory. The offline selector decodes up to 120
seconds, samples candidates throughout the recording, downsizes to 960 pixels
on the long edge, rejects blurred/feature-poor candidates and near duplicates,
and prefers overlapping candidates in temporal bins. Low overlap and limited
clip coverage are warnings, not guarantees of geometry quality. Source
timestamps are nominal frame-index/FPS, not synchronized physical timestamps.
If MOV decoding fails, export landscape H.264 MP4. No automatic codec
installation is required.

Phone scan camera identity is unique and carries no webcam intrinsics. The
existing calibrated webcam and surveyed metric workflow remain independent;
markerless localization, floor estimation, uncertainty and trajectory
integration are deliberately deferred until video reconstruction is validated.


## MPS memory-constrained reconstruction

The reconstruction view budget beside Reconstruct scene defaults to 6. It is
independent of the capture keyframe count. All saved frames remain unchanged.
Select 4 or 3 if MPS reports out of memory; larger budgets or All views are
explicit experiments. The subset spans the saved frame sequence and is
reconstructed jointly in one coordinate frame. Subsampling can reduce overlap
and coverage; inspect the gallery and geometry. Do not disable the MPS
allocator's memory limit. No automatic device fallback or independent-map
merging is performed. Existing CLI/API callers that omit max_views retain
full-view behavior.
