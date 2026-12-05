import numpy as np
from peekabot.web.occupancy_display import occupied_surface


def expanded(rects):
    return {(axis,sign,plane,u,v) for axis,sign,plane,u,v0,v1 in rects for v in range(v0,v1)}


def reference(state):
    faces=set()
    for idx in np.argwhere(state==2):
        for axis in range(3):
            for sign in (-1,1):
                q=idx.copy()
                q[axis]+=sign
                if np.any(q<0) or np.any(q>=state.shape) or state[tuple(q)]!=2:
                    a,b=[i for i in range(3) if i!=axis]
                    faces.add((axis,sign,int(idx[axis])+(sign==1),int(idx[a]),int(idx[b])))
    return faces


def test_exact_surface():
    rng=np.random.default_rng(5)
    for state in [np.full((3,4,5),2),rng.integers(0,3,(6,7,8)),np.zeros((2,2,2))]:
        before=state.copy()
        out=occupied_surface(state,np.zeros(3),.2)
        assert expanded(out["rects"])==reference(state)
        assert np.array_equal(state,before)


def test_cutaway_selects_original_cells():
    state=np.full((3,4,10),2)
    cut=state.copy()
    z=(np.arange(10)+.5)*.2
    cut[:,:,(z<.12)|(z>1.5)]=0
    assert expanded(occupied_surface(state,np.zeros(3),.2,z_min=.12,z_max=1.5)["rects"])==reference(cut)
