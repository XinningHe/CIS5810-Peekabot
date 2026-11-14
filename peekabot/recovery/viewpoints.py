"""Rank reachable, target-facing viewpoints by travel distance."""

from dataclasses import dataclass
from math import atan2, cos, sin, tau

from .contracts import Point, Scene
from .geometry import free, visible
from .planning import path_length, plan_path


@dataclass(frozen=True)
class Candidate:
    """Output: sampled position, rejection reason or travel cost and safe path."""

    position: Point
    reason: str
    cost: float | None = None
    path: tuple[Point, ...] = ()


@dataclass(frozen=True)
class RecoveryPlan:
    """Output: selected candidate, all evaluations, and target-facing yaw radians."""

    selected: Candidate | None
    candidates: tuple[Candidate, ...]
    yaw: float | None


def choose_viewpoint(
    scene: Scene, camera: Point, radius: float = 1.0, samples: int = 16
) -> RecoveryPlan:
    """Input: scene, current pose, target ring radius and sample count.

    Output: shortest feasible recovery route within path-length budget.
    Every candidate is aimed at the target, which puts it in the image centre.
    Equal costs resolve in ring order. No claim of learned visibility scoring.
    """
    if not 0.2 <= radius <= 5 or not 4 <= samples <= 64:
        raise ValueError("Invalid ring radius or sample count")
    candidates = []
    for i in range(samples):
        angle = tau * i / samples
        p = Point(scene.target.x + radius * cos(angle), scene.target.y + radius * sin(angle))
        if not free(scene, p):
            candidates.append(Candidate(p, "occupied_or_outside"))
        elif not visible(scene, p):
            candidates.append(Candidate(p, "occluded"))
        else:
            path = plan_path(scene, camera, p)
            if path is None:
                candidates.append(Candidate(p, "unreachable"))
            else:
                cost = path_length(path)
                candidates.append(
                    Candidate(p, "feasible" if cost <= scene.budget else "over_budget", cost, path)
                )
    feasible = [c for c in candidates if c.reason == "feasible"]
    chosen = min(feasible, key=lambda c: c.cost) if feasible else None
    yaw = (
        atan2(scene.target.y - chosen.position.y, scene.target.x - chosen.position.x)
        if chosen
        else None
    )
    return RecoveryPlan(chosen, tuple(candidates), yaw)
