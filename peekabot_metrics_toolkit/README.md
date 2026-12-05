# Peekabot baseline recording and metrics

> Offline evaluation and native recorder. For the current live imported-scene demo see the [main README](../README.md). The metrics recorder uses its own native pipeline; stop Studio before opening the same camera. Browser floor/depth references below describe earlier research workflows.

This toolkit launches your **existing native video pipeline**, saves the exact raw frames that it processes, helps you review independent ground truth, and maintains trial/group CSV reports. It does not change detection, identity verification, motion prediction or planning algorithms. It does add recording overhead, so use the same instrumentation for every comparison.

## Quick start

The recorder uses the native pipeline, not a running browser session. Stop the
browser camera before recording. For the current feature set, clone:

```sh
git clone --branch feature/iteration3 https://github.com/XinningHe/CIS5810-Peekabot.git
```

```sh
cd CIS5810-Peekabot
```

Use `feature/iteration2` for motion-only development or
`feature/identity-motion-recovery` for the original integrated baseline. Neither
iteration is merged into `main`. `--motion-policy` selects the fit on iteration
branches; `--policy` is a report label.

Use Python 3.11 with OpenCV, torch, torchreid, and the repository's detector/identity
extras. Follow the [repository setup and model instructions](../README.md#run-it)
to create `.venv-runtime` and download the OSNet checkpoint. Do not copy another
person's virtual environment. Scoring, forecasts, and reports can also run
with Python 3.10+ and **only the standard library**, directly from this script.

After `pip install -e .` in your chosen environment, the same CLI is available
as `peekabot-metrics`; `python -m peekabot_metrics_toolkit` also works. Recording
still requires the real native runtime and local model files. No model weights,
raw footage, labels, or personal results are shipped in this package.

From the repo root:

```bash
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py record \
  --condition short_occlusion \
  --camera 0 \
  --checkpoint .venv-runtime/models/osnet_x0_25_msmt17.pth \
  --stationary-camera
```

The default scene is `configs/recovery_demo.json`; override `--scene` for your scene. Defaults preserve both existing baseline YAML configs. Detector weights must already be downloaded at the configured local path (usually repo-root `yolo11n.pt`). CPU is the default; change it explicitly with `--device` if appropriate. The script hashes detector and identity weights before recording. It never fetches or trains a model.
If `yolo11n.pt` is not present, download it once through the installed vendor
library **before** recording, from the repository root:

```sh
.venv-runtime/bin/python -c "from ultralytics import YOLO; YOLO('yolo11n.pt')"
```

This one-time setup may download weights. The recorder itself never does.
Stop the browser's real pipeline/native camera client before starting it.

Click the selected person **once**. Keep that target for the entire trial. Existing native controls remain: `m` moving, `s` stationary, space waypoint arrival, `q` finish. Each launch creates a fresh timestamped folder and prints its path. Use one designed occlusion/recovery per trial; record a fresh trial for another loss or target reselection.

Then replace `TRIAL_FOLDER` below with the printed folder name:

```bash
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py annotate \
  baseline_runs/TRIAL_FOLDER --annotator your-name

.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py score \
  baseline_runs/TRIAL_FOLDER

.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py summary \
  --root baseline_runs
```

## Is this the best recording method?

For this milestone, synchronized **raw processed frames + system events + independently reviewed labels** is the useful foundation. A screen recording alone cannot reliably separate system decisions from actual target presence or recover capture timing. You can additionally screen-record the map/browser to demonstrate UI behavior.

The clean-frame copy happens before the native capture timestamp is assigned;
its `raw_copy_ns` is recorded separately and is not included in acquisition-to-overlay
latency. That latency is not total sensor/recording/display latency.

This recorder saves the frames the pipeline actually consumed; it does not independently acquire every webcam sensor frame. It cannot measure sensor-level dropped frames. It does not measure the exact display presentation time. For later performance work, capture at acquisition in a dedicated process and log all queues/drop counters; that is a separate implementation change.

Start with a 10-second practice recording. Open both AVI files, verify that target selection and logs look right, and rehearse labeling before recording all trials. A manual camera/review-window check on your Mac is still required. The repo validation includes the actual native loop with synthetic perception and real AVI codecs; GUI display calls are mocked, and no physical recording/recognition accuracy is claimed.

## What is saved per trial?

| File | Purpose |
|---|---|
| `raw.avi` | Clean, pre-overlay processed frames (MJPEG); not lossless sensor data |
| `overlay.avi` | Existing native runtime's annotated output |
| `system.jsonl` | Existing system event schema, identity evidence, predictions and states |
| `frames.jsonl` | Raw-frame index, host/media timestamps, raw-copy and raw-write overhead |
| `manifest.json` | Condition, policy, exact code revision, dirty state, config/weight hashes and run outcome |
| `tracked_changes.patch` | Tracked local changes relative to HEAD |
| copied scene/config files | Settings used for the recording |
| `labels.json` | Independent human review; never loaded by the runtime |
| `metrics.json`, `metrics.csv` | Recomputed per-trial measurements |
| `frames.csv` | Joined per-frame system evidence and human labels |

The tool records hashes of untracked source/config files but does not archive their contents. Freeze/commit or separately archive your complete source before formal experiments. Do not treat a commit SHA alone as a complete snapshot of a dirty checkout.

`summary` writes `reports/trials.csv`, `reports/summary.csv` and `reports/unreadable_trials.json`. It recomputes from source logs/labels rather than trusting potentially stale saved metric files. Groups are separated by policy, condition, commit and a fingerprint of tracked changes, source/config/model hashes, instrumentation, Python/package/platform versions, device override, headless mode, stationarity declaration and webcam/video source mode. Camera indices are distinguished; different source-video hashes are retained in each manifest but do not automatically split repeated clips of the same declared condition. Unknown reviews and unreadable trials remain explicit in the inventory/reports.

## Frame-review controls

The reviewer shows clean raw imagery, the **system candidate in yellow**, and any independent target box you draw in blue. Judge the selected person from their appearance, not from the candidate ID or system's claim.

| Key/action | Meaning |
|---|---|
| `s` | Evaluation start, after initial enrollment/settling |
| `e` | Evaluation end |
| `1` | Selected target is visible/localizable |
| `0` | Selected target absent from view or fully occluded |
| `u` | Unreviewed/uncertain; prevents finalized scoring where required |
| `c` | Current MATCH+TRACK confirmation is the correct selected person |
| `w` | Current MATCH+TRACK confirmation is wrong |
| `l` | First true loss/occlusion frame; also labels it absent |
| `r` | First target-visible-again frame; also labels it visible |
| `x` | Target never returned during this trial; clears reappearance marker |
| `a` / `d` | Previous/next frame |
| `p` / `n` | Previous/next sampling step |
| `b`, then `f` | Mark range start; after inspecting the segment, fill it using current visibility/identity judgement |
| Drag a rectangle | Independent target bounding box for forecast-error measurement |
| Enter | Validate and finalize the review |
| `q` | Save unfinished review and exit |

Range filling copies the current visibility and confirmation judgement, but **never copies a box across frames**. Only use it for a segment you have inspected and know has the same truth. The system may have no confirmation on some frames; those are marked `none`. Partial visibility counts as visible if you can independently identify/localize the target. Detection failure is not the same as target absence.

On Enter, missing required labels are reported and the tool jumps to the first unreviewed required frame where possible. All labels autosave after keyboard actions. If you close unexpectedly, resume the same command and inspect saved work before finalizing.

Default review samples every frame. `--step 5` reduces the coverage sample density, but **every system confirmation after loss is still required**. This avoids optimistic recovery times/false-match counts caused by reviewing only sparse frames. Reports explicitly label coverage as sample-frame coverage, not a time-weighted visibility metric.

The script supports a single designed loss interval. If the target disappears again after first reappearance, end the evaluation before that next loss or record it as a new trial. A review can be complete even when no target is recovered; zero recovery and no wrong confirmations are legitimate results.

## Measurements and interpretation

| Metric | Exact meaning |
|---|---|
| `correct_recovery` | At least one independently correct current MATCH+TRACK after annotated first reappearance |
| `loss_to_confirmation_s` | First correct confirmation minus first true disappearance |
| `visible_to_confirmation_s` | First correct confirmation minus first visible-again frame |
| `recovery_at_5s` / `10s` / `20s` / `30s` | Correct confirmation within that deadline after disappearance |
| `wrong_confirmation_after_loss` | Any independently wrong MATCH+TRACK after loss, even if later corrected |
| `visible_sample_coverage` | Correctly confirmed visible sample frames / reviewed visible sample frames |
| `false_present_sample_rate` | Confirmed absent-target sample frames / reviewed absent-target sample frames |
| `prediction_availability` | Non-null predictions during first 1.5 s of the annotated hidden interval / all processed frames in that interval |
| `prediction_camera_declared_stationary_fraction` | Fraction of those frames explicitly declared stationary |
| `prediction_zero_velocity_fraction` | Fraction of available hidden predictions with near-zero velocity (speed <1e-9 px/s); diagnostic, not automatically an error |
| `acquisition_to_overlay_log_p50/p95_ms` | Capture timestamp to overlay log event, including earlier instrumentation overhead; not photon-to-display latency |
| `processed_fps` | Processed frame intervals per capture/media second; source replay FPS is not replay processing throughput |

The scorer requires **both current identity MATCH and supervisor TRACK** to count confirmation. A stale TRACK state without current matching evidence does not count. Identity correctness is manually judged; an internal tracker ID alone is never ground truth. `loss_registered_by_supervisor` separately reports whether the supervisor left TRACK during the hidden interval.

Recovery deadlines are right-censored: a trial stopped after 6 seconds without recovery is a measurable failure at 5 seconds, but unknown at 10/20/30 seconds. Continue failed/no-return trials for at least 30 seconds after loss to evaluate every deadline. Continuous-visibility trials have no recovery denominator. Group CSVs show evaluable counts, censored/not-applicable counts, and Wilson 95% intervals. Recovery-time medians/p90 are explicitly success-only and must be read with recovery/failure counts.

For aborted runtime trials, the manifest records `failed` or `interrupted`; preserve and inspect these instead of deleting inconvenient results. If a technical failure invalidates a comparison, report it separately and state your exclusion rule before rerunning. Do not simply relabel it a normal successful run.

Actual physical travel, map-region containment, plan validity and sensor drops are **not measured** by this passive recorder. Travel/drops remain null rather than guessed. Add separate geometry/physical annotations when evaluating the active planner. A ground-truth review does not establish hidden trajectories from an occluded camera image.

## Prediction-error experiment

Use a separate `continuous` trial where the target stays visible and the camera is stationary. Mark the whole interval visible, and draw independent target boxes at the desired future evaluation frames. For reliable eligibility, label every intermediate frame visible, even if only drawing boxes on selected frames.

```bash
.venv-runtime/bin/python peekabot_metrics_toolkit/peekabot_metrics.py forecast \
  baseline_runs/TRIAL_FOLDER --horizons 0.5 1.0
```

This freezes each recorded anchor position/velocity, extrapolates to the closest frame near the requested horizon (default tolerance 0.1 s), and compares against the independent future box centre. It also compares **hold last position**. Future observations never enter the anchor forecast. A finalized **continuous** review is required, with valid boxes; unfinished or malformed reviews are rejected. Every intermediate frame must be labelled visible and declared stationary. It writes `forecast_pairs.csv` and `forecast_summary.csv`.

Iteration 2 adds FDE (endpoint error), ADE (mean error over independently boxed
future samples), corresponding hold-last errors, labeled-point counts and eligible
pair fraction. Both methods use identical anchors/endpoints. Eligibility is counted
before checking prediction availability. Actual evaluated horizon plus anchor
missing time must remain within 1.5 s. Compare paired rows on `anchor_frame`,
`target_frame` and requested horizon across policies; different coverage must not
silently change the comparison set. ADE uses labeled samples, not an inferred
continuous ground-truth trajectory.

This is a synthetic-withholding diagnostic of the current constant-velocity predictor. It does not rerun the whole pipeline with actual missing frames, does not prove real hidden-motion accuracy, and is not a LaSOT/CVPR benchmark score. Diagonal-normalized centre error is a custom diagnostic, not the standard normalized-precision curve. Forecast pairs from one clip are correlated; do not treat each pair as an independent experimental trial.

## Iteration 3 floor-range evaluation

`scene-score` evaluates manual calibrated floor measurements from the **browser**
log against separate held-out tape labels. The native recorder above remains
pixel-only; it does not collect browser calibration. Follow the
[calibration, label schema and exact command](../docs/recovery/ITERATIONS.md#score-the-held-out-obstacle-range).
Outputs are per-measurement signed/absolute range and optional base-width errors,
plus counts/MAE/RMSE in metres. No valid calibration means no measurement to score.
Repeated IDs, label/episode/calibration mismatches and obvious calibration-point
reuse are rejected. Labels must declare an independent source; the program
cannot establish that a human's measurement was independent. These scores do not
establish hidden-person depth, obstacle height, physical travel or confidence calibration.

## Initial recording protocol

Record three repeats for each condition: `continuous`, `short_occlusion`, `long_occlusion`, `reversal`, `distractor_absence`. Keep camera, scene, lighting, target and configurations consistent. For `continuous`, omit loss/reappearance markers; set evaluation start/end. For no-return distractor trials, mark `l`, then `x`, and keep recording for the declared deadline.

`--policy` names a report group only. Iteration 2 adds actual algorithm selection
with `--motion-policy baseline` or `--motion-policy gap_tolerant` (default).
Use distinct report labels and preserve matching source/enrollment/labels.

Useful durations: a few seconds of stable visible tracking before each loss, the designed occlusion, and a few seconds after successful return. Do not change thresholds between baseline repeats. Use a distinct `--policy` name after implementing a new method. Replay can compare passive perception, while camera-action benefits require fresh matched live trials.

For fixed source-video replay, replace `--camera 0` with `--video /absolute/path/to/clip.mp4`. The existing runtime requires constant frame rate. Use `--select-frame N --select-track-id ID` for repeatable enrollment; these refer to the new runtime's detections, not independently correct ground truth.

## Validation provided

Run the included tests with:

```bash
python3 -m unittest discover -s peekabot_metrics_toolkit/tests -v
```

The original toolkit had 26 standard-library tests and one optional native/codec
integration test. Iterations add horizon/coverage regressions and scene-scoring cases.
Current iteration checks are recorded in [ITERATIONS.md](../docs/recovery/ITERATIONS.md).
They cover replay clocks, current evidence versus stale TRACK, recovery/return
and false confirmations, censoring, incomplete/sampled/second-loss review,
forecast validation, missing enrollment, blank logs, environment/settings fingerprints, import-path
restoration, and recording cleanup. The codec integration runs the checked-in
native loop with explicit synthetic perception and real OpenCV AVI encoding,
decoding, raw/overlay separation, annotation key handling, scoring, forecasting,
and grouped CSV generation. It is skipped when video dependencies are missing.

The toolkit tests are also collected by the repository's normal `python -m pytest`.
The installed console/module entry points and a built wheel are checked outside
the source checkout; scientific packages are not needed for score/summary.

These are synthetic correctness/integration tests. The actual Mac webcam,
encoder/device combination, visible review window and manual target labels still
need a **10-second practice recording before baseline collection**. No real
tracking results are included or claimed. The reviewer currently shows system
candidates as an aid, so it is **not blinded**; independent labels mean your
manual judgement/drawn boxes, never copied from the system's decisions.

## Repository integration notes

- `baseline_runs/` and `baseline_reports/` are ignored by Git and Docker. Keep
  alternative output roots out of source control too; raw footage is not code.
- The recorder does not train or modify algorithms. It calls the current branch
  native client, not the browser worker; no server is needed. Iteration 2 changes
  the default motion fit while preserving selectable baseline behavior.
- Runtime initialization/cleanup failures remain failed trials. Generated
  recordings and human labels must not be silently treated as successful runs.
- A trial without exactly one target enrollment is unscored, not a valid failed
  recovery baseline.
- A second annotated disappearance after reappearance requires a new trial or
  an earlier evaluation end; it is rejected instead of biasing first-loss metrics.
- Configuration and model hashes are provenance, not evidence of calibrated
  thresholds, real identity correctness, hidden trajectories, or physical travel.
