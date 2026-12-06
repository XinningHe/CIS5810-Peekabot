from peekabot.web.rate_meter import RateMeter


def test_rate_meter_counts_skipped_source_frames():
    m=RateMeter()
    assert m.observe(0,10_000_000,1,4,2) is None
    for i in range(1,6):
        result=m.observe(i*100_000_000,i*100_000_000+20_000_000,1+3*i,4,2)
    assert result["inference_fps"]==9.8
    assert result["capture_fps"]==30
    assert result["skipped_captures"]==10
    assert result["capture_to_evidence_p95_ms"]==20
    assert result["identity_p95_ms"]==2
    assert m.observe(600_000_000,620_000_000,19) is None


def test_rate_meter_unknown_capture_sequence():
    m=RateMeter()
    m.observe(0,10_000_000)
    result=m.observe(1_000_000_000,1_010_000_000)
    assert result["capture_fps"] is None
    assert result["skipped_captures"] is None
    assert result["inference_fps"]==1
