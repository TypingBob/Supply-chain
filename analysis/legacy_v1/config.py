"""Shared paths and analysis defaults."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent

# Inputs
REVIEWED_JSON = REPO / "update" / "reviewed_supply_chain_structure.json"
MFG_TIMES_JSON = REPO / "update" / "manufacturing_time_edges.json"

# Outputs
FIGURES_DIR = ROOT / "figures"
OUTPUTS_DIR = ROOT / "outputs"

# Facility kill only (not vendors). Keep/remove process edges — no weight alter.
ROOT_NODE_ID = "0"
DEFAULT_SEED = 7
DEFAULT_TRIALS = 1000
DEFAULT_FACILITY_RATES = (0.0025, 0.005, 0.01, 0.02, 0.03)
DEFAULT_FACILITY_RATE = 0.01

# Dependency edges kept for the analysis BOM DAG
KEEP_RELATIONSHIPS = frozenset(
    {
        "constituent_of",
        "necessary_input_for",
        "feeds_into",
        "consumed_in_process",
    }
)
