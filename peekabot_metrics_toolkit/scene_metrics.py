"""Score logged floor measurements against separate, independently measured truth.

This module uses only the standard library and is imported by the offline CLI.
Runtime perception never reads these truth files. A declared independent source
records the annotation protocol; it cannot prove that the measurements are honest.
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path


def _object(pairs):
    """Refuse ambiguous duplicate JSON keys instead of silently taking the last."""
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def _invalid_constant(value):
    raise ValueError(f"Nonfinite JSON value: {value}")


def _json(text):
    """Parse strict JSON so NaN/Infinity cannot enter or vanish during scoring."""
    return json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_constant)


def _text(value, field):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{field} must be a nonempty string")
    return value


def _distance(value, field):
    """Distances are finite nonnegative numbers; booleans are not measurements."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{field} must be a finite nonnegative number")
    try:
        number = float(value)
    except OverflowError as exc:
        raise ValueError(f"{field} must be a finite nonnegative number") from exc
    if not math.isfinite(number) or number < 0:
        raise ValueError(f"{field} must be a finite nonnegative number")
    return number


def _measurements(path):
    """Select unique scene_measurement events while checking the whole episode."""
    episode_id, measurements = None, {}
    with Path(path).open(encoding="utf-8") as stream:
        for line_number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            event = _json(line)
            if (
                not isinstance(event, dict)
                or event.get("schema") != "peekabot-episode/1"
            ):
                raise ValueError(f"Invalid episode event on line {line_number}")
            identifier = _text(event.get("episode_id"), "event episode_id")
            if episode_id is not None and identifier != episode_id:
                raise ValueError("Mixed episode IDs in the system log")
            episode_id = identifier
            if event.get("kind") != "scene_measurement":
                continue
            value = event.get("payload")
            if not isinstance(value, dict):
                raise ValueError("scene_measurement payload must be an object")
            measurement_id = _text(value.get("measurement_id"), "measurement_id")
            if measurement_id in measurements:
                raise ValueError(
                    f"Repeated measurement_id in system log: {measurement_id}"
                )
            _text(value.get("calibration_id"), "calibration_id")
            if value.get("calibration_overlap") is not False:
                raise ValueError(
                    "Calibration overlap must be explicitly false for held-out scoring"
                )
            _distance(value.get("horizontal_range_m"), "estimated horizontal_range_m")
            if value.get("base_width_m") is not None:
                _distance(value["base_width_m"], "estimated base_width_m")
            measurements[measurement_id] = dict(
                value, event_index=event.get("event_index")
            )
    if not measurements:
        raise ValueError("System log contains no scene_measurement events")
    return episode_id, measurements


def score_scene(episode_path, labels_path):
    """Join each measurement once to held-out truth; never infer missing labels."""
    episode_id, estimates = _measurements(episode_path)
    labels = _json(Path(labels_path).read_text(encoding="utf-8"))
    if not isinstance(labels, dict) or labels.get("schema") != "peekabot-scene-truth/1":
        raise ValueError("Labels must use schema peekabot-scene-truth/1")
    if _text(labels.get("episode_id"), "label episode_id") != episode_id:
        raise ValueError("Label episode_id does not match the system log")
    annotator = _text(labels.get("annotator"), "annotator")
    independent_source = _text(labels.get("independent_source"), "independent_source")
    entries = labels.get("measurements")
    if not isinstance(entries, list) or not entries:
        raise ValueError("Labels need a nonempty measurements list")
    truth = {}
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError("Each truth measurement must be an object")
        identifier = _text(entry.get("measurement_id"), "label measurement_id")
        if identifier in truth:
            raise ValueError(f"Duplicate truth measurement_id: {identifier}")
        _text(entry.get("calibration_id"), "label calibration_id")
        _distance(entry.get("horizontal_range_m"), "truth horizontal_range_m")
        if "base_width_m" in entry:
            _distance(entry["base_width_m"], "truth base_width_m")
        truth[identifier] = entry
    if estimates.keys() != truth.keys():
        raise ValueError("Measurement IDs in labels and system log must match exactly")

    rows = []
    for identifier, estimate in estimates.items():
        label = truth[identifier]
        if estimate["calibration_id"] != label["calibration_id"]:
            raise ValueError(f"Calibration ID mismatch for {identifier}")
        predicted = float(estimate["horizontal_range_m"])
        actual = float(label["horizontal_range_m"])
        error = predicted - actual
        row = dict(
            episode_id=episode_id,
            measurement_id=identifier,
            calibration_id=estimate["calibration_id"],
            event_index=estimate["event_index"],
            estimated_horizontal_range_m=predicted,
            truth_horizontal_range_m=actual,
            range_error_m=error,
            range_abs_error_m=abs(error),
            estimated_base_width_m=estimate.get("base_width_m"),
            truth_base_width_m=label.get("base_width_m"),
            width_error_m=None,
            width_abs_error_m=None,
        )
        if "base_width_m" in label:
            if estimate.get("base_width_m") is None:
                raise ValueError(
                    f"Width truth has no estimated base width for {identifier}"
                )
            width_error = float(estimate["base_width_m"]) - float(label["base_width_m"])
            row.update(width_error_m=width_error, width_abs_error_m=abs(width_error))
        rows.append(row)

    def aggregate(field):
        errors = [row[field] for row in rows if row[field] is not None]
        if not errors:
            return 0, None, None
        scale = max(abs(error) for error in errors)
        if not scale:
            return len(errors), 0.0, 0.0
        return (
            len(errors),
            scale * (math.fsum(abs(error) / scale for error in errors) / len(errors)),
            scale
            * math.sqrt(
                math.fsum((error / scale) ** 2 for error in errors) / len(errors)
            ),
        )

    n_range, mae_range, rmse_range = aggregate("range_error_m")
    n_width, mae_width, rmse_width = aggregate("width_error_m")
    summary = dict(
        schema="peekabot-scene-score/1",
        episode_id=episode_id,
        annotator=annotator,
        independent_source=independent_source,
        n_measurements=n_range,
        range_mae_m=mae_range,
        range_rmse_m=rmse_range,
        n_width_measurements=n_width,
        width_mae_m=mae_width,
        width_rmse_m=rmse_width,
        scope="Manual floor-contact range/marked base width; not hidden-person accuracy",
    )
    return rows, summary


def scene_score(args):
    """Write per-measurement CSV plus NAME.summary.json after full validation."""
    episode, labels = Path(args.episode).resolve(), Path(args.labels).resolve()
    output = Path(args.output).resolve()
    if output.suffix.lower() != ".csv":
        raise ValueError("--output must name a CSV file")
    summary_path = output.with_suffix(".summary.json")
    if output in (episode, labels) or summary_path in (episode, labels):
        raise ValueError("Score outputs must not overwrite episode or truth inputs")
    rows, summary = score_scene(episode, labels)
    # Serialize first: invalid values never leave a partial report behind.
    summary_json = json.dumps(summary, indent=2, allow_nan=False) + "\n"
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("w", newline="", encoding="utf-8") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    summary_path.write_text(summary_json, encoding="utf-8")
    print(summary_json, end="")
