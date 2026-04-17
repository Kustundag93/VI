"""Layer 1 screening — spec Part III.

Stage A: Binary hard filter (~500 → ~200-250)
Stage B: Composite scoring (5-dim weighted, ~200 → top 30-50)
Stage C: Deep anti-trap check (~30-50 → 10-15)
"""
from vi.layer1.stage_a import StageAResult, evaluate_ticker, run_stage_a
from vi.layer1.stage_b import (
    DEFAULT_MIN_SECTOR_SIZE, DIMENSION_WEIGHTS,
    DimensionScore, StageBResult, compute_stage_b_scores, run_stage_b,
)
from vi.layer1.stage_c import (
    BENEISH_PASS_THRESHOLD, MGMT_QUICK_PASS_RATIO, RED_FLAG_MAX_ALLOWED,
    StageCResult, evaluate_stage_c, run_stage_c,
)

__all__ = [
    "BENEISH_PASS_THRESHOLD",
    "DEFAULT_MIN_SECTOR_SIZE",
    "DIMENSION_WEIGHTS",
    "DimensionScore",
    "MGMT_QUICK_PASS_RATIO",
    "RED_FLAG_MAX_ALLOWED",
    "StageAResult",
    "StageBResult",
    "StageCResult",
    "compute_stage_b_scores",
    "evaluate_stage_c",
    "evaluate_ticker",
    "run_stage_a",
    "run_stage_b",
    "run_stage_c",
]
