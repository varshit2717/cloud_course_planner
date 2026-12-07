
from pathlib import Path
import pandas as pd

# Locate the downloaded CUR billing report
files = list(
    Path("evidence/billing-dec05").rglob("*.parquet")
)

if not files:
    raise FileNotFoundError("No Parquet billing files found.")

# Read billing records
df = pd.concat(
    [pd.read_parquet(file) for file in files],
    ignore_index=True
)

print("\nTotal billing records:", len(df))

# Select relevant billing columns
columns = [
    "line_item_usage_start_date",
    "line_item_usage_end_date",
    "line_item_product_code",
    "line_item_resource_id",
    "line_item_usage_type",
    "line_item_line_item_type",
    "line_item_usage_amount",
    "line_item_unblended_cost",
    "line_item_currency_code",
    "resource_tags"
]

available_columns = [
    column for column in columns
    if column in df.columns
]

billing = df[available_columns].copy()

# Export billing records
output = Path("evidence/billing-dec05/billing_analysis.csv")
billing.to_csv(output, index=False)

print("\nBilling CSV saved to:", output)

# Summarize AWS costs by service
print("\n=== COST BY AWS SERVICE ===")

print(
    df.groupby("line_item_product_code")[
        "line_item_unblended_cost"
    ].sum().to_string()
)

# Display resource tags
if "resource_tags" in df.columns:
    print("\n=== RESOURCE TAGS ===")
    print(
        df["resource_tags"]
        .astype(str)
        .value_counts()
        .to_string()
    )

print("\n=== TOTAL UNBLENDED COST ===")
print(df["line_item_unblended_cost"].sum())
