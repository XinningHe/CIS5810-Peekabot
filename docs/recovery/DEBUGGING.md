# Integration debugging record

## Mismatched supervisor APIs

The old Docker Engine accessed supervisor.last_time, loss_started, and streak and called planned(success). The repo's newer Supervisor hides counters, requires explicit select_target, and accepts planned(success, now). Replacing imports alone would break the integration.

Decision: use a new RecoveryController calling only public methods. Add can_replan/request_replan as a narrow extension to the newer supervisor; preserve its loss deadline. Test replanning during MOVE/VERIFY, at timeout, and with invalid time before building the controller.

## Duplicate operator acknowledgments

The prototype acknowledged whichever waypoint happened to be next. A delayed/repeated click could acknowledge a different segment.

Decision: require epoch, plan_id, and waypoint_index. Repeated acknowledgment or a response to an old plan returns HTTP 409. Tests exercise duplicates and pose-triggered route replacement.

## Observation freshness and identity

The old engine turned green detection presence into confirmation. The repo distinguishes unavailable detector output from empty OK observations and requires target_confirmed evidence.

Decision: support simulation LOS and external explicit approvals as separate modes. Add a bridge requiring selected current track plus identity approval; unavailable output only ticks the watchdog. Tests prove another track ID and unobserved tracks cannot confirm. A separate appearance verifier remains future work.

## Planning completion after deadline

Checking a deadline before planning is insufficient if computation is slow.

Decision: call the injected clock again when accepting the result. The regression test advances a fake clock inside the planner and proves a successful but expired route cannot enable movement.

## Test dependencies and browser

Installed-package testing from /tmp initially passed 94 tests but failed an existing detector fixture that opens configs/detector_baseline.yaml relative to the working directory. Inspecting that failure also revealed the initial Docker recipe omitted configs/. The image now copies configs, and the installed-package suite runs from repository root with isolated Python imports so it still exercises the installed package. Outside-directory checks separately verify installed UI assets. This preserves the existing detector fixture's documented repository-root invocation.

The initial host lacked pytest; an isolated test environment installed the repository-compatible pytest 8.x. The FastAPI/Starlette TestClient emits a documented deprecation warning about httpx; tests pass with the pinned tested versions.

Chromium was absent and its installation downloaded invalid/empty archives. We retained a real-browser test but did not claim it passed. The executed Node VM UI test uses a mocked DOM/canvas and real HTTP service. Docker/Podman/Buildah were absent, so container execution remains unverified; the same application and stdlib smoke script run successfully outside Docker.

## Diagnosing your run

Patch validation used exact upstream blob bytes rather than the earlier text-tool snapshots. That stricter check caught extra blank lines at the ends of three edited metadata files; those were normalized before regenerating and checking the patch. No source behavior changed.

A malformed-selection regression exposed a test-editing mistake: the new test definition split an existing integration test, so its remaining assertions ran in the wrong setup. The traceback showed an unselected IDLE session. The test boundaries were corrected and both cases passed; application behavior was not weakened to satisfy the failure.

1. Health fails: check service logs and a port-8000 conflict.
2. State stays IDLE: explicitly select the target; detection alone cannot select it.
3. State stays VERIFY externally: inspect identity approval, frame gaps and detector status. Three fresh approved observations are required.
4. Missing track with STALE/ERROR detector: treat as unavailable; use the watchdog, not an invented negative frame.
5. No route: inspect per-candidate rejection reasons, map scale, clearance, radius and travel budget.
6. HTTP 409: refresh epoch/route state. Do not replay old evidence under a new epoch.
7. Route appears after timeout but movement disabled: the result is retained for inspection; LOST forbids motion.
8. Camera marker differs from hardware: pose is supplied, not measured. Acknowledge only after actual arrival.
9. Returning person gets a new ID: the current memory cannot independently reidentify them. Add a verifier/rebinding contract; reselecting is a new episode.
