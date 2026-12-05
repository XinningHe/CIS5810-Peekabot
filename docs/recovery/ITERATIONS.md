# Iterations: motion prediction, surface depth and optional floor measurements

| Version | Branch | Scope |
| --- | --- | --- |
| Baseline | `feature/identity-motion-recovery` at `0efafd1` | Identity-aware tracking/recovery and native metrics |
| Iteration 2 | `feature/iteration2` | Short-gap fitting, future overlays and paired forecast metrics |
| Iteration 3 | `feature/iteration3` | Iteration 2 plus surface depth; optional floor calibration and scene scoring |

Both iteration branches are published. Neither has been merged into `main`.
Development branch labels do not establish measured performance gains. For the
midterm, identify changes relative to the submitted proposal, which already
included tracking trails, a state machine, a supplied-map planner and a REST UI.

## Objectives and implementation

| Module | Why it exists | Integration gate |
| --- | --- | --- |
| 2.1: motion fitting | Use sparse identity-approved observations across short gaps; reset on binding changes | Predictor through shared bridge and native/browser callers |
| 2.2: overlays and metrics | Make future forecasts inspectable and compare with hold-last on matched points | JavaScript, Chromium, native codecs and scoring |
| 3.1: calibrated floor geometry | Measure manual base contact in metres without inventing depth | Known geometry and guarded HTTP session |
| 3.2: floor UI | Collect measured correspondences and show conditional regions separately from planner | Chromium calibration/base-marking/movement invalidation |
| 3.3: independent scene scoring | Compare estimates with held-out tape truth | CLI and actual session-log join |

Each module was connected and tested before work moved to the next. Source,
model and environment requirements are in [Setup](IDENTITY_MOTION_STARTUP.md);
reported counts and physical limits are in [Validation](VALIDATION.md).

Surface distance is the primary iteration 3 experiment; see [depth setup](DEPTH.md).
Measured-floor controls are optional, closed by default under **Advanced / experimental
floor geometry**. Neither feature replaces supplied planner coordinates.

## Run either iteration

Stop the old server before switching branches. Choose `git switch feature/iteration2`
for motion comparisons or `git switch feature/iteration3` for floor measurements.
From a configured checkout:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. [The user guide](USER_GUIDE.md) covers enrollment,
stationarity, calibration, controls and physical guidance.

## Compare motion methods

| Fit | Accepted history | Constraints |
| --- | --- | --- |
| `baseline` | Up to 0.5 seconds | Consecutive frame IDs |
| `gap_tolerant` (default) | Up to 1 second | Timestamp gaps ≤0.3 seconds |

Both need three samples spanning at least 0.05 seconds to fit velocity; otherwise
they hold position. Green trails are observations. Blue constant-velocity forecasts
use +0.25/+0.5/+1 seconds only where missing time plus offset remains ≤1.5 seconds.
The magenta search circle is heuristic, not a calibrated confidence interval.
Longer fitting can lag turns; improvement must be measured. Predictions never
enter observation history, confirm identity or replace the supplied planner target.

`--motion-policy` selects the algorithm. `--policy` only labels a report group.
For a recorded constant-frame-rate clip, run each command separately:

```sh
.venv-runtime/bin/python -m peekabot_metrics_toolkit record --condition continuous --video recordings/continuous.mp4 --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --stationary-camera --motion-policy baseline --policy baseline
```

```sh
.venv-runtime/bin/python -m peekabot_metrics_toolkit record --condition continuous --video recordings/continuous.mp4 --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth --stationary-camera --motion-policy gap_tolerant --policy iteration2
```

Use the same target and evaluation interval. For headless enrollment, first
identify a valid frame/track for each run; IDs are not ground truth. Review each
trial with `annotate`, then run `score` and `forecast` as described in the
[toolkit guide](../../peekabot_metrics_toolkit/README.md). Copying labels requires
checking frame alignment, enrollment and all run-specific confirmation judgments.

Forecast outputs add endpoint error (FDE), mean error over independently boxed
future samples (ADE), hold-last errors and eligible coverage. Both methods use
identical future points; compare common anchor/target/horizon rows across runs.
Report coverage separately rather than comparing means from different subsets.
The untouched old metrics script still works with the branch default but cannot
select an algorithm. Native pixel metrics on iteration 3 evaluate the same motion
method as iteration 2; they do not measure the added floor geometry.

## Calibrate and test scene measurements

1. Fix the camera and declare stationarity. Collect 4–32 floor correspondences,
   spread laterally and in depth, with at least four hull corners enclosing the test area.
2. Enter measured X/Y metres and the camera ground origin in that same frame.
   No metric estimate is available before calibration. Height alone and a straight
   line of distance samples are not supported calibration inputs.
3. Mark an obstacle floor-contact point or two base endpoints. Save a unique ID.
   Output is horizontal floor range and optional base width, not height or slant range.
4. Test a held-out obstacle independently measured at, for example, 1 m. Its tape
   answer belongs only in the scoring labels, not in fitting the calibration.

The feet proxy uses bbox bottom only with an explicit feet-visible declaration.
Its expiring heuristic region can intersect a behind-base shadow under a separate
operator assumption. Any minimum range is conditional, not proof that the person
is there. Out-of-domain or degenerate geometry is unavailable. Camera movement,
source/dimension changes and restart invalidate calibration. Neither calibrated
floor output nor pixel forecasts change the supplied recovery map or target.

## Score the held-out obstacle range

The old native recorder still collects pixel metrics on either branch. It does
not run browser floor calibration. For metric scene evaluation, download the
browser system JSONL after saving a base measurement. Put independent tape
truth in another file, e.g. `episodes/trial-01.scene-truth.json`:

```json
{
  "schema": "peekabot-scene-truth/1",
  "episode_id": "COPY_EPISODE_UUID_FROM_LOG_OR_UI",
  "annotator": "your-name",
  "independent_source": "Held-out tape measurement from camera ground origin to nearest marked base",
  "measurements": [{
    "measurement_id": "obstacle-trial-01",
    "calibration_id": "COPY_CALIBRATION_UUID_FROM_UI",
    "horizontal_range_m": 1.0
  }]
}
```

The 1.0 above is an example independent answer, never a runtime input. Use the
actual tape value and matching IDs. Optionally add `base_width_m` when you
marked two endpoints and measured that same width independently.

```sh
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py scene-score episodes/trial-01.system.jsonl --labels episodes/trial-01.scene-truth.json --output baseline_reports/trial-01-range.csv
```

Outputs: signed/absolute range and width errors per measurement, plus
`trial-01-range.summary.json` with counts, MAE and RMSE in metres. Repeated IDs,
missing/mismatched labels, unavailable measurements and obvious calibration-point
reuse are refused. A false overlap flag does not prove independence: use other
floor points for calibration and keep the obstacle tape measurement held out.
Repeated clicks on the same obstacle are not independent trials. This scorer
does not measure a hidden person's true range, obstacle height or route execution.


See [Validation](VALIDATION.md) for synthetic checks, the limited hardware smoke,
and remaining real identity, geometry, recovery, browser and Docker evaluation.
