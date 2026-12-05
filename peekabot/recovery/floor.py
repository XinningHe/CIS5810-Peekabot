"""Source-scoped planar measurements; no metric output without measured calibration.

World points are user-measured floor coordinates, not recovered 3D structure.
The camera ground origin must use that same coordinate frame. Person centers
are never projected; optional bbox-bottom proxies require a feet-visible declaration.
"""

from collections import deque
from math import cos, hypot, sin, tau
from uuid import uuid4

import numpy as np

from peekabot.tracker.motion import predict_motion


def hull(points):
    """Counterclockwise convex hull, excluding collinear interior points."""
    points = sorted(set(tuple(map(float, p)) for p in points))

    def cross(a, b, c):
        """Signed planar turn."""
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])

    halves = []
    for part in (points, list(reversed(points))):
        half = []
        for p in part:
            while len(half) >= 2 and cross(half[-2], half[-1], p) <= 1e-10:
                half.pop()
            half.append(p)
        halves.append(half[:-1])
    return halves[0] + halves[1]


def inside(p, polygon):
    """Closed convex-polygon containment."""
    return len(polygon) >= 3 and all(
        (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0]) >= -1e-8
        for a, b in zip(polygon, polygon[1:] + polygon[:1])
    )


def clip(subject, boundary):
    """Intersect convex polygons; no extrapolation outside calibrated floor."""
    if len(subject) < 3 or len(boundary) < 3:
        return []
    result = list(subject)
    for a, b in zip(boundary, boundary[1:] + boundary[:1]):
        old, result = result, []
        if not old:
            break

        def signed(p):
            """Signed distance numerator from a clipping edge."""
            return (b[0] - a[0]) * (p[1] - a[1]) - (b[1] - a[1]) * (p[0] - a[0])

        for p, q in zip(old, old[1:] + old[:1]):
            sp, sq = signed(p), signed(q)
            if sp >= 0:
                result.append(p)
            if (sp >= 0) != (sq >= 0):
                f = sp / (sp - sq)
                result.append([p[i] + f * (q[i] - p[i]) for i in (0, 1)])
    result = hull(result) if len(result) >= 3 else []
    return result if len(result) >= 3 else []


def segment_range(origin, a, b):
    """Horizontal distance from a supplied origin to a marked floor segment."""
    delta = np.asarray(b) - a
    denom = float(delta @ delta)
    t = (
        0
        if denom == 0
        else float(np.clip((np.asarray(origin) - a) @ delta / denom, 0, 1))
    )
    point = np.asarray(a) + t * delta
    return hypot(*(point - origin))


class FloorCalibration:
    """Normalized DLT mapping, restricted to the convex calibration footprint."""

    def __init__(self, points, image_size, camera_origin):
        """Fit >=4 measured [image x,y, floor x,y] pairs; reject degeneracy."""
        data = np.asarray(points, dtype=float)
        if (
            data.ndim != 2
            or data.shape[1] != 4
            or not 4 <= len(data) <= 32
            or not np.isfinite(data).all()
        ):
            raise ValueError("Need 4–32 finite measured image/floor correspondences")
        if len(image_size) != 2 or any(
            type(v) is not int or not 0 < v <= 8192 for v in image_size
        ):
            raise ValueError("Invalid calibration image dimensions")
        self.camera = np.asarray(camera_origin, dtype=float)
        if (
            self.camera.shape != (2,)
            or not np.isfinite(self.camera).all()
            or np.max(np.abs(self.camera)) > 100
        ):
            raise ValueError("Camera ground origin must be finite floor metres")
        self.pixels = data[:, :2]
        world = data[:, 2:]
        if np.max(np.abs(world)) > 100 or any(
            not (0 <= p[0] <= image_size[0] and 0 <= p[1] <= image_size[1])
            for p in self.pixels
        ):
            raise ValueError("Calibration coordinates outside supported bounds")
        self.image_hull = hull(self.pixels)
        self.world_hull = hull(world)
        if (
            len(self.image_hull) < 4
            or len(self.world_hull) < 4
            or len(set(map(tuple, self.pixels))) != len(data)
            or len(set(map(tuple, world))) != len(data)
        ):
            raise ValueError("Calibration needs distinct non-collinear floor corners")

        def normalize(p):
            """Center/scale coordinates before solving the homogeneous system."""
            center = p.mean(axis=0)
            scale = np.sqrt(2) / np.mean(np.linalg.norm(p - center, axis=1))
            transform = np.array(
                [
                    [scale, 0, -scale * center[0]],
                    [0, scale, -scale * center[1]],
                    [0, 0, 1],
                ]
            )
            return (p - center) * scale, transform

        src, ts = normalize(self.pixels)
        dst, td = normalize(world)
        rows = []
        for (u, v), (x, y) in zip(src, dst):
            rows.extend(
                [
                    [-u, -v, -1, 0, 0, 0, u * x, v * x, x],
                    [0, 0, 0, -u, -v, -1, u * y, v * y, y],
                ]
            )
        rows = np.asarray(rows)
        if np.linalg.matrix_rank(rows) < 8:
            raise ValueError("Degenerate calibration")
        _, _, vt = np.linalg.svd(rows, full_matrices=True)
        hn = vt[-1].reshape(3, 3)
        if np.linalg.cond(hn) > 1e8:
            raise ValueError("Unstable calibration")
        self.matrix = np.linalg.inv(td) @ hn @ ts
        self.matrix /= np.linalg.norm(self.matrix)
        denoms = np.c_[self.pixels, np.ones(len(data))] @ self.matrix[2]
        if np.min(np.abs(denoms)) < 1e-8 or np.min(denoms) * np.max(denoms) <= 0:
            raise ValueError("Calibration crosses the projective horizon")
        projected = np.array([self._project(p) for p in self.pixels])
        self.fit_rms_m = float(
            np.sqrt(np.mean(np.sum((projected - world) ** 2, axis=1)))
        )
        span = np.linalg.norm(np.ptp(world, axis=0))
        if self.fit_rms_m > max(0.01, 0.02 * span):
            raise ValueError("Correspondences do not fit one floor plane")
        self.image_size = list(image_size)
        self.id = str(uuid4())

    def _project(self, p):
        """Project a validated point with a finite homogeneous denominator."""
        value = self.matrix @ np.array([*p, 1.0])
        if abs(value[2]) < 1e-8:
            raise ValueError("Projection near horizon")
        out = value[:2] / value[2]
        if not np.isfinite(out).all() or np.max(np.abs(out)) > 100:
            raise ValueError("Unbounded floor projection")
        return out.tolist()

    def project(self, p):
        """Return metres only inside the measured image hull; otherwise None."""
        if len(p) != 2 or not np.isfinite(p).all() or not inside(p, self.image_hull):
            return None
        return self._project(p)

    def describe(self):
        """Fit residual is training consistency, never held-out range accuracy."""
        return dict(
            id=self.id,
            image_size=self.image_size,
            camera_origin_m=self.camera.tolist(),
            floor_hull_m=self.world_hull,
            image_hull_px=self.image_hull,
            fit_rms_m=self.fit_rms_m,
            note="Fit residual is not independent accuracy",
        )


class SpatialSession:
    """Calibrated obstacle measurements and explicitly conditional loss regions."""

    def __init__(self):
        """Start unavailable; never synthesize a default metric calibration."""
        self.calibration = None
        self.obstacle = None
        self.history = deque(maxlen=60)
        self.feet_visible = False
        self.assume_behind = False
        self.reason = "not_calibrated"
        self.source_id = None

    def invalidate(self, reason):
        """Camera/source changes invalidate measurements and all spatial history."""
        self.calibration = None
        self.obstacle = None
        self.history.clear()
        self.reason = reason
        self.feet_visible = False
        self.assume_behind = False

    def calibrate(self, points, image_size, camera_origin):
        """Replace calibration only after validation succeeds."""
        value = FloorCalibration(points, image_size, camera_origin)
        self.calibration = value
        self.obstacle = None
        self.history.clear()
        self.reason = "calibrated"
        self.feet_visible = self.assume_behind = False
        return value.describe()

    def mark_obstacle(self, pixels, measurement_id):
        """Manual floor-contact point/visible base endpoints, not obstacle detection."""
        if not self.calibration:
            raise ValueError("Calibrate measured floor points first")
        if not 1 <= len(pixels) <= 2:
            raise ValueError("Mark one base point or two base endpoints")
        floor = [self.calibration.project(p) for p in pixels]
        if any(p is None for p in floor):
            raise ValueError("Obstacle base outside calibrated area")
        a, b = np.asarray(floor[0]), np.asarray(floor[-1])
        if len(floor) == 2 and hypot(*(b - a)) < 0.01:
            raise ValueError("Base endpoints too close")
        self.obstacle = dict(
            measurement_id=measurement_id,
            calibration_id=self.calibration.id,
            pixels=pixels,
            base_points_m=floor,
            horizontal_range_m=segment_range(self.calibration.camera, a, b),
            base_width_m=hypot(*(b - a)) if len(floor) == 2 else None,
            calibration_overlap=any(
                np.linalg.norm(np.asarray(p) - c) <= 2
                for p in pixels
                for c in self.calibration.pixels
            ),
            method="manual floor contact; horizontal range from supplied camera ground origin",
        )
        return self.obstacle

    def view(self):
        """Static scene state; dynamic hypotheses are recomputed per frame."""
        return dict(
            available=bool(self.calibration),
            reason=self.reason,
            calibration=self.calibration.describe() if self.calibration else None,
            obstacle=self.obstacle,
            feet_proxy_enabled=self.feet_visible,
            behind_assumption=self.assume_behind,
            person_proxy_m=None,
            possible_region_m=None,
            conditional_occlusion=None,
            uncertainty_kind="heuristic, not a calibrated confidence interval",
        )

    def update(self, frame, accepted, stationary, stamp):
        """Publish a separate spatial event; never alter pixel evidence or planner target."""
        if self.source_id not in (None, frame.source_id):
            self.invalidate("source_changed")
        self.source_id = frame.source_id
        if not stationary and self.calibration:
            self.invalidate("camera_moving")
        if (
            self.calibration
            and list(frame.rgb.shape[1::-1]) != self.calibration.image_size
        ):
            self.invalidate("image_size_changed")
        result = self.view()
        if not self.calibration:
            return result
        if not self.feet_visible:
            self.history.clear()
            result["proxy_reason"] = "feet_proxy_disabled"
            return result
        if accepted is not None and self.feet_visible:
            x1, y1, x2, y2 = accepted["bbox_xyxy"]
            p = ((x1 + x2) / 2, y2)
            if self.calibration.project(p) is None:
                self.history.clear()
                result["proxy_reason"] = "observed_foot_outside_calibrated_area"
                return result
            else:
                if (
                    self.history
                    and self.history[-1]["track_id"] != accepted["track_id"]
                ):
                    self.history.clear()
                self.history.append(
                    dict(
                        frame_id=frame.frame_id,
                        t_capture_ns=stamp,
                        center=p,
                        track_id=accepted["track_id"],
                    )
                )
        prediction = predict_motion(self.history, stamp, "gap_tolerant")
        if prediction:
            result["person_proxy_m"] = self.calibration.project(prediction.center)
            ring = [
                self.calibration.project(
                    (
                        prediction.center[0]
                        + prediction.search_radius_px * cos(tau * i / 24),
                        prediction.center[1]
                        + prediction.search_radius_px * sin(tau * i / 24),
                    )
                )
                for i in range(24)
            ]
            if all(p is not None for p in ring):
                result["possible_region_m"] = hull(ring)
            if (
                accepted is None
                and self.assume_behind
                and self.obstacle
                and len(self.obstacle["base_points_m"]) == 2
            ):
                a, b = [np.asarray(p) for p in self.obstacle["base_points_m"]]
                o = self.calibration.camera
                far = 2 * max(
                    hypot(*(np.asarray(p) - o)) for p in self.calibration.world_hull
                )
                if min(hypot(*(a - o)), hypot(*(b - o))) > 0.01:
                    shadow = clip(
                        hull(
                            [
                                a,
                                b,
                                b + (b - o) / np.linalg.norm(b - o) * far,
                                a + (a - o) / np.linalg.norm(a - o) * far,
                            ]
                        ),
                        self.calibration.world_hull,
                    )
                    computable = bool(result["possible_region_m"] and shadow)
                    region = (
                        clip(result["possible_region_m"], shadow) if computable else []
                    )
                    result["conditional_occlusion"] = dict(
                        region_m=region,
                        minimum_range_m=min(
                            segment_range(o, np.asarray(a), np.asarray(b))
                            for a, b in zip(region, region[1:] + region[:1])
                        )
                        if region
                        else None,
                        assumption="IF behind marked base segment AND within motion region; not established by disappearance",
                        consistent=bool(region) if computable else None,
                        reason="computed_intersection"
                        if computable
                        else "region_outside_calibrated_area_or_degenerate_shadow",
                    )
        return result
