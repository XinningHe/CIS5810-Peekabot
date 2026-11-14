# Integration and validation record

> Historical validation record for the legacy standard-library demo. Its
> environment and browser/Docker observations are not current merged-tree
> results. See [current validation](recovery/VALIDATION.md) for what ran locally.

1. Inspected repository state at tree 0e2d3f2d6516538639a64e9c81aa21b80462cf64.
   The state machine implementation and its tests are present. Recovery has
   only __init__.py. The add-on does not write to GitHub or alter the detector.
2. Restored the earlier supplied-map contracts, geometry, A* and viewpoint
   selection code. Validated each in dependency order before controller work.
   Tests check segment safety and inaccessible goals, not just route endpoints.
3. Used the current supervisor API instead of the old prototype's public timer
   fields and direct state mutations. Setup edits during recovery are rejected;
   waypoint acknowledgments preserve the validated route. Selection/reset is
   explicit and clears prior episode state.
4. REST core passed loss/recovery tests. The first static-route test failed
   because frontend files had not yet been created. Added static test fixtures,
   reran the boundary suite successfully, then replaced those fixtures with
   the requested top-view/reference/live UI and reran integration.
5. User refined the UI to exactly a top-view map plus saved and current frames,
   with a Track button. Added a separately tested, fixed-reference patch
   matcher. Synthetic tests cover movement, brightness, absence, duplicate
   appearances and invalid input; absence never updates the reference.
6. Webcam evidence and simulation visibility are independent. Webcam watchdog
   ticks cannot fabricate positive observations from the map. Server receipt
   time owns deadlines; increasing sequence and UUID epochs reject old evidence.
   Selection also rotates the epoch so pending frames cannot cross references.
7. UI/REST integration passed with a mocked DOM and synthetic webcam frames.
   Verified frozen reference preservation through matching, loss and recovery,
   MOVE guidance gating, and camera stop. It does not validate a real browser's
   rendering or actual camera permissions.
8. Attempted a Playwright browser installation. Downloads were truncated and
   failed archive validation. No retry workaround was substituted for visual
   validation. The remaining browser/hardware checks are stated explicitly.
9. Docker is not installed in this environment. Added an isolated Dockerfile
   that runs the Python suites during build and a local smoke-test script.
   Build/startup remain unverified until run on the user's Mac.

## Debugging on your Mac

If port 8000 is busy, stop the earlier demo. For a native run, use --port 8001
and browse localhost:8001. For Docker, edit the left side of the port mapping.

If imports fail, run from the repository root and check that the existing
peekabot/state_machine/machine.py and __init__.py remain present.

If Track stays disabled in webcam mode, start capture and draw a box ≥32×32.
If initialization rejects the region, select a patterned patch with variation.
If it cannot match a stationary target, inspect score/alternate score in the
live panel. Camera angle, size change, repeated patterns and low-resolution
sampling can defeat this baseline; changing thresholds is not an identity fix.

If a route is missing, inspect candidate reasons in GET /api/v1/state: occupied
or outside, occluded, unreachable, over budget. Check camera/target coordinates,
clearance and units. A rejected map does not replace the working session.

If camera position does not move automatically, that is the supplied-pose
baseline: physically arrive, then acknowledge. Camera localization is later.

If the UI reports an old session, a reset/reselection invalidated a pending
request. Refresh/reselect rather than reusing the old epoch. State revisions
prevent older REST replies overwriting newer rendered snapshots.
