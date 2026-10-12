from collections import deque


class TargetMemory:
    def __init__(self):
        self.track_id = None
        self.status = "not selected"
        self.history = deque(maxlen=60)

    def select(self, track):
        # a new selection starts a new history
        self.track_id = track["track_id"]
        self.history.clear()
        self.status = "visible"
        self._remember(track)

    def clear(self):
        self.track_id = None
        self.status = "not selected"
        self.history.clear()

    def update(self, tracks):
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