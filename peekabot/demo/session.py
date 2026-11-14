"""Connect recovery geometry to the existing state machine.

This adapter supplies simulated observations; it does not perform detection.
The REST service serializes all public methods with a shared lock.
"""

from dataclasses import asdict, replace
from math import atan2
from time import monotonic
from typing import Callable

from peekabot.recovery import Point, Rect, RecoveryPlan, Scene, choose_viewpoint
from peekabot.recovery.geometry import distance, free, traversable, visible
from peekabot.state_machine import State, Supervisor


class DemoSession:
    """One selected stationary target and one manually supplied camera pose.

    Inputs: an optional known Scene and a monotonic seconds clock.
    Outputs: JSON-compatible snapshots and state transitions.
    The clock is injected so tests can advance time without sleeping.
    """

    def __init__(self, scene: Scene | None = None, clock: Callable[[], float] = monotonic, mode: str = "simulation"):
        """Start IDLE in a visible viewpoint; leave target selection explicit."""
        self.clock = clock
        if mode not in ("simulation", "webcam"):
            raise ValueError("mode must be simulation or webcam")
        self.mode = mode
        self.started_at = clock()
        self.scene = scene or replace(Scene(), camera=Point(.6, .5))
        if not free(self.scene, self.scene.camera):
            raise ValueError("Camera violates observer clearance")
        self.camera = self.scene.camera
        # Human-paced simulation allows one minute for manual waypoint clicks.
        self.supervisor = Supervisor(deadline_seconds=60.0)
        self.plan: RecoveryPlan | None = None
        self.next_waypoint = 1
        self.last_sample = None
        self.last_sequence = -1
        self.last_match = None
        self.events = []
        self._record("Session ready; select the simulated target")

    def select(self) -> dict:
        """Input: operator selection. Output: VERIFY and a cleared old route."""
        self.supervisor.select_target(self.clock())
        self.plan = None
        self.next_waypoint = 1
        self.last_sample = None
        self.last_sequence = -1
        self.last_match = None
        self._record("VERIFY: selected target reference initialized")
        return self.snapshot()

    def advance(self) -> dict:
        """Input: clock and map LOS. Output: updated state and possible route.

        Each scheduled call supplies one synthetic observation from visibility.
        Planning runs synchronously so results cannot cross session boundaries.
        The post-planning clock includes compute time in the deadline.
        """
        now = self.clock()
        previous = self.supervisor.state
        if self.mode == "webcam":
            self.supervisor.tick(now)
        elif self.last_sample is None or now > self.last_sample:
            self.supervisor.observe(visible(self.scene, self.camera), now)
            self.last_sample = now
        else:
            self.supervisor.tick(now)
        self._transition(previous)
        self._maybe_plan()
        return self.snapshot()

    def observe(self, target_confirmed: bool, sequence: int) -> dict:
        """Consume browser template-match evidence, never simulation LOS.

        Input: match approval and strictly increasing sequence for this selection.
        Output: updated state/route. Server receipt time owns the clock.
        The browser keeps the reference frame; the backend stores no camera image.
        """
        if self.mode != "webcam":
            raise ValueError("Webcam observations require webcam mode")
        if type(sequence) is not int or sequence < 0 or sequence <= self.last_sequence:
            raise ValueError("Observation sequence must increase strictly")
        if type(target_confirmed) is not bool:
            raise ValueError("target_confirmed must be bool")
        previous = self.supervisor.state
        self.supervisor.observe(target_confirmed, self.clock())
        self.last_sequence = sequence
        self.last_match = target_confirmed
        self._transition(previous)
        self._maybe_plan()
        return self.snapshot()

    def _maybe_plan(self) -> None:
        """Request recovery once PLAN is reached from either evidence source."""
        if self.supervisor.state == State.PLAN:
            self.plan = choose_viewpoint(self.scene, self.camera)
            self.next_waypoint = 1
            self.supervisor.planned(self.plan.selected is not None, self.clock())
            self._transition(State.PLAN)

    def set_pose(self, position: Point) -> dict:
        """Input: a supplied world point. Output: moved simulated camera.

        Setup clicks may teleport the simulated camera while IDLE or TRACK.
        During recovery only waypoint acknowledgments can move it, preserving
        the active route. Reset or select again to change the setup then.
        """
        if self.supervisor.state not in (State.IDLE, State.TRACK):
            raise ValueError("Reset before editing camera pose during recovery")
        if not free(self.scene, position):
            raise ValueError("Camera position violates clearance")
        self.camera = position
        self.plan = None
        self._record("Operator supplied simulated camera position")
        return self.snapshot()

    def occlude(self) -> dict:
        """Input: operator action. Output: same camera, moved known obstacle.

        Translate the single supplied box to the midpoint of the camera-target
        sightline. Its new geometry is explicit simulation input. The box stays
        fixed for recovery; subsequent observations detect the geometric loss.
        """
        if self.supervisor.state != State.TRACK:
            raise ValueError("Wait for TRACK before occluding the target")
        if self.mode != "simulation":
            raise ValueError("Occlude button is for simulation; physically occlude the webcam target")
        if len(self.scene.obstacles) != 1:
            raise ValueError("Occlude shortcut requires exactly one obstacle")
        box = self.scene.obstacles[0]
        x = (self.camera.x + self.scene.target.x) / 2
        y = (self.camera.y + self.scene.target.y) / 2
        half_w, half_h = (box.xmax - box.xmin) / 2, (box.ymax - box.ymin) / 2
        obstacle = Rect(x - half_w, y - half_h, x + half_w, y + half_h)
        proposed = replace(self.scene, obstacles=(obstacle,), camera=self.camera)
        if not free(proposed, self.camera) or visible(proposed, self.camera):
            raise ValueError("This scene cannot use the occlude shortcut")
        self.scene = proposed
        self.plan = None
        self._record("Known obstacle moved into sightline; camera remains fixed")
        return self.snapshot()

    def acknowledge(self) -> dict:
        """Input: waypoint arrival click. Output: simulated pose advanced once.

        Only MOVE accepts arrivals. Recheck the complete segment before moving.
        This is a simulated/manual acknowledgment, never camera localization.
        """
        if self.supervisor.state != State.MOVE or not self.plan or not self.plan.selected:
            raise ValueError("Waypoint arrival requires an active MOVE route")
        path = self.plan.selected.path
        if self.next_waypoint >= len(path):
            raise ValueError("Already at destination; wait for verification")
        destination = path[self.next_waypoint]
        if not traversable(self.scene, self.camera, destination):
            raise ValueError("Route segment is no longer traversable")
        self.camera = destination
        self._record(f"Waypoint {self.next_waypoint} acknowledged (simulated position)")
        self.next_waypoint += 1
        return self.snapshot()

    def snapshot(self) -> dict:
        """Output: state, map, candidate evaluations, route and UI guidance.

        Reading never generates evidence. A completed route is retained for
        inspection, but movement permission always follows the current state.
        """
        state = self.supervisor.state
        selected = self.plan.selected if self.plan else None
        waypoint = (
            selected.path[self.next_waypoint]
            if selected and self.next_waypoint < len(selected.path) else None
        )
        instruction = {
            State.IDLE: "Draw a box in the webcam feed, then press Track" if self.mode == "webcam" else "Select the simulated target to begin",
            State.VERIFY: "Hold: confirm the selected target",
            State.TRACK: "Target tracked. Occlude it to request a recovery route.",
            State.COAST: "Hold: brief visibility loss",
            State.PLAN: "Evaluate revealing viewpoints and their routes",
            State.MOVE: "Follow the numbered route; acknowledge each arrival",
            State.LOST: "Recovery failed or timed out. Reset to retry.",
        }[state]
        if state == State.MOVE and waypoint is None:
            instruction = "At destination: face the remembered target and await verification"
        return {
            "mode": self.mode, "state": state.value,
            "scene": asdict(self.scene), "camera": asdict(self.camera),
            "plan": asdict(self.plan) if self.plan else None,
            "next_waypoint": self.next_waypoint,
            "next_position": asdict(waypoint) if waypoint else None,
            "next_distance": distance(self.camera, waypoint) if waypoint else None,
            "yaw": atan2(self.scene.target.y - self.camera.y, self.scene.target.x - self.camera.x),
            "target_visible": visible(self.scene, self.camera) if self.mode == "simulation" else self.last_match,
            "movement_enabled": state == State.MOVE,
            "instruction": instruction,
            "pose_source": "simulated waypoint acknowledgments" if self.mode == "simulation" else "operator supplied; no live localization",
            "evidence_source": "synthetic visibility from a supplied map" if self.mode == "simulation" else "browser fixed-reference patch matching; not general person ReID",
            "last_sequence": self.last_sequence,
            "events": list(self.events),
            "recovery_deadline_seconds": self.supervisor.deadline_seconds,
        }

    def _transition(self, previous: State) -> None:
        """Record state changes for the meeting/demo event timeline."""
        if self.supervisor.state != previous:
            self._record(f"{previous.value} → {self.supervisor.state.value}")

    def _record(self, message: str) -> None:
        """Keep the latest 20 events; elapsed times use the injected clock."""
        self.events.append({"seconds": round(self.clock() - self.started_at, 2), "message": message})
        self.events = self.events[-20:]
