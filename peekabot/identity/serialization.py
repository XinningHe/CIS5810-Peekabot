"""JSON and JSONL serialization for identity verification results."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
from typing import Any, Mapping, TextIO

from .models import IdentityFrameResult


def result_to_dict(result: IdentityFrameResult) -> dict[str, Any]:
    """Serialize the complete public result without private gallery data."""

    value = asdict(result)
    value["status"] = result.status.value
    value["unknown_reason"] = (
        result.unknown_reason.value if result.unknown_reason is not None else None
    )
    value["candidate_scores"] = [
        asdict(candidate) for candidate in result.candidate_scores
    ]
    return value


def identity_event(
    result: IdentityFrameResult,
    versions: Mapping[str, str] | None = None,
) -> dict[str, Any]:
    """Return the compact diagnostic event used by normal JSONL logs."""

    event: dict[str, Any] = {
        "contract_version": result.contract_version,
        "config_id": result.config_id,
        "model_id": result.model_id,
        "resolved_device": result.resolved_device,
        "target_uid": result.target_uid,
        "source_id": result.source_id,
        "frame_id": result.frame_id,
        "t_capture_ns": result.t_capture_ns,
        "t_start_ns": result.t_start_ns,
        "t_finish_ns": result.t_finish_ns,
        "status": result.status.value,
        "unknown_reason": (
            result.unknown_reason.value
            if result.unknown_reason is not None
            else None
        ),
        "error_code": result.error_code,
        "bound_track_id": result.bound_track_id,
        "candidate_track_id": result.candidate_track_id,
        "best_similarity": result.best_similarity,
        "second_best_similarity": result.second_best_similarity,
        "candidate_count": len(result.candidate_scores),
        "gallery_size": result.gallery_size,
        "rebind_approved": result.rebind_approved,
        "embedding_ms": result.embedding_ms,
        "matching_ms": result.matching_ms,
        "total_ms": result.total_ms,
    }
    if versions is not None:
        event["versions"] = dict(versions)
    return event


def write_jsonl(
    handle: TextIO,
    result: IdentityFrameResult,
    *,
    include_candidate_scores: bool = False,
) -> None:
    value = (
        result_to_dict(result)
        if include_candidate_scores
        else identity_event(result)
    )
    handle.write(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")
    handle.flush()


def append_jsonl(
    path: str | Path,
    result: IdentityFrameResult,
    *,
    include_candidate_scores: bool = False,
) -> None:
    with Path(path).open("a", encoding="utf-8") as handle:
        write_jsonl(
            handle,
            result,
            include_candidate_scores=include_candidate_scores,
        )
