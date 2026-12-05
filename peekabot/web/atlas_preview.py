"""Bounded, display-only diagnostics for a validated SceneBundle."""
import base64
from pathlib import Path

import numpy as np


MAX_POINTS = 36000


def sample_indices(valid, limit=MAX_POINTS):
    """Allocate a balanced budget, then interleave deterministic random samples."""
    counts = valid.reshape(len(valid), -1).sum(axis=1).astype(int)
    budget = min(int(counts.sum()), limit)
    quotas = np.zeros(len(counts), dtype=int)
    while budget:
        active = np.flatnonzero(quotas < counts)
        add = np.minimum(counts[active] - quotas[active], max(1, budget // len(active)))
        if add.sum() > budget:
            add = (np.arange(len(active)) < budget).astype(int)
        quotas[active] += add
        budget -= int(add.sum())
    rng = np.random.default_rng(42)
    selected = [rng.choice(np.flatnonzero(mask.ravel()), size=q, replace=False)
                for mask, q in zip(valid, quotas)]
    views = np.repeat(np.arange(len(valid)), quotas)
    pixels = np.concatenate(selected)
    ranks = np.concatenate([np.arange(q) for q in quotas])
    order = np.argsort(ranks, kind="stable")
    return views[order], pixels[order], quotas


def thumbnail(rgb):
    import cv2
    h, w = rgb.shape[:2]
    scale = min(1., 192 / max(h, w))
    size = (max(1, round(w * scale)), max(1, round(h * scale)))
    small = cv2.resize(rgb, size, interpolation=cv2.INTER_AREA)
    ok, data = cv2.imencode(".jpg", cv2.cvtColor(small, cv2.COLOR_RGB2BGR),
                            [cv2.IMWRITE_JPEG_QUALITY, 72])
    return "data:image/jpeg;base64," + base64.b64encode(data).decode("ascii") if ok else None


def camera_frustum(K, T, width, height, depth):
    """Optical +Z forward; return image corners in the unchanged world frame."""
    try:
        if not np.isfinite(depth) or depth <= 0 or np.linalg.cond(K) > 1e8:
            return None
        uv = np.array([[0, 0, 1], [width-1, 0, 1],
                       [width-1, height-1, 1], [0, height-1, 1]], float)
        rays = np.linalg.solve(K, uv.T).T
        if np.any(rays[:, 2] <= 0):
            return None
        local = depth * rays / rays[:, 2:3]
        world = local @ T[:3, :3].T + T[:3, 3]
        return world.tolist() if np.isfinite(world).all() else None
    except np.linalg.LinAlgError:
        return None


def build_preview(bundle):
    """No geometry mutation, scale inference, or metric certification."""
    n, h, w = bundle.valid.shape
    views, pixels, quotas = sample_indices(bundle.valid)
    y, x = np.divmod(pixels, w)
    pts = bundle.xyz[views, y, x]
    colors = bundle.rgb[views, y, x]
    conf = bundle.confidence[views, y, x]
    cameras = bundle.T_WC[:, :3, 3].astype(float)
    ranges = np.linalg.norm(pts.astype(float) - cameras[views], axis=1)
    scale = float(np.median(ranges)) if len(ranges) else 0.
    span = float(np.linalg.norm(cameras[:, None] - cameras[None, :], axis=-1).max())
    ratio = span / scale if scale > 1e-9 else None
    frames = []
    rows = bundle.meta.get("keyframes") or []
    for i in range(n):
        row = rows[i] if i < len(rows) and isinstance(rows[i], dict) else {}
        rotation = None
        if i:
            relative = bundle.T_WC[i-1, :3, :3].T @ bundle.T_WC[i, :3, :3]
            rotation = float(np.degrees(np.arccos(np.clip((np.trace(relative)-1)/2, -1, 1))))
        frames.append(dict(index=i, source=Path(str(row.get("file", f"view {i+1}"))).name,
                           image=thumbnail(bundle.rgb[i]), valid_fraction=float(bundle.valid[i].mean()),
                           sample_count=int(quotas[i]), rotation_from_previous_deg=rotation,
                           translation_from_previous=float(np.linalg.norm(cameras[i]-cameras[i-1])) if i else None,
                           frustum=camera_frustum(bundle.K[i], bundle.T_WC[i], w, h, scale*.10)))
    warnings = []
    source_count = bundle.meta.get("source_view_count", n)
    if source_count > n:
        warnings.append(f"Reconstructed {n} of {source_count} saved views; reduced view budget may omit geometry.")
    verified = bundle.meta.get("input_rgb_verified") is True
    if not verified:
        warnings.append("RGB-to-input verification not recorded; rerun reconstruction to check source association.")
    if ratio is None or ratio < .02:
        warnings.append("Small predicted camera span relative to scene range; inspect capture translation and overlap.")
    if any(f["valid_fraction"] < .25 for f in frames):
        warnings.append("At least one view has less than 25% valid model pixels.")
    return dict(points=pts.tolist(), colors=colors.tolist(), cameras=cameras.tolist(), frames=frames,
                reconstruction=dict(backend=bundle.meta.get("backend"), device=bundle.meta.get("requested_device"),
                                    inference_seconds=bundle.meta.get("inference_seconds"),
                                    source_view_count=source_count, reconstructed_view_count=n,
                                    valid_fraction=float(bundle.valid.mean()), total_valid_points=int(bundle.valid.sum()),
                                    confidence_p10_p50_p90=np.percentile(conf, [10,50,90]).tolist() if len(conf) else None,
                                    input_rgb_verified=verified, camera_span=span, relative_camera_span=ratio,
                                    warnings=warnings))
