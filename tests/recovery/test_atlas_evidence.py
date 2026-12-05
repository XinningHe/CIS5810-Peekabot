from types import SimpleNamespace
import pytest
from peekabot.recovery.atlas_evidence import frame_evidence


def test_atlas_evidence():
    frame=SimpleNamespace(rgb=SimpleNamespace(shape=(480,640,3)),
                          source_id="camera",frame_id=4,t_capture_ns=123)
    track=dict(observed=True,frame_id=4,t_capture_ns=123,
               bbox_xyxy=[100,100,200,400],track_id=7)
    kw=dict(stationary=True,feet_proxy_enabled=True,motion_ns=123,
            source_kind="webcam")
    obs=frame_evidence(frame,track,"target",**kw)["observation"]
    assert obs["uv"]==[150.,400.]
    assert obs["feet_proxy_enabled"] is True
    assert frame_evidence(frame,None,"target",**kw)["observation"] is None
    assert not frame_evidence(frame,dict(track,bbox_xyxy=[100,100,200,480]),
                              "target",**kw)["observation"]["feet_proxy_enabled"]
    with pytest.raises(ValueError):
        frame_evidence(frame,dict(track,observed=False),"target",**kw)
    with pytest.raises(ValueError):
        frame_evidence(frame,dict(track,frame_id=3),"target",**kw)
