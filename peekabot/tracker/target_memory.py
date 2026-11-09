from collections import deque


class TargetMemory:
    def __init__(self):
        self.target_uid = None
        self.track_id = None
        self.status = "not selected"
        self.history = deque(maxlen=60)

    def select(self, track, target_uid=None):
        # a new selection starts a new history
        self.target_uid = target_uid
        self.track_id = track["track_id"]
        self.history.clear()
        self.status = "visible"
        self._remember(track)

    def clear(self):
        self.target_uid = None
        self.track_id = None
        self.status = "not selected"
        self.history.clear()

    def rebind(self, track_id):
        """Bind the selected target to a newly verified tracker ID."""
        if self.track_id is None:
            raise ValueError("cannot rebind before selecting a target")
        self.track_id = track_id
        self.status = "visible"

    def update_verified(self, track):
        """Record one current observation already approved by identity verification."""
        if self.track_id is None:
            return None
        if track["track_id"] != self.track_id:
            raise ValueError("verified track does not match the current binding")
        self.status = "visible"
        self._remember(track)
        return track

    def update(self, tracks):
        """Legacy tracker-only update retained for the existing webcam demo."""
        if self.track_id is None:
            return None

        # unavailable detection does not prove the target is missing
        if tracks is None:
            self.status = "unknown"
            return None

        for track in tracks:
            if track["track_id"] == self.track_id:
                self.status = "visible"
                self._remember(track)
                return track

        self.status = "missing"
        return None

    def _remember(self, track):
        # store only current observations, once per frame
        if self.history:
            if self.history[-1]["frame_id"] == track["frame_id"]:
                return

        self.history.append({
            "frame_id": track["frame_id"],
            "t_capture_ns": track["t_capture_ns"],
            "center": track["center"],
        })
