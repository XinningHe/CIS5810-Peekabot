import time

import cv2

from peekabot.detector import DetectorConfig, FramePacket, YoloDetector
from peekabot.tracker.byte_tracker import PersonTracker
from peekabot.tracker.target_memory import TargetMemory


def main():
    capture = cv2.VideoCapture(0)
    detector = None
    target = TargetMemory()
    displayed_tracks = []
    window = "Peekabot tracking"

    def on_click(event, x, y, flags, param):
        if event != cv2.EVENT_LBUTTONDOWN:
            return

        # select the smallest box containing the click
        candidates = []
        for track in displayed_tracks:
            x1, y1, x2, y2 = track["bbox_xyxy"]
            if x1 <= x < x2 and y1 <= y < y2:
                candidates.append(track)

        if candidates:
            selected = min(
                candidates,
                key=lambda t: (
                    (t["bbox_xyxy"][2] - t["bbox_xyxy"][0])
                    * (t["bbox_xyxy"][3] - t["bbox_xyxy"][1])
                ),
            )
            target.select(selected)
            print("selected track:", target.track_id)

    try:
        if not capture.isOpened():
            raise RuntimeError("could not open camera")

        config = DetectorConfig.from_yaml("configs/detector_baseline.yaml")
        detector = YoloDetector(config)
        detector.warmup()
        tracker = PersonTracker()

        cv2.namedWindow(window)
        cv2.setMouseCallback(window, on_click)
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
            displayed_tracks = tracks if tracks is not None else []
            target.update(tracks)

            for track in displayed_tracks:
                selected = track["track_id"] == target.track_id
                color = (0, 255, 255) if selected else (0, 255, 0)

                x1, y1, x2, y2 = [
                    round(value) for value in track["bbox_xyxy"]
                ]
                cx, cy = [round(value) for value in track["center"]]

                cv2.rectangle(bgr, (x1, y1), (x2, y2), color, 2)
                cv2.circle(bgr, (cx, cy), 4, color, -1)

                label = f"ID {track['track_id']}"
                if selected:
                    label += " TARGET"

                cv2.putText(
                    bgr, label, (x1, max(65, y1 - 8)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.7, color, 2,
                )

            # leave gaps where the target was not observed
            history = list(target.history)
            for previous, current in zip(history, history[1:]):
                if current["frame_id"] != previous["frame_id"] + 1:
                    continue

                start = tuple(round(v) for v in previous["center"])
                end = tuple(round(v) for v in current["center"])
                cv2.line(bgr, start, end, (0, 255, 255), 2)

            cv2.putText(
                bgr,
                f"target: {target.status} | detector: {result.status.value}",
                (10, 25),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.55,
                (255, 255, 255),
                2,
            )
            cv2.putText(
                bgr,
                "click a person | r: clear selection | q: quit",
                (10, 48),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                (255, 255, 255),
                1,
            )

            cv2.imshow(window, bgr)
            frame_id += 1
            key = cv2.waitKey(1) & 0xFF

            if key in (27, ord("q")):
                break
            if key == ord("r"):
                target.clear()

    finally:
        capture.release()
        if detector is not None:
            detector.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()