import json
from dataclasses import asdict, dataclass
from datetime import datetime
from typing import Dict, List, Tuple

import pandas as pd
import streamlit as st


# -----------------------------
# Helpers
# -----------------------------
def to_float(x, default=0.0) -> float:
    try:
        if x is None:
            return default
        if isinstance(x, str) and x.strip() == "":
            return default
        return float(x)
    except Exception:
        return default


def safe_div(a: float, b: float) -> float:
    return a / b if b not in (0, 0.0, None) else 0.0


def liters_from_cans(n_cans: int, ml_per_can: float) -> float:
    return (n_cans * ml_per_can) / 1000.0


def fmt_mxn(x: float) -> str:
    return f"${x:,.2f} MXN"


def fmt_num(x: float, decimals: int = 2) -> str:
    return f"{x:,.{decimals}f}"


# -----------------------------
# Data model
# -----------------------------
@dataclass
class BatchMeta:
    batch_name: str
    currency: str
    ml_per_can: float
    packaging_cost_per_can: float
    # Volume choices
    use_can_yield: bool
    can_yield: int
    packaged_liters_override: float
    # Optional volumes (for tracking only)
    into_fermenter_liters: float
    end_of_boil_liters: float
    notes: str


@dataclass
class CostResults:
    packaged_liters: float
    total_bom_cost: float
    total_utilities_cost: float
    total_variable_cost_no_packaging: float
    cost_per_liter_unpacked: float
    beer_cost_per_can_unpacked: float
    total_cost_per_can_packaged: float


# -----------------------------
# Streamlit UI
# -----------------------------
st.set_page_config(page_title="Beer Costing — Contribution Model", layout="wide")

st.title("Beer Costing — Contribution Model (Variable Costing)")

with st.expander("What is the contribution model, and how is it different from absorption costing?", expanded=True):
    st.markdown(
        """
### Contribution model (variable costing)
This app calculates **variable production cost**. That means it includes costs that **change because you produced this batch**:
- Ingredients and process aids (BOM)
- Packaging (for packaged unit cost)
- Production-related utilities that scale with production (gas, electricity, water used for brewing, CIP chemicals, CO₂, etc.)

It **excludes** costs that do not depend on whether you brewed this batch:
- Salaries and fixed monthly labor (your current situation)
- Rent, insurance, admin, marketing, accounting
- Depreciation, interest, general overhead allocations

The main outputs:
- **Unpackaged cost per liter (MXN/L)**: variable production cost of beer *before packaging*
- **Packaged cost per 355 ml can (MXN/can)**: beer-in-can cost + packaging cost per can

### Absorption costing (not used here)
Absorption costing assigns (absorbs) **fixed overhead** into the cost of each unit produced.
That approach is useful for GAAP inventory valuation, but it can distort decision-making:
- It makes unit cost depend heavily on volume and allocation rules
- It can hide whether a product is actually contributing cash to cover fixed expenses

### Why this matters
Operational profitability (in contribution terms) is:
> Total Contribution Margin = Revenue − Variable Costs  
> Operating Profit = Contribution Margin − Fixed Expenses

This app focuses on the **variable cost** side with high clarity and auditability.
        """
    )

# -----------------------------
# Sidebar: Batch metadata
# -----------------------------
st.sidebar.header("Batch Settings")

batch_name = st.sidebar.text_input("Batch name", value="Helles — Batch")
currency = st.sidebar.selectbox("Currency", options=["MXN"], index=0)

ml_per_can = st.sidebar.number_input("Can size (ml)", min_value=100.0, max_value=1000.0, value=355.0, step=1.0)
packaging_cost_per_can = st.sidebar.number_input(
    "Packaging cost per can (MXN) (can + label + carton pro-rata)",
    min_value=0.0,
    value=10.0,
    step=0.5
)

st.sidebar.markdown("---")
st.sidebar.subheader("Packaged volume denominator")

use_can_yield = st.sidebar.toggle("Use can yield to compute packaged liters", value=True)

can_yield = st.sidebar.number_input("Packaged cans produced (count)", min_value=0, value=3000, step=50, disabled=not use_can_yield)
packaged_liters_override = st.sidebar.number_input(
    "Or enter packaged liters directly (L)",
    min_value=0.0,
    value=1065.0,
    step=1.0,
    disabled=use_can_yield
)

st.sidebar.markdown("---")
st.sidebar.subheader("Optional volume tracking (not required)")
into_fermenter_liters = st.sidebar.number_input("Into fermenter (L)", min_value=0.0, value=1350.0, step=1.0)
end_of_boil_liters = st.sidebar.number_input("End of boil (L)", min_value=0.0, value=1427.0, step=1.0)

notes = st.sidebar.text_area("Notes", value="Utilities and labor policy: labor is fixed monthly → excluded.")

meta = BatchMeta(
    batch_name=batch_name,
    currency=currency,
    ml_per_can=ml_per_can,
    packaging_cost_per_can=packaging_cost_per_can,
    use_can_yield=use_can_yield,
    can_yield=int(can_yield),
    packaged_liters_override=float(packaged_liters_override),
    into_fermenter_liters=float(into_fermenter_liters),
    end_of_boil_liters=float(end_of_boil_liters),
    notes=notes,
)

# Compute packaged liters
packaged_liters = liters_from_cans(meta.can_yield, meta.ml_per_can) if meta.use_can_yield else meta.packaged_liters_override

# -----------------------------
# Main: BOM editor
# -----------------------------
st.markdown("## 1) Bill of Materials (BOM) — Ingredients & Process Aids")
st.caption("Enter each BOM line item with quantity and unit cost. The app calculates variable batch cost from these lines.")

default_bom = pd.DataFrame([
    {"Category": "Malt", "Item": "Pale Ale Malt", "Unit": "kg", "Quantity": 265.18, "Unit Cost (MXN/unit)": 29.60},
    {"Category": "Malt", "Item": "Pilsner Malt", "Unit": "kg", "Quantity": 38.57, "Unit Cost (MXN/unit)": 29.60},
    {"Category": "Malt", "Item": "Vienna Malt", "Unit": "kg", "Quantity": 4.82, "Unit Cost (MXN/unit)": 61.03},
    {"Category": "Hops", "Item": "Magnum", "Unit": "kg", "Quantity": 1.74, "Unit Cost (MXN/unit)": 1226.00},
    {"Category": "Hops", "Item": "Tettnang", "Unit": "kg", "Quantity": 0.77, "Unit Cost (MXN/unit)": 1188.00},
    {"Category": "Yeast", "Item": "Fermolager W", "Unit": "pkg", "Quantity": 1.90, "Unit Cost (MXN/unit)": 95.00},
    {"Category": "Additive", "Item": "Brewshield", "Unit": "L", "Quantity": 2.08, "Unit Cost (MXN/unit)": 928.00},
    {"Category": "Additive", "Item": "Spindasol SB3", "Unit": "L", "Quantity": 0.28929, "Unit Cost (MXN/unit)": 683.70},
    {"Category": "Nutrient", "Item": "Servomyces", "Unit": "g", "Quantity": 12.54, "Unit Cost (MXN/unit)": 9.899},
    {"Category": "Water Chem", "Item": "Chalk (CaCO3)", "Unit": "g", "Quantity": 169.20, "Unit Cost (MXN/unit)": 0.04967},  # ~49.67 MXN/kg
])

bom_df = st.data_editor(
    default_bom,
    use_container_width=True,
    num_rows="dynamic",
    hide_index=True
)

# Calculate line totals
bom_df = bom_df.copy()
bom_df["Line Total (MXN)"] = bom_df.apply(
    lambda r: to_float(r.get("Quantity")) * to_float(r.get("Unit Cost (MXN/unit)")),
    axis=1
)

total_bom_cost = float(bom_df["Line Total (MXN)"].sum()) if len(bom_df) else 0.0

st.markdown("## 2) Production-related Utilities (Variable) — Per Batch")
st.caption("Enter utilities and chemicals that scale with production. Keep fixed overhead out.")

default_utils = pd.DataFrame([
    {"Utility/Item": "Gas / Steam (brewday)", "Unit": "batch", "Amount (MXN)": 0.0},
    {"Utility/Item": "Electricity (brewday + chilling)", "Unit": "batch", "Amount (MXN)": 0.0},
    {"Utility/Item": "Water (incremental brewing water)", "Unit": "batch", "Amount (MXN)": 0.0},
    {"Utility/Item": "CIP chemicals (incremental per batch)", "Unit": "batch", "Amount (MXN)": 0.0},
    {"Utility/Item": "CO₂ (purge + packaging)", "Unit": "batch", "Amount (MXN)": 0.0},
])

utils_df = st.data_editor(
    default_utils,
    use_container_width=True,
    num_rows="dynamic",
    hide_index=True
)

utils_df = utils_df.copy()
utils_df["Amount (MXN)"] = utils_df["Amount (MXN)"].apply(lambda x: to_float(x))
total_utilities_cost = float(utils_df["Amount (MXN)"].sum()) if len(utils_df) else 0.0

# -----------------------------
# Calculations
# -----------------------------
total_variable_cost_no_packaging = total_bom_cost + total_utilities_cost
cost_per_liter_unpacked = safe_div(total_variable_cost_no_packaging, packaged_liters)

beer_cost_per_can_unpacked = cost_per_liter_unpacked * (meta.ml_per_can / 1000.0)
total_cost_per_can_packaged = beer_cost_per_can_unpacked + meta.packaging_cost_per_can

results = CostResults(
    packaged_liters=packaged_liters,
    total_bom_cost=total_bom_cost,
    total_utilities_cost=total_utilities_cost,
    total_variable_cost_no_packaging=total_variable_cost_no_packaging,
    cost_per_liter_unpacked=cost_per_liter_unpacked,
    beer_cost_per_can_unpacked=beer_cost_per_can_unpacked,
    total_cost_per_can_packaged=total_cost_per_can_packaged
)

# -----------------------------
# Output section
# -----------------------------
st.markdown("## Results")

c1, c2, c3, c4 = st.columns(4)
c1.metric("Packaged liters (denominator)", fmt_num(results.packaged_liters, 2) + " L")
c2.metric("Variable cost (BOM + utilities)", fmt_mxn(results.total_variable_cost_no_packaging))
c3.metric("Unpackaged cost per liter", f"{fmt_num(results.cost_per_liter_unpacked, 2)} MXN/L")
c4.metric("Packaged cost per 355 ml can", f"{fmt_num(results.total_cost_per_can_packaged, 2)} MXN/can")

st.markdown("### Breakdown")
b1, b2, b3 = st.columns(3)
b1.write("**BOM total**")
b1.write(fmt_mxn(results.total_bom_cost))
b2.write("**Utilities total (variable)**")
b2.write(fmt_mxn(results.total_utilities_cost))
b3.write("**Beer-only cost per can (no packaging)**")
b3.write(f"{fmt_num(results.beer_cost_per_can_unpacked, 2)} MXN/can")

st.markdown("---")

# Show tables
st.markdown("## BOM Detail")
st.dataframe(bom_df, use_container_width=True)

st.markdown("## Utilities Detail")
st.dataframe(utils_df, use_container_width=True)

# -----------------------------
# Export
# -----------------------------
st.markdown("## Export")

export_payload = {
    "timestamp": datetime.now().isoformat(timespec="seconds"),
    "meta": asdict(meta),
    "packaged_liters": results.packaged_liters,
    "bom": bom_df.to_dict(orient="records"),
    "utilities": utils_df.to_dict(orient="records"),
    "results": asdict(results),
}

json_bytes = json.dumps(export_payload, ensure_ascii=False, indent=2).encode("utf-8")
st.download_button(
    label="Download JSON (batch inputs + results)",
    data=json_bytes,
    file_name=f"{meta.batch_name.replace(' ', '_').replace('/', '-')}_costing.json",
    mime="application/json"
)

# Simple CSV exports
bom_csv = bom_df.to_csv(index=False).encode("utf-8")
utils_csv = utils_df.to_csv(index=False).encode("utf-8")
res_df = pd.DataFrame([asdict(results)])
res_csv = res_df.to_csv(index=False).encode("utf-8")

st.download_button("Download BOM CSV", bom_csv, file_name="bom.csv", mime="text/csv")
st.download_button("Download Utilities CSV", utils_csv, file_name="utilities.csv", mime="text/csv")
st.download_button("Download Results CSV", res_csv, file_name="results.csv", mime="text/csv")

st.markdown("---")
st.caption(
    "Policy baked in: fixed monthly labor and non-production overhead are excluded by default. "
    "If you later want an optional 'variable labor per batch' input, we can add a toggle without changing the logic."
)