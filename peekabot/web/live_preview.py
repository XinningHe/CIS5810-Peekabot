"""Opt-in latest-frame webcam fanout. Capture and JPEG encoding never wait for inference."""
from threading import Condition, Thread
import time


class LatestCamera:
    """One reader, one encoder, two bounded slots; retain native pixel dimensions."""
    def __init__(self, capture):
        self.capture = capture
        self.cv = Condition()
        self.closed = False
        self.error = None
        self.preview_error = None
        self.sample = None
        self.jpeg = None
        self.reader = Thread(target=self._capture, name="peekabot-camera", daemon=True)
        self.encoder = Thread(target=self._encode, name="peekabot-preview", daemon=True)
        self.reader.start()
        self.encoder.start()

    def _capture(self):
        seq = 0
        try:
            while True:
                with self.cv:
                    if self.closed:
                        return
                ok, frame = self.capture.read()
                stamp = time.perf_counter_ns()
                if not ok or frame is None:
                    raise RuntimeError("Camera stopped providing frames")
                frame = frame.copy()
                with self.cv:
                    if self.closed:
                        return
                    seq += 1
                    self.sample = (seq, stamp, frame)
                    self.cv.notify_all()
        except Exception as exc:
            with self.cv:
                self.error = str(exc)
                self.cv.notify_all()

    def _encode(self):
        import cv2
        seq = 0
        try:
            while True:
                with self.cv:
                    self.cv.wait_for(lambda: self.closed or self.error or
                                     (self.sample is not None and self.sample[0] != seq))
                    if self.closed or self.error:
                        return
                    seq, stamp, frame = self.sample
                ok, encoded = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if not ok:
                    raise RuntimeError("Live JPEG encoding failed")
                height, width = frame.shape[:2]
                with self.cv:
                    if self.closed:
                        return
                    self.jpeg = (seq, stamp, encoded.tobytes(), width, height)
        except Exception as exc:
            with self.cv:
                self.preview_error = str(exc)

    def read_after(self, seq):
        """Inference gets the most recent new capture, not an unbounded FIFO."""
        with self.cv:
            ready = self.cv.wait_for(lambda: self.closed or self.error or
                                     (self.sample is not None and self.sample[0] != seq), timeout=2.)
            if self.error:
                raise RuntimeError(self.error)
            if self.closed:
                return None
            if not ready:
                raise RuntimeError("No new camera frame in two seconds")
            return self.sample

    def packet(self):
        with self.cv:
            return None if self.closed or self.error else self.jpeg

    def info(self):
        with self.cv:
            packet = self.jpeg
            age = max(0., (time.perf_counter_ns()-packet[1])/1e9) if packet else None
            return dict(ready=bool(packet and not self.closed and not self.error and not self.preview_error),
                        stale=age is None or age > 1., age_s=age,
                        width=packet[3] if packet else None, height=packet[4] if packet else None,
                        error=self.error or self.preview_error)

    def close(self):
        # Never release the OpenCV handle while a reader still owns it. A blocked
        # driver keeps the pipeline STOPPING, preserving exclusive ownership.
        with self.cv:
            self.closed = True
            self.cv.notify_all()
        self.reader.join()
        self.encoder.join()
