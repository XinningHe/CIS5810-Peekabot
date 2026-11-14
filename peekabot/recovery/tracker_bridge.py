"""Adapter for the existing detector/PersonTracker/TargetMemory contracts."""

from math import isfinite

from peekabot.detector import DetectorStatus
from peekabot.tracker.target_memory import TargetMemory

from .controller import RecoveryController


class TrackerRecoveryBridge:
    """Forward selected-track evidence plus explicit identity approval.

    Args:
        controller: External-mode RecoveryController; simulation is rejected.
        memory: Optional existing TargetMemory, otherwise created here.

    No Ultralytics import is needed by this adapter. The caller still runs
    PersonTracker.update and supplies its observations. Matching a track ID is
    necessary for this adapter but is not an independent identity verifier.
    """

    def __init__(
        self, controller: RecoveryController, memory: TargetMemory | None = None
    ):
        """Initialize the external adapter; reject simulation controllers."""
        if controller.mode != "external":
            raise ValueError("Tracker bridge requires external mode")
        self.controller = controller
        self.memory = memory or TargetMemory()

    def select(self, track: dict) -> dict:
        """Input: clicked current observed track. Output: new VERIFY snapshot."""
        self._validate_track(track)
        snapshot = self.controller.select_target(f"track:{track['track_id']}")
        self.memory.select(track)
        return snapshot

    def update(
        self, result, tracks: list[dict] | None, identity_approved: bool = False
    ) -> dict:
        """Input: DetectionFrameResult, tracker output and verifier/operator bool.

        Output: controller snapshot. STALE/ERROR or None tracker output is
        unknown availability: tick the watchdog, not a negative observation.
        An OK result with no selected track is a negative observation.
        Never turn 'any person detected' into identity-confirmed evidence.
        """
        if type(identity_approved) is not bool:
            raise ValueError("identity_approved must be bool")
        if result.status != DetectorStatus.OK or tracks is None:
            self.memory.update(None)
            return self.controller.tick()
        if result.frame_id <= self.controller.last_sequence:
            raise ValueError("Stale or duplicate tracker frame")
        if self.controller.source_id not in (None, result.source_id):
            raise ValueError("Source changed; create a fresh session")
        for track in tracks:
            self._validate_track(track)
            if track["frame_id"] != result.frame_id:
                raise ValueError("Tracks must describe current observed detections")
        selected = self.memory.update(tracks)
        if self.controller.target_id is None:
            return self.controller.tick()
        return self.controller.observe(
            target_confirmed=selected is not None and identity_approved,
            sequence=result.frame_id,
            source_id=result.source_id,
        )

    @staticmethod
    def _validate_track(track: dict) -> None:
        """Validate fields consumed by TargetMemory before any session mutation."""
        if not isinstance(track, dict) or track.get("observed") is not True:
            raise ValueError("Track must be a current observed dictionary")
        for field in ("track_id", "frame_id", "t_capture_ns"):
            if type(track.get(field)) is not int or track[field] < 0:
                raise ValueError(f"Track {field} must be a nonnegative integer")
        center = track.get("center")
        try:
            valid = len(center) == 2 and all(isfinite(v) for v in center)
        except (TypeError, ValueError):
            valid = False
        if not valid:
            raise ValueError("Track center must contain two finite coordinates")
