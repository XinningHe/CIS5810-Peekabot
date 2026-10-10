"""Small timing helpers."""

from __future__ import annotations

import time


def monotonic_ns() -> int:
    return time.perf_counter_ns()


def elapsed_ms(start_ns: int, finish_ns: int) -> float:
    return max(0.0, (finish_ns - start_ns) / 1_000_000)

