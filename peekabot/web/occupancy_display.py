"""Exact exposed surfaces of Atlas occupied voxels, for display only."""
import numpy as np

MAX_RECTS = 100_000


def occupied_surface(state, origin, resolution, *, z_min=None, z_max=None):
    """Merge contiguous coplanar faces along one axis, without resampling.

    Rectangles are [axis, normal_sign, plane, u, v_begin, v_end] in voxel
    boundary coordinates; u and v are the remaining axes in order.
    Optional Z limits select whole original cells by center height.
    """
    solid = np.asarray(state) == 2
    if z_min is not None or z_max is not None:
        z = origin[2] + (np.arange(solid.shape[2]) + .5) * resolution
        keep = np.ones(len(z), dtype=bool)
        if z_min is not None:
            keep &= z >= z_min
        if z_max is not None:
            keep &= z <= z_max
        solid &= keep[None, None, :]
    rects = []
    for axis in range(3):
        a = np.moveaxis(solid, axis, 0)
        padded = np.pad(a, ((1,1),(0,0),(0,0)), constant_values=False)
        for sign, neighbor in ((-1, padded[:-2]), (1, padded[2:])):
            exposed = a & ~neighbor
            edges = np.diff(np.pad(exposed.astype(np.int8), ((0,0),(0,0),(1,1))), axis=2)
            starts, ends = np.argwhere(edges == 1), np.argwhere(edges == -1)
            if len(rects) + len(starts) > MAX_RECTS:
                return dict(error="Exact occupied surface exceeds display budget", rects=[])
            for (plane, u, v0), (_, _, v1) in zip(starts, ends):
                rects.append([axis, sign, int(plane)+(sign==1), int(u), int(v0), int(v1)])
    return dict(rects=rects, occupied_cells=int(solid.sum()))


def occupancy_display(voxels, grid_id):
    origin = np.asarray(voxels.origin, float)
    r = float(voxels.resolution)
    return dict(schema="atlas-occupied-surface/1", map_id=voxels.map_id,
                grid_id=grid_id, origin=origin.tolist(), resolution=r,
                shape=list(voxels.state.shape),
                cutaway=occupied_surface(voxels.state, origin, r, z_min=.12, z_max=1.5),
                full=occupied_surface(voxels.state, origin, r),
                cutaway_center_z_m=[.12,1.5])
