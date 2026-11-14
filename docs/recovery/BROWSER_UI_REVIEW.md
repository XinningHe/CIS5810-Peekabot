# Browser UI change review

Branch: **feature/browser-pipeline-ui**. Review base was **541b450**
(`Integrate identity, motion prediction, and recovery pipeline`).
This is the implementation-stage review snapshot, taken before staging, commit,
or push. Later publication does not change the recorded validation scope.
All previous source work is retained.

## Result

The browser now owns a real server-captured pipeline rather than displaying
only the map simulator. It shows video/boxes, clicked-person reference,
identity evidence and approved/pending binding, image predictions, recovery
state, supplied geometry, route guidance, and the shared episode log.

| Change | Implementation |
| --- | --- |
| One real session | PipelineSession + actual OpenCV/YOLO/ByteTrack/OSNet runtime, loaded on Start |
| Click enrollment | Run/selection epochs + immutable displayed frame token; bounded age and observed ID check |
| Readable UI | Video/evidence first, supplied map and guidance below, explicit simulation and stale/no-evidence states |
| Coordinate boundary | Original pixel overlays; supplied metric map/target/pose preserved |
| Resource ownership | Worker lifecycle, bounded Stop, no double-open, cleanup on errors/EOF/server shutdown |
| Usable retention | Approximately 5 Hz JPEG publication, eight retained RGB/JPEG frames; inference/logging process every acquired frame |
| Episode audit | Shared metadata/actions/transitions/plans; stable download snapshot; separate human outcome annotations |
| Source guide | README responsibilities/API tables/startup/reading order, browser integration guide, refreshed schema/signatures |

## Verification of final runtime code

- Full suite: **161 passed**, 1 opt-in browser test skipped; one existing TestClient deprecation warning.
- Real Chromium test: **passed separately**, using an explicitly synthetic runtime.
- JavaScript unit/syntax checks: **passed**, including delayed image, click scaling,
  mismatched coordinate dimensions, prediction clearing, stale frame and stop guards.
- Actual camera/models/HTTP: **passed**, three real 1920×1080 JPEG frames,
  detector OK, unchanged supplied target, successful Stop cleanup. No target
  enrolled: identity NOT_ENROLLED, no identity/recovery accuracy claim.
- Existing map HTTP and Node/REST simulation flows: **passed**.
- Scoped Ruff check/format, local doc links, Compose configuration, and
  `git diff --check`: **passed**.
- Real recorded-video recognition, real selected-target webcam recovery,
  physical route execution, Docker runtime, and pixel-map conversion remain
  unvalidated/unimplemented as described in BROWSER_UI_INTEGRATION.md.

Runtime/source/config/test fingerprint (sorted paths + bytes, including
pyproject.toml; excluding documentation and ignored runtime artifacts):
`f4b1227f27cb8c1a0ad1cf71e777e021d89fe3f8bef9619d6198b76447c3be8b`.

The Chromium screenshot is an explicitly synthetic-source test, not a real
person recognition result. Raw webcam images were not saved by the real smoke.
Only local ignored episode metadata was written. Environments, models,
recordings, logs, screenshots and browser binaries are not proposed changes.

## Diff summary

**14 modified tracked files + 7 new files = 21 files**, including this review.
The following Git stat covers tracked edits only; the full diff also includes
all new files listed below.

```text
 README.md                                | 192 ++++++++-----
 docs/recovery/API.md                     |  14 +-
 docs/recovery/API_REFERENCE.md           | 333 +++++++++++++++++++++-
 docs/recovery/ARCHITECTURE.md            |  19 +-
 docs/recovery/COMMIT_REVIEW.md           |   7 +-
 docs/recovery/IDENTITY_MOTION_STARTUP.md |  25 +-
 docs/recovery/LOCAL_INTEGRATION.md       |  22 +-
 docs/recovery/VALIDATION.md              |  53 ++--
 docs/recovery/openapi.json               | 465 ++++++++++++++++++++++++++++++-
 peekabot/recovery/episode.py             |   5 +-
 peekabot/web/app.py                      | 175 +++++++++++-
 peekabot/web/static/index.html           |  82 +++++-
 peekabot/web/static/map.js               |  11 +-
 peekabot/web/static/style.css            |  22 ++
 14 files changed, 1290 insertions(+), 135 deletions(-)
```

A complete review patch, including untracked source, is saved locally as
`validation/browser-ui.diff` (ignored and not proposed for commit).

## Exact changed-file manifest

```text
README.md
docs/recovery/API.md
docs/recovery/API_REFERENCE.md
docs/recovery/ARCHITECTURE.md
docs/recovery/BROWSER_UI_INTEGRATION.md
docs/recovery/BROWSER_UI_REVIEW.md
docs/recovery/COMMIT_REVIEW.md
docs/recovery/IDENTITY_MOTION_STARTUP.md
docs/recovery/LOCAL_INTEGRATION.md
docs/recovery/VALIDATION.md
docs/recovery/openapi.json
peekabot/recovery/episode.py
peekabot/web/app.py
peekabot/web/pipeline.py
peekabot/web/static/index.html
peekabot/web/static/map.js
peekabot/web/static/pipeline.js
peekabot/web/static/style.css
scripts/smoke_browser_pipeline.py
scripts/test_pipeline_ui.cjs
tests/web/test_pipeline.py
```

## Run the updated dashboard

Stop an old server with Ctrl+C, then run this one command from the repository root:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000 → Start real pipeline → click a current person box →
wait for identity confirmation. Declare Camera stationary only when it is still.
See [the complete integration guide](BROWSER_UI_INTEGRATION.md) before a physical trial.
