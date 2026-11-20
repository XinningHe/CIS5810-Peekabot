# Peekabot M2 Identity Verification Technical Specification

**Status:** Baseline implemented; webcam evaluation and threshold calibration pending
**Contract version:** `m2-identity/0.1.0`
**Owner:** Identity verification developer
**Upstream producers:** M1A detector and M1B person tracker
**Downstream consumers:** selected-target memory, recovery supervisor, and demo UI

## 1. Purpose

M2 determines whether a currently observed person is the user-selected target. It uses body-appearance person re-identification (ReID), not a tracker ID alone, so the target can be recognized after occlusion, leaving and re-entering the frame, or receiving a new ByteTrack ID.

```text
RGB Frame + Person Tracks
        -> M2 Identity Verification
        -> IdentityFrameResult
        -> TargetMemory / Supervisor
```

The user enrolls a target by clicking a current person box. M2 extracts an appearance embedding from that person's image crop and builds a small reference gallery. On later frames, M2 compares current person embeddings with the gallery and returns one of three evidence states:

- `MATCH`: sufficient evidence supports that the selected target is present;
- `MISMATCH`: valid person evidence was evaluated but did not match the target;
- `UNKNOWN`: the available evidence is missing, invalid, low quality, stale, failed, or ambiguous.

M2 verifies continuity of the selected person. It does not determine a person's name, legal identity, or account identity, and it does not perform face recognition.

## 2. Confirmed product decisions

The initial implementation uses the following decisions:

1. Identity means selected-person body-appearance verification and reacquisition.
2. Enrollment begins when the user clicks a currently tracked person.
3. The primary development platform is the current Apple Silicon Mac (`arm64`).
4. Verification exposes `MATCH`, `MISMATCH`, and `UNKNOWN`, rather than only a boolean.
5. A returning target is automatically rebound to its new tracker ID after consecutive confirmation.
6. The reference gallery is updated conservatively and has a fixed maximum size.
7. Evaluate and calibrate with independently labeled project footage; the collection protocol below defines the baseline.

## 3. Scope

### 3.1 M2 owns

- Validating enrollment and verification inputs.
- Cropping person regions from the original RGB frame.
- Rejecting unusable or low-quality person crops.
- Loading and running a pretrained person-ReID embedding model.
- L2-normalizing appearance embeddings.
- Creating a stable `target_uid` for each selection episode.
- Maintaining the selected target's in-memory reference gallery.
- Comparing candidates with the gallery using cosine similarity.
- Ranking candidates and detecting ambiguous matches.
- Producing typed `MATCH`, `MISMATCH`, and `UNKNOWN` evidence.
- Supporting automatic reacquisition when ByteTrack assigns a new ID.
- Preventing unsafe reference-gallery drift.
- Identity-specific timing, status, errors, logging, and benchmarks.
- Providing a fake embedding backend for deterministic tests.

### 3.2 M2 does not own

- Person detection, detector confidence, NMS, or bounding-box generation.
- ByteTrack association, motion prediction, or tracker ID allocation.
- Treating a tracker ID as a permanent identity.
- Face detection, face recognition, names, biometrics-based authentication, or legal identity.
- State-machine transitions, movement planning, camera control, or route execution.
- Persisting reference images or embeddings across application restarts in the baseline.
- Training a new ReID model in the baseline.
- Silently updating the gallery from uncertain observations.

### 3.3 Core invariants

```text
Tracker identity is not person identity.

MATCH requires current-frame visual evidence.

Missing or unusable evidence is UNKNOWN, not MISMATCH.

Only consecutively confirmed evidence may rebind the selected target.

Low-confidence evidence never updates the reference gallery.
```

## 4. Pipeline placement and module boundaries

The project pipeline becomes:

```text
FramePacket.rgb
    -> M1A YOLO detector
    -> DetectionFrameResult
    -> M1B ByteTrack PersonTracker
    -> TrackObservation[]
    -> M2 IdentityVerifier
    -> IdentityFrameResult
    -> TargetMemory + Supervisor
    -> UI / recovery behavior
```

M1A remains detector-only. M1B continues to produce current-frame track observations. M2 consumes the original RGB frame plus those observations; it must not depend on Ultralytics vendor result objects.

`TargetMemory` owns the currently bound tracker ID and trajectory of verified observations. M2 owns the `target_uid`, reference embeddings, and identity evidence. The controller coordinates them.

## 5. Terminology

- **Selection episode:** the period beginning when the user clicks a target and ending when the target is cleared or replaced.
- **Target UID:** stable identifier for one selection episode. It does not change when ByteTrack changes IDs.
- **Track ID:** temporary integer assigned by ByteTrack.
- **Reference crop:** an RGB crop of the selected target accepted for enrollment or gallery update.
- **Embedding:** fixed-length floating-point appearance vector produced by the ReID backend.
- **Gallery:** bounded collection of accepted target embeddings.
- **Candidate:** one current-frame person track that can be evaluated against the gallery.
- **Reacquisition:** recognizing the target after the previously bound track is unavailable or has changed.
- **Rebinding:** updating `TargetMemory.track_id` after confirmed reacquisition.

## 6. Upstream input contracts

### 6.1 Frame input

M2 consumes the same original-orientation RGB frame used by the detector:

```python
@dataclass(frozen=True)
class IdentityFrame:
    source_id: str
    frame_id: int
    t_capture_ns: int
    rgb: np.ndarray  # uint8[H,W,3], RGB
```

Requirements:

- `source_id` is nonempty.
- `frame_id` is a nonnegative integer.
- `t_capture_ns` is a positive monotonic timestamp.
- `rgb` is `uint8[H,W,3]` with positive dimensions.
- Frame orientation and mirroring match the displayed frame and track boxes.
- `(source_id, frame_id)` matches every candidate observation supplied with the frame.

### 6.2 Track observation input

The current tracker emits dictionaries. M2 initially supports an adapter for that shape, while its own public contract uses a typed value:

```python
@dataclass(frozen=True)
class TrackObservation:
    track_id: int
    detection_id: str
    frame_id: int
    t_capture_ns: int
    bbox_xyxy: tuple[float, float, float, float]
    center: tuple[float, float]
    score: float
    observed: bool
```

Requirements:

- A candidate must be backed by a current-frame detection (`observed=True`).
- `track_id` is nonnegative and unique within one frame.
- `detection_id` is nonempty and unique within one frame.
- `frame_id` and `t_capture_ns` match the frame.
- `bbox_xyxy` uses original-image half-open coordinates.
- `score` is detector confidence, not identity probability.
- Predicted-only tracker boxes are not valid identity evidence.

### 6.3 Upstream unavailable behavior

- Detector `STALE` or `ERROR` results must not be represented as zero candidates.
- When tracking is unavailable because the detector result was stale or failed, the controller calls M2 with an explicit unavailable reason.
- M2 returns `UNKNOWN`; it must not infer `MISMATCH` from upstream failure.

## 7. Public identity data types

### 7.1 Verification status

```python
class VerificationStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    UNKNOWN = "UNKNOWN"
```

### 7.2 Unknown reason

```python
class UnknownReason(str, Enum):
    NOT_ENROLLED = "NOT_ENROLLED"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
    NO_CANDIDATES = "NO_CANDIDATES"
    NO_VALID_CROPS = "NO_VALID_CROPS"
    LOW_QUALITY = "LOW_QUALITY"
    AMBIGUOUS = "AMBIGUOUS"
    STALE_FRAME = "STALE_FRAME"
    EMBEDDING_FAILED = "EMBEDDING_FAILED"
```

### 7.3 Candidate score

```python
@dataclass(frozen=True)
class CandidateIdentityScore:
    track_id: int
    detection_id: str
    similarity: float
    valid_gallery_comparisons: int
    crop_quality: float
```

`similarity` is cosine similarity after L2 normalization. It is not a calibrated probability.

### 7.4 Frame result

```python
@dataclass(frozen=True)
class IdentityFrameResult:
    contract_version: str
    config_id: str
    model_id: str
    resolved_device: str
    target_uid: str | None
    source_id: str
    frame_id: int
    t_capture_ns: int
    t_start_ns: int
    t_finish_ns: int
    status: VerificationStatus
    candidate_track_id: int | None
    bound_track_id: int | None
    best_similarity: float | None
    second_best_similarity: float | None
    candidate_scores: tuple[CandidateIdentityScore, ...]
    gallery_size: int
    rebind_approved: bool
    unknown_reason: UnknownReason | None
    error_code: str | None
    error_message: str | None
    embedding_ms: float
    matching_ms: float
    total_ms: float
```

Result invariants:

- `MATCH` requires a nonnull `target_uid`, `candidate_track_id`, and `best_similarity`.
- `MATCH` requires `unknown_reason=None` and null error fields.
- `MISMATCH` requires successful evaluation of at least one valid candidate.
- `UNKNOWN` requires a nonnull `unknown_reason` or `error_code`.
- `rebind_approved=True` requires `status=MATCH`.
- `rebind_approved=True` requires the same candidate tracker ID to pass the configured consecutive confirmation rule.
- Similarities must be finite and in `[-1, 1]`.
- Timing values must be finite and nonnegative.
- Candidate scores are ordered by descending similarity, then ascending tracker ID.

## 8. Identity backend interface

Vendor- and model-specific behavior remains behind this protocol:

```python
class IdentityBackend(Protocol):
    @property
    def model_id(self) -> str: ...

    @property
    def resolved_device(self) -> str: ...

    @property
    def embedding_dimension(self) -> int: ...

    def warmup(self) -> None: ...

    def embed(self, rgb_crops: Sequence[np.ndarray]) -> np.ndarray:
        """Return float32[N,D] embeddings in input order."""

    def close(self) -> None: ...
```

Backend requirements:

- Accept RGB `uint8` crops.
- Apply model-specific resize and normalization internally.
- Return exactly one finite embedding for each crop.
- Return `float32[N,D]` with a stable positive `D`.
- L2-normalize embeddings, or clearly declare that the verifier must normalize them.
- Preserve input order.
- Avoid retaining full input crops after inference.
- `close()` is idempotent.
- The fake backend implements the same interface without model downloads.

## 9. Baseline model and device policy

The verified baseline is:

- implementation: Torchreid `1.4.0` from commit `f8cd150fdf77e8d9e1ed143b7f308c2c609ded50`;
- architecture: `osnet_x0_25`;
- checkpoint: `osnet_x0_25_msmt17_combineall_256x128_amsgrad_ep150_stp60_lr0.0015_b64_fb10_softmax_labelsmooth_flip_jitter.pth`;
- checkpoint source: the model author's `kaiyangzhou/osnet` Hugging Face repository;
- checkpoint SHA-256: `cf55163d78fc44c62c82f85ab62d39f10438679b5abe8c698ae08cfa84aa6e18`;
- training data: MSMT17 with `combineall` as identified by the published checkpoint;
- input preprocessing: RGB crop resized to `256x128`, converted to a tensor, and normalized with ImageNet mean/std by Torchreid `FeatureExtractor`;
- output: `float32[N,512]` appearance embeddings;
- code/model repository license: MIT.

The baseline requires a local checkpoint path and does not silently substitute ImageNet-only weights. No custom training is required.

Device resolution on the current Apple Silicon Mac:

1. If `device=auto` and PyTorch reports MPS available, resolve to `mps`.
2. Otherwise, if CUDA is available, resolve to `cuda:0`.
3. Otherwise resolve to `cpu`.
4. Explicitly requested unavailable devices fail at startup.
5. The resolved device is recorded in every result and benchmark.
6. Numerical comparison tests use tolerances appropriate for device differences.

On the current development Mac, PyTorch is built with MPS support but reports MPS unavailable. The verified smoke test therefore resolves to CPU and returns one 512-dimensional embedding. MPS performance and stability remain unverified.

## 10. Configuration

Proposed starting configuration:

```yaml
contract_version: "m2-identity/0.1.0"

backend:
  provider: "osnet"
  model_id: "osnet_x0_25"
  weights_id: "osnet_x0_25_msmt17"
  device: "auto"
  batch_size: 8

crop:
  horizontal_padding_fraction: 0.05
  vertical_padding_fraction: 0.02
  minimum_width_px: 24
  minimum_height_px: 48
  minimum_area_px: 2304
  minimum_detector_score: 0.25
  maximum_border_clip_fraction: 0.35

matching:
  similarity: "cosine"
  match_threshold: 0.65
  ambiguity_margin: 0.05
  reacquisition_confirmations: 3
  bound_track_confirmations: 1

gallery:
  initial_target_size: 5
  maximum_size: 12
  update_threshold: 0.80
  update_minimum_margin: 0.10
  minimum_update_interval_frames: 5

runtime:
  stale_after_s_from_capture: 0.30
  warmup_batches: 1
  fail_fast_on_invalid_config: true
```

These values are implementation starting points, not measured conclusions. Model-specific similarity thresholds must be calibrated using collected project data.

Configuration requirements:

- Reject unknown fields.
- Reject nonfinite thresholds and invalid ranges.
- Require `update_threshold >= match_threshold`.
- Require `update_minimum_margin >= ambiguity_margin`.
- Require all confirmation counts and gallery sizes to be positive integers.
- Require `maximum_size >= initial_target_size`.
- Compute a deterministic `config_id` from resolved behavior-changing settings.
- Record model/checkpoint identity and checksum when practical.

## 11. Crop extraction and quality gates

### 11.1 Crop geometry

For each candidate:

1. Validate finite, positive-area `xyxy` geometry.
2. Add configured padding.
3. Clip the padded box to image bounds.
4. Convert the final half-open box to deterministic integer array indices.
5. Copy or create a contiguous RGB crop as required by the backend.

The crop uses the original RGB frame. M2 must not crop an annotated display image containing rectangles or text.

### 11.2 Required quality gates

A crop is rejected when any of the following is true:

- observation is predicted-only;
- detector score is below `minimum_detector_score`;
- box geometry is invalid or fully outside the frame;
- clipped width, height, or area is below its minimum;
- border clipping exceeds `maximum_border_clip_fraction`;
- the crop is empty or has the wrong dtype/shape.

Rejected crops are not embedded. If all candidates are rejected, the frame result is `UNKNOWN`, not `MISMATCH`.

### 11.3 Future quality extensions

Blur, occlusion, pose, and foreground-visibility metrics may be added later. New gates must be measurable and tested; they must not silently alter existing config semantics.

## 12. Enrollment

### 12.1 Click selection

The webcam UI displays current tracker boxes. When the user clicks inside one or more boxes, it selects the smallest containing box, matching current demo behavior.

The selection event must retain or reference the exact unannotated RGB frame and `frame_id` associated with the displayed box. Enrollment must reject a stale click whose frame no longer matches the selected observation.

### 12.2 Enrollment algorithm

1. Validate the frame and selected observation.
2. Apply crop and quality rules.
3. Extract and normalize one reference embedding.
4. Generate a new opaque selection-episode ID, recommended form `target:<uuid>`.
5. Clear all prior gallery, candidate streak, and rebind state.
6. Store the initial embedding with frame, track, and quality metadata.
7. Set the initial bound tracker ID to the clicked track.
8. Return an enrollment result to the controller.
9. Call `Supervisor.select_target()` using the same monotonic clock domain.

If initial enrollment fails, the previous selection must not be partially replaced. The UI reports the reason and remains in its prior safe state.

### 12.3 Initial gallery collection

After the first valid reference, M2 may collect additional embeddings from the bound track until `initial_target_size` is reached. Each addition must:

- match the existing gallery at or above the update threshold;
- pass the stricter gallery update quality rules;
- respect the minimum frame interval;
- be rejected if ambiguous with another candidate.

The initial selection may operate with one reference while the gallery grows. The UI should distinguish `enrolled` from `gallery ready` for diagnostics.

## 13. Similarity and gallery aggregation

### 13.1 Embedding normalization

For embedding `e`:

```text
normalized(e) = e / ||e||2
```

Zero-norm, NaN, or infinite embeddings are backend failures and must never enter the gallery.

### 13.2 Pairwise similarity

For normalized candidate `c` and gallery entry `g`:

```text
cosine_similarity(c, g) = dot(c, g)
```

### 13.3 Gallery score

The baseline candidate score is the maximum valid similarity against the gallery:

```text
candidate_similarity = max(similarity(candidate, reference) for reference in gallery)
```

The implementation should also retain all pairwise scores internally so later iterations can compare max, mean-of-top-k, centroid, or quality-weighted aggregation.

## 14. Candidate decision rules

Let `s1` be the highest candidate similarity and `s2` the second-highest similarity among valid current candidates.

### 14.1 MATCH

Return `MATCH` when:

- at least one valid candidate was embedded;
- `s1 >= match_threshold`; and
- either there is only one valid candidate or `s1 - s2 >= ambiguity_margin`.

The best candidate becomes `candidate_track_id`.

### 14.2 MISMATCH

Return `MISMATCH` when:

- at least one valid candidate was embedded; and
- the best candidate similarity is below `match_threshold`.

`MISMATCH` means valid visual evidence did not match. It does not mean the target is permanently lost.

### 14.3 UNKNOWN

Return `UNKNOWN` when:

- M2 is not enrolled;
- upstream evidence is unavailable;
- there are no current candidates;
- all crops fail quality checks;
- embedding fails;
- the frame is stale; or
- the top two candidates are too close to distinguish safely.

An ambiguous above-threshold result is `UNKNOWN`, never `MATCH`.

## 15. Bound tracking and reacquisition

### 15.1 Bound-track verification

When the currently bound tracker ID exists in the frame, M2 evaluates it and all other valid candidates needed for ambiguity checking. It must not automatically trust the bound ID.

The baseline may accept one frame for ordinary bound-track continuity (`bound_track_confirmations=1`) because ByteTrack already supplies short-term motion association. The recovery supervisor still applies its own lifecycle behavior.

### 15.2 Reacquisition search

When the bound track is absent, mismatched, or no longer reliable:

1. Evaluate all valid current person tracks.
2. Rank them by gallery similarity.
3. Apply the threshold and ambiguity margin.
4. Maintain a pending candidate tracker ID and consecutive-match count.
5. Reset the count when the best track changes, evidence is not `MATCH`, or the observation stream becomes stale.
6. Approve rebinding after the same candidate reaches `reacquisition_confirmations` consecutive matches.

### 15.3 Automatic rebinding

When confirmation succeeds:

- return `rebind_approved=True` and the new `candidate_track_id`;
- update `TargetMemory.track_id` through an explicit controller call;
- keep the same `target_uid` and existing gallery;
- record a rebind event containing old ID, new ID, frame ID, similarity, and streak length;
- do not add the reacquired crop to the gallery until it passes the stricter gallery update rule.

Rebinding is never approved from a single recovery-frame match under the baseline configuration.

## 16. Gallery management and drift prevention

Each gallery entry stores at least:

```python
@dataclass(frozen=True)
class ReferenceEmbedding:
    embedding: np.ndarray  # float32[D], normalized
    source_id: str
    frame_id: int
    track_id: int
    detector_score: float
    crop_quality: float
```

A candidate may update the gallery only when:

- identity status is `MATCH`;
- it belongs to the confirmed bound track;
- similarity is at least `update_threshold`;
- the top-two margin is at least `update_minimum_margin` when alternatives exist;
- crop quality passes update rules;
- the minimum update interval has elapsed;
- the observation is not the first frame of a newly approved rebind.

When the gallery is full, the baseline removes the oldest non-initial entry. The first valid enrollment reference remains protected unless the entire target is cleared.

The gallery is cleared when:

- the user clears the target;
- the user selects a new target;
- the source changes;
- the identity backend or embedding dimension changes;
- a fatal verifier reset occurs.

## 17. Integration with TargetMemory

`TargetMemory` currently treats one tracker ID as the target. Integration requires these additive behaviors:

- store `target_uid` separately from `track_id`;
- expose an explicit `rebind(track_id)` operation;
- record trajectory points only for identity-approved observations;
- preserve the trajectory across an approved tracker-ID rebind;
- never select or rebind solely because a track ID exists;
- distinguish unavailable evidence from a valid mismatch;
- clear both tracker binding and `target_uid` on user reset.

Reference embeddings remain private to M2 and are not stored in trajectory history.

## 18. Integration with Supervisor

The current `Supervisor.observe()` consumes a boolean. The controller adapts M2 evidence as follows:

```python
target_confirmed = identity_result.status is VerificationStatus.MATCH
state = supervisor.observe(
    target_confirmed=target_confirmed,
    now=identity_result.t_capture_ns / 1_000_000_000,
)
```

Additional integration rules:

- `Supervisor.select_target()` is called only after successful enrollment.
- Candidate changes during reacquisition must break the confirmation streak. M2's pending-candidate logic guarantees that `rebind_approved` cannot combine evidence from different tracks.
- `UNKNOWN` is adapted to `False` for the initial state-machine API, but logs retain the reason.
- Detector/tracker failures remain `UNKNOWN`; the controller must also call `tick()` so silence deadlines advance.
- Movement remains disabled while the supervisor is in `VERIFY`.
- A later contract iteration may allow the supervisor to consume typed evidence directly instead of collapsing `UNKNOWN` and `MISMATCH` into `False`.

## 19. Per-frame algorithm

1. Receive the original RGB frame, current track observations, and upstream availability.
2. Validate source, frame, timestamp, image, and observation consistency.
3. If not enrolled, return `UNKNOWN/NOT_ENROLLED`.
4. If upstream is unavailable, return `UNKNOWN/UPSTREAM_UNAVAILABLE`.
5. Reject a frame older than the freshness horizon.
6. Validate and crop each current observed person.
7. If no candidate crop is usable, return the appropriate `UNKNOWN` reason.
8. Batch valid crops through the embedding backend.
9. Validate and normalize the embeddings.
10. Compare every candidate with the reference gallery.
11. Sort candidates deterministically.
12. Apply threshold and ambiguity rules.
13. Update the pending reacquisition streak for the same candidate only.
14. Decide whether rebinding is approved.
15. Apply conservative gallery update rules.
16. Record timing and diagnostics.
17. Validate result invariants.
18. Return exactly one `IdentityFrameResult`.

## 20. Errors and unavailable evidence

Initial error codes:

```text
INVALID_FRAME
INVALID_OBSERVATION
FRAME_OBSERVATION_MISMATCH
UNSUPPORTED_CONFIGURATION
MODEL_LOAD_FAILED
DEVICE_UNAVAILABLE
EMBEDDING_FAILED
INVALID_EMBEDDING
STALE_FRAME
```

Behavior:

- Invalid config, model load, and unavailable explicit device fail fast at startup.
- Per-frame model failures produce `UNKNOWN/EMBEDDING_FAILED` with a safe error code.
- Error text includes exception type but not secrets, full environment dumps, or raw model paths containing private information.
- An error is never converted into `MISMATCH` or an empty successful match result.
- Enrollment failure leaves the prior valid selection unchanged.

## 21. Ordering, concurrency, and reset

- Frames for one source must arrive in strictly increasing `frame_id` order.
- The baseline verifier processes calls sequentially on one controller thread/event loop.
- Enrollment, verification, clear, and close operations are serialized.
- A source change requires clearing the current selection and gallery.
- Duplicate frames cannot increase reacquisition confirmation counts.
- Stale results cannot update streaks, bindings, or the gallery.
- `clear_target()` is idempotent.
- `close()` is idempotent and releases model resources.

## 22. Performance and logging

Measure:

- crop preparation time;
- embedding inference time;
- matching time;
- total M2 latency;
- number of candidates and valid crops;
- gallery size;
- `MATCH/MISMATCH/UNKNOWN` counts;
- unknown-reason counts;
- rebind attempts and approvals;
- gallery additions and rejected updates;
- p50 and p95 M2 latency;
- detector + tracker + identity end-to-end latency.

Initial engineering targets:

- Correctness tests pass on CPU.
- The selected backend runs on the development Mac using verified MPS or CPU fallback.
- Identity p95 latency is measured with one, two, and four person candidates.
- The complete live pipeline remains responsive enough for the webcam demo; no FPS claim is made before measurement.

Each identity JSONL event records contract/config/model/device IDs, target UID, source/frame/timestamp, status, reason, bound/candidate track IDs, best and second-best similarity, candidate count, gallery size, rebind decision, and latency. Do not log full frames, crops, or raw embeddings by default.

## 23. Privacy and data handling

- The baseline keeps crops and embeddings in memory only.
- No identity data is uploaded or transmitted by M2.
- Do not persist frames, crops, or embeddings unless a later evaluation tool explicitly requests it.
- Any saved evaluation video requires participant awareness and course-appropriate consent.
- Logs use opaque `target_uid` values and avoid names.
- Clearing the target removes in-memory gallery data.
- Documentation must state that body appearance can fail after clothing, viewpoint, illumination, or occlusion changes and must not be used for security authentication.

## 24. Recommended code structure

```text
peekabot/
  identity/
    __init__.py
    backend.py
    config.py
    crop.py
    models.py
    osnet_backend.py
    similarity.py
    verifier.py
    serialization.py

configs/
  identity_baseline.yaml

tests/
  identity/
    test_config.py
    test_crop.py
    test_identity.py
    test_integration.py
    test_osnet_backend.py
    test_similarity.py
    test_serialization.py

examples/
  run_identity_webcam.py
  benchmark_identity.py
  collect_identity_evaluation.py
```

## 25. Required tests

### 25.1 Contract and configuration tests

- Reject unknown configuration fields.
- Reject invalid thresholds, sizes, margins, and confirmation counts.
- Verify deterministic `config_id` behavior.
- Reject invalid status/reason combinations.
- Reject invalid frame and observation metadata.
- Verify frame/observation source, ID, and timestamp consistency.

### 25.2 Crop tests

- Crop an in-bounds box correctly.
- Clip boxes at all four borders.
- Apply deterministic padding and integer conversion.
- Reject empty, reversed, NaN, infinite, and out-of-frame boxes.
- Reject crops below width, height, area, detector-score, and border-clip thresholds.
- Verify that unannotated RGB pixels are used.

### 25.3 Similarity tests

- Normalize finite embeddings correctly.
- Reject zero-norm and nonfinite embeddings.
- Compute known cosine similarities.
- Aggregate a candidate against multiple gallery references.
- Sort ties deterministically by tracker ID.
- Apply the match threshold and ambiguity margin at boundary values.

### 25.4 Enrollment tests

- Successful click creates a new target UID and one gallery entry.
- Failed enrollment does not partially replace an existing target.
- New selection clears prior gallery and pending streaks.
- Clear removes target UID, binding, gallery, and streaks.
- Initial gallery accepts only strict high-confidence updates.

### 25.5 Verification tests

- Same-identity fake embedding returns `MATCH`.
- Different-identity fake embedding returns `MISMATCH`.
- No candidates returns `UNKNOWN/NO_CANDIDATES`.
- All rejected crops return `UNKNOWN/NO_VALID_CROPS` or `LOW_QUALITY`.
- Similar top candidates return `UNKNOWN/AMBIGUOUS`.
- Backend failure returns `UNKNOWN/EMBEDDING_FAILED`.
- Stale and upstream-unavailable frames cannot match.

### 25.6 Reacquisition tests

- A new tracker ID is not rebound after one recovery match.
- The same new tracker ID is rebound after the configured consecutive matches.
- Switching candidates resets the rebind streak.
- `UNKNOWN` and `MISMATCH` reset the rebind streak.
- Duplicate or nonmonotonic frames cannot increase the streak.
- Approved rebind preserves target UID and gallery.
- Unapproved candidates never enter target trajectory history.

### 25.7 Gallery drift tests

- Below-threshold matches never update the gallery.
- Ambiguous matches never update the gallery.
- Updates respect minimum frame interval.
- Gallery size never exceeds its maximum.
- The initial reference is protected by baseline eviction.
- Newly reacquired evidence is not immediately trusted for update.

### 25.8 Integration tests

- Click enrollment enters supervisor `VERIFY`.
- Consecutive identity-approved observations enter `TRACK`.
- Missing, mismatch, and unknown evidence follow safe supervisor behavior.
- Short occlusion recovers without unsafe rebinding.
- Long loss searches all candidates and rebinds the correct new track.
- Two people crossing do not combine different candidates into one confirmation streak.
- Detector stale/error evidence never produces a match.

## 26. Evaluation data collection plan

Collect a reproducible, independently labeled dataset before making threshold or accuracy claims.

### 26.1 Minimum recordings

Record at least the following short clips on the development Mac webcam:

1. **Single-person continuity:** target walks, turns, changes scale, and partially occludes.
2. **Leave and return:** target exits fully and returns so ByteTrack is likely to assign a new ID.
3. **Two-person crossing:** target and distractor cross or overlap.
4. **Similar appearance:** target and distractor wear visually similar colors.
5. **Lighting/viewpoint:** target changes orientation and moves between brighter and darker regions.
6. **Negative clip:** only non-target people appear after target enrollment.

For each clip, retain an evaluation annotation with target presence, target tracker ID when visible, and any expected reacquisition event. Raw videos should remain local unless the team explicitly agrees to share them.

### 26.2 Metrics

Report:

- true target acceptance rate;
- false target acceptance rate;
- false rejection rate;
- `UNKNOWN` rate and reason distribution;
- reacquisition success rate;
- frames and seconds required to rebind;
- tracker-ID changes correctly recovered;
- incorrect rebind count;
- identity p50/p95 latency by candidate count;
- complete pipeline processed FPS and p95 latency.

Frame-level results must be complemented by episode-level reacquisition outcomes; otherwise many easy consecutive frames can hide a failed recovery episode.

## 27. Development iterations

### Baseline

- One enrollment reference.
- Pretrained embedding backend.
- Maximum gallery similarity.
- One match threshold.
- Consecutive reacquisition requirement.

### Iteration 1: Multi-reference gallery

- Collect multiple high-quality views.
- Compare single-reference and gallery performance.
- Measure changes in false rejection and latency.

### Iteration 2: Quality and ambiguity handling

- Add crop quality gates.
- Add top-one/top-two ambiguity margin.
- Measure false acceptance reduction and `UNKNOWN` increase.

### Iteration 3: Conservative adaptation

- Add high-confidence gallery updates.
- Protect initial reference and prevent immediate post-rebind update.
- Evaluate longer sequences for drift and recovery robustness.

Every iteration records configuration, model/checkpoint identity, dataset version, metrics, and observed failure cases.

## 28. Definition of done

M2 is complete when:

1. Typed identity inputs, outputs, statuses, reasons, and validators exist.
2. A backend-neutral embedding interface and deterministic fake backend exist.
3. The real pretrained ReID backend runs on the current Mac using verified MPS or CPU fallback.
4. Click selection creates a target UID and valid reference gallery.
5. Verification distinguishes `MATCH`, `MISMATCH`, and `UNKNOWN`.
6. Low-quality, stale, failed, and ambiguous evidence cannot produce a match.
7. A returning target with a new ByteTrack ID is automatically rebound only after consecutive confirmation.
8. Gallery updates follow strict drift-prevention rules.
9. `TargetMemory` records only verified target trajectory observations.
10. The identity result safely drives the existing recovery supervisor.
11. Unit and integration tests cover enrollment, matching, ambiguity, reacquisition, and reset.
12. A webcam demo displays target UID, tracker ID, similarity, identity status, and supervisor state.
13. The minimal evaluation dataset is collected and documented.
14. Baseline and at least three development iterations are measured.
15. Identity latency and complete pipeline latency are benchmarked on the development Mac.
16. Model source, license, dependency version, preprocessing, and checkpoint checksum are documented.

## 29. Handoff artifacts

Deliver:

- this specification;
- identity data models and configuration;
- fake and real embedding backends;
- crop and similarity utilities;
- identity verifier and gallery manager;
- target-memory and supervisor integration adapter;
- unit and integration tests;
- webcam demo;
- evaluation data-collection helper;
- identity benchmark;
- sample JSONL events for match, mismatch, unknown, error, and rebind cases;
- baseline and iteration results;
- dependency/model attribution and change log.

## 30. Open implementation decisions

The real backend contract and CPU smoke test are complete. The following remain open for evaluation and later iterations:

- Whether the OSNet operations are stable and faster on MPS when it becomes available.
- Whether CPU or MPS is faster and more stable on the development Mac.
- Calibrated match, ambiguity, and update thresholds.
- Final crop-quality formula beyond the required geometric gates.
- Whether gallery aggregation should remain maximum similarity or move to top-k/centroid scoring.
- Final storage location and sharing policy for evaluation videos and annotations.
- How teammates should obtain the checkpoint without committing model weights to Git.

Until calibration data exists, use configurable starting values, label results as baseline measurements, and do not describe similarity as a probability.
