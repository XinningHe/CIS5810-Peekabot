"""Run-scoped manual recovery execution; no spatial inference or identity selection."""
from copy import deepcopy
import time
from uuid import uuid4


class ManualRecovery:
    def __init__(self):
        self.current = None
        self.cutoff_ns = None

    @property
    def moving(self):
        return bool(self.current and self.current["phase"] == "moving")

    @property
    def active(self):
        return bool(self.current and self.current["phase"] in ("moving", "arrived"))

    def snapshot(self):
        return deepcopy(self.current)

    def _event(self, log, event, **extra):
        log.write("manual_recovery", event=event, **self.snapshot(), **extra)

    def begin(self, log, run_id, epoch, scene_run, map_id, grid_id, target_uid, candidate):
        if self.moving:
            raise ValueError("Recovery movement already active")
        self.fail(log, "superseded")
        self.current = dict(id=str(uuid4()), run_id=run_id, epoch=epoch, scene_run=scene_run,
                            map_id=map_id, grid_id=grid_id, target_uid=target_uid,
                            candidate=deepcopy(candidate), phase="moving",
                            departure_ns=time.perf_counter_ns(), arrival_ns=None,
                            reacquisition_ns=None, actual_pose=None, success=None)
        self.cutoff_ns = None
        self._event(log, "departure")

    def arrive(self, log, recovery_id, pose):
        if not self.moving or self.current["id"] != recovery_id:
            raise ValueError("No matching moving recovery episode")
        self.cutoff_ns = time.perf_counter_ns()
        self.current.update(phase="arrived", arrival_ns=self.cutoff_ns, actual_pose=deepcopy(pose))
        self._event(log, "arrival")

    def spatial_frame_allowed(self, stamp):
        return not self.moving and (self.cutoff_ns is None or stamp > self.cutoff_ns)

    def observe(self, log, stamp, frame_id, accepted, target_uid):
        if (not self.current or self.current["phase"] != "arrived"
                or not self.spatial_frame_allowed(stamp) or accepted is None
                or target_uid != self.current["target_uid"]):
            return
        self.current.update(phase="reacquired", reacquisition_ns=stamp, success=True)
        self._event(log, "reacquisition", verified_frame_id=frame_id)

    def fail(self, log, reason):
        if self.active:
            self.current.update(phase="failed", success=False)
            self._event(log, "failure", reason=reason)
