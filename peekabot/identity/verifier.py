"""Selected-person enrollment, verification, and reacquisition."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
import time
from typing import Any
from uuid import uuid4

import numpy as np

from .backend import IdentityBackend
from .config import IdentityConfig
from .crop import PersonCrop, extract_person_crop
from .models import (
    CONTRACT_VERSION,
    CandidateIdentityScore,
    EnrollmentResult,
    IdentityFrame,
    IdentityFrameResult,
    ReferenceEmbedding,
    TrackObservation,
    UnknownReason,
    VerificationStatus,
)
from .similarity import maximum_gallery_scores, normalize_embeddings


TrackInput = TrackObservation | Mapping[str, Any]


class IdentityVerifier:
    """Verify current person crops against one selected target gallery."""

    def __init__(
        self,
        config: IdentityConfig,
        backend: IdentityBackend,
        target_uid_factory: Callable[[], str] | None = None,
    ) -> None:
        self.config = config
        self.backend = backend
        self.config_id = config.config_id(backend.resolved_device)
        self._target_uid_factory = target_uid_factory or (
            lambda: f"target:{uuid4()}"
        )
        self._closed = False
        self.clear_target()

    @property
    def target_uid(self) -> str | None:
        return self._target_uid

    @property
    def bound_track_id(self) -> int | None:
        return self._bound_track_id

    @property
    def gallery_size(self) -> int:
        return len(self._gallery)

    def warmup(self) -> None:
        self._ensure_open()
        for _ in range(self.config.runtime.warmup_batches):
            self.backend.warmup()

    def enroll(
        self,
        frame: IdentityFrame,
        selected: TrackInput,
    ) -> EnrollmentResult:
        """Replace the selected target after a reference is embedded successfully."""

        self._ensure_open()
        observation = self._observation(selected)
        self._require_same_frame(frame, observation)
        crop = extract_person_crop(frame, observation, self.config.crop)
        if crop is None:
            raise ValueError("selected person crop did not pass identity quality gates")

        embedding = normalize_embeddings(self.backend.embed([crop.rgb]))[0]
        reference = ReferenceEmbedding(
            embedding=embedding,
            source_id=frame.source_id,
            frame_id=frame.frame_id,
            track_id=observation.track_id,
            detector_score=observation.score,
            crop_quality=crop.quality,
        )

        self._target_uid = self._target_uid_factory()
        self._bound_track_id = observation.track_id
        self._source_id = frame.source_id
        self._last_frame_id = frame.frame_id
        self._last_gallery_update_frame = frame.frame_id
        self._gallery = [reference]
        self._reset_pending()
        return EnrollmentResult(
            target_uid=self._target_uid,
            bound_track_id=observation.track_id,
            gallery_size=1,
        )

    def verify(
        self,
        frame: IdentityFrame,
        observations: Sequence[TrackInput],
        *,
        upstream_available: bool = True,
    ) -> IdentityFrameResult:
        """Evaluate all current person observations against the target gallery."""

        self._ensure_open()
        start_ns = time.perf_counter_ns()
        if self._target_uid is None:
            return self._unknown(frame, start_ns, UnknownReason.NOT_ENROLLED)

        if frame.source_id != self._source_id:
            self.clear_target()
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.NOT_ENROLLED,
                error_code="INVALID_FRAME",
                error_message="source changed; target selection was cleared",
            )

        if self._last_frame_id is not None and frame.frame_id <= self._last_frame_id:
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.UPSTREAM_UNAVAILABLE,
                error_code="INVALID_FRAME",
                error_message="identity frames must increase",
            )
        self._last_frame_id = frame.frame_id

        stale_ns = int(
            self.config.runtime.stale_after_s_from_capture * 1_000_000_000
        )
        if start_ns - frame.t_capture_ns > stale_ns:
            self._reset_pending()
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.STALE_FRAME,
                error_code="STALE_FRAME",
                error_message="identity frame exceeded the freshness horizon",
            )

        if not upstream_available:
            self._reset_pending()
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.UPSTREAM_UNAVAILABLE,
            )

        current = tuple(self._observation(value) for value in observations)
        if not current:
            self._reset_pending()
            return self._unknown(frame, start_ns, UnknownReason.NO_CANDIDATES)

        try:
            for observation in current:
                self._require_same_frame(frame, observation)
        except ValueError as exc:
            self._reset_pending()
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.UPSTREAM_UNAVAILABLE,
                error_code="FRAME_OBSERVATION_MISMATCH",
                error_message=str(exc),
            )

        valid: list[tuple[TrackObservation, PersonCrop]] = []
        for observation in current:
            crop = extract_person_crop(frame, observation, self.config.crop)
            if crop is not None:
                valid.append((observation, crop))
        if not valid:
            self._reset_pending()
            return self._unknown(frame, start_ns, UnknownReason.NO_VALID_CROPS)

        embedding_start_ns = time.perf_counter_ns()
        try:
            embeddings = normalize_embeddings(
                self.backend.embed([crop.rgb for _, crop in valid])
            )
        except Exception as exc:
            self._reset_pending()
            embedding_finish_ns = time.perf_counter_ns()
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.EMBEDDING_FAILED,
                error_code="EMBEDDING_FAILED",
                error_message=f"embedding failed: {type(exc).__name__}",
                embedding_ms=_elapsed_ms(embedding_start_ns, embedding_finish_ns),
            )
        embedding_finish_ns = time.perf_counter_ns()

        matching_start_ns = time.perf_counter_ns()
        references = np.stack([item.embedding for item in self._gallery])
        similarities = maximum_gallery_scores(embeddings, references)
        scored = [
            CandidateIdentityScore(
                track_id=observation.track_id,
                detection_id=observation.detection_id,
                similarity=float(similarity),
                valid_gallery_comparisons=len(self._gallery),
                crop_quality=crop.quality,
            )
            for (observation, crop), similarity in zip(valid, similarities)
        ]
        order = sorted(
            range(len(scored)),
            key=lambda index: (-scored[index].similarity, scored[index].track_id),
        )
        candidate_scores = tuple(scored[index] for index in order)
        best = candidate_scores[0]
        second_similarity = (
            candidate_scores[1].similarity if len(candidate_scores) > 1 else None
        )
        matching_finish_ns = time.perf_counter_ns()
        embedding_ms = _elapsed_ms(embedding_start_ns, embedding_finish_ns)
        matching_ms = _elapsed_ms(matching_start_ns, matching_finish_ns)

        if best.similarity < self.config.matching.match_threshold:
            self._reset_pending()
            return self._result(
                frame,
                start_ns,
                status=VerificationStatus.MISMATCH,
                candidate_track_id=best.track_id,
                best_similarity=best.similarity,
                second_best_similarity=second_similarity,
                candidate_scores=candidate_scores,
                embedding_ms=embedding_ms,
                matching_ms=matching_ms,
            )

        if (
            second_similarity is not None
            and best.similarity - second_similarity
            < self.config.matching.ambiguity_margin
        ):
            self._reset_pending()
            return self._unknown(
                frame,
                start_ns,
                UnknownReason.AMBIGUOUS,
                candidate_track_id=best.track_id,
                best_similarity=best.similarity,
                second_best_similarity=second_similarity,
                candidate_scores=candidate_scores,
                embedding_ms=embedding_ms,
                matching_ms=matching_ms,
            )

        rebind_approved = self._update_binding(best.track_id)
        best_index = order[0]
        best_observation, best_crop = valid[best_index]
        if not rebind_approved and best.track_id == self._bound_track_id:
            margin = (
                2.0
                if second_similarity is None
                else best.similarity - second_similarity
            )
            self._maybe_update_gallery(
                frame,
                best_observation,
                best_crop,
                embeddings[best_index],
                best.similarity,
                margin,
            )

        return self._result(
            frame,
            start_ns,
            status=VerificationStatus.MATCH,
            candidate_track_id=best.track_id,
            best_similarity=best.similarity,
            second_best_similarity=second_similarity,
            candidate_scores=candidate_scores,
            rebind_approved=rebind_approved,
            embedding_ms=embedding_ms,
            matching_ms=matching_ms,
        )

    def clear_target(self) -> None:
        self._target_uid: str | None = None
        self._bound_track_id: int | None = None
        self._source_id: str | None = None
        self._last_frame_id: int | None = None
        self._last_gallery_update_frame: int | None = None
        self._gallery: list[ReferenceEmbedding] = []
        self._reset_pending()

    def close(self) -> None:
        if self._closed:
            return
        self.clear_target()
        self.backend.close()
        self._closed = True

    def _update_binding(self, candidate_track_id: int) -> bool:
        if candidate_track_id == self._bound_track_id:
            self._reset_pending()
            return False

        if candidate_track_id == self._pending_track_id:
            self._pending_count += 1
        else:
            self._pending_track_id = candidate_track_id
            self._pending_count = 1

        if self._pending_count < self.config.matching.reacquisition_confirmations:
            return False

        self._bound_track_id = candidate_track_id
        self._reset_pending()
        return True

    def _maybe_update_gallery(
        self,
        frame: IdentityFrame,
        observation: TrackObservation,
        crop: PersonCrop,
        embedding: np.ndarray,
        similarity: float,
        margin: float,
    ) -> None:
        gallery = self.config.gallery
        if similarity < gallery.update_threshold or margin < gallery.update_minimum_margin:
            return
        if (
            self._last_gallery_update_frame is not None
            and frame.frame_id - self._last_gallery_update_frame
            < gallery.minimum_update_interval_frames
        ):
            return

        reference = ReferenceEmbedding(
            embedding=embedding.copy(),
            source_id=frame.source_id,
            frame_id=frame.frame_id,
            track_id=observation.track_id,
            detector_score=observation.score,
            crop_quality=crop.quality,
        )
        if len(self._gallery) < gallery.maximum_size:
            self._gallery.append(reference)
        elif gallery.maximum_size > 1:
            self._gallery.pop(1)
            self._gallery.append(reference)
        self._last_gallery_update_frame = frame.frame_id

    def _unknown(
        self,
        frame: IdentityFrame,
        start_ns: int,
        reason: UnknownReason,
        **values: Any,
    ) -> IdentityFrameResult:
        return self._result(
            frame,
            start_ns,
            status=VerificationStatus.UNKNOWN,
            unknown_reason=reason,
            **values,
        )

    def _result(
        self,
        frame: IdentityFrame,
        start_ns: int,
        *,
        status: VerificationStatus,
        candidate_track_id: int | None = None,
        best_similarity: float | None = None,
        second_best_similarity: float | None = None,
        candidate_scores: tuple[CandidateIdentityScore, ...] = (),
        rebind_approved: bool = False,
        unknown_reason: UnknownReason | None = None,
        error_code: str | None = None,
        error_message: str | None = None,
        embedding_ms: float = 0.0,
        matching_ms: float = 0.0,
    ) -> IdentityFrameResult:
        finish_ns = time.perf_counter_ns()
        return IdentityFrameResult(
            contract_version=CONTRACT_VERSION,
            config_id=self.config_id,
            model_id=self.backend.model_id,
            resolved_device=self.backend.resolved_device,
            target_uid=self._target_uid,
            source_id=frame.source_id,
            frame_id=frame.frame_id,
            t_capture_ns=frame.t_capture_ns,
            t_start_ns=start_ns,
            t_finish_ns=finish_ns,
            status=status,
            candidate_track_id=candidate_track_id,
            bound_track_id=self._bound_track_id,
            best_similarity=best_similarity,
            second_best_similarity=second_best_similarity,
            candidate_scores=candidate_scores,
            gallery_size=len(self._gallery),
            rebind_approved=rebind_approved,
            unknown_reason=unknown_reason,
            error_code=error_code,
            error_message=error_message,
            embedding_ms=embedding_ms,
            matching_ms=matching_ms,
            total_ms=_elapsed_ms(start_ns, finish_ns),
        )

    @staticmethod
    def _observation(value: TrackInput) -> TrackObservation:
        if isinstance(value, TrackObservation):
            return value
        return TrackObservation.from_mapping(value)

    @staticmethod
    def _require_same_frame(
        frame: IdentityFrame,
        observation: TrackObservation,
    ) -> None:
        if (
            observation.frame_id != frame.frame_id
            or observation.t_capture_ns != frame.t_capture_ns
        ):
            raise ValueError("track observation does not match identity frame")

    def _reset_pending(self) -> None:
        self._pending_track_id: int | None = None
        self._pending_count = 0

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("identity verifier is closed")


def _elapsed_ms(start_ns: int, finish_ns: int) -> float:
    return max(0.0, (finish_ns - start_ns) / 1_000_000)
