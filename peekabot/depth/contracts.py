"""Owned immutable frame/depth arrays and explicit pinhole camera geometry.

RGB is H×W×3 uint8; depth is H×W float32 metres along camera +Z, not ray range.
Arrays are copied and made read-only. Timestamps use host perf_counter_ns.
Image coordinates have top-left origin, +u right, +v down; camera axes +X right,
+Y down, +Z forward. No floor/world coordinates enter this package.
"""

import json
from dataclasses import dataclass, replace
from pathlib import Path

import numpy as np


@dataclass(frozen=True)
class Camera:
    """Intrinsic calibration tied to a named camera and exact raw dimensions.

    K is row-major 3×3; distortion is OpenCV radial/tangential (4/5/8 values).
    Invalid/nonfinite or ambiguous matrices raise ValueError. No focal fallback.
    """

    camera_key: str
    calibration_id: str
    width: int
    height: int
    K: tuple
    distortion: tuple = (0.0, 0.0, 0.0, 0.0, 0.0)
    distortion_model: str = "opencv"

    def __post_init__(self):
        """Validate geometry once; immutable tuple storage prevents later mutation."""
        k = np.asarray(self.K, dtype=float)
        d = np.asarray(self.distortion, dtype=float)
        if (
            not self.camera_key
            or not self.calibration_id
            or type(self.width) is not int
            or type(self.height) is not int
            or min(self.width, self.height) <= 0
            or k.size != 9
            or not np.isfinite(k).all()
            or not np.isfinite(d).all()
            or d.ndim != 1
            or len(d) not in (4, 5, 8)
            or self.distortion_model != "opencv"
        ):
            raise ValueError("Invalid camera calibration/dimensions/distortion model")
        k = k.reshape(3, 3)
        if (
            k[0, 0] <= 0
            or k[1, 1] <= 0
            or not np.allclose(k[2], [0, 0, 1])
            or k[0, 1] != 0
            or k[1, 0] != 0
        ):
            raise ValueError("Need positive focal lengths and standard zero-skew K")
        object.__setattr__(self, "K", tuple(k.ravel().tolist()))
        object.__setattr__(self, "distortion", tuple(d.tolist()))

    @classmethod
    def load(cls, path):
        """Read explicit JSON calibration; invalid schema/fields raise ValueError/TypeError."""
        data = json.loads(Path(path).read_text())
        if (
            not isinstance(data, dict)
            or data.pop("schema", None) != "peekabot-intrinsics/1"
        ):
            raise ValueError("Unknown intrinsic calibration schema")
        try:
            return cls(**data)
        except TypeError as exc:
            raise ValueError("Invalid/missing intrinsic calibration fields") from exc

    def transformed(self, crop, size):
        """Return K after raw crop (x,y,w,h), then resize to (width,height).

        Pixel-centre convention matches OpenCV resize. Distortion coefficients
        are unchanged; calibration ID records the derived image transform.
        Caller must apply this exact crop/resize to images, not only metadata.
        """
        x, y, w, h = crop
        nw, nh = size
        if (
            not all(type(v) is int for v in (*crop, *size))
            or min(w, h, nw, nh) <= 0
            or min(x, y) < 0
            or x + w > self.width
            or y + h > self.height
        ):
            raise ValueError("Invalid crop/resize")
        k = np.array(self.K).reshape(3, 3).copy()
        sx, sy = nw / w, nh / h
        k[0, 0] *= sx
        k[1, 1] *= sy
        k[0, 2] = (k[0, 2] - x + 0.5) * sx - 0.5
        k[1, 2] = (k[1, 2] - y + 0.5) * sy - 0.5
        return replace(
            self,
            width=nw,
            height=nh,
            K=tuple(k.ravel()),
            calibration_id=self.calibration_id + ":" + str((*crop, *size)),
        )

    def undistort(self, rgb):
        """Return full-frame undistorted RGB using unchanged K and dimensions.

        No cropping/new-camera-matrix optimization occurs. Edge validity must be
        tracked independently by the backend. Original input is never modified.
        """
        import cv2

        if rgb.shape[:2] != (self.height, self.width):
            raise ValueError("Calibration/image size mismatch")
        return cv2.undistort(
            rgb, np.array(self.K).reshape(3, 3), np.array(self.distortion)
        )

    def pixel(self, u, v):
        """Map raw pixel to undistorted pixel with the matching unchanged K."""
        import cv2

        k = np.array(self.K).reshape(3, 3)
        p = cv2.undistortPoints(
            np.array([[[u, v]]], dtype=float), k, np.array(self.distortion), P=k
        )
        if not np.isfinite(p).all():
            raise ValueError("Calibration produced a nonfinite undistorted pixel")
        return tuple(p[0, 0])

    def raw_pixels(self, points):
        """Reproject undistorted patch corners to raw distorted image pixels.

        Returns a JSON-ready Nx2 list using this calibration's K/distortion.
        Used only to show the sampled patch on its exact original RGB image.
        """
        import cv2

        k = np.array(self.K).reshape(3, 3)
        rays = np.linalg.solve(k, np.c_[points, np.ones(len(points))].T).T
        out, _ = cv2.projectPoints(
            rays, np.zeros(3), np.zeros(3), k, np.array(self.distortion)
        )
        return out[:, 0, :].tolist()

    def range(self, z, u, v):
        """Compute ray range for undistorted pixel and camera-axis Z; metres.

        Nonpositive/nonfinite Z or coordinates raise ValueError. No uncertainty
        calibration is implied by this deterministic geometric conversion.
        """
        if not np.isfinite([z, u, v]).all() or z <= 0:
            raise ValueError("Invalid point/depth")
        ray = np.linalg.solve(np.array(self.K).reshape(3, 3), [u, v, 1.0])
        return float(z * np.linalg.norm(ray))


@dataclass(frozen=True)
class Frame:
    """Owned original RGB frame; source/run/frame IDs identify exact acquisition.

    camera_key is hardware/recording identity, distinct from run-scoped source_id.
    Capture timestamps are host monotonic ns, not sensor-provided exposure times.
    """

    run_id: str
    source_id: str
    frame_id: int
    t_capture_ns: int
    camera_key: str
    rgb: np.ndarray

    def __post_init__(self):
        """Copy uint8 RGB; invalid dimensions/types/identifiers raise ValueError."""
        a = np.asarray(self.rgb)
        if (
            a.ndim != 3
            or a.shape[2] != 3
            or min(a.shape[:2]) <= 0
            or a.dtype != np.uint8
            or not self.run_id
            or not self.source_id
            or not self.camera_key
            or type(self.frame_id) is not int
            or self.frame_id < 0
            or type(self.t_capture_ns) is not int
            or self.t_capture_ns < 0
        ):
            raise ValueError("Invalid RGB frame contract")
        a = a.copy()
        a.flags.writeable = False
        object.__setattr__(self, "rgb", a)


@dataclass(frozen=True)
class DepthResult:
    """Aligned full-frame axis-depth and validity, never colorized display data.

    z_m: owned read-only H×W float32; valid: owned read-only H×W bool.
    With calibration_id, pixels are undistorted using that K; otherwise raw.
    NaN/invalid values are allowed only where valid is false. Errors are exposed
    by the worker rather than fabricated arrays. Completion uses host ns.
    """

    frame: Frame
    z_m: np.ndarray
    valid: np.ndarray
    t_complete_ns: int
    model_id: str
    checkpoint_id: str
    calibration_id: str | None
    device: str
    precision: str = "float32"
    input_size: int | None = None

    def __post_init__(self):
        """Validate exact image alignment, timestamp order and numeric validity."""
        z = np.asarray(self.z_m, dtype=np.float32).copy()
        v = np.asarray(self.valid, dtype=bool).copy()
        if (
            z.shape != self.frame.rgb.shape[:2]
            or v.shape != z.shape
            or type(self.t_complete_ns) is not int
            or self.t_complete_ns < self.frame.t_capture_ns
            or not self.model_id
            or not self.checkpoint_id
            or np.any(v & (~np.isfinite(z) | (z <= 0)))
        ):
            raise ValueError("Invalid depth alignment/timestamps/valid pixels")
        z.flags.writeable = v.flags.writeable = False
        object.__setattr__(self, "z_m", z)
        object.__setattr__(self, "valid", v)
