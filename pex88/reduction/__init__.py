"""Reduced RC schematic generation for PEX88.

This package does not run circuit simulation.  It reads DSPF/SPF, performs a
terminal-level RC reduction, and writes a reduced DSPF plus a plan/manifest
that an external schematic generator or the user can consume.
"""

from .core import NetReduction, TooLarge, reduce_graph
from .service import (ReductionPlan, build_plan, build_plan_cached,
                      clear_plan_cache, write_artifacts)

__all__ = [
    "NetReduction", "TooLarge", "reduce_graph",
    "ReductionPlan", "build_plan", "build_plan_cached", "clear_plan_cache",
    "write_artifacts",
]
