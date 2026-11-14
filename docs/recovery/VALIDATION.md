# Recovery validation

## Current metrics-toolkit integration

The toolkit is included on `feature/identity-motion-recovery`. The full suite
now passes **188 tests**, with one opt-in Chromium test skipped and the existing
TestClient deprecation warning. Toolkit-specific validation covers **26 stdlib
unit tests and one actual-native-loop/real-codec integration test** using explicit
synthetic perception and scripted labels; no physical recognition result is claimed.
Installed CLI/wheel checks are described in the [toolkit README](../../peekabot_metrics_toolkit/README.md).

A manual 10-second camera/encoder/review-window practice run remains required
before recording human baseline trials. The recorder uses the standalone native
pipeline, not an already-running browser worker. Source/algorithms in `peekabot/`
were not modified for metrics. Outputs under `baseline_runs/` and
`baseline_reports/` remain ignored. Forecast evaluation requires a finalized
continuous review; no-enrollment or multiple-loss trials cannot become valid
recovery baselines. See the toolkit README for exact metric denominators and limits.

## Browser UI integration snapshot (before metrics)

Reviewed November 14, 2026 on `feature/browser-pipeline-ui`, based on `541b450`.

| Check | Result / scope |
| --- | --- |
| Full Python suite | **161 passed**, one opt-in browser test skipped, one TestClient deprecation warning |
| Actual Chromium dashboard | **Passed** with explicitly synthetic source/embeddings: frame rendering, click enrollment, reference, TRACK, prediction, moving/stationary, clear, stop and simulation switching |
| JavaScript unit checks | **Passed** token pairing, delayed image guards, pixel scaling, dimension mismatch, stale-frame indication, prediction clearing and stopped-click rejection |
| Real HTTP camera/models | **Passed** three real 1920×1080 frames with detector OK, exact JPEG fetches, unchanged supplied target, and Stop cleanup |
| Real identity in hardware smoke | **Not enrolled**; no automatic approval or identity accuracy claim; predictions null |
| Existing map HTTP recovery | See latest browser integration report; simulation remains independently testable |
| Docker | Compose configuration validated; Docker image build/runtime unvalidated |

Real selected-person webcam identity/occlusion recovery, recorded-video
recognition and physical route execution remain unvalidated. No project
evaluation recording exists. The actual Chromium test validates browser
rendering and interactive controls with test fixtures; it does not establish
real identity accuracy or physical recovery. Browser capture is server-side,
so browser `getUserMedia` permissions are not part of this path.

Pixel-to-map conversion, camera localization and moving-target world prediction
remain absent. The supplied map and stationary target are preserved. The UI
labels stale frames without replacing the verifier's original evidence.

Local `validation/` screenshots/diffs/logs and `episodes/` metadata are ignored
and excluded from the commit. [BROWSER_UI_INTEGRATION.md](BROWSER_UI_INTEGRATION.md)
contains exact startup commands, the live HTTP contract, and validation scope.
The following older results describe the original recovery delivery only.

## Historical delivery validation

Prepared against main commit `20ec7d6bf570702ad008ca596e84f660f55d2c00`. Tests were executed locally; no GitHub push occurred.

## Sequential module gates

| Gate | Cases | Result |
|---|---:|---|
| Recovered contracts | 8 | Passed before controller work |
| Recovered geometry | 7 | Passed |
| Recovered A* planner | 3 | Passed |
| Recovered viewpoint selection | 3 | Passed |
| Existing supervisor | 22 | Passed before extension |
| Supervisor replanning extension | 5 | Passed; original 22 retained |
| New controller | 9 | Passed, including completion after deadline |
| Detector/tracker-contract bridge | 4 | Passed; explicit approval, ambiguity, unavailable output, malformed selection |
| REST | 4 | Passed, using actual controller/planner and fake clock |
| Static assets | 1 | Passed |
| Documentation/private coupling guards | 2 | Passed |
| Existing detector tests | 27 | Passed |

Full Python suite: **95 passed**, with one Starlette TestClient/httpx deprecation warning. Tests do not download model weights. The warning is recorded rather than suppressed.

## Live and packaging checks

- HTTP smoke: actual server lifecycle, target selection, tracking, loss, path generation, movement acknowledgment and recovery passed.
- UI logic: Node VM with mocked DOM/canvas and actual REST service passed simulation recovery, invalid config, and external evidence.
- JavaScript syntax and scoped Ruff lint/format passed.
- Fresh isolated Python 3.12 environment installed the pinned dependency closure and built/installed the package without model dependencies. Dependency consistency and installed-package UI assets were checked outside the repository directory.
- The delivery patch is checked against exact upstream text blob hashes and applied to a clean local snapshot before delivery. Patch verification output is in validation/.

See validation/python-tests.txt, http-smoke.txt, ui-logic.txt, lint.txt, and delivery-verification.txt for captured results. The generated OpenAPI export is docs/recovery/openapi.json.

## Explicit remaining validation

- Docker image build/startup: unavailable because the authoring environment has no Docker/Podman/Buildah engine. Image contains a Python-test gate and smoke script, but that is not evidence of a completed container build.
- Actual browser rendering: unavailable because Chromium installation downloaded invalid archives. The runnable Playwright script is included; the DOM mock is not a visual test.
- Real YOLO/ByteTrack inference and physical Mac webcam recovery: not executed. Bridge tests use real detector data contracts with injected predictions and synthetic track dictionaries.
- Depth, localization, learned identity verification and moving targets: not implemented here.

The native webcam REST client is supplied as an operator-assisted integration example, with explicit confirmation and same-ID continuation limitations. It needs hardware validation before any recovery performance claim.
