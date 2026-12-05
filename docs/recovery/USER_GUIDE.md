# Using Peekabot

This guide covers the integrated browser dashboard. Complete [setup and model
downloads](IDENTITY_MOTION_STARTUP.md) first. Run one camera client and one
Uvicorn worker at a time.

## Start the dashboard

From the repository root:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. The Python server opens its attached camera; the
browser does not request webcam access. Leave CPU selected under **Real model
settings** for the documented baseline. Stop another browser/native camera
session before starting this one.

## First stationary-camera trial

1. Choose **Mac webcam** and its camera index, then **Start real pipeline**.
   Wait for **RUNNING**, visible video, and person boxes. Startup errors appear
   below the video; starting the server alone does not start inference.
2. Click the intended person's current box. A reference crop should appear.
   The supervisor enters VERIFY; keep the person visible until it reaches TRACK.
   Three fresh confirmations are required by default.
3. With the camera fixed, click **Camera stationary**. This enables motion
   estimation from identity-approved observations. Choose the motion fit under
   **Real model settings** before starting.
4. Briefly occlude the person, then reveal them. Watch identity evidence,
   the prediction gap, and the supervisor state. A prediction can expire after
   1.5 seconds even while recovery continues.
5. Confirm visually that the returning person is the original target. Do not
   click them again to count reacquisition: clicking starts a new selection.
6. Use **Download system JSONL** for metadata. **Stop camera** ends capture;
   Ctrl+C in Terminal stops the server.

For this first trial, leave the camera fixed. A displayed map route still uses
the example's supplied world target, not the moving person's pixel prediction.

## Read the display

| Display | Meaning |
| --- | --- |
| Green person boxes | Current tracker observations with temporary track numbers |
| Gold box | Current match on the selected person's approved tracker binding |
| Selected-person crop | Enrollment reference, not a new observation |
| MATCH / MISMATCH / UNKNOWN | Current appearance evidence; inspect the reason and competing scores |
| Pending rebinding | Appearance matches a new track. Recovery confirmation and motion history wait for the binding to be approved |
| Green trail / blue forecast | Accepted observations / constant-velocity future positions |
| Magenta center/circle | Current pixel estimate and heuristic search region; not a probability interval |
| STALE FRAME | Video is old; cached prediction and clicking are disabled |
| VERIFY | Hold movement while collecting confirmations |
| COAST / PLAN / MOVE | Tolerate brief loss, compute a route, then permit guidance |
| LOST | Deadline expired or no feasible route; reset/clear or explicitly select again |

Similarity scores are not probabilities. System TRACK/MATCH is a decision;
independent review establishes whether the person is correct.

## Visible-surface distance (iteration 3)

In **Surface distance**, enable the metric model, choose **Select surface**, then
click an interior surface point in live video. No target enrollment, stationary
motion declaration or floor calibration is required. The sampled patch appears on
its exact source frame. Surface range needs matching intrinsic calibration;
forward depth can be displayed without it. Valid stale results stay visible as
**Last frame estimate (STALE)** with age and exact source image; they remain invalid
for live recording/scoring. Keep the camera and object fixed. The depth input-size
setting defaults to 364; use 518 for the original baseline. Record attempted
samples with placement IDs, then export JSONL and label independent tape truth.
See [depth setup and evaluation](DEPTH.md) for definitions, commands and limitations.

## Optional floor experiment (advanced)

Tracking, prediction and surface depth work without this section. It starts closed
below the recovery controls. Closing it cancels point collection and draft base
clicks; saved measurements remain available until invalidated by camera changes.

1. Fix the camera and declare **Camera stationary**. Open **Advanced / experimental
   floor geometry**, then **Calibrate and mark an obstacle**.
2. Collect 4–32 floor points, spread left/right and near/far, with at least four
   hull corners enclosing the test area. Enter measured floor X/Y metres for
   every clicked pixel point and the camera's ground X/Y in the same frame.
3. Apply calibration. Unknown coordinates must remain unavailable; do not invent
   measurements. A straight walking line or radial distances alone do not supply
   the required 2D floor correspondences. Person height is not a supported input.
4. Mark one obstacle floor-contact point or two visible base endpoints. Save with
   a unique measurement ID. The separate floor view shows horizontal range and
   optional base width, not height or camera-to-object slant distance.
5. Optionally enable the feet-visible proxy and behind-base assumption. These
   produce expiring heuristic regions and conditional bounds, not occupancy proof.
6. Download the system log. Keep independent tape truth in another file and use
   [scene-score](ITERATIONS.md#score-the-held-out-obstacle-range).

The obstacle test point must be inside the measured footprint and held out of
calibration. Fit RMS is training consistency, not independent accuracy. Movement,
source/image-size changes and restart invalidate calibration. The supplied
recovery map and target remain separate and unchanged.

## Physical guidance with a measured scene

Use a stationary world target and a measured obstacle footprint for this trial.
The current system cannot convert a moving person's image prediction into a
world destination.

1. Stop capture. Open **Scene configuration**, enter measured workspace,
   obstacle, target, and starting camera coordinates in metres, then click
   **Apply and reset**. This discards the previous recovery selection.
2. Start capture, enroll the target, and establish TRACK before occlusion.
3. When guidance reaches MOVE, declare **Camera moving** before carrying it.
   Follow the numbered blue route and face the indicated target direction.
4. Acknowledge the next waypoint only after physically reaching it. Alternatively,
   click the map to supply a measured current pose; this can invalidate/replan
   the route. Neither action estimates localization.
5. Once stopped, declare **Camera stationary** again to rebuild image-motion
   history. Arrival acknowledgment also disables prediction until re-declared.
6. Reappearance must be identity-confirmed before counting recovery. VERIFY
   pauses movement. Stop/error/EOF disables guidance even if a route remains.

Blue is the route, yellow the selected viewpoint, green dots feasible candidates,
and the arrow is desired viewing direction. It is not measured camera heading.

## Simulation and recorded playback

- **Simulation:** stop capture, choose **Use / reset map simulation**, then
  **Select target**. Wait for TRACK before **Move to occluded view**, and
  acknowledge simulated waypoints. This shortcut resets the default map and
  changes supplied pose; it does not physically move a camera or obstacle.
- **Playback:** choose **Recorded video (server file)**, enter a server-side
  path to a constant-frame-rate clip, and start. Enroll from a visible box.
  This field is a file path, not a browser upload. Declare stationarity only
  for fixed-camera footage. EOF stops the pipeline.

Changing the source requires Stop/restart. **Clear selected person** resets
identity/history/route while retaining supplied geometry and pose; a new Start
creates a new episode log.

## Record scored trials

The browser's JSONL download contains metadata, not video. Stop browser capture
and use the separate [native metrics recorder](../../peekabot_metrics_toolkit/README.md)
to save clean/overlay video, review independent labels, and score a trial.
Those frame-level labels differ from the simpler outcome-sidecar script.

Use [Debugging](DEBUGGING.md) for failed enrollment, missing predictions, stale
frames, or route errors. [Browser integration](BROWSER_UI_INTEGRATION.md) explains
the implementation/API; [Validation](VALIDATION.md) lists what has been tested.
