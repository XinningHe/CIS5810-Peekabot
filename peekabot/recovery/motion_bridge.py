"""Feed identity-approved observations into Colin's stationary-image predictor."""

from collections import deque
from dataclasses import asdict

from peekabot.tracker.motion import fit_samples, predict_motion


class MotionObservationBridge:
    """Keep original-image pixels separate from supplied world-map metres."""

    def __init__(self, log, *, stationary=False, policy="gap_tolerant"):
        """Disable prediction unless the operator declares a stationary camera."""
        if policy not in ("baseline", "gap_tolerant"):
            raise ValueError("Unknown motion policy")
        self.policy = policy
        self.log = log
        self.stationary = stationary
        self.history = deque(maxlen=60)
        self.source_id = None
        self.last_frame = -1
        self.last_time = -1

    def set_stationary(self, stationary):
        """Reset motion history whenever the camera-motion declaration changes."""
        self.stationary = stationary
        self.history.clear()
        self.log.write("operator_action", action="camera_stationary", value=stationary)

    def update(self, frame, accepted, *, motion_t_ns=None):
        """Accept observed identity evidence; extrapolate gaps for at most 1.5s.

        motion_t_ns may be deterministic video presentation time. Capture time
        retains its monotonic decode/acquisition clock for verifier freshness.
        Predictions never become observations or world-map target updates.
        """
        stamp = frame.t_capture_ns if motion_t_ns is None else motion_t_ns
        if self.source_id not in (None, frame.source_id):
            raise ValueError("Motion source changed; start a new episode")
        if frame.frame_id <= self.last_frame or stamp <= self.last_time:
            raise ValueError("Motion frame and timestamps must increase")
        if accepted is not None:
            if (
                accepted.get("observed") is not True
                or accepted["frame_id"] != frame.frame_id
                or accepted["t_capture_ns"] != frame.t_capture_ns
            ):
                raise ValueError(
                    "Motion input must be a current observed identity match"
                )
        self.source_id = frame.source_id
        self.last_frame, self.last_time = frame.frame_id, stamp
        # Only measured, identity-accepted centers enter the fit. Extrapolating
        # a prediction back into history would falsely reinforce its velocity.
        if self.stationary and accepted is not None:
            if self.history and self.history[-1].get("track_id") != accepted.get(
                "track_id"
            ):
                self.history.clear()  # Do not fit a discontinuous rebind jump.
            self.history.append(
                dict(
                    frame_id=frame.frame_id,
                    t_capture_ns=stamp,
                    center=accepted["center"],
                    track_id=accepted.get("track_id"),
                )
            )
        prediction = (
            predict_motion(self.history, stamp, self.policy)
            if self.stationary
            else None
        )
        # Attach the frame contract here so every consumer can reject an
        # accidental pixel-to-map conversion or a differently sized image.
        payload = dict(
            coordinate_frame="original_image_pixels",
            units="pixels",
            origin="top_left",
            axes="x_right_y_down",
            source_id=frame.source_id,
            image_size=[frame.rgb.shape[1], frame.rgb.shape[0]],
            motion_t_ns=stamp,
            stationary=self.stationary,
            value=asdict(prediction) if prediction else None,
        )
        samples = fit_samples(self.history, self.policy)
        span = (
            (samples[0]["t_capture_ns"] - samples[-1]["t_capture_ns"]) / 1e9
            if samples
            else 0
        )
        reason = (
            "camera_moving"
            if not self.stationary
            else "no_verified_history"
            if not samples
            else "expired"
            if prediction is None
            else "insufficient_samples_hold"
            if len(samples) < 3 or span < 0.05
            else "velocity_fit"
        )
        forecasts = []
        if prediction is not None:
            for offset in (0.25, 0.5, 1.0):
                if prediction.seconds_missing + offset <= 1.5:
                    forecasts.append(
                        dict(
                            offset_s=offset,
                            center=[
                                p + v * offset
                                for p, v in zip(
                                    prediction.center, prediction.velocity_px_s
                                )
                            ],
                            heuristic_radius_px=prediction.search_radius_px
                            + 80 * offset,
                        )
                    )
        payload.update(
            policy=self.policy,
            reason=reason,
            sample_count=len(samples),
            sample_span_s=span,
            forecasts=forecasts,
            trail=[
                dict(frame_id=r["frame_id"], t_ns=r["t_capture_ns"], center=r["center"])
                for r in self.history
            ]
            if self.stationary
            else [],
        )
        self.log.write(
            "prediction",
            t_capture_ns=frame.t_capture_ns,
            frame_id=frame.frame_id,
            **payload,
        )
        return payload
