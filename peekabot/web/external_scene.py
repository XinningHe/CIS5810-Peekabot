"""Bounded, data-only import of an estimated demo scene; never certify geometry."""
from io import BytesIO
import json
from pathlib import Path
from uuid import uuid4
from zipfile import ZipFile, BadZipFile

import numpy as np

MAX_UPLOAD = 64 * 1024 * 1024
MAX_POINTS = 1_000_000
MAX_VOXELS = 5_000_000
SCHEMA = "peekabot-external-scene/1"
ESTIMATED = "estimated_not_independently_validated"


def _json(value):
    return json.dumps(value, allow_nan=False)


def _read_npz(data, specs):
    """Check NPY headers and exact payload lengths before NumPy allocates arrays."""
    with ZipFile(BytesIO(data)) as z:
        names = z.namelist()
        if len(names) != len(specs) or set(names) != {k + '.npy' for k in specs}:
            raise ValueError("Unexpected or duplicate NPZ entries")
        result = {}
        for key, check in specs.items():
            info = z.getinfo(key + '.npy')
            if info.file_size > 32 * 1024 * 1024:
                raise ValueError("NPY entry exceeds size limit")
            with z.open(info) as f:
                version = np.lib.format.read_magic(f)
                readers = {(1, 0): np.lib.format.read_array_header_1_0,
                           (2, 0): np.lib.format.read_array_header_2_0}
                if version not in readers:
                    raise ValueError("Unsupported NPY header version")
                shape, _, dtype = readers[version](f)
                if dtype.hasobject or not check(shape, dtype):
                    raise ValueError("Invalid array: " + key)
                from math import prod
                if info.file_size - f.tell() != prod(shape) * dtype.itemsize:
                    raise ValueError("Invalid array payload length")
            with z.open(info) as f:
                result[key] = np.load(f, allow_pickle=False)
        return result


def _scalar_text(s, d):
    return s == () and d.kind == 'U' and 0 < d.itemsize <= 131072


def _float(s, d, shape):
    return s == shape and d.kind == 'f' and d.itemsize in (4, 8)


def display_geometry(state, origin, resolution, limit=2500):
    """Coarse occupied cells for visualization only; never alter the planning map."""
    occupied = np.argwhere(state == 2)
    factor = max(1, int(np.ceil(.20 / resolution)))
    while True:
        cells = np.unique(occupied // factor, axis=0)
        if len(cells) <= limit:
            break
        factor *= 2
    return dict(schema="peekabot-display-voxels/1", origin=origin.tolist(),
                resolution=float(resolution * factor), cells=cells.tolist(),
                map_bounds=[origin.tolist(), (origin+np.asarray(state.shape)*resolution).tolist()])


def ensure_display_geometry(folder):
    """Upgrade previously imported local scene previews, not the occupancy map."""
    folder = Path(folder)
    path = folder / "cloud.json"
    cloud = json.loads(path.read_text())
    if "display_geometry" in cloud:
        return
    with np.load(folder/"voxels_demo.npz", allow_pickle=False) as grid:
        if str(grid["map_id"].item()) != cloud.get("map_id"):
            raise ValueError("Imported map identity mismatch")
        cloud["display_geometry"] = display_geometry(grid["state"],grid["origin"],float(grid["resolution"]))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(_json(cloud))
    tmp.replace(path)


def prepare_scene(archive, output):
    """Create fresh scene artifacts in a caller-owned private staging folder."""
    output = Path(output)
    try:
        with ZipFile(archive) as z:
            infos = z.infolist()
            names = [i.filename for i in infos]
            if len(infos) > 32 or len(set(names)) != len(names) or sum(i.file_size for i in infos) > 128*1024*1024:
                raise ValueError("Scene archive exceeds limits or has duplicate entries")
            def read(name, limit):
                matches = [i for i in infos if i.filename in (name, 'peekabot_demo_scene/' + name)]
                if len(matches) != 1 or matches[0].file_size > limit:
                    raise ValueError("Missing, ambiguous or oversized " + name)
                return z.read(matches[0])
            cloud = _read_npz(read('scene_external.npz', 32*1024*1024), {
                'xyz': lambda s,d: len(s)==2 and 1<=s[0]<=MAX_POINTS and s[1]==3 and d==np.dtype('float32'),
                'rgb': lambda s,d: len(s)==2 and 1<=s[0]<=MAX_POINTS and s[1]==3 and d==np.dtype('uint8'),
                'T_WC_est': lambda s,d: len(s)==3 and 0<=s[0]<=60 and _float(s,d,(s[0],4,4)),
                'meta': _scalar_text})
            voxels = _read_npz(read('voxels_demo.npz', 16*1024*1024), {
                'state': lambda s,d: len(s)==3 and min(s)>0 and __import__('math').prod(s)<=MAX_VOXELS and d==np.dtype('uint8'),
                'origin': lambda s,d: _float(s,d,(3,)),
                'resolution': lambda s,d: _float(s,d,()),
                'map_id': _scalar_text, 'meta': _scalar_text})
        meta = json.loads(str(cloud['meta'].item()))
        vm = json.loads(str(voxels['meta'].item()))
        xyz, rgb, poses = cloud['xyz'], cloud['rgb'], cloud['T_WC_est']
        state, origin, resolution = voxels['state'], voxels['origin'], float(voxels['resolution'])
        source = meta.get('map_id')
        if (meta.get('schema') != SCHEMA or meta.get('metric_status') != ESTIMATED or
                not isinstance(source,str) or not source or len(source)>128 or
                source != str(voxels['map_id'].item()) or vm.get('source_map_id') != source or
                vm.get('schema') != 'atlas-voxels/1' or vm.get('demo_only') is not True or
                vm.get('metric_status') != ESTIMATED or meta.get('physical_safety_validated') is not False or
                vm.get('physical_safety_validated') is not False):
            raise ValueError("Expected matching estimated demo map, not validated metric evidence")
        if (xyz.shape != rgb.shape or not np.isfinite(xyz).all() or np.abs(xyz).max()>100 or
                not np.isfinite(poses).all() or not np.allclose(poses[:,3,:],[0,0,0,1]) or
                not np.allclose(poses[:,:3,:3].transpose(0,2,1)@poses[:,:3,:3],np.eye(3),atol=1e-4) or
                not np.allclose(np.linalg.det(poses[:,:3,:3]),1,atol=1e-4) or
                not np.isfinite(origin).all() or not .01<=resolution<=1 or
                np.abs(origin).max()>100 or (np.array(state.shape)*resolution).max()>100 or
                state.max()>2 or not (state==1).any()):
            raise ValueError("Invalid external geometry or occupancy")
        # Reject NaN in metadata too. Fresh map identity prevents cross-import stale evidence.
        ident = str(uuid4())
        meta = dict(meta, source_map_id=source, map_id=ident)
        vm = dict(vm, source_map_id=ident, imported_source_map_id=source)
        cloud['meta'] = np.array(_json(meta))
        voxels.update(meta=np.array(_json(vm)), map_id=np.array(ident))
        np.savez_compressed(output/'scene_external.npz', **cloud)
        np.savez_compressed(output/'voxels_demo.npz', **voxels)
        # Generate a bounded preview from checked arrays, not uploaded HTML/JSON.
        idx = np.random.default_rng(42).choice(len(xyz),min(36000,len(xyz)),replace=False)
        preview = dict(points=xyz[idx].tolist(), colors=rgb[idx].tolist(), cameras=[], frames=[],
            map_id=ident, metric=False, demo=True, display_geometry=display_geometry(state, origin, resolution), reconstruction=dict(backend='external fused cloud',
                total_valid_points=len(xyz), warnings=['Estimated metres; occupancy is an unverified demo model.',
                'Place the estimated physical webcam pose before spatial tracking. Paths are advisory, not safety-certified.']))
        (output/'cloud.json').write_text(_json(preview))
    except (BadZipFile, EOFError, KeyError, TypeError, AttributeError, OverflowError, RuntimeError) as exc:
        raise ValueError("Invalid external scene archive") from exc
