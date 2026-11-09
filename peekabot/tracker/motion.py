"""Short-horizon target prediction in stationary-camera image coordinates."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MotionPrediction:
    center: tuple[float, float]
    velocity_px_s: tuple[float, float]
    seconds_missing: float
    search_radius_px: float


def predict_motion(history, t_capture_ns: int) -> MotionPrediction | None:
    """Predict from the latest uninterrupted observations (oldest first)."""
    if not history:
        return None

    last = history[-1]
    elapsed = (t_capture_ns - last["t_capture_ns"]) / 1e9
    if not 0 <= elapsed <= 1.5:
        return None

    # fit a line to recent samples; don't estimate velocity across an occlusion
    samples = [last]
    for observation in reversed(list(history)[:-1]):
        newer = samples[-1]
        if observation["frame_id"] + 1 != newer["frame_id"]:
            break
        if observation["t_capture_ns"] >= newer["t_capture_ns"]:
            break
        if last["t_capture_ns"] - observation["t_capture_ns"] > 500_000_000:
            break
        samples.append(observation)

    times = [(s["t_capture_ns"] - last["t_capture_ns"]) / 1e9 for s in samples]
    mean_time = sum(times) / len(times)
    offsets = [t - mean_time for t in times]
    variance = sum(t * t for t in offsets)
    velocity = (0.0, 0.0)
    if len(samples) >= 3 and -times[-1] >= 0.05:
        velocity = tuple(
            sum(dt * s["center"][axis] for dt, s in zip(offsets, samples)) / variance
            for axis in range(2)
        )

    # anchor to the last measured center and widen the search region over time
    center = tuple(p + v * elapsed for p, v in zip(last["center"], velocity))
    return MotionPrediction(center, velocity, elapsed, 20.0 + 80.0 * elapsed)
