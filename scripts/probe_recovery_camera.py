"""Probe physical frame acquisition only; this does not validate inference."""

import argparse
import json
import time


def main():
    """Attempt a few real camera frames and print hardware availability."""
    import cv2

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--camera", type=int, default=0)
    args = parser.parse_args()
    capture = cv2.VideoCapture(args.camera)
    try:
        if not capture.isOpened():
            raise RuntimeError("Physical webcam could not open; check OS permission/device availability")
        for index in range(3):
            ok, frame = capture.read()
            if not ok:
                raise RuntimeError("Physical webcam opened but returned no frame")
            print(json.dumps(dict(kind="hardware_probe", frame_id=index,
                                  t_capture_ns=time.perf_counter_ns(),
                                  image_size=[frame.shape[1], frame.shape[0]],
                                  inference_exercised=False)), flush=True)
    finally:
        capture.release()


if __name__ == "__main__":
    main()
