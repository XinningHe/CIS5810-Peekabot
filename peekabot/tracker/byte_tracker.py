from types import SimpleNamespace

import numpy as np
from ultralytics.engine.results import Boxes
from ultralytics.trackers.byte_tracker import BYTETracker

from peekabot.detector import DetectorStatus


class PersonTracker:
    def __init__(self):
        settings = SimpleNamespace(
            track_high_thresh=0.25,
            track_low_thresh=0.10,
            new_track_thresh=0.25,
            track_buffer=90,
            match_thresh=0.80,
            fuse_score=True,
        )

        self.tracker = BYTETracker(settings)
        self.source_id = None
        self.last_frame_id = None

    def update(self, result):
        # stale or failed detection is not an empty observation
        if result.status != DetectorStatus.OK:
            return None

        if self.source_id is None:
            self.source_id = result.source_id
        elif result.source_id != self.source_id:
            raise ValueError("use a new tracker for a different video")

        if self.last_frame_id is not None:
            if result.frame_id <= self.last_frame_id:
                raise ValueError("frames must arrive in increasing order")

        detections = [
            detection for detection in result.detections
            if detection.class_id == 0
        ]

        # each row contains xyxy, confidence, and class
        rows = [
            [*d.bbox_xyxy, d.score, d.class_id]
            for d in detections
        ]
        data = np.asarray(rows, dtype=np.float32).reshape(-1, 6)
        boxes = Boxes(data, (result.image_height, result.image_width))

        tracked = self.tracker.update(boxes)
        self.last_frame_id = result.frame_id

        observations = []
        for row in tracked:
            detection = detections[int(row[7])]
            x1, y1, x2, y2 = detection.bbox_xyxy

            # return the current detection as visual evidence
            observations.append({
                "track_id": int(row[4]),
                "detection_id": detection.detection_id,
                "frame_id": result.frame_id,
                "t_capture_ns": result.t_capture_ns,
                "bbox_xyxy": (x1, y1, x2, y2),
                "center": ((x1 + x2) / 2, (y1 + y2) / 2),
                "score": detection.score,
                "observed": True,
            })

        return observations