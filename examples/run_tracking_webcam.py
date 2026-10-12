import time

import cv2

from peekabot.detector import DetectorConfig, FramePacket, YoloDetector
from peekabot.tracker.byte_tracker import PersonTracker


def main():
    capture = cv2.VideoCapture(0)
    detector = None

    try:
        if not capture.isOpened():
            raise RuntimeError("could not open camera")

        config = DetectorConfig.from_yaml("configs/detector_baseline.yaml")
        detector = YoloDetector(config)
        detector.warmup()
        tracker = PersonTracker()
        frame_id = 0

        while True:
            ok, bgr = capture.read()
            if not ok:
                break

            packet = FramePacket(
                frame_id=frame_id,
                source_id="webcam:0",
                t_capture_ns=time.perf_counter_ns(),
                rgb=cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB),
            )

            result = detector.detect(packet)
            tracks = tracker.update(result)

            if tracks is not None:
                for track in tracks:
                    x1, y1, x2, y2 = [
                        round(value) for value in track["bbox_xyxy"]
                    ]
                    cx, cy = [
                        round(value) for value in track["center"]
                    ]

                    cv2.rectangle(
                        bgr, (x1, y1), (x2, y2), (0, 255, 0), 2
                    )
                    cv2.circle(bgr, (cx, cy), 4, (0, 0, 255), -1)
                    cv2.putText(
                        bgr,
                        f"ID {track['track_id']}",
                        (x1, max(20, y1 - 8)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.7,
                        (0, 255, 0),
                        2,
                    )

            cv2.putText(
                bgr,
                f"detector: {result.status.value}",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.6,
                (255, 255, 255),
                2,
            )

            cv2.imshow("Peekabot tracking", bgr)
            frame_id += 1

            if cv2.waitKey(1) & 0xFF in (27, ord("q")):
                break

    finally:
        capture.release()
        if detector is not None:
            detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()