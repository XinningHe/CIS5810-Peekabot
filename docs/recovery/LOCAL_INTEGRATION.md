# Integration provenance

| Component | Source |
| --- | --- |
| Detector, baseline tracker, supervisor | Repository main at `20ec7d6` |
| Identity verification | `feature/identity-verification` at `1343c261458b0b484ed44eb76685f5888c429b53` |
| Motion predictor | `colin/motion-prediction` at `10be0ba161bf661dab4ae6a6951b1dd88a158965` |
| Browser integration | Incorporated in `8c0531c` |
| Metrics toolkit integration | `0efafd1` |

Recovery geometry/planning and the standard-library demo were retained.
Integration added a public controller/replanning interface, identity and motion
bridges, native orchestration, shared episode logs, independent outcome sidecars,
and the FastAPI map service.

The identity backend resolves an explicitly requested CPU device before importing
torch, allowing injected-extractor tests without the full inference stack.
The original predictor was imported unchanged; iteration 2 retains it as
`baseline` and adds the selectable short-gap fit. TargetMemory retains its legacy methods
while accepting verified observations and approved rebinding.

The browser session reuses those modules with one worker, exact-frame enrollment,
and shared state/logging. It does not attach to a separately running native client.
The metrics recorder instruments the native client; it does not record a running
browser worker or change the perception/planning algorithms.

Use [Setup](IDENTITY_MOTION_STARTUP.md), [Architecture](ARCHITECTURE.md), and
[Validation](VALIDATION.md) for current operation. Older delivery manifests and
pre-commit inventories are not setup instructions.

## Iterations 2 and 3

Iteration 2 adds bounded short-gap fitting, future overlays and paired forecast
metrics. Iteration 3 adds measured floor calibration, guarded browser controls,
manual obstacle-base measurements and separate held-out range scoring. Neither
changes the supplied planner target or establishes real physical accuracy.
See [iteration workflow](ITERATIONS.md) and [validation](VALIDATION.md).
