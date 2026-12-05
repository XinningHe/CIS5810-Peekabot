"""Short-horizon target prediction in stationary-camera image coordinates."""

from dataclasses import dataclass


@dataclass(frozen=True)
class MotionPrediction:
    center: tuple[float, float]
    velocity_px_s: tuple[float, float]
    seconds_missing: float
    search_radius_px: float


def predict_motion(
    history, t_capture_ns: int, policy: str = "baseline"
) -> MotionPrediction | None:
    """Predict from accepted history (oldest first) using the selected gap policy."""
    if not history:
        return None

    last = history[-1]
    elapsed = (t_capture_ns - last["t_capture_ns"]) / 1e9
    if not 0 <= elapsed <= 1.5:
        return None

    samples = fit_samples(history, policy)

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


def fit_samples(history, policy="baseline"):
    """Newest-first samples, bounded by time and a maximum observation gap.

    Gap-tolerant mode accepts skipped frame IDs, never a gap longer than 0.3s.
    Its 1s window supports sparse accepted observations; the baseline uses 0.5s
    and consecutive IDs exactly as before. No prediction becomes a sample.
    """
    if policy not in ("baseline", "gap_tolerant"):
        raise ValueError("Unknown motion policy")
    if not history:
        return []
    last = history[-1]
    samples = [last]
    window = 500_000_000 if policy == "baseline" else 1_000_000_000
    for observation in reversed(list(history)[:-1]):
        newer = samples[-1]
        gap = newer["t_capture_ns"] - observation["t_capture_ns"]
        if gap <= 0 or observation["frame_id"] >= newer["frame_id"]:
            break
        if policy == "baseline" and observation["frame_id"] + 1 != newer["frame_id"]:
            break
        if policy == "gap_tolerant" and gap > 300_000_000:
            break
        if last["t_capture_ns"] - observation["t_capture_ns"] > window:
            break
        samples.append(observation)
    return samples
