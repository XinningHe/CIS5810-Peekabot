# Recovery validation

## Current working tree

The merged identity/motion/recovery tree passed **151 Python tests** with one
TestClient deprecation warning. The live HTTP recovery check also passed.
These were rerun for the feature-branch commit review on November 14, 2026.

- Real OSNet CPU warmup and checkpoint checksum were verified.
- The CPU webcam smoke acquired three real 1920×1080 frames, detector OK.
  No target was enrolled: identity NOT_ENROLLED and predictions null. Webcam
  selected-person identity accuracy and physical recovery remain unvalidated.
- Recorded-video recognition/occlusion recovery is unvalidated: no recording
  exists yet. Synthetic contract tests are not real recognition evaluation.
- Docker Compose configuration is validated; Docker image build/runtime is
  unvalidated because the daemon was unavailable.
- Actual browser rendering, permissions, and interactive behavior remain
  unvalidated. Earlier delivery-side Node/DOM checks are historical evidence;
  Node/browser checks were not rerun in this local environment.
- Pixel-to-map conversion and camera localization are not implemented. Supplied
  map geometry and stationary world target remain unchanged.

Local run logs under `validation/` are ignored and excluded from the proposed
commit. [LOCAL_INTEGRATION.md](LOCAL_INTEGRATION.md) and
[IDENTITY_MOTION_STARTUP.md](IDENTITY_MOTION_STARTUP.md) describe the merged
tree; the following results describe the original recovery delivery only.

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
