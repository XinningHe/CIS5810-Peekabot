> Historical research reference. For the current imported-scene workflow see [Studio](PEEKABOT_STUDIO.md) and the [README](../../README.md). Retired UI and commands are available in the [pre-cleanup snapshot](https://github.com/XinningHe/CIS5810-Peekabot/tree/c999257de25b006b503b7d95b610acd6b9326ae7).

# Validation

This page separates reported branch checks from task performance. Test counts
describe snapshots, not a benchmark or a guarantee about a different environment.

## Optional-floor UI cleanup

On `feature/ui-floor-cleanup`, based on iteration 3 `db1444d`: **236 Python
checks passed**, three default opt-in skips; both opt-in Chromium workflows and
both JavaScript guard scripts passed separately. Chromium verifies that advanced
floor controls start closed, closing collection restores real enrollment clicks,
floor calibration/base measurement still works, and depth works independently.
It uses injected perception/depth and establishes UI wiring, not physical accuracy.
The existing TestClient deprecation warning remains.

No real webcam, physical recovery, real-model browser/depth performance or Docker
runtime was revalidated for this cleanup. See the [cleanup plan](UI_CLEANUP.md).

## Iteration 3 metric-depth validation

Software checks: **236 passed**, three default opt-in skips, existing TestClient
warning. The actual metric checkpoint/real-photo smoke and two actual Chromium
checks passed separately. Injected tests do not establish physical accuracy.
A real-photo depth worker also completed inference and bounded shutdown.

The real webcam produced a 1920×1080 depth result, but it was stale at about
2.91 s and its numbers were hidden. No intrinsics or independent tape labels
were supplied. The 90-frame CPU replay measured substantial contention and
missed the 2 s p95 freshness budget. MPS was unavailable; Docker daemon was
not running. Physical range accuracy, calibrated real-camera UI, selected-person
combined performance and Docker replay remain unvalidated. See the
[full evidence, commands and limits](DEPTH.md).

## Latest reported checks

The iteration branches report the following implementation checks:

| Branch / check | Result | Scope |
| --- | --- | --- |
| Iteration 2 (`75ed484`) | 192 passed, one opt-in browser skipped | Original and short-gap prediction, metrics and session integration |
| Iteration 3 (`5c417c1`) | 214 passed, one opt-in browser skipped | Adds floor geometry, guarded controls and independent scene scoring |
| Chromium and JavaScript | Passed separately | Synthetic perception, real HTTP/rendering and calibration controls |
| Untouched baseline metrics script | Passed with both iteration runtimes | Synthetic perception, real codecs, record/review/score/forecast |

The test suite emits an existing TestClient deprecation warning. These are
implementation checks, not measured improvements on real project footage.

The preceding browser integration reports:

| Check | Reported result | Scope |
| --- | --- | --- |
| Chromium dashboard | Passed separately | Synthetic source: rendering, enrollment, reference, controls, and simulation |
| JavaScript checks | Passed | Frame pairing, click scaling, stale image guards, prediction clearing |
| Live map HTTP cycle | Passed | Simulation selection, loss, planning, acknowledgment, recovery |
| Real camera/model HTTP smoke | Three 1920×1080 frames, detector OK; JPEG retrieval and Stop passed | No target enrollment; identity NOT_ENROLLED and predictions null |
| OSNet initialization | CPU warmup and checkpoint checksum passed | Model loading, not recognition accuracy |
| Docker Compose configuration | Validated | Image build and runtime remain unverified |

Documentation integration recheck: the full suites passed again (214 on
iteration 3, 192 on iteration 2). Local links and anchors, API-entry preservation,
unchanged OpenAPI, and `git diff --check` were checked. No camera or physical
accuracy experiment was repeated for this documentation change. Historical
ignored logs/screenshots are not shipped; use the commands below to reproduce checks.

## Reproduce

From a configured inference environment at the repository root:

```sh
.venv-runtime/bin/python -m pytest
.venv-runtime/bin/python scripts/run_integration_checks.py
# Retired UI check: use the pre-cleanup snapshot for this historical test.
```

For the opt-in Chromium test:

```sh
.venv-runtime/bin/python -m pip install playwright
.venv-runtime/bin/python -m playwright install chromium
PEEKABOT_BROWSER_TESTS=1 .venv-runtime/bin/python -m pytest tests/web/test_pipeline.py -k real_browser
```

The test uses a synthetic runtime, not learned recognition. A separate real
camera smoke is available as `scripts/smoke_browser_pipeline.py --camera 0 --frames 3`.

## Remaining evaluation

- Record and review selected-person tracking, occlusion, distractors, and reappearance.
- Calibrate similarity and freshness settings on project footage.
- Test guidance using measured map geometry and physical camera movement.
- Validate held-out floor range/width, point-marking repeatability and calibration sensitivity.
- Build and run both Docker configurations.
- Verify a fresh standalone inference installation and the actual camera/codec/review window.

There is no demonstrated real identity/recovery accuracy in the committed results.
Iteration 3 provides experimental monocular surface depth and optional measured
planar floor-contact projection; physical range accuracy remains unvalidated.
Camera localization, metric 3D person velocity and moving-target planner integration
are not implemented. The example map is supplied geometry, not reconstruction.

Before collecting baseline trials, make a short recording and inspect both
videos, the event log, and the annotation workflow. Use independent labels and
retain failures/timeouts. [Metric definitions](../../peekabot_metrics_toolkit/README.md#measurements-and-interpretation)
specify denominators, censoring, and what is not measured.
