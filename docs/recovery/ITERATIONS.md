# Iteration 2 and 3 objectives

Baseline: `0efafd1` on `feature/identity-motion-recovery`. That branch stays unchanged.
Work proceeds in order; each module must pass tests through its real caller
before the next module starts. Commits are local; no push is requested.

## Iteration 2 — make motion prediction usable

Branch: `feature/iteration2`.

**Objective:** handle short gaps between identity-approved observations and show
what the predictor expects next. A changing state is not evidence that a forecast
is accurate. We will measure error rather than assume improvement.

| Gate | Change | Integration check |
| --- | --- | --- |
| 2.1 | Timestamp-bounded motion fit, explicit reasons, observed trail, finite-horizon future positions | Existing motion bridge, native codec recorder and browser session tests |
| 2.2 | Draw trail/forecast in browser and native overlay; add matched-anchor trajectory metrics | JavaScript + real browser, native recording, old scoring commands |

Baseline predictor remains selectable in Python; iteration 2 uses the new policy
through the shared bridge. Identity approvals, map target and planner are unchanged.
Predictions never enter observation history or confirm identity. Forecasts expire
1.5 seconds after the last accepted observation, including their future offsets.

## Iteration 3 — calibrated floor measurements

Branch: `feature/iteration3`, based on completed iteration 2.

**Objective:** estimate horizontal floor range to a manually marked obstacle base,
then show conditional possible regions during loss. The current detector detects
people, not obstacles. This is manual scene measurement, not autonomous scene reconstruction.

| Gate | Change | Integration check |
| --- | --- | --- |
| 3.1 | Validated planar calibration and source-scoped spatial observations, connected to the live session/API | Synthetic known geometry and guarded HTTP pipeline |
| 3.2 | Calibration/base-point UI, separate floor view, expiring heuristic uncertainty | Browser interaction and no-calibration tests |
| 3.3 | Independent held-out distance scoring | Separate labels, CLI tests and old metrics compatibility |

No metric estimate before valid calibration. Four or more measured floor
correspondences and the camera's ground position in that coordinate frame are
required. Invalidate calibration on camera movement, restart or image-size change.
Never project a person's image center as a floor point or change the supplied
recovery map/target. A floor-contact proxy requires an explicit feet-visible assumption.

The independent tape value (e.g. 1 m) belongs only in scoring labels. It must not
be an input used to make the predicted answer equal 1 m. Disappearance alone
does not prove the person is behind the obstacle. Any behind-obstacle region or
minimum range is conditional on the marked geometry and stated occlusion assumption.
Heuristic uncertainty is not a calibrated 95% confidence interval.

## Comparison protocol

Use the existing record/annotate/score/forecast commands on each branch with
`--policy iteration1`, `--policy iteration2`, or `--policy iteration3`. Reuse the
same recorded source and independently reviewed labels after checking frame alignment.
Never compare different anchors silently; report eligible coverage and error
against hold-last on the same endpoints. Map range needs a separate held-out
label file; the old image metrics cannot establish metric scene accuracy.

## Gate results

2.1 integrated: 21 tests passed, 1 opt-in browser test skipped. The real native
recorder/codec integration, browser session and motion bridge exercised the
additive contract. Gap-tolerant fit is experimental; baseline remains selectable.

2.2 adds actual `--motion-policy` selection (the older `--policy` is only a
report label), observed trails, expiring forecasts and matched-point ADE/FDE.
The longer fit may lag reversals; improvement must be measured, not assumed.

## Run iteration 2

Start the same browser server under `.venv-runtime`; restart it after changing
branches. In Real model settings choose the short-gap or baseline fit. Green
segments are observed samples; blue forecasts are constant velocity at +0.25,
+0.5 and +1 seconds where the total 1.5-second horizon permits them. The magenta
circle is a heuristic search area, not a calibrated probability interval.

The native CLI and metrics recorder accept `--motion-policy baseline` or
`--motion-policy gap_tolerant`. The recorder's `--policy` is only a report label.
For matched source replay use the same video, enrollment frame/ID and reviewed
interval, e.g. append `--motion-policy gap_tolerant --policy iteration2` to the
existing record command. For the untouched old metrics script use the branch
default and `--policy iteration2`; that script cannot select an algorithm.

The existing forecast command still writes old columns and adds ADE/FDE and
hold-last ADE/FDE on the same labeled future points. Coverage counts independent
eligible future endpoints, including anchors without a prediction. Compare
policies by joining `anchor_frame`, `target_frame` and requested horizon in
`forecast_pairs.csv`, not by comparing means on different sets of anchors.

2.2 integrated: full suite 191 passed (1 browser opt-in skipped); real Chromium
passed separately. The untouched metrics script from `0efafd1` also completed
record/review/score/forecast with the current native loop and real codecs using
explicit synthetic perception. No physical accuracy improvement is claimed.

Adversarial review fixes: lock the active policy control and show the actual
policy; reject offline endpoints beyond the model's total 1.5-second lifetime.
The policy survives Clear. Regression gate: 37 tests passed, one browser opt-in
skipped; JavaScript checks passed. No recordings, caches or runtime artifacts are committed.

## Iteration 3 measurement protocol

The user has no measured calibration yet. Metric estimates must therefore
start unavailable. Calibration uses floor correspondences measured relative to
an explicitly supplied camera ground origin. Obstacle marking identifies a
floor-contact point (or the two floor-contact endpoints of its visible width).
It is not an automatic obstacle detector or a 3D size measurement.

For the 1 m test: calibrate using other measured points, mark the held-out
obstacle base, then compare its estimated horizontal floor range with a
separate 1 m tape label. Do not enter the held-out 1 m answer into calibration.
A behind-obstacle zone is only a conditional wedge beyond marked endpoints;
absence alone does not establish occupancy or a lower bound on a person's range.

3.1 integrated: 18 geometry/API/documentation tests passed, one browser opt-in
skipped. Calibration is normalized projective floor mapping, restricted to its
measured hull. Camera movement/source/size changes invalidate it. A marked base
has horizontal range, not 3D camera range. Optional bbox-bottom regions and
behind-base intersections are expiring assumptions, never identity evidence.
No real calibration or held-out physical range accuracy has been established.

## Run iteration 3

Start the browser with the same command above. Declare **Camera stationary**,
then open **Calibrate and mark an obstacle**. Collect at least four floor points
in the video, spread across the floor. Each click adds `[image_x, image_y, null,
null]`; replace the nulls with measured floor X/Y metres. Enter the camera's
ground X/Y in the same frame and apply calibration. No example measurements
are supplied and no metric output is shown until this succeeds.

Choose **Mark obstacle base**, click one floor-contact point or two visible base
endpoints, enter a unique measurement ID and save. The separate floor view
shows horizontal range and optional base width. It does not measure height or
3D camera distance. Keep the tape-measured answer outside the runtime.

The optional feet proxy uses the last visible bounding-box bottom, not a person's
image center. It is approximate. Enabling the behind-base assumption allows an
expiring intersection of that heuristic motion region and the marked-base
shadow. A lower bound is explicitly conditional, never proof of occupancy.
Turn assumptions off if they do not apply. Camera movement/restart invalidates
calibration; collect new measurements after repositioning.

3.2 integrated: JavaScript guards passed; actual Chromium completed calibration,
held-out base marking, range display and movement invalidation with a synthetic
source. Geometry/API/docs gate: 20 passed, one opt-in browser test skipped.
These are wiring checks, not physical range or real identity accuracy results.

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

3.3 integrated: 52 metrics/session tests passed, one opt-in browser test skipped.
This includes an actual browser-API measurement log joined to separate truth,
and stdlib-only CLI scoring. A deliberately wrong 2 m estimate against a 1 m
label produces 1 m error. The untouched baseline script still completes native
record/review/score/forecast on iteration 3 using synthetic perception/real codecs.

## Final checks and branch use

| Branch | Check | Result |
| --- | --- | --- |
| `feature/iteration2` | Full Python suite | 192 passed, 1 opt-in browser skipped |
| `feature/iteration3` | Full Python suite after adversarial fixes | 214 passed, 1 opt-in browser skipped |
| `feature/iteration3` | Actual Chromium + JavaScript guards | Passed; synthetic perception explicitly labeled |
| `feature/iteration3` | Physical webcam HTTP/JPEG/start/stop smoke | Three real 1920×1080 frames; detector OK, no enrollment or calibration |
| Both | Untouched baseline metrics compatibility | Passed record/review/score/forecast with synthetic perception and real codecs |

One upstream TestClient deprecation warning remains. Adversarial fixes reject
zero-area shadows, clear retracted/out-of-domain feet history, distinguish
unavailable geometry from disagreement, retain rejected UI drafts, and prevent
forecast evaluation from extending the 1.5-second lifetime. Lint and
`git diff --check` passed. README, API/reference/OpenAPI and startup guides were updated.

After stopping any server, select `git switch feature/iteration2` for the motion
experiment or `git switch feature/iteration3` for both iterations, then run:

```sh
.venv-runtime/bin/python -m uvicorn peekabot.web.app:app --host 127.0.0.1 --port 8000 --workers 1
```

Open http://localhost:8000. These are local branches with module/test/integration
commits; nothing was pushed. Metric output remains unavailable until measured
calibration. Still unvalidated: real selected-person webcam/recorded occlusion
recovery, held-out physical range accuracy, hidden-person position, physical
route execution, Docker runtime, and browser behavior with real enrolled people.
Synthetic browser controls pass; that does not establish those physical results.
