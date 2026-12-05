"""Offline independent range scoring: every labeled attempt stays in coverage."""

import json
from collections import Counter
from pathlib import Path

import numpy as np


def score_measurements(measurements, truth):
    """Join sample IDs to independent range labels; aggregate by placement.

    Inputs are decoded metadata dictionaries and peekabot-depth-truth/1 labels.
    Each sample has one placement_id, sample_id, split (development/held_out),
    and finite positive optical-centre-to-selected-surface range_m. Different
    splits are never pooled. Missing predictions count as rejected attempts.
    Duplicate/unknown IDs, mixed placement splits and malformed values raise
    ValueError. No label is passed to backend or runtime inference.
    """
    if (
        truth.get("schema") != "peekabot-depth-truth/1"
        or not truth.get("annotator")
        or not truth.get("procedure")
    ):
        raise ValueError("Need independent annotator/procedure and truth schema")
    labels = truth.get("samples", [])
    pred = {}
    seen = set()
    splits = {}
    rows = []
    for m in measurements:
        key = m.get("sample_id")
        if not key or key in pred:
            raise ValueError("Duplicate/missing prediction sample ID")
        pred[key] = m
    for t in labels:
        key = t.get("sample_id")
        place = t.get("placement_id")
        split = t.get("split")
        value = t.get("range_m")
        if (
            not key
            or key in seen
            or not place
            or split not in ("development", "held_out")
            or type(value) not in (int, float)
            or not np.isfinite(value)
            or value <= 0
        ):
            raise ValueError("Invalid/duplicate independent truth sample")
        if place in splits and splits[place] != split:
            raise ValueError("Placement appears in both splits")
        splits[place] = split
        seen.add(key)
        m = pred.get(key, {})
        if m and m.get("placement_id") != place:
            raise ValueError("Prediction/label placement mismatch")
        estimate = m.get("range_m")
        valid = (
            m.get("valid") is True
            and type(estimate) in (int, float)
            and np.isfinite(estimate)
            and estimate > 0
        )
        row = dict(
            placement_id=place,
            sample_id=key,
            split=split,
            truth_range_m=float(value),
            estimated_range_m=float(estimate) if valid else None,
            valid=bool(valid),
            reason=(
                "missing_intrinsics_or_range"
                if m.get("valid") is True and estimate is None
                else m.get("reason", "missing_result")
            ),
            age_ms=m.get("age_ms"),
            latency_ms=m.get("latency_ms"),
        )
        rows.append(row)
    if not rows or set(pred) - seen:
        raise ValueError("No labels or predictions with no independent label")
    placements = []
    for place, split in splits.items():
        samples = [r for r in rows if r["placement_id"] == place]
        valid = [r for r in samples if r["valid"]]
        errors = [r["estimated_range_m"] - r["truth_range_m"] for r in valid]
        placements.append(
            dict(
                placement_id=place,
                split=split,
                attempts=len(samples),
                valid_count=len(valid),
                coverage=len(valid) / len(samples),
                bias_m=float(np.mean(errors)) if errors else None,
                mae_m=float(np.mean(np.abs(errors))) if errors else None,
                mse_m=float(np.mean(np.square(errors))) if errors else None,
                abs_relative_error=float(
                    np.mean(
                        [
                            abs(r["estimated_range_m"] - r["truth_range_m"])
                            / r["truth_range_m"]
                            for r in valid
                        ]
                    )
                )
                if valid
                else None,
                temporal_std_m=float(np.std([r["estimated_range_m"] for r in valid]))
                if len(valid) >= 2
                else None,
            )
        )
    summaries = {}
    for split in ("development", "held_out"):
        ps = [p for p in placements if p["split"] == split]
        vs = [p for p in ps if p["valid_count"]]
        rs = [r for r in rows if r["split"] == split]
        if not rs:
            continue
        summary = dict(
            placements=len(ps),
            valid_placements=len(vs),
            attempts=len(rs),
            valid_coverage=sum(r["valid"] for r in rs) / len(rs),
            rejection_reasons=dict(Counter(r["reason"] for r in rs if not r["valid"])),
        )
        for key in ("bias_m", "mae_m", "abs_relative_error"):
            summary[key] = float(np.mean([p[key] for p in vs])) if vs else None
        summary["rmse_m"] = (
            float(np.sqrt(np.mean([p["mse_m"] for p in vs]))) if vs else None
        )
        for key in ("age_ms", "latency_ms"):
            values = [
                r[key]
                for r in rs
                if type(r[key]) in (int, float) and np.isfinite(r[key]) and r[key] >= 0
            ]
            summary[key] = (
                dict(
                    median=float(np.median(values)),
                    p95=float(np.quantile(values, 0.95)),
                )
                if values
                else None
            )
        summary["within_initial_range"] = all(1 <= r["truth_range_m"] <= 3 for r in rs)
        summary["acceptance_eligible"] = (
            split == "held_out" and len(ps) >= 12 and summary["within_initial_range"]
        )
        summary["engineering_target_met"] = bool(
            summary["acceptance_eligible"]
            and summary["mae_m"] is not None
            and summary["mae_m"] <= 0.25
            and summary["valid_coverage"] >= 0.9
        )
        summaries[split] = summary
    return dict(
        schema="peekabot-depth-score/1",
        summary=summaries,
        placements=placements,
        attempts=rows,
    )


def score_files(measurements_path, truth_path, output_path):
    """Read separate JSONL predictions/JSON truth and write JSON report; no model load.

    Refuse overwriting either input. Missing files and malformed JSON propagate
    actionable errors. No adjacent frames are counted as independent placements.
    """
    paths = [Path(p).resolve() for p in (measurements_path, truth_path, output_path)]
    if paths[2] in paths[:2]:
        raise ValueError("Output must not overwrite measurement/truth input")
    data = [
        json.loads(line) for line in paths[0].read_text().splitlines() if line.strip()
    ]
    result = score_measurements(data, json.loads(paths[1].read_text()))
    paths[2].parent.mkdir(parents=True, exist_ok=True)
    paths[2].write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")
    return result
