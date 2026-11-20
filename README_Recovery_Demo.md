# Legacy recovery demo

This standard-library prototype uses browser-side RGB patch matching.
It is separate from the recommended [YOLO/OSNet dashboard](README.md) and does
not establish learned identity-reacquisition performance.

## Run

Run from a source checkout with Python 3.10+. The current wheel omits this
legacy demo's static assets; installing the wheel alone is insufficient.

From the repository root:

```sh
python3 -m peekabot.demo.server --host 127.0.0.1 --port 8000
```

Or build the legacy container:

```sh
docker compose -f compose.recovery.yaml up --build
```

Open http://localhost:8000. Do not run another service on the same port.
Docker runtime remains unverified.

## Use

In simulation, click Track, occlude the simulated target, and acknowledge
waypoints. The reference/live image panels stay empty.

For browser webcam mode, supply measured scene coordinates, start the webcam,
and drag a textured region at least 32×32 pixels in the 640×360 capture view.
Track freezes the reference. Occlude/reveal the patch and acknowledge route
waypoints only after physical arrival. Camera pose is supplied, not localized.
This legacy path uses browser camera permission; the main dashboard uses
server-side capture.

## Limits

The matcher uses normalized RGB patch correlation at low resolution, three
reference scales, a 0.90 score threshold, and a 0.04 competing-match margin.
These are starting settings, not calibrated identity probabilities.
Repeated patterns, deformation, scale, and viewing changes can break matching.

The map/target are supplied, with a stationary world target. Planning chooses
among sampled viewpoints using collision-checked grid routes. The demo's
60 s recovery deadline differs from the main controller's 30 s default.

## Checks and reference

```sh
python3 scripts/validate_recovery.py
node scripts/test_tracker.cjs
python3 scripts/run_recovery_ui_tests.py
```

These checks cover core behavior and mocked browser logic, not physical
recovery. [Interfaces](docs/RECOVERY_DEMO_INTERFACES.md) describe the legacy APIs;
[troubleshooting](docs/RECOVERY_DEMO_DEBUGGING.md) covers its controls.
