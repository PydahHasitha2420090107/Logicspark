"""Rule-based exception priority and reconciliation financial metrics."""

import math
from typing import Any

import pandas as pd

PRIORITIES = ("Critical", "High", "Medium", "Low")
PRIORITY_BADGES = {
    "Critical": "🔴 Critical",
    "High": "🟠 High",
    "Medium": "🟡 Medium",
    "Low": "🟢 Low",
}
EXCEPTION_CATEGORIES = (
    "Amount Mismatch",
    "Duplicate",
    "Missing in Bank",
    "Missing in Company Ledger",
    "Requires Manual Review",
)
CRITICAL_AMOUNT = 100_000.0
HIGH_AMOUNT = 25_000.0
MEDIUM_AMOUNT = 5_000.0


def _positive_amount(value: Any) -> float | None:
    if value is None or pd.isna(value):
        return None
    try:
        amount = abs(float(value))
    except (TypeError, ValueError):
        return None
    return amount if math.isfinite(amount) else None


def exception_priority_amount(row: pd.Series) -> float:
    """Return the amount used to prioritize an exception, without summing both sides."""
    status = row.get("status")
    if status == "Amount Mismatch":
        return _positive_amount(row.get("difference")) or 0.0
    if status == "Missing in Bank":
        return _positive_amount(row.get("company_amount")) or 0.0
    if status == "Missing in Company Ledger":
        return _positive_amount(row.get("bank_amount")) or 0.0
    if status in {"Duplicate", "Requires Manual Review"}:
        bank_amount = _positive_amount(row.get("bank_amount"))
        company_amount = _positive_amount(row.get("company_amount"))
        return max(bank_amount or 0.0, company_amount or 0.0)
    return 0.0


def classify_exception_priority(
    status: str, amount: float | None = None
) -> str | None:
    """Classify a non-matched result using exception type and amount thresholds.

    Critical starts at ₹100,000; High at ₹25,000; Medium at ₹5,000.
    Duplicates, missing-side records, and manual-review cases are at least High.
    """
    if status == "Matched":
        return None

    value = _positive_amount(amount) or 0.0
    if value >= CRITICAL_AMOUNT:
        return "Critical"
    if status in {
        "Duplicate",
        "Missing in Bank",
        "Missing in Company Ledger",
        "Requires Manual Review",
    } or value >= HIGH_AMOUNT:
        return "High"
    if value >= MEDIUM_AMOUNT:
        return "Medium"
    return "Low"


def add_exception_priorities(results: pd.DataFrame) -> pd.DataFrame:
    """Return a copy with priorities for exceptions and no priority for matches."""
    if "status" not in results.columns and not results.empty:
        raise ValueError("Reconciliation results must contain a status column.")

    output = results.copy()
    if output.empty:
        output["priority"] = pd.Series(index=output.index, dtype="object")
        return output
    output["priority"] = output.apply(
        lambda row: classify_exception_priority(
            row["status"], exception_priority_amount(row)
        ),
        axis=1,
    )
    return output


def _unique_exception_rows(results: pd.DataFrame) -> pd.DataFrame:
    if results.empty or "status" not in results.columns:
        columns = list(results.columns)
        if "status" not in columns:
            columns.append("status")
        if "priority" not in columns:
            columns.append("priority")
        return pd.DataFrame(columns=columns)
    exceptions = add_exception_priorities(results)
    exceptions = exceptions[exceptions["status"] != "Matched"].copy()
    if "exception_id" in exceptions.columns:
        missing_id = exceptions["exception_id"].isna()
        identified = exceptions[~missing_id].drop_duplicates("exception_id")
        exceptions = pd.concat([identified, exceptions[missing_id]], ignore_index=True)
    return exceptions


def _duplicate_exposure(duplicates: pd.DataFrame) -> float:
    """Count excess duplicate copies once, preferring bank values when tied."""
    if duplicates.empty:
        return 0.0
    total = 0.0
    if "transaction_id" in duplicates.columns:
        groups = duplicates.groupby("transaction_id", dropna=False, sort=False)
    else:
        groups = [(None, duplicates)]

    for _, group in groups:
        bank_count = int(group["bank_count"].max()) if "bank_count" in group else 0
        company_count = int(group["company_count"].max()) if "company_count" in group else 0
        if bank_count >= company_count and bank_count > 1:
            row_column, amount_column = "bank_row", "bank_amount"
        elif company_count > 1:
            row_column, amount_column = "company_row", "company_amount"
        else:
            continue
        if row_column not in group or amount_column not in group:
            continue
        source_rows = (
            group.loc[group[row_column].notna(), [row_column, amount_column]]
            .drop_duplicates(row_column)
            .sort_values(row_column)
        )
        for value in source_rows.iloc[1:][amount_column]:
            total += _positive_amount(value) or 0.0
    return total


def calculate_financial_insights(
    results: pd.DataFrame,
    resolutions: dict[str, dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Summarize actual result rows while counting each reconciled amount once."""
    resolutions = resolutions or {}
    if results.empty or "status" not in results.columns:
        columns = list(results.columns)
        for required in ("status", "priority"):
            if required not in columns:
                columns.append(required)
        result_rows = pd.DataFrame(columns=columns)
    else:
        result_rows = add_exception_priorities(results)

    matched = result_rows[result_rows["status"] == "Matched"].copy()
    if not matched.empty:
        matched["_insight_key"] = matched.apply(
            lambda row: (
                f"id:{str(row.get('transaction_id')).strip()}"
                if pd.notna(row.get("transaction_id"))
                and str(row.get("transaction_id")).strip()
                else f"row:{row.get('exception_id', row.name)}"
            ),
            axis=1,
        )
        matched = matched.drop_duplicates("_insight_key")
        total_reconciled = 0.0
        for _, row in matched.iterrows():
            amount = _positive_amount(row.get("bank_amount"))
            if amount is None:
                amount = _positive_amount(row.get("company_amount"))
            total_reconciled += amount or 0.0
    else:
        total_reconciled = 0.0

    exceptions = _unique_exception_rows(result_rows)
    priority_counts = {
        priority: int(exceptions["priority"].eq(priority).sum())
        if "priority" in exceptions else 0
        for priority in PRIORITIES
    }
    category_counts = {
        category: int(exceptions["status"].eq(category).sum())
        if "status" in exceptions else 0
        for category in EXCEPTION_CATEGORIES
    }
    most_common_count = max(category_counts.values(), default=0)
    most_common_category = next(
        (
            category for category in EXCEPTION_CATEGORIES
            if category_counts[category] == most_common_count
        ),
        None,
    ) if most_common_count else None

    resolved_count = 0
    for _, row in exceptions.iterrows():
        resolution = resolutions.get(str(row.get("exception_id")), {})
        if resolution.get("status") == "Resolved":
            resolved_count += 1
    exception_count = len(exceptions)
    unresolved_count = exception_count - resolved_count
    resolution_percentage = (
        resolved_count / exception_count * 100 if exception_count else 0.0
    )

    amount_mismatches = exceptions[exceptions["status"] == "Amount Mismatch"]
    missing_bank = exceptions[exceptions["status"] == "Missing in Bank"]
    missing_company = exceptions[
        exceptions["status"] == "Missing in Company Ledger"
    ]
    duplicates = exceptions[exceptions["status"] == "Duplicate"]

    outstanding = 0.0
    if "difference" in amount_mismatches:
        outstanding += sum(
            _positive_amount(value) or 0.0
            for value in amount_mismatches["difference"]
        )
    if "company_amount" in missing_bank:
        outstanding += sum(
            _positive_amount(value) or 0.0
            for value in missing_bank["company_amount"]
        )
    if "bank_amount" in missing_company:
        outstanding += sum(
            _positive_amount(value) or 0.0
            for value in missing_company["bank_amount"]
        )
    outstanding += _duplicate_exposure(duplicates)

    return {
        "total_reconciled_amount": round(total_reconciled, 2),
        "total_outstanding_discrepancy_amount": round(outstanding, 2),
        "exception_resolution_percentage": round(resolution_percentage, 1),
        "most_common_discrepancy_category": most_common_category,
        "resolved_exception_count": resolved_count,
        "unresolved_exception_count": unresolved_count,
        "exception_count": exception_count,
        "priority_counts": priority_counts,
        "category_counts": category_counts,
        "resolution_counts": {
            "Resolved": resolved_count,
            "Unresolved": unresolved_count,
        },
    }
