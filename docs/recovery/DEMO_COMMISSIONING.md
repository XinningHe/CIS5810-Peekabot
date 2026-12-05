# Peekabot demo commissioning plan

## Scope and ownership

Freeze new algorithm/model work. The active demo uses a prepared external scene
package, one live webcam, identity-gated ground-plane tracking, spatial belief,
visibility-weighted viewpoint selection, and simulated or operator-executed
recovery. A simulated pose is never a measured physical camera pose.

- Scene/backend chat: own scene import, metric alignment, occupancy, initial pose
  and post-movement validation. Do not duplicate reconstruction in the live UI.
- UI chat: own Studio modules, exact-frame enrollment, overlays, plan status and
  acknowledgement. Keep raw preview separate from analyzed evidence.
- Stabilization: bounded search policy, candidate freshness/deadline guards,
  cross-repo evidence contract and regression gates.
- Freeze compatible revisions before hardware commissioning. Do not merge both
  repos independently and assume compatibility.

## Gates in dependency order

| Gate | Required evidence |
|---|---|
| G1 Import | Real scene ZIP accepted, malformed package rejected, scene/frame IDs consistent, measured metric scale and floor alignment checked. Render estimated geometry as estimated. |
| G2 World pose | Initial camera intrinsics and pose established from known placement or measurements. Independent landmarks validate expected projection; camera movement invalidates prior pose. No hidden PnP requirement for the controlled demo. |
| G3 Tracking | Explicit enrollment, identity-approved current frame exported, footpoint proxy enabled only when appropriate; compare world positions against measured landmarks. |
| G4 Search | Short trajectory forecast limited to 1.5 s; longer uncertain search window provisionally 5 s. No invented observations. Reject stale, zero-benefit or deadline-infeasible candidates. |
| G5 Motion | Follow selected path in simulation or by human moving camera. Never label simulation as actual viewpoint evidence. Independently validate the actual new pose before accepting measurements. |
| G6 Closure | Reacquire the enrolled target from the new physical view, update belief, measure uncertainty and record rejection reasons. Explicit failure when no useful candidate or pose cannot be validated. |
| G7 Regression | Both Python suites, Studio unit/browser tests, real cross-repo evidence contract, fresh MPS video replay and hardware run. |
| G8 Evaluation | Matched stationary-camera baseline vs active recovery; short, long, reversal, distractor and blocked-view cases. Report correct reacquisition, latency, false identity, spatial error, uncertainty coverage, travel and failure count. |

## Stabilization policy

Atlas retains the old 1.5 s default for other callers; the Peekabot Atlas worker
opts into 5 s bounded search and 1.5 s short trajectory. Search-only belief is
still a constant-velocity Gaussian extrapolation, not calibrated long-horizon
motion prediction. Candidate score is a visibility-based utility proxy, not
entropy reduction. Actual camera motion, floor geometry, map completeness and
uncertainty parameters require independent validation.

## Cross-repo regression

The companion Atlas stabilization branch must be installed with Peekabot in an
isolated test environment. Record both git SHAs. After merging/rebasing, record
the new compatible pair rather than blindly using branch HEADs.

```sh
git -C /path/to/Robotics rev-parse HEAD
git -C /path/to/CIS5810-Peekabot rev-parse HEAD
python -m pip install -e /path/to/Robotics/Atlas
python -c 'from atlas.perception.evidence_runtime import EvidenceSession; import cv2'
python -m pytest -ra tests/integration/test_atlas_contract.py
node validation/studio-unit.mjs
```

The cross-repo smoke uses synthetic identity-approved inputs through the real
Peekabot exporter and Atlas consumer. It does not establish real-world accuracy
or closed-loop physical recovery. Run both full regression suites separately.
Studio browser CI uses mocked APIs and cannot certify scene import or cameras.

## Remaining risks

A blocked camera-driver read deliberately holds exclusive capture ownership;
do not release the handle concurrently. For bounded hardware recovery, use
an isolated capture process or a verified backend timeout; test unplug/stall
and restart on the Mac. Do not merely add a join timeout and release the same
handle from another thread.

Do not tune search horizon, Gaussian process noise, map clearance or detection
probabilities to a single successful clip. Record failures. Dynamic obstacle
handling and autonomous hardware actuation are out of scope for this demo.
