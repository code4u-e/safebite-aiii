"""Compare the packaged snapshot with the live City of Chicago portal. Needs internet."""
import pandas as pd
from dataset import SOURCE, fetch_copy

fetch_copy()
old = pd.read_csv(SOURCE).set_index("inspection_id")
new = pd.read_csv(SOURCE.with_name("refresh.csv.gz")).set_index("inspection_id")
shared = old.index.intersection(new.index)
print(f"Snapshot rows: {len(old):,}. Still on the portal: {len(shared):,} ({len(shared) / len(old):.2%})")
for column in ["license_", "results", "inspection_date", "inspection_type", "risk"]:
    a, b = old.loc[shared, column], new.loc[shared, column]
    print(f"{column}: {(a.eq(b) | (a.isna() & b.isna())).mean():.3%} identical")
print(f"Newer rows on the portal (2026 onward): {(new.inspection_date >= '2026').sum():,}")
