"""Robust local surface measurement; heuristic quality is not confidence."""

from dataclasses import asdict, dataclass

import numpy as np

from .contracts import Camera, DepthResult


@dataclass(frozen=True)
class Selection:
    """Exact depth-frame undistorted pixel, square patch radius and selection ID.

    u/v use the depth result's coordinate grid (raw only without intrinsics).
    Runtime rebinds a declared fixed-screen point to each exact frame; this is
    not object tracking. radius is in original-resolution pixels.
    """

    run_id: str
    source_id: str
    frame_id: int
    u: float
    v: float
    selection_id: str
    radius: int = 5


@dataclass(frozen=True)
class Policy:
    """Engineering rejection thresholds, not calibrated probability limits."""

    min_count: int = 25
    min_coverage: float = 0.8
    max_relative_spread: float = 0.25
    max_center_difference: float = 0.15

    def __post_init__(self):
        """Refuse impossible policies rather than silently accepting all samples."""
        if (
            type(self.min_count) is not int
            or self.min_count < 1
            or not 0 < self.min_coverage <= 1
            or not np.isfinite(
                [self.max_relative_spread, self.max_center_difference]
            ).all()
            or min(self.max_relative_spread, self.max_center_difference) <= 0
        ):
            raise ValueError("Invalid measurement policy")


@dataclass(frozen=True)
class SurfaceMeasurement:
    """Compact exact-frame result; forward Z and ray range are separate metres.

    valid means patch depth passed. range_m additionally needs matching K.
    patch_xyxy is half-open in the depth grid. spread_m is q90-q10, a heuristic
    mixture diagnostic, not a confidence interval or whole-obstacle clearance.
    """

    run_id: str
    source_id: str
    frame_id: int
    t_capture_ns: int
    t_complete_ns: int
    selection_id: str
    pixel: tuple
    patch_xyxy: tuple
    valid: bool
    reason: str
    forward_depth_m: float | None
    range_m: float | None
    sample_count: int
    coverage: float
    spread_m: float | None
    calibration_id: str | None
    model_id: str
    checkpoint_id: str
    device: str
    precision: str
    coordinate_frame: str
    units: str = "metres"
    axis_depth_convention: str = "camera_Z_forward"

    def json(self):
        """JSON-ready metadata only; never serialize image/depth arrays into logs."""
        return asdict(self)


def measure_surface(
    depth: DepthResult,
    selection: Selection,
    camera: Camera | None = None,
    policy: Policy = Policy(),
) -> SurfaceMeasurement:
    """Measure a small approximately uniform visible surface patch.

    Representative axis Z is the median of valid pixels; ray range uses this Z
    at the selected centre with inverse(K). Reject broad mixtures and a centre
    inconsistent with its patch median, but semantic obstacle identity is not
    established. All mismatches/invalid selections return an invalid result;
    no heuristic is presented as calibrated confidence. No input is mutated.
    """
    f = depth.frame
    u, v = selection.u, selection.v
    r = selection.radius
    reason = "ok"
    box = ()
    n = 0
    coverage = 0.0
    spread = z = ray = None
    if (selection.run_id, selection.source_id, selection.frame_id) != (
        f.run_id,
        f.source_id,
        f.frame_id,
    ):
        reason = "frame_selection_mismatch"
    elif camera and (
        camera.calibration_id != depth.calibration_id
        or camera.camera_key != f.camera_key
        or (camera.height, camera.width) != depth.z_m.shape
    ):
        reason = "calibration_mismatch"
    elif camera is None and depth.calibration_id is not None:
        reason = "calibration_required_for_alignment"
    elif not np.isfinite([u, v]).all() or type(r) is not int or not 1 <= r <= 15:
        reason = "invalid_selection"
    else:
        x, y = round(u), round(v)
        h, w = depth.z_m.shape
        if x - r < 0 or y - r < 0 or x + r >= w or y + r >= h:
            reason = "patch_outside_image"
        else:
            box = (x - r, y - r, x + r + 1, y + r + 1)
            values = depth.z_m[y - r : y + r + 1, x - r : x + r + 1]
            mask = depth.valid[y - r : y + r + 1, x - r : x + r + 1]
            good = values[mask]
            n = len(good)
            coverage = n / values.size
            if n < policy.min_count or coverage < policy.min_coverage:
                reason = "insufficient_valid_pixels"
            elif not depth.valid[y, x]:
                reason = "invalid_centre"
            else:
                med = float(np.median(good))
                spread = float(np.quantile(good, 0.9) - np.quantile(good, 0.1))
                if (
                    spread / med > policy.max_relative_spread
                    or abs(float(depth.z_m[y, x]) - med) / med
                    > policy.max_center_difference
                ):
                    reason = "mixed_surface_patch"
                else:
                    z = med
                    if camera:
                        ray = camera.range(z, u, v)
                    else:
                        reason = "forward_only_missing_intrinsics"
    return SurfaceMeasurement(
        f.run_id,
        f.source_id,
        f.frame_id,
        f.t_capture_ns,
        depth.t_complete_ns,
        selection.selection_id,
        (u, v),
        box,
        z is not None,
        reason,
        z,
        ray,
        n,
        coverage,
        spread,
        depth.calibration_id,
        depth.model_id,
        depth.checkpoint_id,
        depth.device,
        depth.precision,
        "undistorted_image_pixels" if depth.calibration_id else "raw_image_pixels",
    )
