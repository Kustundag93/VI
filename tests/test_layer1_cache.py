"""Layer 1 pipeline cache — dump/load round-trip, stale detection, corruption."""
from __future__ import annotations

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

_SRC = Path(__file__).resolve().parents[1] / "src"
if str(_SRC) not in sys.path:
    sys.path.insert(0, str(_SRC))

from vi.pipeline.layer1 import CandidateSnapshot
from vi.pipeline.layer1_cache import dump_cache, load_cache


def _make_candidate(ticker: str = "AAPL") -> CandidateSnapshot:
    return CandidateSnapshot(
        ticker=ticker,
        sector="Information Technology",
        stage_a_passed=True,
        dcf_per_share=200.0,
        relative_preferred=180.0,
        relative_median=175.0,
        triangle_floor=150.0,
        triangle_median=190.0,
        spot_price=170.0,
        mos_vs_dcf=0.15,
        mos_vs_relative_preferred=0.055,
        mos_vs_triangle_median=0.105,
        piotroski_fscore=8,
        red_flag_count=0,
        roic_latest=0.25,
        stage_b_composite=0.85,
        stage_c_passed=True,
        stage_c_reasons_failed=[],
        rank_score=0.105,
        errors=[],
    )


def test_roundtrip_basic(tmp_path):
    """Dump → Load aynı candidate'lar dönmeli."""
    originals = [_make_candidate("AAPL"), _make_candidate("MSFT")]
    dump_cache(originals, tmp_path)

    loaded = load_cache(tmp_path)
    assert loaded is not None
    assert len(loaded) == 2
    assert loaded[0].ticker == "AAPL"
    assert loaded[1].ticker == "MSFT"
    assert loaded[0].piotroski_fscore == 8
    assert loaded[0].stage_c_passed is True


def test_load_missing_returns_none(tmp_path):
    """Cache dosyası yoksa None dönmeli."""
    result = load_cache(tmp_path)
    assert result is None


def test_load_corrupted_json_returns_none(tmp_path):
    """Bozuk JSON None dönmeli."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "layer1_latest.json").write_text("{not valid json")
    assert load_cache(tmp_path) is None


def test_load_wrong_format_returns_none(tmp_path):
    """Dict değil JSON (array) None dönmeli."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    (cache_dir / "layer1_latest.json").write_text(json.dumps(["not", "dict"]))
    assert load_cache(tmp_path) is None


def test_stale_cache_returns_none(tmp_path):
    """>24 saat eski cache None dönmeli."""
    old_ts = datetime.now(timezone.utc) - timedelta(hours=25)
    originals = [_make_candidate("AAPL")]
    dump_cache(originals, tmp_path, as_of=old_ts)

    result = load_cache(tmp_path)
    assert result is None


def test_fresh_cache_loads(tmp_path):
    """<24 saat cache yüklenmeli."""
    recent_ts = datetime.now(timezone.utc) - timedelta(hours=1)
    originals = [_make_candidate("AAPL")]
    dump_cache(originals, tmp_path, as_of=recent_ts)

    result = load_cache(tmp_path)
    assert result is not None
    assert len(result) == 1


def test_custom_age_threshold(tmp_path):
    """max_age_hours override çalışmalı."""
    ts = datetime.now(timezone.utc) - timedelta(hours=10)
    dump_cache([_make_candidate("AAPL")], tmp_path, as_of=ts)

    # 5 saat threshold → stale
    assert load_cache(tmp_path, max_age_hours=5.0) is None
    # 20 saat threshold → fresh
    assert load_cache(tmp_path, max_age_hours=20.0) is not None


def test_invalid_candidate_skipped(tmp_path):
    """Eksik field'lı candidate atlanmalı, diğerleri yüklenmeli."""
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    payload = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "candidates": [
            {"ticker": "GARBAGE"},  # Missing required fields
            {  # Valid
                "ticker": "AAPL",
                "sector": "IT",
                "stage_a_passed": True,
                "dcf_per_share": 200.0,
                "relative_preferred": None,
                "relative_median": None,
                "triangle_floor": None,
                "triangle_median": None,
                "spot_price": 170.0,
                "mos_vs_dcf": None,
                "mos_vs_relative_preferred": None,
                "mos_vs_triangle_median": None,
                "piotroski_fscore": 8,
                "red_flag_count": 0,
                "roic_latest": None,
            },
        ],
    }
    (cache_dir / "layer1_latest.json").write_text(json.dumps(payload))

    loaded = load_cache(tmp_path)
    assert loaded is not None
    assert len(loaded) == 1
    assert loaded[0].ticker == "AAPL"


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
