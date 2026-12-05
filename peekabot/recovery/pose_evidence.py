"""Same-frame COCO pose measurements, associated with verified person boxes."""
import numpy as np


def associate_landmarks(candidates,bbox,image_size):
    a=np.asarray(bbox,float)
    if a.shape!=(4,) or not np.isfinite(a).all():
        return []
    scores=[]
    for c in candidates:
        b=np.asarray(c["bbox"],float)
        inter=np.maximum(0,np.minimum(a[2:],b[2:])-np.maximum(a[:2],b[:2])).prod()
        union=np.maximum(0,a[2:]-a[:2]).prod()+np.maximum(0,b[2:]-b[:2]).prod()-inter
        scores.append((float(inter/union) if union>0 else 0.,c))
    scores.sort(key=lambda x:-x[0])
    if not scores or scores[0][0]<.45 or (len(scores)>1 and scores[0][0]-scores[1][0]<.15):
        return []
    c=scores[0][1]
    xy=np.asarray(c["xy"],float)
    conf=np.asarray(c["confidence"],float)
    if xy.shape!=(17,2) or conf.shape!=(17,):
        return []
    width,height=image_size
    result=[]
    for kind,ids in (("nose",[0]),("shoulder_midpoint",[5,6]),("ankle_midpoint",[15,16])):
        pts=xy[ids]; cs=conf[ids]
        if not np.isfinite(pts).all() or not np.isfinite(cs).all() or cs.min()<.60:
            continue
        if not ((pts[:,0]>3)&(pts[:,0]<width-3)&(pts[:,1]>3)&(pts[:,1]<height-3)).all():
            continue
        margin=np.maximum(5.,(a[2:]-a[:2])*.08)
        if not ((pts>=a[:2]-margin)&(pts<=a[2:]+margin)).all():
            continue
        result.append(dict(kind=kind,uv=pts.mean(axis=0).tolist(),confidence=float(cs.min()),association_iou=scores[0][0]))
    return result


class PoseEvidence:
    def __init__(self,device):
        self.device=device
        self.model=None
        self.error=None

    def infer(self,bgr):
        if self.error:
            return [],self.error
        try:
            if self.model is None:
                from ultralytics import YOLO
                self.model=YOLO("yolo11n-pose.pt")
            result=self.model.predict(bgr,device=self.device,imgsz=640,conf=.35,verbose=False,max_det=8)[0]
            if result.keypoints is None or result.keypoints.conf is None:
                return [],None
            boxes=result.boxes.xyxy.cpu().numpy()
            xy=result.keypoints.xy.cpu().numpy()
            conf=result.keypoints.conf.cpu().numpy()
            return [dict(bbox=b.tolist(),xy=k.tolist(),confidence=c.tolist()) for b,k,c in zip(boxes,xy,conf)],None
        except Exception as exc:
            self.error=type(exc).__name__+": "+str(exc)[:500]
            return [],self.error
