"""Feed identity-approved observations into Colin's stationary-image predictor."""

from collections import deque
from dataclasses import asdict

from peekabot.tracker.motion import predict_motion


class MotionObservationBridge:
    """Keep original-image pixels separate from supplied world-map metres."""

    def __init__(self, log, *, stationary=False):
        """Disable prediction unless the operator declares a stationary camera."""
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
            if (accepted.get("observed") is not True
                    or accepted["frame_id"] != frame.frame_id
                    or accepted["t_capture_ns"] != frame.t_capture_ns):
                raise ValueError("Motion input must be a current observed identity match")
        self.source_id = frame.source_id
        self.last_frame, self.last_time = frame.frame_id, stamp
        # Only measured, identity-accepted centers enter the fit. Extrapolating
        # a prediction back into history would falsely reinforce its velocity.
        if self.stationary and accepted is not None:
            self.history.append(dict(frame_id=frame.frame_id, t_capture_ns=stamp,
                                     center=accepted["center"]))
        prediction = predict_motion(self.history, stamp) if self.stationary else None
        # Attach the frame contract here so every consumer can reject an
        # accidental pixel-to-map conversion or a differently sized image.
        payload = dict(coordinate_frame="original_image_pixels", units="pixels",
                       origin="top_left", axes="x_right_y_down",
                       source_id=frame.source_id,
                       image_size=[frame.rgb.shape[1], frame.rgb.shape[0]],
                       motion_t_ns=stamp, stationary=self.stationary,
                       value=asdict(prediction) if prediction else None)
        self.log.write("prediction", t_capture_ns=frame.t_capture_ns,
                       frame_id=frame.frame_id, **payload)
        return payload
