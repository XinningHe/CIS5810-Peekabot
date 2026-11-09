"""Public interfaces for selected-person identity verification."""

from .backend import FakeIdentityBackend, IdentityBackend
from .config import (
    BackendSettings,
    CropSettings,
    GallerySettings,
    IdentityConfig,
    MatchingSettings,
    RuntimeSettings,
)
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
from .osnet_backend import TorchreidOSNetBackend
from .verifier import IdentityVerifier

__all__ = [
    "CONTRACT_VERSION",
    "BackendSettings",
    "CandidateIdentityScore",
    "CropSettings",
    "EnrollmentResult",
    "FakeIdentityBackend",
    "GallerySettings",
    "IdentityBackend",
    "IdentityConfig",
    "IdentityFrame",
    "IdentityFrameResult",
    "IdentityVerifier",
    "MatchingSettings",
    "ReferenceEmbedding",
    "RuntimeSettings",
    "TrackObservation",
    "TorchreidOSNetBackend",
    "UnknownReason",
    "VerificationStatus",
]
