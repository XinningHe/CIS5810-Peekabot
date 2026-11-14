"""Connect the branch identity verifier to recovery without track-ID proxies."""

from peekabot.identity import UnknownReason, VerificationStatus
from peekabot.tracker.target_memory import TargetMemory


class IdentityRecoveryBridge:
    """Consume actual identity results; only approved binding updates history."""

    def __init__(self, controller, verifier, log):
        """Require external recovery and share one episode log with the client."""
        if controller.mode != "external":
            raise ValueError("Identity bridge requires external recovery")
        self.controller, self.verifier, self.log = controller, verifier, log
        self.memory = TargetMemory()
        self.source_id = None
        self.last_frame = -1

    def enroll(self, frame, selected):
        """Enroll an operator-selected current crop before starting recovery."""
        self.log.context = dict(t_capture_ns=frame.t_capture_ns, frame_id=frame.frame_id)
        result = self.verifier.enroll(frame, selected)
        self.source_id = frame.source_id
        self.last_frame = frame.frame_id
        self.memory.select(selected, target_uid=result.target_uid)
        self.log.write("operator_action", t_capture_ns=frame.t_capture_ns,
                       frame_id=frame.frame_id, action="enroll", enrollment=result)
        state = self.controller.select_target(result.target_uid)
        self.log.write("supervisor", t_capture_ns=frame.t_capture_ns,
                       frame_id=frame.frame_id, snapshot=state)
        return state

    def update(self, frame, tracks, *, upstream_available=True):
        """Return (identity result, accepted track or None, recovery snapshot).

        MATCH drives supervisor confirmation. Motion history has an additional
        binding gate: the verifier must approve which tracker ID owns the UID.
        Reject reordered frames/source changes before calling the verifier.
        """
        if self.source_id is not None and frame.source_id != self.source_id:
            raise ValueError("Source changed; start a new episode")
        if frame.frame_id <= self.last_frame:
            raise ValueError("Identity bridge requires increasing frames")
        self.log.context = dict(t_capture_ns=frame.t_capture_ns, frame_id=frame.frame_id)
        self.last_frame = frame.frame_id
        result = self.verifier.verify(frame, tracks or (),
                                      upstream_available=upstream_available and tracks is not None)
        self.log.write("identity", t_capture_ns=frame.t_capture_ns,
                       frame_id=frame.frame_id, evidence=result)
        accepted = None
        # A visual MATCH can precede approved rebinding. Do not let a pending
        # candidate contribute trajectory samples for the selected person.
        if result.status is VerificationStatus.MATCH:
            candidate = next((t for t in tracks or ()
                              if t["track_id"] == result.candidate_track_id), None)
            if candidate is not None and result.bound_track_id == result.candidate_track_id:
                if self.memory.track_id != result.bound_track_id:
                    self.memory.rebind(result.bound_track_id)
                accepted = self.memory.update_verified(candidate)
        self.memory.status = "visible" if accepted else "unknown"
        before = self.controller.snapshot()["state"]
        # Missing/ambiguous people are unconfirmed observations. Failed or stale
        # inference is unavailable evidence: let the watchdog expire it instead.
        unavailable = (not upstream_available or tracks is None or result.error_code is not None
                       or result.unknown_reason in (UnknownReason.UPSTREAM_UNAVAILABLE,
                                                    UnknownReason.STALE_FRAME,
                                                    UnknownReason.EMBEDDING_FAILED))
        if self.controller.target_id is None or unavailable:
            state = self.controller.tick()
        else:
            state = self.controller.observe(result.target_confirmed,
                                            frame.frame_id, frame.source_id)
        self.log.write("supervisor", t_capture_ns=frame.t_capture_ns,
                       frame_id=frame.frame_id, previous_state=before, snapshot=state)
        return result, accepted, state
