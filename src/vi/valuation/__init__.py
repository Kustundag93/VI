"""Valuation modülleri — Layer 2a (spec Philosophy).

DCF, relative (Damodaran), liquidation floor, triangle, convergence, cyclical trap.
"""
from vi.valuation.dcf import (
    DCFAssumptions, DCFResult, MOAT_CAP_YEARS,
    compute_dcf, infer_base_fcf, infer_initial_growth,
    infer_net_debt, latest_diluted_shares, get_risk_free_rate,
    project_fcf, sensitivity_grid,
)
from vi.valuation.liquidation import (
    GRAHAM_BARGAIN_FRACTION, LiquidationResult, compute_liquidation_floor,
)
from vi.valuation.relative import (
    MultipleResult, RelativeValuationResult,
    SECTOR_PREFERRED_METHOD, compute_relative_valuation,
)
from vi.valuation.triangle import ValuationTriangle, build_valuation_triangle
from vi.valuation.convergence import ConvergenceReport, compute_convergence
from vi.valuation.cyclical_trap import (
    CyclicalTrapReport, detect_cyclical_trap,
    DEFAULT_PEAK_FRACTION, DEFAULT_AVG_RATIO, DEFAULT_NORMALIZE_YEARS,
)
