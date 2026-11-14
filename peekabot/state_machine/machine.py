"""Recovery lifecycle; no detector, geometry, UI, or network dependencies."""

from enum import Enum
from math import isfinite


class State(str, Enum):
    """Use .value when exposing a state in JSON."""

    IDLE = "IDLE"
    VERIFY = "VERIFY"
    TRACK = "TRACK"
    COAST = "COAST"
    PLAN = "PLAN"
    MOVE = "MOVE"
    LOST = "LOST"


class Supervisor:
    """Consume selected-target evidence and return recovery states.

    target_confirmed must come from an identity verifier or operator.
    Repeated evidence debounces a match; this class cannot identify people.

    Only MOVE permits movement guidance. VERIFY pauses guidance.
    Call tick regularly even when the camera provides no frames.
    Run all methods sequentially on one controller thread/event loop.
    """

    def __init__(
        self,
        coast_seconds: float = 0.5,
        deadline_seconds: float = 30.0,
        confirmations: int = 3,
        max_frame_gap: float = 1.0,
    ) -> None:
        """Configure timing and consecutive confirmation requirements.

        Args:
            coast_seconds: Missing-evidence tolerance before requesting a plan.
            deadline_seconds: Maximum initial acquisition or recovery duration.
            confirmations: Consecutive identity-approved observations required.
            max_frame_gap: Seconds before webcam silence becomes missing evidence.
        """
        for value in (coast_seconds, deadline_seconds, max_frame_gap):
            if not isfinite(value):
                raise ValueError("Timing settings must be finite")

        if not 0 <= coast_seconds < deadline_seconds or max_frame_gap <= 0:
            raise ValueError("Invalid timing settings")

        if type(confirmations) is not int or confirmations < 1:
            raise ValueError("confirmations must be a positive integer")

        self.coast_seconds = coast_seconds
        self.deadline_seconds = deadline_seconds
        self.confirmations = confirmations
        self.max_frame_gap = max_frame_gap

        self.reset()

    def reset(self) -> State:
        """Clear selection, counters and clocks; return IDLE."""
        self.state = State.IDLE

        self._selected = False
        self._last_time = None
        self._last_observation = None
        self._loss_started = None
        self._streak = 0
        self._resume_state = State.VERIFY

        return self.state

    def select_target(self, now: float) -> State:
        """Start a fresh selected-target episode; return VERIFY.

        Args:
            now: Monotonic time in seconds.

        The controller separately stores the selected ID/reference images.
        Selecting again intentionally replaces the previous episode.
        """
        self._check_time(now)

        self._selected = True
        self._last_observation = None
        self._loss_started = now
        self._streak = 0
        self._resume_state = State.VERIFY
        self.state = State.VERIFY

        return self.state

    def observe(self, target_confirmed: bool, now: float) -> State:
        """Consume one fresh observation; return the updated state.

        Args:
            target_confirmed: Whether the selected person's identity is approved.
                False includes missing detections, mismatches and ambiguity.
            now: Monotonic observation time in seconds.

        Observation times must increase strictly. All method times must be
        finite and nondecreasing. Duplicate observations cannot add matches.
        A deadline takes precedence over evidence arriving at that deadline.
        """
        if type(target_confirmed) is not bool:
            raise ValueError("target_confirmed must be a bool")

        if self._last_observation is not None and now <= self._last_observation:
            raise ValueError("Observation timestamps must increase strictly")

        self._check_time(now)

        # Expire old evidence before accepting the new observation.
        self._advance(now)
        self._last_observation = now

        # Seeing someone does not implicitly select a target.
        # A failed episode requires reset or explicit target selection.
        if not self._selected or self.state == State.LOST:
            return self.state

        if not target_confirmed:
            self._missing(now)
            self._advance(now)
            return self.state

        if self.state != State.TRACK:
            if self.state != State.VERIFY:
                # Save recovery state in case confirmation is interrupted.
                self._resume_state = self.state
                self._streak = 0

            self.state = State.VERIFY
            self._streak += 1

            if self._streak >= self.confirmations:
                self.state = State.TRACK
                self._loss_started = None
                self._streak = 0

        return self.state

    def planned(self, success: bool, now: float) -> State:
        """Accept a current planning result; return MOVE or LOST.

        Args:
            success: Whether the planner found a feasible recovery route.
            now: Monotonic time when the result is accepted.

        The controller stores the route. Reject results outside PLAN.
        Expired results become LOST even when a route was found.
        """
        if type(success) is not bool:
            raise ValueError("success must be a bool")

        if self.state != State.PLAN:
            raise ValueError("Planning results require PLAN")

        self._check_time(now)
        self._advance(now)

        if self.state != State.LOST:
            self.state = State.MOVE if success else State.LOST

        return self.state

    def tick(self, now: float) -> State:
        """Advance silence and deadlines without a new frame.

        Args:
            now: Monotonic time in seconds.

        Returns:
            Updated state.
        """
        self._check_time(now)
        self._advance(now)

        return self.state

    @property
    def can_replan(self) -> bool:
        """Whether an active recovery episode can accept a new route request.

        Initial acquisition VERIFY is excluded: no tracked target has been
        lost yet. This read-only property avoids controller access to counters.
        """
        return (
            self._selected
            and self._loss_started is not None
            and (
                self.state in (State.COAST, State.PLAN, State.MOVE)
                or (self.state == State.VERIFY and self._resume_state != State.VERIFY)
            )
        )

    def request_replan(self, now: float) -> State:
        """Invalidate recovery guidance after a supplied pose changes.

        Args:
            now: Monotonic seconds on the same clock as observe/tick.

        Returns:
            PLAN, or LOST if the original episode deadline has elapsed.

        Raises:
            ValueError: No active recovery, or invalid/backward time.

        Reset the confirmation streak, but retain the original loss start.
        The controller owns and discards the previous route itself.
        """
        if not self.can_replan:
            raise ValueError("Replanning requires an active recovery episode")
        self._check_time(now)
        self._advance(now)
        if self.state != State.LOST:
            self.state = State.PLAN
            self._streak = 0
            self._resume_state = State.PLAN
        return self.state

    def _check_time(self, now: float) -> None:
        """Validate monotonic seconds before changing the clock."""
        if not isfinite(now) or (self._last_time is not None and now < self._last_time):
            raise ValueError("Time must be finite and nondecreasing")

        self._last_time = now

    def _missing(self, now: float) -> None:
        """Break verification; begin loss if tracking was active."""
        self._streak = 0

        if self.state == State.VERIFY:
            self.state = self._resume_state

        if self.state == State.TRACK:
            self._loss_started = now
            self.state = State.COAST

    def _advance(self, now: float) -> None:
        """Apply stale-evidence, deadline and coast transitions in order."""
        if not self._selected or self.state == State.LOST:
            return

        if self._last_observation is not None:
            stale_at = self._last_observation + self.max_frame_gap

            if now >= stale_at:
                # Use the actual expiry instant, even if tick ran late.
                self._missing(stale_at)

        if self._loss_started is not None:
            elapsed = now - self._loss_started

            if elapsed >= self.deadline_seconds:
                self.state = State.LOST

            elif self.state == State.COAST and elapsed >= self.coast_seconds:
                self.state = State.PLAN
