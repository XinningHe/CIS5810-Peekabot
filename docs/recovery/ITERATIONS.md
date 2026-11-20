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
| 3.2 | Calibration/base-point UI, separate floor view, expiring heuristic uncertainty, independent distance scoring | Browser interaction, no-calibration tests, old metrics compatibility |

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
