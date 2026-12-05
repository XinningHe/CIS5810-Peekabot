# Active perception consolidation

This branch is the integration baseline for the imported-scene Peekabot demo.
Both repositories use the branch name `feature/active-perception-consolidated`.
They remain separate repositories; install Atlas using the existing workstation
configuration. The previous `feature/active-perception-e2e` branches and main
are retained unchanged.

## Baseline snapshot (2026-12-05)

- Peekabot: `017a33991ca910f3b7e9e24c1941e9a05b2a70c6` — minimal imported-scene UI, external ZIP importer,
  independent native-resolution camera stream.
- Atlas: `2af6ef594d69f0fc95fab70b49317ea158746a93` — current perception runtime, conservative visibility
  optimization and existing geometry, belief, planner and simulator.

These are the first parents of the consolidation commits. Their executable
trees are intentionally unchanged. Only this consolidation record is added.
Historical divergent parents are included for ancestry, not to reintroduce
superseded implementations.

## Demo scope

Imported geometry is estimated, not a surveyed metric certification.
The live camera stream and analyzed evidence are distinct. The imported-scene
backend and UI are present; operator-confirmed camera pose, world-frame
identity-approved target estimation, uncertainty and viewpoint recovery still
require integration and physical validation. Do not describe a rendered scene
as proof of end-to-end recovery. Keep legacy workflows accessible but do not
make room scanning or marker calibration prerequisites for the demo UI.

## Release gate

Run the complete existing Python suites in both native environments and the
Peekabot frontend unit/browser tests. Import the real demo ZIP, start/stop the
camera, verify exact-frame identity evidence, then validate the proposed pose,
belief and trajectory contracts. No regression suite or hardware validation
is claimed by this ancestry-only consolidation.
Do not merge new feature work into main until the integrated demo passes.

## Peekabot branch resolutions

Already ancestral: main, colin/module2, docs/streamline-integration-guides,
feature/browser-pipeline-ui, feature/identity-motion-recovery, feature/iteration2,
feature/iteration3, feature/ui-floor-cleanup, fix/depth-static-measurement.

- colin/motion-prediction (`10be0ba161bf661dab4ae6a6951b1dd88a158965`): retain current baseline and
  gap-tolerant fit implementation; original motion tests are byte-identical.
  Do not restore the older standalone withheld-observation example or README.
  Its historical demonstration remains accessible at the source branch.
- feature/identity-verification (`1343c261458b0b484ed44eb76685f5888c429b53`): identity modules,
  configuration and all identity tests are already present. Retain current
  OSNet adapter, dependencies, updated documentation and target memory.
- feature/atlas-active-3d-perception (`741248346d53f63bd30b7d5f52d20b2b2fc2b36a`): do not restore
  obsolete CI dependency setup, installation guide or the older static-image
  benchmark using private model APIs. Use the existing workstation benchmark
  and native runtime documentation; the older probe is retained in history.
