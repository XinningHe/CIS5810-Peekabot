# Debugging

Reproduce a failure with the same recording, configuration, weights, and selection.
Inspect the event log before changing thresholds. Work across boundaries in order:
capture → detector → tracker → identity → motion/supervisor → planner → UI.

| Symptom | Inspect | Next step |
| --- | --- | --- |
| Server will not start | Traceback, selected interpreter, port 8000 | Install the appropriate extras; stop the old server or use another port |
| Camera fails | macOS camera access, index, competing clients | Allow the host application; use one acquisition client |
| MPS NMS error | Device setting and torchvision build | Use CPU for the documented baseline |
| State stays IDLE | Successful enrollment and selected UID | Click a current observed person; detection alone does not select |
| VERIFY never completes | Current identity reason/scores, capture age, confirmation gaps | Determine whether evidence is stale, ambiguous, low quality, or mismatched |
| New track ID does not update motion | Candidate ID, bound ID, pending rebinding | Wait for verifier-approved rebinding; do not substitute ID equality for identity |
| Predictions absent or stationary | Stationarity declaration, accepted history, frame continuity | Both fits need three samples spanning 0.05 s. Baseline uses consecutive frames over 0.5 s; short-gap uses 1 s with gaps ≤0.3 s. Total prediction lifetime is 1.5 s |
| STALE/ERROR inference | Capture and completion timestamps | Treat as unavailable; the watchdog handles silence without inventing observations |
| Wrong person confirmed | Reference crop, competing scores, independent labels | Preserve the failure and tune on separate development footage |
| HTTP 409 | Latest epoch, run ID, frame token, plan ID/index | Refresh state and issue a fresh action; do not replay old evidence under a new epoch |
| No route | Candidate rejection reasons, units, clearance, map bounds, budget | Inspect occupied/outside, occluded, unreachable, and over-budget candidates |
| Route remains but guidance is disabled | Supervisor state and source lifecycle | Only MOVE permits guidance; VERIFY, timeout, stop/error/EOF disable it |
| Map camera differs from hardware | Supplied pose and arrival acknowledgments | Pose is manual; no visual localization runs |
| Browser image appears old | Frame token/age and worker status | Check source progress; polling cannot create fresh evidence |
| Metrics cannot finalize | Enrollment count, evaluation interval, missing labels | Review required frames; use one designed loss and one target enrollment |

Keep pixels and metres separate. Fixing a video prediction cannot correct an
incorrect supplied map target.

| Spatial symptom | Inspect | Next step |
| --- | --- | --- |
| Metric floor output absent | Calibration, stationarity, current source and image size | Enter measured non-collinear floor points; recalibrate after camera changes |
| Person floor region absent | Feet assumption, last accepted foot point, calibrated hull, expiry | A proxy outside the footprint or an expired estimate is unavailable |
| Scene scoring rejected | Episode/calibration/measurement IDs, duplicate IDs, control-point overlap | Use unique measurements and independent held-out tape labels |

## Design decisions relevant to failures

- **Public supervisor interface:** the controller calls lifecycle methods rather
  than editing timers or counters. Replanning preserves the original loss deadline.
- **Planning completion time:** a successful route is checked again when planning
  finishes; an expired result cannot enable movement.
- **Command guards:** epochs, run IDs, and route versions prevent delayed actions
  from affecting another selection or waypoint.
- **Unknown evidence:** failed/stale inference advances the watchdog. Valid but
  missing, rejected, or ambiguous target evidence is unconfirmed.
- **Identity and motion gates:** MATCH supports supervisor confirmation; motion
  samples additionally require the approved tracker binding.
- **Independent outcomes:** system states are decisions. Frame-level human labels
  establish correctness for metrics; arriving at a waypoint does not prove recovery.

Startup commands are in [Setup](IDENTITY_MOTION_STARTUP.md), request fields in
[API](API.md), and check scope in [Validation](VALIDATION.md).
