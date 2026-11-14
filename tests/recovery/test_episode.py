"""Ensure human outcome labels cannot overwrite the system decision log."""

import json
from pathlib import Path
import subprocess
import sys

from peekabot.recovery.episode import EpisodeLog


def test_annotations_are_separate_and_linked(tmp_path):
    system, labels = tmp_path / "system.jsonl", tmp_path / "labels.jsonl"
    log = EpisodeLog(system)
    log.write("configuration", source="test-only")
    episode_id = log.episode_id
    log.close()
    before = system.read_bytes()
    script = Path(__file__).resolve().parents[2] / "scripts/annotate_recovery_episode.py"
    args = [sys.executable, str(script), "--system-log", str(system), "--annotations",
            str(labels), "--start-frame", "0", "--end-frame", "5", "--outcome",
            "human-labeled-recovery", "--annotator", "test"]
    subprocess.run(args, check=True)
    assert json.loads(labels.read_text())["episode_id"] == episode_id
    assert system.read_bytes() == before
    args[args.index(str(labels))] = str(system)
    assert subprocess.run(args, capture_output=True).returncode != 0
    assert system.read_bytes() == before
