"""Append-only shared system-decision log; outcome labels live elsewhere."""

from dataclasses import asdict, is_dataclass
from enum import Enum
import json
from pathlib import Path
import time
from uuid import uuid4


def json_value(value):
    """Convert module dataclasses and enums without serializing image arrays."""
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Enum):
        return value.value
    raise TypeError(f"Unsupported episode value: {type(value).__name__}")


class EpisodeLog:
    """Write one flushed JSON event per line with a shared episode identifier."""

    def __init__(self, path):
        """Create a new log exclusively so a repeated trial cannot overwrite it."""
        self.episode_id = str(uuid4())
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("x", encoding="utf-8")
        self.sequence = 0
        self.context = {}

    def write(self, kind, *, t_capture_ns=None, frame_id=None, **payload):
        """Record a JSONL event; use current frame context for nested operations.

        Callers serialize writes: the native loop or browser session control
        lock owns ordering. No images/embeddings are accepted by the serializer;
        human outcome labels use a sidecar.
        """
        if kind in ("ground_truth", "outcome", "annotation"):
            raise ValueError("Write outcome annotations to a separate file")
        # Planner/controller events inherit the initiating capture metadata,
        # allowing one frame's evidence, transitions, and route to be correlated.
        if t_capture_ns is None:
            t_capture_ns = self.context.get("t_capture_ns")
        if frame_id is None:
            frame_id = self.context.get("frame_id")
        event = dict(schema="peekabot-episode/1", episode_id=self.episode_id,
                     event_index=self.sequence, kind=kind,
                     logged_monotonic_ns=time.perf_counter_ns(),
                     t_capture_ns=t_capture_ns, frame_id=frame_id, payload=payload)
        line = json.dumps(event, default=json_value, allow_nan=False)
        # Serialize before writing so invalid payloads cannot leave partial JSON.
        self.file.write(line + "\n")
        self.file.flush()
        self.sequence += 1

    def close(self):
        """Flush and close the episode stream."""
        self.file.close()
