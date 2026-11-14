"""Immutable, validated data shared by modules. World coordinates use metres."""

from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Point:
    """Input: finite x/y metres. Output: immutable world-plane position."""

    x: float
    y: float

    def __post_init__(self):
        """Reject NaN/infinity before geometry or grid indexing."""
        if not all(isfinite(v) for v in (self.x, self.y)):
            raise ValueError("Point coordinates must be finite")


@dataclass(frozen=True)
class Rect:
    """Input: ordered min/max bounds. Output: closed obstacle footprint."""

    xmin: float
    ymin: float
    xmax: float
    ymax: float

    def __post_init__(self):
        """Reject degenerate or nonfinite obstacles."""
        if (
            not all(isfinite(v) for v in (self.xmin, self.ymin, self.xmax, self.ymax))
            or self.xmin >= self.xmax
            or self.ymin >= self.ymax
        ):
            raise ValueError("Rectangle must have finite, increasing bounds")


@dataclass(frozen=True)
class Scene:
    """Known workspace, obstacles, fixed target, supplied camera, and clearance."""

    width: float = 4.0
    height: float = 3.0
    obstacles: tuple[Rect, ...] = (Rect(1.6, 1.1, 2.4, 1.7),)
    target: Point = Point(2.0, 2.4)
    camera: Point = Point(2.0, 0.5)
    clearance: float = 0.12
    resolution: float = 0.1
    budget: float = 4.0

    def __post_init__(self):
        """Validate bounded workload and all geometry before accepting a map."""
        if not all(
            isfinite(v)
            for v in (self.width, self.height, self.clearance, self.resolution, self.budget)
        ):
            raise ValueError("Scene parameters must be finite")
        if not (
            0 < self.width <= 20
            and 0 < self.height <= 20
            and 0.05 <= self.resolution <= 1
            and 0 <= self.clearance < min(self.width, self.height) / 2
            and 0 < self.budget <= 100
        ):
            raise ValueError("Scene dimensions, resolution, clearance, or budget out of range")
        if len(self.obstacles) > 30:
            raise ValueError("At most 30 obstacles supported")
        if (self.width / self.resolution + 1) * (self.height / self.resolution + 1) > 10_000:
            raise ValueError("Grid exceeds 10,000 vertices; increase resolution")
        for p in (self.target, self.camera):
            if not (0 <= p.x <= self.width and 0 <= p.y <= self.height):
                raise ValueError("Target/camera outside workspace")
        for r in self.obstacles:
            if not (0 <= r.xmin < r.xmax <= self.width and 0 <= r.ymin < r.ymax <= self.height):
                raise ValueError("Obstacle outside workspace")
            for p in (self.target, self.camera):
                if r.xmin <= p.x <= r.xmax and r.ymin <= p.y <= r.ymax:
                    raise ValueError("Target/camera inside obstacle")
