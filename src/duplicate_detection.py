"""Duplicate transaction ID detection helpers."""

import pandas as pd


def duplicate_id_counts(frame: pd.DataFrame) -> pd.Series:
    """Return counts for non-empty normalized transaction IDs occurring more than once."""
    if "transaction_id" not in frame.columns:
        return pd.Series(dtype="int64")
    identifiers = frame["transaction_id"].dropna().astype(str).str.strip()
    identifiers = identifiers[identifiers.ne("")]
    counts = identifiers.value_counts()
    return counts[counts > 1]
