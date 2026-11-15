# Peekabot

Peekabot is a CIS 5810 project for selected-person tracking and occlusion recovery.
It combines YOLO detection, ByteTrack association, OSNet appearance verification,
short-term image-motion prediction, and observer path planning.

The browser dashboard shows video, the selected reference, identity evidence,
predictions, and a recovery map in one session.

**Scope:** predictions use image pixels; planning uses a supplied map and stationary
target in metres. There is no pixel-to-map conversion or camera localization.
Routes guide a human carrying the camera; the system does not control a robot.

## Run it

For a fresh checkout, follow [environment and model setup](docs/recovery/IDENTITY_MOTION_STARTUP.md).
If that setup is complete, run from the repository root:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000:

1. Click **Start real pipeline**, wait for RUNNING, then click a person box.
   Keep the target visible until VERIFY advances to TRACK.
2. Keep the camera fixed and click **Camera stationary** to enable prediction.
3. Occlude and reveal the target; inspect identity evidence and recovery state.
4. Declare **Camera moving** before moving. Use measured scene geometry and
   acknowledge waypoints only after reaching them.
5. Click **Stop camera** to release the source.

The [UI and trial walkthrough](docs/recovery/USER_GUIDE.md) explains each display,
physical guidance, playback, simulation, and recording.

Use one acquisition client at a time. The Python server opens the camera, not
the browser. The example map is illustrative; it is not a measurement of the room.

For a camera-free map simulation:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[web,test]'
.venv/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Use **Use / reset map simulation**, **Select target**, then **Move to occluded view**.
Simulation uses map visibility rather than computer vision. It cannot run alongside
an active camera session. Docker instructions are in the [map-service guide](docs/recovery/INTEGRATION.md).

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
```

| Module | Responsibility |
| --- | --- |
| [Detector](peekabot/detector/yolo_detector.py) | Person boxes, freshness, and failure status |
| [Tracker](peekabot/tracker/byte_tracker.py) | Temporary IDs for current detections |
| [Identity](peekabot/identity/verifier.py) | Appearance comparison, ambiguity handling, and tracker-ID rebinding |
| [Motion](peekabot/tracker/motion.py) | Constant-velocity estimate from recent verified centers |
| [Supervisor](peekabot/state_machine/machine.py) | IDLE → VERIFY → TRACK; loss leads to COAST, PLAN, MOVE, or LOST |
| [Recovery](peekabot/recovery/controller.py) | Supplied pose, sampled viewpoints, collision-checked routes, and arrival acknowledgments |
| [Browser session](peekabot/web/pipeline.py) | One capture worker, models, controller, frame cache, and episode log |
| [Native client](peekabot/recovery/video.py) | Standalone video alternative used by the metrics recorder |

The predictor produces one estimated center and an expanding search circle,
not a future trajectory. It extrapolates for up to 1.5 seconds after the last
accepted observation. Camera movement clears the motion history.
[Architecture and design decisions](docs/recovery/ARCHITECTURE.md) explain the boundaries.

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

## Tests

```sh
.venv-runtime/bin/python -m pytest
.venv-runtime/bin/python scripts/run_integration_checks.py
node scripts/test_pipeline_ui.cjs
```

The Python suite uses synthetic inputs for algorithm and integration checks.
Optional Chromium checks, camera smoke commands, and the distinction between
reported checks and physical evaluation are in [Validation](docs/recovery/VALIDATION.md).

## Documentation

| Guide | Contents |
| --- | --- |
| [UI and trial walkthrough](docs/recovery/USER_GUIDE.md) | Step-by-step controls, displays, and complete trial workflows |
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
