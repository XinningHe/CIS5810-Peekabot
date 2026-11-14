# Historical feature-branch commit review

> This records the pre-browser integration review, subsequently included in
> commit `541b450`. Its main-branch/status/manifest/test fingerprint describe
> that earlier snapshot, not the current UI branch. See
> [BROWSER_UI_INTEGRATION.md](BROWSER_UI_INTEGRATION.md) for the browser changes.

Reviewed November 14, 2026. No staging, branch switch, commit, or push performed.

## Branch, status, and diff summary

- Current branch: `main`.
- Suggested feature branch: `feature/recovery-identity-motion` (not created).
- Index: empty; no staged changes.
- Working tree after housekeeping: **6 modified tracked files,
  95 untracked files** including this review.
- The exact staging proposal below includes both the previously existing
  uncommitted recovery/demo work and the new identity/motion integration.

Tracked-file diff (Git omits untracked source from this statistic):

```text
 .gitignore                        |  18 ++
 README.md                         | 361 +++++++++++++++++++++++++++++++++++---
 peekabot/recovery/__init__.py     |  13 +-
 peekabot/state_machine/machine.py |  52 +++++-
 peekabot/tracker/target_memory.py |  25 ++-
 pyproject.toml                    |  23 ++-
 6 files changed, 439 insertions(+), 53 deletions(-)
```

Untracked additions cover recovery planning/controller, both demo runtimes,
identity source/tests, predictor source/tests, integration bridges, logging,
video orchestration, scripts, configs, packaging, and documentation. The full
file list below makes those additions explicit rather than hiding them behind
`git add .`.

## Housekeeping and sensitive-artifact audit

- Scanned text in tracked and proposed files for private keys, common provider token
  formats, AWS/GitHub/service credentials, and quoted secret assignments.
  No credential-pattern matches found; secret values were not printed.
- No environments, model weights, recordings, live episode logs, caches, or
  generated build output are tracked or proposed for staging.
- Expanded `.gitignore` for `.pth`/`.onnx` weights, recordings, credentials, and
  all local `validation/` artifacts. Existing environments/caches/build output
  remain ignored. `.env.example` may still be deliberately versioned.
- Expanded `.dockerignore` for `.venv-runtime`, episodes, recordings, credentials,
  additional model formats, package metadata, and build output.
- Local `validation/webcam-*.jsonl` and historical delivery `.txt` outputs stay
  on disk but are excluded. No source was removed.
- Existing tracked `examples/sample_detection_results.jsonl` is an intentional
  synthetic detector-contract example already in HEAD, not a recorded episode.
  It is unchanged and is not in the staging list.
- Generated `docs/recovery/API_REFERENCE.md` and `openapi.json` are intentional
  API documentation; `package-lock.json` is the browser-tool dependency lock.
  These are proposed, unlike caches/build products.

## Portability

Executable code, configs, packaging, and Docker/Compose files were checked for
user-home, platform-specific installation, and integration-download absolute
paths. No machine-specific executable/config paths were found. The local
Python-environment provenance examples in documentation are explicitly labeled.
Runtime commands accept configurable scene, checkpoint, source, and log paths.

## Verification against current code

- `.venv-runtime/bin/python -m pytest`: **151 passed**, one TestClient
  deprecation warning, rerun for this review.
- `.venv/bin/python scripts/run_integration_checks.py`: **passed**, rerun.
- Both recovery Compose configurations: **validated** with `config --quiet`.
- `git diff --check`: **passed**. Untracked text was also inspected separately
  for trailing whitespace, because ordinary git diff does not cover new files.
- Tested source/config/script/test fingerprint (SHA-256 over sorted paths and
  bytes, including `pyproject.toml`, excluding docs and ignored artifacts):
  `e726de05f967089c3d7ae02efef45457b0544a5aec981a34f20ea037d506dd6b`.
- Only housekeeping/documentation changed during this review. Tests are not
  being cited against a subsequently changed runtime implementation.

## Documentation limits confirmed

`README.md`, `VALIDATION.md`, `LOCAL_INTEGRATION.md`, and
`IDENTITY_MOTION_STARTUP.md` distinguish these cases:

| Evidence | Limit |
| --- | --- |
| OSNet CPU warmup and three real webcam frames, detector OK | No target enrollment; webcam identity accuracy and physical recovery unvalidated |
| Synthetic contract and bridge tests | No real recorded-video recognition/occlusion evaluation; no recording available |
| Compose configuration checks | Docker image build/startup/runtime unvalidated |
| Historical delivery Node/DOM checks | Actual browser rendering, permissions, and interactive behavior unvalidated locally |
| Pixel prediction and metric planning interfaces | Pixel-to-map conversion and camera localization absent; supplied map/target retained |

Historical delivery validation pages are now clearly labeled, so their older
95-test/browser/environment statements are not presented as current results.

## Proposed commit message

```text
Integrate identity verification, motion prediction, and recovery demos
```

## Exact files proposed for staging

All **101** paths below, and no local validation logs or ignored artifacts.
This is a review manifest, not a staging operation. Switch from `main` to the suggested new feature branch when committing is
authorized.

```text
.dockerignore
.gitignore
Dockerfile.recovery
Document/Identity_Verification_Test_Instructions.md
Document/Peekabot_M2_Identity_Verification_Technical_Spec.md
README.md
README_Recovery_Demo.md
compose.recovery.integration.yaml
compose.recovery.yaml
configs/identity_baseline.yaml
configs/recovery_demo.json
docker/recovery.Dockerfile
docs/RECOVERY_DEMO_DEBUGGING.md
docs/RECOVERY_DEMO_INTERFACES.md
docs/recovery/API.md
docs/recovery/API_REFERENCE.md
docs/recovery/ARCHITECTURE.md
docs/recovery/COMMIT_REVIEW.md
docs/recovery/DEBUGGING.md
docs/recovery/IDENTITY_MOTION_STARTUP.md
docs/recovery/INTEGRATION.md
docs/recovery/LOCAL_INTEGRATION.md
docs/recovery/VALIDATION.md
docs/recovery/openapi.json
examples/run_identity_webcam.py
examples/run_recovery_tracking_webcam.py
package-lock.json
package.json
peekabot/demo/__init__.py
peekabot/demo/server.py
peekabot/demo/session.py
peekabot/demo/static/api.html
peekabot/demo/static/index.html
peekabot/demo/static/style.css
peekabot/demo/static/tracker.js
peekabot/demo/static/ui.js
peekabot/identity/__init__.py
peekabot/identity/backend.py
peekabot/identity/config.py
peekabot/identity/crop.py
peekabot/identity/models.py
peekabot/identity/osnet_backend.py
peekabot/identity/serialization.py
peekabot/identity/similarity.py
peekabot/identity/verifier.py
peekabot/recovery/__init__.py
peekabot/recovery/contracts.py
peekabot/recovery/controller.py
peekabot/recovery/episode.py
peekabot/recovery/geometry.py
peekabot/recovery/identity_bridge.py
peekabot/recovery/motion_bridge.py
peekabot/recovery/planning.py
peekabot/recovery/tracker_bridge.py
peekabot/recovery/video.py
peekabot/recovery/viewpoints.py
peekabot/state_machine/machine.py
peekabot/tracker/motion.py
peekabot/tracker/target_memory.py
peekabot/web/__init__.py
peekabot/web/app.py
peekabot/web/static/index.html
peekabot/web/static/map.js
peekabot/web/static/style.css
pyproject.toml
requirements/recovery.lock
scripts/annotate_recovery_episode.py
scripts/build_recovery_reference.py
scripts/probe_recovery_camera.py
scripts/run_integration_checks.py
scripts/run_recovery_ui_tests.py
scripts/smoke_recovery.py
scripts/smoke_recovery_map.py
scripts/test_recovery_ui.cjs
scripts/test_tracker.cjs
scripts/validate_browser.cjs
scripts/validate_recovery.py
scripts/validate_ui.cjs
tests/demo/test_server.py
tests/demo/test_session.py
tests/identity/test_config.py
tests/identity/test_crop.py
tests/identity/test_identity.py
tests/identity/test_integration.py
tests/identity/test_osnet_backend.py
tests/identity/test_serialization.py
tests/identity/test_similarity.py
tests/recovery/test_contracts.py
tests/recovery/test_controller.py
tests/recovery/test_documentation.py
tests/recovery/test_episode.py
tests/recovery/test_geometry.py
tests/recovery/test_identity_bridge.py
tests/recovery/test_motion_bridge.py
tests/recovery/test_planning.py
tests/recovery/test_tracker_bridge.py
tests/recovery/test_viewpoints.py
tests/recovery/test_web_api.py
tests/recovery/test_web_assets.py
tests/state_machine/test_replanning.py
tests/tracker/test_motion.py
```
