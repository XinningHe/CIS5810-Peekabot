# UI cleanup: keep floor geometry optional

**Objective:** make tracking, image prediction and surface depth the main workflow.
Measured-floor tools remain available for experiments without appearing required
for iteration 3 depth. This branch builds on `feature/iteration3` at `db1444d`.

## Changes

1. Move floor controls below the recovery controls into a closed **Advanced /
   experimental floor geometry** section.
2. Closing it cancels collection and draft base clicks, hides its image overlays,
   and restores normal person selection. Saved calibration/measurements survive.
3. Keep surface depth independent of floor calibration. Distinguish camera
   intrinsics from floor points and correct stale depth claims in the guides.

The floor Python module, guarded APIs, scoring and invalidation rules remain.
The supplied map, target and operator camera pose stay authoritative; neither
floor measurements nor depth replace planner coordinates. No algorithms, model
weights, thresholds, startup commands or public API schemas change.

## Run and review

```bash
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

At http://localhost:8000, check that floor controls start closed. Start video and
use tracking or depth normally. Open advanced geometry to calibrate. Begin point
collection, close the section, and verify a video click enrolls a person again.
Reopen to inspect saved measurements. Stop the camera when finished.

## Validation and limits

Validation: 236 Python tests passed (three opt-in skips); two Chromium workflows
and both JavaScript guard scripts passed separately. These cover default
visibility, restored enrollment after closing, floor calibration/base measurement,
map isolation and the independent depth workflow. Chromium uses injected perception
and depth; this UI cleanup does not validate real-camera identity, physical recovery,
metric range accuracy, real-model browser performance or Docker runtime.
