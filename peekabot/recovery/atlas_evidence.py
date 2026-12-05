"""Export only current identity-approved observations; no world estimates."""
import math


def frame_evidence(frame, accepted, target_uid, *, stationary, feet_proxy_enabled,
                   motion_ns, source_kind, height_landmarks=None, pose_diagnostics=None):
    """Serialize fresh identity evidence and label any usable bounding-box proxy."""
    width, height = frame.rgb.shape[1], frame.rgb.shape[0]
    result = dict(contract="atlas-frame/1", source_id=frame.source_id,
                  source_kind=source_kind, target_uid=target_uid,
                  image_size=[width, height], stationary=bool(stationary),
                  motion_ns=int(motion_ns), observation=None)
    if pose_diagnostics is not None:
        result["pose_diagnostics"]=pose_diagnostics
    if accepted is None or not target_uid:
        return result
    if (accepted.get("observed") is not True or
            accepted.get("frame_id") != frame.frame_id or
            accepted.get("t_capture_ns") != frame.t_capture_ns):
        raise ValueError("Atlas evidence requires a fresh identity-approved detection")
    x1, y1, x2, y2 = map(float, accepted["bbox_xyxy"])
    if not all(map(math.isfinite, (x1, y1, x2, y2))):
        raise ValueError("Nonfinite detection bounds")
    unclipped = 1 < x1 < x2 < width-1 and 1 < y1 < y2 < height-1
    result["observation"] = dict(
        bbox_xyxy=[x1, y1, x2, y2], track_id=int(accepted["track_id"]),
        uv=[(x1+x2)/2, y2], identity_accepted=True,
        footpoint_kind="bbox_bottom_proxy",
        feet_proxy_enabled=bool(feet_proxy_enabled and unclipped))
    if height_landmarks is not None:
        result["observation"]["height_landmarks"]=height_landmarks
    return result
