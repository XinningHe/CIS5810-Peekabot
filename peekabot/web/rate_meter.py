"""Bounded live throughput measurements, independent of UI publication rate."""
from collections import deque
import math


class RateMeter:
    def __init__(self):
        self.rows = deque(maxlen=512)
        self.last_report = None

    def observe(self, capture_ns, done_ns, sequence=None, inference_ms=0., identity_ms=0.):
        self.rows.append((capture_ns, done_ns, sequence, inference_ms, identity_ms))
        while len(self.rows)>1 and done_ns-self.rows[0][1]>2_000_000_000:
            self.rows.popleft()
        if self.last_report is not None and done_ns-self.last_report<1_000_000_000:
            return None
        if len(self.rows)<2 or done_ns-self.rows[0][1]<500_000_000:
            return None
        self.last_report=done_ns
        first,last=self.rows[0],self.rows[-1]
        n=len(self.rows)-1
        elapsed=(last[1]-first[1])/1e9
        capture_elapsed=(last[0]-first[0])/1e9
        source_delta=(last[2]-first[2]) if first[2] is not None and last[2] is not None else None
        def p95(values):
            values=sorted(values)
            return round(values[max(0,math.ceil(.95*len(values))-1)],2)
        return dict(window_s=round(elapsed,3), samples=len(self.rows),
                    inference_fps=round(n/elapsed,2),
                    capture_fps=round(source_delta/capture_elapsed,2) if source_delta is not None and capture_elapsed>0 else None,
                    skipped_captures=max(0,source_delta-n) if source_delta is not None else None,
                    capture_to_evidence_p95_ms=p95([(v[1]-v[0])/1e6 for v in self.rows]),
                    detector_tracker_p95_ms=p95([v[3] for v in self.rows]),
                    identity_p95_ms=p95([v[4] for v in self.rows]))
