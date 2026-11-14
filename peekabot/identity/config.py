"""Configuration for the identity verification pipeline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, fields
import hashlib
import json
import math
from pathlib import Path
from typing import Any, Mapping

from .models import CONTRACT_VERSION


@dataclass(frozen=True)
class BackendSettings:
    provider: str = "osnet"
    model_id: str = "osnet_x0_25"
    weights_id: str = "osnet_x0_25_msmt17"
    device: str = "auto"
    batch_size: int = 8


@dataclass(frozen=True)
class CropSettings:
    horizontal_padding_fraction: float = 0.05
    vertical_padding_fraction: float = 0.02
    minimum_width_px: int = 24
    minimum_height_px: int = 48
    minimum_area_px: int = 2304
    minimum_detector_score: float = 0.25
    maximum_border_clip_fraction: float = 0.35


@dataclass(frozen=True)
class MatchingSettings:
    similarity: str = "cosine"
    match_threshold: float = 0.65
    ambiguity_margin: float = 0.05
    reacquisition_confirmations: int = 3
    bound_track_confirmations: int = 1


@dataclass(frozen=True)
class GallerySettings:
    initial_target_size: int = 5
    maximum_size: int = 12
    update_threshold: float = 0.80
    update_minimum_margin: float = 0.10
    minimum_update_interval_frames: int = 5


@dataclass(frozen=True)
class RuntimeSettings:
    stale_after_s_from_capture: float = 0.30
    warmup_batches: int = 1
    fail_fast_on_invalid_config: bool = True


@dataclass(frozen=True)
class IdentityConfig:
    contract_version: str = CONTRACT_VERSION
    backend: BackendSettings = BackendSettings()
    crop: CropSettings = CropSettings()
    matching: MatchingSettings = MatchingSettings()
    gallery: GallerySettings = GallerySettings()
    runtime: RuntimeSettings = RuntimeSettings()

    def __post_init__(self) -> None:
        if self.contract_version != CONTRACT_VERSION:
            raise ValueError(f"unsupported contract_version: {self.contract_version}")

        backend = self.backend
        if not all((backend.provider, backend.model_id, backend.weights_id, backend.device)):
            raise ValueError("backend identifiers and device must be nonempty")
        _require_positive_int(backend.batch_size, "backend.batch_size")

        crop = self.crop
        _require_fraction(crop.horizontal_padding_fraction, "crop.horizontal_padding_fraction")
        _require_fraction(crop.vertical_padding_fraction, "crop.vertical_padding_fraction")
        _require_fraction(crop.minimum_detector_score, "crop.minimum_detector_score")
        _require_fraction(crop.maximum_border_clip_fraction, "crop.maximum_border_clip_fraction")
        for name in ("minimum_width_px", "minimum_height_px", "minimum_area_px"):
            if getattr(crop, name) < 0:
                raise ValueError(f"crop.{name} must be nonnegative")

        matching = self.matching
        if matching.similarity != "cosine":
            raise ValueError("matching.similarity must be cosine")
        _require_similarity(matching.match_threshold, "matching.match_threshold")
        if not math.isfinite(matching.ambiguity_margin) or not 0 <= matching.ambiguity_margin <= 2:
            raise ValueError("matching.ambiguity_margin must be in [0, 2]")
        _require_positive_int(
            matching.reacquisition_confirmations,
            "matching.reacquisition_confirmations",
        )
        _require_positive_int(
            matching.bound_track_confirmations,
            "matching.bound_track_confirmations",
        )

        gallery = self.gallery
        _require_positive_int(gallery.initial_target_size, "gallery.initial_target_size")
        _require_positive_int(gallery.maximum_size, "gallery.maximum_size")
        _require_positive_int(
            gallery.minimum_update_interval_frames,
            "gallery.minimum_update_interval_frames",
        )
        _require_similarity(gallery.update_threshold, "gallery.update_threshold")
        if not math.isfinite(gallery.update_minimum_margin) or not 0 <= gallery.update_minimum_margin <= 2:
            raise ValueError("gallery.update_minimum_margin must be in [0, 2]")
        if gallery.maximum_size < gallery.initial_target_size:
            raise ValueError("gallery.maximum_size must cover initial_target_size")
        if gallery.update_threshold < matching.match_threshold:
            raise ValueError("gallery.update_threshold must be at least match_threshold")
        if gallery.update_minimum_margin < matching.ambiguity_margin:
            raise ValueError("gallery update margin must be at least ambiguity_margin")

        runtime = self.runtime
        if not math.isfinite(runtime.stale_after_s_from_capture) or runtime.stale_after_s_from_capture <= 0:
            raise ValueError("runtime.stale_after_s_from_capture must be positive")
        if runtime.warmup_batches < 0:
            raise ValueError("runtime.warmup_batches must be nonnegative")

    @classmethod
    def from_mapping(cls, value: Mapping[str, Any]) -> "IdentityConfig":
        _reject_unknown(value, cls, "root")
        backend = _section(value, "backend", BackendSettings)
        crop = _section(value, "crop", CropSettings)
        matching = _section(value, "matching", MatchingSettings)
        gallery = _section(value, "gallery", GallerySettings)
        runtime = _section(value, "runtime", RuntimeSettings)
        try:
            return cls(
                contract_version=value.get("contract_version", CONTRACT_VERSION),
                backend=BackendSettings(**backend),
                crop=CropSettings(**crop),
                matching=MatchingSettings(**matching),
                gallery=GallerySettings(**gallery),
                runtime=RuntimeSettings(**runtime),
            )
        except TypeError as exc:
            raise ValueError(f"invalid identity configuration: {exc}") from exc

    @classmethod
    def from_yaml(cls, path: str | Path) -> "IdentityConfig":
        try:
            import yaml
        except ImportError as exc:
            raise RuntimeError("PyYAML is required to load identity configuration") from exc

        with Path(path).open("r", encoding="utf-8") as handle:
            value = yaml.safe_load(handle)
        if not isinstance(value, Mapping):
            raise ValueError("identity configuration root must be a mapping")
        return cls.from_mapping(value)

    def config_id(self, resolved_device: str) -> str:
        payload = asdict(self)
        payload["backend"]["device"] = resolved_device
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        digest = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        return f"cfg:{digest[:16]}"


def _section(
    root: Mapping[str, Any],
    name: str,
    target: type[Any],
) -> Mapping[str, Any]:
    value = root.get(name, {})
    if not isinstance(value, Mapping):
        raise ValueError(f"{name} must be a mapping")
    _reject_unknown(value, target, name)
    return value


def _reject_unknown(value: Mapping[str, Any], target: type[Any], name: str) -> None:
    allowed = {field.name for field in fields(target)}
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise ValueError(f"unsupported {name} field(s): {', '.join(unknown)}")


def _require_positive_int(value: int, name: str) -> None:
    if type(value) is not int or value < 1:
        raise ValueError(f"{name} must be a positive integer")


def _require_fraction(value: float, name: str) -> None:
    if not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError(f"{name} must be in [0, 1]")


def _require_similarity(value: float, name: str) -> None:
    if not math.isfinite(value) or not -1 <= value <= 1:
        raise ValueError(f"{name} must be in [-1, 1]")
