from types import SimpleNamespace

from peekabot.detector import DetectorStatus
from peekabot.tracker.byte_tracker import PersonTracker


tracker = PersonTracker()
ids = []

# pretend one person moves slightly between frames
for frame_id in range(3):
    detection = SimpleNamespace(
        detection_id=f"det:{frame_id}",
        class_id=0,
        bbox_xyxy=(100 + frame_id * 5, 50, 200 + frame_id * 5, 250),
        score=0.90,
    )

    result = SimpleNamespace(
        status=DetectorStatus.OK,
        source_id="sample",
        frame_id=frame_id,
        t_capture_ns=(frame_id + 1) * 33_000_000,
        image_height=480,
        image_width=640,
        detections=(detection,),
    )

    tracks = tracker.update(result)
    assert len(tracks) == 1
    ids.append(tracks[0]["track_id"])
    print("frame:", frame_id, "id:", ids[-1], "center:", tracks[0]["center"])

assert len(set(ids)) == 1
print("same ID maintained across all three frames")