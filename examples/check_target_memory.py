from peekabot.tracker.target_memory import TargetMemory


target = TargetMemory()

track = {
    "track_id": 1,
    "frame_id": 0,
    "t_capture_ns": 1,
    "center": (100, 100),
}

target.select(track)
assert target.status == "visible"
assert len(target.history) == 1

target.update([])
assert target.status == "missing"
assert len(target.history) == 1

target.update(None)
assert target.status == "unknown"

other = dict(track, track_id=2, frame_id=1)
assert target.update([other]) is None
assert target.track_id == 1

returned = dict(track, frame_id=2, t_capture_ns=3)
assert target.update([returned]) == returned
assert target.status == "visible"
assert len(target.history) == 2

target.clear()
assert target.track_id is None
assert len(target.history) == 0

print("target memory checks passed")