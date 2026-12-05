# Peekabot

Peekabot is a CIS 5810 project for selected-person tracking and occlusion recovery.
It combines YOLO detection, ByteTrack association, OSNet appearance verification,
short-term image-motion prediction, and observer path planning.

The single browser workspace combines the physical camera, imported source
point cloud, and exact Atlas planning grid. Estimated camera poses and geometry
are explicitly unvalidated; recovery paths are advisory, not robot control.

## Run it

Use the existing native runtime and matching Atlas checkout. From the repo root:

```sh
bash scripts/workstation.sh launch
```

Open **http://localhost:8000/peekabot**. The old root and active-perception URLs
redirect to the same interface.

1. Import a Peekabot scene ZIP and prepare its Atlas planning grid.
2. Place and rotate the camera on a clear cell, adjust height and tilt, confirm.
3. Start the camera, confirm the visible-feet proxy, and enroll the target.
4. Record the experiment and inspect the spatial belief and recovery candidates.
5. Declare camera motion before repositioning, then confirm the new pose.

See the [current Studio guide](docs/recovery/PEEKABOT_STUDIO.md).
Other recovery guides may describe historical interfaces; their algorithms,
backend APIs, and offline validation remain available.

## Architecture

```mermaid
flowchart TD
    F["Camera or recorded frame"] --> D["YOLO and ByteTrack"]
    F --> I["OSNet identity verification"]
    D --> I
    I --> B["Identity bridge"]
    B --> S["Supervisor and recovery controller"]
    B --> M["Verified motion history"]
    M --> P["Pixel prediction"]
    G["Supplied map, target and pose"] --> S
    S --> R["Viewpoint and route planning"]
    I --> U["Browser dashboard"]
    P --> U
    R --> U
    F --> Z["Optional metric depth worker"]
    Z --> U
```

| Module | Responsibility |
| --- | --- |
| [Detector](peekabot/detector/yolo_detector.py) | Person boxes, freshness, and failure status |
| [Tracker](peekabot/tracker/byte_tracker.py) | Temporary IDs for current detections |
| [Identity](peekabot/identity/verifier.py) | Appearance comparison, ambiguity handling, and tracker-ID rebinding |
| [Motion](peekabot/tracker/motion.py) | Constant-velocity estimate from recent verified centers |
| [Metric surface depth](peekabot/depth/backend.py) | Full-frame metric Z and selected ray range; optional, no planner input |
| [Floor measurements](peekabot/recovery/floor.py) | Measured floor mapping, manual obstacle-base range/width, conditional regions |
| [Supervisor](peekabot/state_machine/machine.py) | IDLE → VERIFY → TRACK; loss leads to COAST, PLAN, MOVE, or LOST |
| [Recovery](peekabot/recovery/controller.py) | Supplied pose, sampled viewpoints, collision-checked routes, and arrival acknowledgments |
| [Browser session](peekabot/web/pipeline.py) | One capture worker, models, controller, frame cache, and episode log |
| [Native client](peekabot/recovery/video.py) | Standalone video alternative used by the metrics recorder |

The default short-gap fit uses up to 1 second of verified observations with gaps
no larger than 0.3 seconds. The original consecutive-frame fit remains selectable.
Green trails show observations; blue forecasts show future positions. Missing time
plus forecast offset never exceeds 1.5 seconds. Motion requires a fixed camera.

Legacy depth, floor and map-simulation controls are no longer exposed in the
current UI. Their backend APIs remain unchanged; see the historical documentation
for experiments on those interfaces.

[Architecture](docs/recovery/ARCHITECTURE.md) explains ownership and coordinate frames.
[Iteration walkthrough](docs/recovery/ITERATIONS.md) covers calibration and comparisons.

## Record and measure

The [metrics toolkit](peekabot_metrics_toolkit/README.md) starts the native pipeline
and records processed video, overlays, events, and configuration/model fingerprints.
Stop the browser camera before starting a recording.

```sh
.venv-runtime/bin/python -m peekabot_metrics_toolkit record --condition short_occlusion --camera 0 --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --stationary-camera
```

Enroll one person and use one designed occlusion per trial. Review the saved
frames independently before scoring; system confirmations are not ground truth.
The toolkit documents recovery rates, false confirmations, coverage, latency,
forecast error, censoring, and metric denominators.

Floor-range evaluation uses `scene-score` with browser measurement logs and
separate tape labels. The native recorder does not collect browser calibration;
the browser does not automatically record video.

## Tests

```sh
.venv-runtime/bin/python -m pytest
.venv-runtime/bin/python scripts/run_integration_checks.py
node validation/studio-unit.mjs
```

The Python suite uses synthetic inputs for algorithm and integration checks.
Optional Chromium checks, camera smoke commands, and the distinction between
reported checks and physical evaluation are in [Validation](docs/recovery/VALIDATION.md).

See [Validation](docs/recovery/VALIDATION.md) for versioned test results and
remaining webcam, physical recovery, browser/model and Docker limitations.
Software checks do not establish real identity or distance accuracy.

## Documentation

| Guide | Contents |
| --- | --- |
| [UI cleanup plan](docs/recovery/UI_CLEANUP.md) | Main workflow, optional floor controls, manual review and limits |
| [Metric surface distance](docs/recovery/DEPTH.md) | Model setup, intrinsics, UI, recording, scoring and CPU replay |
| [UI and trial walkthrough](docs/recovery/USER_GUIDE.md) | Step-by-step controls, displays, and complete trial workflows |
| [Iteration comparison and calibration](docs/recovery/ITERATIONS.md) | Policies, measured floor setup, independent range labels and scoring |
| [Setup and native playback](docs/recovery/IDENTITY_MOTION_STARTUP.md) | Environment, weights, commands, and controls |
| [Browser integration](docs/recovery/BROWSER_UI_INTEGRATION.md) | Session ownership, frame guards, HTTP contract |
| [Python and REST APIs](docs/recovery/API.md) | Inputs, outputs, units, errors, and snapshots |
| [Generated reference](docs/recovery/API_REFERENCE.md) | Source signatures, fields, and docstrings |
| [Debugging](docs/recovery/DEBUGGING.md) | Symptoms, evidence to inspect, and recovery steps |
| [Validation](docs/recovery/VALIDATION.md) | Test scope and remaining physical checks |
| [Identity specification](Document/Peekabot_M2_Identity_Verification_Technical_Spec.md) | Appearance verification contract |
| [Detector specification](Document/Peekabot_M1A_Detector_Technical_Spec.md) | Detection contract |
| [Integration provenance](docs/recovery/LOCAL_INTEGRATION.md) | Source revisions and compatibility decisions |
| [Legacy patch-matching demo](README_Recovery_Demo.md) | Separate standard-library prototype |

Real selected-person recovery and physical route execution still require
evaluation. Passing software tests does not establish identity accuracy,
prediction accuracy, or recovery performance.
