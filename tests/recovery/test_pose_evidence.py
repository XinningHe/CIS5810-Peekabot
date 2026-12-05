import numpy as np
from peekabot.recovery.pose_evidence import associate_landmarks


def test_partial_body_same_frame_unique_association():
    xy=np.zeros((17,2)); conf=np.zeros(17)
    xy[[0,5,6]]=[[150,80],[125,150],[175,150]]
    conf[[0,5,6]]=.9
    c=dict(bbox=[100,30,200,480],xy=xy,confidence=conf)
    result=associate_landmarks([c],c["bbox"],[640,480])
    assert [x["kind"] for x in result]==["nose","shoulder_midpoint"]
    assert associate_landmarks([c,c],c["bbox"],[640,480])==[]
    assert associate_landmarks([c],[300,30,400,480],[640,480])==[]
