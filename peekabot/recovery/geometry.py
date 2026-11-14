"""Pure 2D collision and visibility functions; no API or perception dependency."""

from math import hypot

from .contracts import Point, Rect, Scene


def distance(a: Point, b: Point) -> float:
    """Input: two world points. Output: Euclidean distance in metres."""
    return hypot(a.x - b.x, a.y - b.y)


def inflate(rect: Rect, margin: float) -> Rect:
    """Input: footprint and nonnegative margin. Output: conservative AABB."""
    if margin < 0:
        raise ValueError("Negative clearance")
    return Rect(rect.xmin - margin, rect.ymin - margin, rect.xmax + margin, rect.ymax + margin)


def contains(rect: Rect, p: Point) -> bool:
    """Return whether a point lies on or inside the closed rectangle."""
    return rect.xmin <= p.x <= rect.xmax and rect.ymin <= p.y <= rect.ymax


def intersects(a: Point, b: Point, rect: Rect) -> bool:
    """Input: segment and rectangle. Output: intersection, including touching.

    Slab clipping keeps the overlapping parameter interval t in [0,1].
    Parallel segments are rejected only when outside that axis's slab.
    """
    low, high = 0.0, 1.0
    for start, delta, lower, upper in (
        (a.x, b.x - a.x, rect.xmin, rect.xmax),
        (a.y, b.y - a.y, rect.ymin, rect.ymax),
    ):
        if abs(delta) < 1e-12:
            if start < lower or start > upper:
                return False
        else:
            t1, t2 = sorted(((lower - start) / delta, (upper - start) / delta))
            low, high = max(low, t1), min(high, t2)
            if low > high:
                return False
    return True


def free(scene: Scene, p: Point) -> bool:
    """Check observer clearance from obstacles and workspace boundaries."""
    c = scene.clearance
    return (
        c <= p.x <= scene.width - c
        and c <= p.y <= scene.height - c
        and not any(contains(inflate(r, c), p) for r in scene.obstacles)
    )


def traversable(scene: Scene, a: Point, b: Point) -> bool:
    """Return whether the complete observer segment has footprint clearance."""
    return (
        free(scene, a)
        and free(scene, b)
        and not any(intersects(a, b, inflate(r, scene.clearance)) for r in scene.obstacles)
    )


def visible(scene: Scene, observer: Point) -> bool:
    """Check target sightline against raw footprints, not robot inflation.

    Assumes fixed viewing height, tall opaque obstacles, and target-facing
    camera orientation; this is a supplied-map visibility model, not depth.
    """
    return not any(intersects(observer, scene.target, r) for r in scene.obstacles)
