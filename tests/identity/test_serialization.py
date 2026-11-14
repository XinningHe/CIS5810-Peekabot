"""Identity result serialization tests."""

import io
import json
import unittest

from peekabot.identity import (
    CandidateIdentityScore,
    IdentityFrameResult,
    VerificationStatus,
)
from peekabot.identity.serialization import identity_event, result_to_dict, write_jsonl


def match_result() -> IdentityFrameResult:
    return IdentityFrameResult(
        contract_version="m2-identity/0.1.0",
        config_id="cfg:test",
        model_id="fake",
        resolved_device="cpu",
        target_uid="target:test",
        source_id="camera",
        frame_id=3,
        t_capture_ns=100,
        t_start_ns=110,
        t_finish_ns=120,
        status=VerificationStatus.MATCH,
        candidate_track_id=7,
        bound_track_id=7,
        best_similarity=0.91,
        second_best_similarity=0.42,
        candidate_scores=(
            CandidateIdentityScore(
                track_id=7,
                detection_id="det:3:7",
                similarity=0.91,
                valid_gallery_comparisons=3,
                crop_quality=0.8,
            ),
        ),
        gallery_size=3,
        rebind_approved=True,
        unknown_reason=None,
        error_code=None,
        error_message=None,
        embedding_ms=2.0,
        matching_ms=0.1,
        total_ms=2.3,
    )


class SerializationTests(unittest.TestCase):
    def test_complete_result_is_json_compatible(self) -> None:
        value = result_to_dict(match_result())
        encoded = json.dumps(value)
        decoded = json.loads(encoded)
        self.assertEqual(decoded["status"], "MATCH")
        self.assertIsNone(decoded["unknown_reason"])
        self.assertEqual(decoded["candidate_scores"][0]["track_id"], 7)

    def test_compact_event_omits_detailed_candidate_rows(self) -> None:
        event = identity_event(match_result(), versions={"python": "test"})
        self.assertEqual(event["candidate_count"], 1)
        self.assertEqual(event["versions"], {"python": "test"})
        self.assertNotIn("candidate_scores", event)
        self.assertNotIn("error_message", event)

    def test_write_jsonl_writes_one_event(self) -> None:
        output = io.StringIO()
        write_jsonl(output, match_result())
        lines = output.getvalue().splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["target_uid"], "target:test")


if __name__ == "__main__":
    unittest.main()
