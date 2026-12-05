"""Operator-assumed camera geometry for an explicitly estimated demo map."""
import math
from uuid import uuid4
import numpy as np

ESTIMATED = "estimated_not_independently_validated"


def build_demo_pose(*, map_id, run_id, image_size, placement, origin, shape, resolution):
    """OpenCV +X right, +Y down, +Z forward; scene floor Z=0.

    Intrinsics are approximate pinhole FOV, not a calibrated webcam model.
    Pose covariance and model noise are heuristic and cannot certify accuracy.
    """
    def number(key, lo, hi):
        v = placement[key]
        if type(v) not in (int, float) or not math.isfinite(v) or not lo <= v <= hi:
            raise ValueError("Invalid camera " + key)
        return float(v)
    x, y = number("x", -100, 100), number("y", -100, 100)
    height = number("height", .25, 2.5)
    yaw = math.radians(number("yaw_deg", -180, 180))
    pitch = math.radians(number("pitch_deg", -20, 70))
    hfov = number("hfov_deg", 40, 110)
    if (len(image_size) != 2 or any(type(v) is not int or not 1 <= v <= 10000 for v in image_size)):
        raise ValueError("Fresh analyzed image dimensions required")
    origin = np.asarray(origin, float)
    upper = origin + np.asarray(shape) * resolution
    if not np.all(origin <= [x,y,height]) or not np.all([x,y,height] < upper):
        raise ValueError("Camera center outside estimated scene bounds")
    forward = np.array([math.cos(yaw)*math.cos(pitch), math.sin(yaw)*math.cos(pitch), -math.sin(pitch)])
    right = np.array([math.sin(yaw), -math.cos(yaw), 0.])
    down = np.cross(forward, right)
    T = np.eye(4)
    T[:3,:3] = np.column_stack((right, down, forward))
    T[:3,3] = [x,y,height]
    w,h = image_size
    focal = w / (2 * math.tan(math.radians(hfov)/2))
    vfov = math.degrees(2*math.atan(h/(2*focal)))
    K = [[focal,0,(w-1)/2],[0,focal,(h-1)/2],[0,0,1]]
    return dict(map_id=map_id, source_id="webcam:"+run_id,
                calibration_id="estimated:"+str(uuid4()), image_size=image_size, K=K,
                distortion=[0.]*5, T_WC=T.tolist(),
                pose_kind="operator_assumed_stationary", metric_status=ESTIMATED,
                physical_safety_validated=False, horizontal_fov_deg=hfov, vertical_fov_deg=vfov,
                pose_cov=np.diag([.25**2,.25**2,.15**2]+[math.radians(8)**2]*3).tolist(),
                pixel_sigma=8., placement=dict(x=x,y=y,height=height,
                    yaw_deg=math.degrees(yaw),pitch_deg=math.degrees(pitch),hfov_deg=hfov))
