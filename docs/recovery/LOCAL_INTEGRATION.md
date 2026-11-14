# Local integration review

Integrated the delivery from `~/Downloads/Peekabot_Recovery_Integration` after
reading HOW_TO_APPLY.md and comparing its patch with the working tree.

## Baseline metrics toolkit (current)

Imported the delivered script, README and 18 tests from the local metrics package,
then integrated toolkit version 1.0.1 and added validation/packaging regressions.
The existing perception, tracker, prediction, recovery and UI algorithms are unchanged.

- Full suite: **188 passed**, one optional browser test skipped.
- Toolkit: 26 stdlib tests plus one real-native-loop/AVI-codec test with synthetic
  perception and scripted GUI labels. No physical recognition result is claimed.
- Installed console/module CLI and a clean wheel were tested outside the checkout;
  score/summary worked without NumPy or OpenCV installed.
- Native recording saves clean processed frames, overlays, metadata and provenance;
  independent labels drive scores/forecasts. Missing enrollment, unfinished forecast
  review, invalid boxes and repeated loss cannot silently count as valid baselines.
- `baseline_runs/` and `baseline_reports/` are ignored by Git and Docker. No model
  files, personal footage, labels, result datasets or environments are published.
- The manual 10-second webcam/review practice remains required before collecting
  baseline trials. See [toolkit usage](../../peekabot_metrics_toolkit/README.md).

## Browser UI follow-up (before metrics)

The UI changes are on `feature/browser-pipeline-ui`, based on the already
committed integration `541b450`. One server-owned pipeline now shares camera,
real models, identity/motion bridges, controller, map, and episode log with the
browser dashboard. The standalone native client remains an alternative.

- **161 Python tests passed**; one opt-in Chromium test skipped by default.
- Actual Chromium dashboard test passed with an explicit synthetic source.
- JavaScript frame/selection/prediction guards passed.
- Real camera/HTTP smoke fetched three 1920×1080 JPEG frames, detector OK,
  then stopped/released resources. No target enrolled; no physical recovery claim.
- Recorded-video identity, real selected-target browser recovery, pixel-map
  calibration, and Docker runtime remain unvalidated.
- Source and API comments, README architecture/reading guide, OpenAPI and generated
  interface reference are updated. Logs, weights, environments and screenshots remain local.
- Implementation was prepared and reviewed before publication. See
  [BROWSER_UI_INTEGRATION.md](BROWSER_UI_INTEGRATION.md).

## Earlier merge decisions

- Applied compatible patch entries without staging, committing, or pushing.
- Retained the existing recovery contracts, geometry, planning, and viewpoints:
  incoming differences were formatting only. Retained their existing tests,
  which exercise the same cases as the incoming replacements.
- Extended the existing public recovery exports with RecoveryController.
- Retained peekabot/demo, its tests, documentation, and smoke script.
- Added compose.recovery.integration.yaml and scripts/smoke_recovery_map.py
  for the new REST service, leaving compose.recovery.yaml on the existing demo.
  Updated the new service documentation, test runner, and Dockerfile accordingly.
- Scoped Dockerfile.recovery test copies to its existing standard-library tests
  so incoming pytest tests do not add dependencies to that demo image.
- Added the controller, tracker bridge, REST map, supervisor replanning,
  service tests, packaging, integration scripts, and documentation.

## Earlier local validation

- Created .venv and installed the web/test extras (Python 3.13).
- Full pytest suite: **109 passed**, one TestClient deprecation warning.
- Live HTTP integration runner: **passed** complete recovery cycle.
- git diff --check: **passed**.
- Both Docker Compose configurations: **validated**.
- JavaScript/UI and optional browser checks: not run; Node is absent.
- Docker builds/runtime: not run; the Docker daemon is unavailable.
- Physical webcam and YOLO inference: not exercised.

The files in validation/ shipped with the delivery describe its author's earlier
checks; the results above describe this merged working tree. Local socket tests
required execution outside the socket-restricted sandbox.

## Identity and motion follow-up

Integrated the actual identity branch at `1343c261458b0b484ed44eb76685f5888c429b53`
and motion predictor at `10be0ba161bf661dab4ae6a6951b1dd88a158965` after refreshing
remote references. Existing recovery work and legacy demo remain available.

- Final Python 3.11 runtime suite: **151 passed**, one TestClient deprecation warning.
- Identity → supervisor, identity-accepted observations → predictor, and
  predictions → native video overlay were tested in sequence.
- Shared episode logging and separate human annotation sidecars are implemented.
- Existing live HTTP integration still passes; git diff --check passes.
- Real OSNet checkpoint checksum and CPU warmup passed.
- CPU webcam smoke run acquired three real 1920×1080 frames with detector OK.
  No operator target selection occurred: identity NOT_ENROLLED, predictions null.
- Earlier attempts exposed OS camera authorization and unsupported MPS NMS;
  the CPU retry succeeded at acquisition. This does not validate selected-person
  recognition or physical recovery.
- Real recorded-video validation is pending: the user confirmed no recording
  currently exists. Synthetic test fixtures were explicitly labeled as such.
- Supplied map and target remain unchanged; image-to-map calibration is absent.

Exact startup commands, interfaces, environment provenance, and remaining
blockers are in [IDENTITY_MOTION_STARTUP.md](IDENTITY_MOTION_STARTUP.md).
No staging, commit, or push was performed.
