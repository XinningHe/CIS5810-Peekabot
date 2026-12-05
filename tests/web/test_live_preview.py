"""Synthetic test of native-resolution, independent capture and preview."""
import time
import numpy as np
import pytest
from peekabot.web.live_preview import LatestCamera

cv2 = pytest.importorskip("cv2")


class Source:
    def __init__(self):
        self.count = 0

    def read(self):
        time.sleep(.012)
        self.count += 1
        return True, np.full((480, 640, 3), self.count % 255, np.uint8)


def test_latest_preview_advances_without_inference():
    source = Source()
    camera = LatestCamera(source)
    try:
        first = camera.read_after(0)
        end = time.monotonic() + 3
        while time.monotonic() < end:
            packet = camera.packet()
            if packet and packet[0] >= first[0] + 3:
                break
            time.sleep(.02)
        else:
            pytest.fail("Independent JPEG did not advance")
        assert packet[3:] == (640, 480)
        decoded = cv2.imdecode(np.frombuffer(packet[2], np.uint8), cv2.IMREAD_COLOR)
        assert decoded.shape == (480, 640, 3)
        new = camera.read_after(first[0])
        assert new[0] > first[0] and new[1] > first[1]
        assert camera.info()["ready"]
    finally:
        camera.close()
    assert camera.packet() is None
    assert not camera.reader.is_alive() and not camera.encoder.is_alive()
