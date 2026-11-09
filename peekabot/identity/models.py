"""Public data contracts for selected-person identity verification."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import math
from typing import Any, Mapping

import numpy as np


CONTRACT_VERSION = "m2-identity/0.1.0"


class VerificationStatus(str, Enum):
    MATCH = "MATCH"
    MISMATCH = "MISMATCH"
    UNKNOWN = "UNKNOWN"


class UnknownReason(str, Enum):
    NOT_ENROLLED = "NOT_ENROLLED"
    UPSTREAM_UNAVAILABLE = "UPSTREAM_UNAVAILABLE"
    NO_CANDIDATES = "NO_CANDIDATES"
    NO_VALID_CROPS = "NO_VALID_CROPS"
    LOW_QUALITY = "LOW_QUALITY"
    AMBIGUOUS = "AMBIGUOUS"
    STALE_FRAME = "STALE_FRAME"
    EMBEDDING_FAILED = "EMBEDDING_FAILED"


@dataclass(frozen=True)
class IdentityFrame:
    """Original RGB frame used to crop current person observations."""

    source_id: str
    frame_id: int
    t_capture_ns: int
    rgb: np.ndarray

    def __post_init__(self) -> None:
        if not self.source_id:
            raise ValueError("source_id must be nonempty")
        if self.frame_id < 0:
            raise ValueError("frame_id must be nonnegative")
        if self.t_capture_ns <= 0:
            raise ValueError("t_capture_ns must be positive")
        if self.rgb.dtype != np.uint8 or self.rgb.ndim != 3 or self.rgb.shape[2] != 3:
            raise ValueError("rgb must be a uint8[H,W,3] array")
        if self.rgb.shape[0] == 0 or self.rgb.shape[1] == 0:
            raise ValueError("rgb dimensions must be positive")


@dataclass(frozen=True)
class TrackObservation:
    """Current-frame person evidence produced by the tracker."""

    track_id: int
    detection_id: str
    frame_id: int
    t_capture_ns: int
    bbox_xyxy: tuple[float, float, float, float]
    center: tuple[float, float]
    score: float
    observed: bool = True

    def __post_init__(self) -> None:
        if self.track_id < 0:
            raise ValueError("track_id must be nonnegative")
        if not self.detection_id:
            raise ValueError("detection_id must be nonempty")
        if self.frame_id < 0 or self.t_capture_ns <= 0:
            raise ValueError("observation frame metadata is invalid")
        x1, y1, x2, y2 = self.bbox_xyxy
        if not all(math.isfinite(value) for value in self.bbox_xyxy) or x1 >= x2 or y1 >= y2:
            raise ValueError("bbox_xyxy must be a finite positive-area box")
        if not 0.0 <= self.score <= 1.0:
            raise ValueError("score must be in [0, 1]")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "TrackObservation":
        """Adapt the dictionaries currently emitted by PersonTracker."""

        return cls(
            track_id=int(value["track_id"]),
            detection_id=str(value["detection_id"]),
            frame_id=int(value["frame_id"]),
            t_capture_ns=int(value["t_capture_ns"]),
            bbox_xyxy=tuple(float(v) for v in value["bbox_xyxy"]),  # type: ignore[arg-type]
            center=tuple(float(v) for v in value["center"]),  # type: ignore[arg-type]
            score=float(value["score"]),
            observed=bool(value.get("observed", True)),
        )


@dataclass(frozen=True)
class CandidateIdentityScore:
    track_id: int
    detection_id: str
    similarity: float
    valid_gallery_comparisons: int
    crop_quality: float


@dataclass(frozen=True)
class ReferenceEmbedding:
    """One accepted target embedding and its provenance."""

    embedding: np.ndarray
    source_id: str
    frame_id: int
    track_id: int
    detector_score: float
    crop_quality: float


@dataclass(frozen=True)
class EnrollmentResult:
    target_uid: str
    bound_track_id: int
    gallery_size: int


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

    def __post_init__(self) -> None:
        if self.t_finish_ns < self.t_start_ns:
            raise ValueError("finish time must not precede start time")
        if min(self.embedding_ms, self.matching_ms, self.total_ms) < 0:
            raise ValueError("timings must be nonnegative")
        if self.status is VerificationStatus.MATCH:
            if self.target_uid is None or self.candidate_track_id is None or self.best_similarity is None:
                raise ValueError("MATCH requires target, candidate, and similarity")
            if self.unknown_reason is not None or self.error_code is not None:
                raise ValueError("MATCH cannot contain unknown or error metadata")
        elif self.status is VerificationStatus.MISMATCH:
            if not self.candidate_scores:
                raise ValueError("MISMATCH requires at least one evaluated candidate")
        elif self.unknown_reason is None and self.error_code is None:
            raise ValueError("UNKNOWN requires a reason or error code")
        if self.rebind_approved and self.status is not VerificationStatus.MATCH:
            raise ValueError("rebinding requires MATCH")

    @property
    def target_confirmed(self) -> bool:
        """Boolean adapter for the current Supervisor interface."""

        return self.status is VerificationStatus.MATCH
