"""Transaction normalization and reconciliation engine."""

import hashlib
import re
from io import BytesIO
from typing import BinaryIO

import numpy as np
import pandas as pd

from src.duplicate_detection import duplicate_id_counts
from src.explanations import explain_exception
from src.smart_matching import suggest_missing_id_matches

REQUIRED_COLUMNS = ("transaction_id", "date", "description", "amount", "reference_id")
RESULT_COLUMNS = (
    "transaction_id", "bank_transaction_id", "company_transaction_id",
    "bank_amount", "company_amount", "difference", "bank_date", "company_date",
    "bank_description", "company_description", "bank_reference_id",
    "company_reference_id", "bank_row", "company_row", "bank_count",
    "company_count", "status", "explanation", "manual_confirmed", "exception_id",
)
ALIASES = {
    "transaction_id": {
        "transactionid", "transaction_id", "txn_id", "txn", "id",
        "transaction_no", "transaction_number",
    },
    "date": {"date", "transaction_date", "txn_date", "value_date", "posting_date"},
    "description": {
        "description", "narration", "details", "transaction_details", "particulars",
        "merchant", "memo",
    },
    "amount": {"amount", "transaction_amount", "txn_amount", "value", "total"},
    "reference_id": {
        "reference_id", "reference", "ref_id", "reference_no", "utr", "invoice_id",
    },
}


def _column_key(value: object) -> str:
    return re.sub(r"[^a-z0-9]", "", str(value).strip().lower())


def normalize_transactions(frame: pd.DataFrame) -> pd.DataFrame:
    """Map common column variants to the canonical schema and normalize values."""
    if frame.empty and len(frame.columns) == 0:
        raise ValueError("The CSV is empty and has no column headers.")
    rename = {}
    reverse_aliases = {
        _column_key(alias): canonical
        for canonical, aliases in ALIASES.items()
        for alias in aliases | {canonical}
    }
    for column in frame.columns:
        canonical = reverse_aliases.get(_column_key(column))
        if canonical and canonical not in rename.values():
            rename[column] = canonical
    normalized = frame.rename(columns=rename).copy()
    missing = [column for column in REQUIRED_COLUMNS if column not in normalized.columns]
    if missing:
        raise ValueError("Missing required columns: " + ", ".join(missing))

    normalized = normalized.loc[:, list(REQUIRED_COLUMNS)].copy()
    normalized["transaction_id"] = (
        normalized["transaction_id"].astype("string").str.strip().str.upper()
    )
    normalized["transaction_id"] = normalized["transaction_id"].replace("", pd.NA)
    normalized["reference_id"] = normalized["reference_id"].astype("string").str.strip()
    normalized["reference_id"] = normalized["reference_id"].replace("", pd.NA)
    normalized["description"] = normalized["description"].fillna("").astype(str).str.strip()
    normalized["date"] = pd.to_datetime(normalized["date"], errors="coerce").dt.strftime(
        "%Y-%m-%d"
    )
    normalized["amount"] = pd.to_numeric(
        normalized["amount"].astype(str).str.replace(",", "", regex=False)
        .str.replace("₹", "", regex=False).str.strip(),
        errors="coerce",
    )
    normalized = normalized.reset_index(drop=True)
    normalized.index.name = "source_row"
    return normalized


def read_transactions_csv(source: str | BinaryIO | BytesIO) -> pd.DataFrame:
    """Read and normalize a CSV path or file-like upload."""
    try:
        return normalize_transactions(pd.read_csv(source))
    except pd.errors.EmptyDataError as error:
        raise ValueError("The uploaded CSV is empty.") from error
    except pd.errors.ParserError as error:
        raise ValueError(f"The CSV could not be parsed: {error}") from error
    except UnicodeDecodeError as error:
        raise ValueError("The CSV must be encoded as UTF-8.") from error


def _safe_amount(value: object) -> float | None:
    return None if pd.isna(value) or not np.isfinite(float(value)) else float(value)


def _result_row(
    status: str,
    transaction_id: str | None,
    bank_record: pd.Series | None,
    company_record: pd.Series | None,
    bank_count: int,
    company_count: int,
    bank_row: int | None,
    company_row: int | None,
    explanation: str = "",
) -> dict:
    bank_amount = _safe_amount(bank_record["amount"]) if bank_record is not None else None
    company_amount = (
        _safe_amount(company_record["amount"]) if company_record is not None else None
    )
    difference = (
        round(bank_amount - company_amount, 2)
        if bank_amount is not None and company_amount is not None
        else None
    )
    result = {
        "transaction_id": transaction_id or "",
        "bank_transaction_id": (
            str(bank_record["transaction_id"]) if bank_record is not None
            and pd.notna(bank_record["transaction_id"]) else ""
        ),
        "company_transaction_id": (
            str(company_record["transaction_id"]) if company_record is not None
            and pd.notna(company_record["transaction_id"]) else ""
        ),
        "bank_amount": bank_amount,
        "company_amount": company_amount,
        "difference": difference,
        "bank_date": bank_record["date"] if bank_record is not None else "",
        "company_date": company_record["date"] if company_record is not None else "",
        "bank_description": bank_record["description"] if bank_record is not None else "",
        "company_description": company_record["description"] if company_record is not None else "",
        "bank_reference_id": (
            bank_record["reference_id"] if bank_record is not None else ""
        ),
        "company_reference_id": (
            company_record["reference_id"] if company_record is not None else ""
        ),
        "bank_row": bank_row,
        "company_row": company_row,
        "bank_count": bank_count,
        "company_count": company_count,
        "status": status,
        "explanation": explanation,
        "manual_confirmed": False,
    }
    payload = "|".join(
        str(result[key]) for key in ("transaction_id", "bank_row", "company_row", "status")
    )
    result["exception_id"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]
    return result


def reconcile_transactions(
    bank_frame: pd.DataFrame,
    company_frame: pd.DataFrame,
    tolerance: float = 0.01,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return all reconciliation rows and a separate list of uncertain suggestions."""
    if tolerance < 0:
        raise ValueError("Amount tolerance cannot be negative.")
    bank = normalize_transactions(bank_frame)
    company = normalize_transactions(company_frame)
    bank_duplicates = duplicate_id_counts(bank)
    company_duplicates = duplicate_id_counts(company)
    rows = []

    bank_ids = set(bank["transaction_id"].dropna().astype(str))
    company_ids = set(company["transaction_id"].dropna().astype(str))
    for transaction_id in sorted(bank_ids | company_ids):
        bank_group = bank[bank["transaction_id"] == transaction_id]
        company_group = company[company["transaction_id"] == transaction_id]
        bank_count, company_count = len(bank_group), len(company_group)
        duplicated = transaction_id in bank_duplicates.index or transaction_id in company_duplicates.index
        if duplicated:
            for occurrence in range(max(bank_count, company_count)):
                bank_record = bank_group.iloc[occurrence] if occurrence < bank_count else None
                company_record = (
                    company_group.iloc[occurrence] if occurrence < company_count else None
                )
                rows.append(_result_row(
                    "Duplicate", transaction_id, bank_record, company_record,
                    bank_count, company_count,
                    int(bank_group.index[occurrence]) if occurrence < bank_count else None,
                    int(company_group.index[occurrence]) if occurrence < company_count else None,
                    explain_exception(
                        "Duplicate", transaction_id, bank_count, company_count
                    ),
                ))
        elif bank_count and company_count:
            bank_record, company_record = bank_group.iloc[0], company_group.iloc[0]
            bank_amount = _safe_amount(bank_record["amount"])
            company_amount = _safe_amount(company_record["amount"])
            if bank_amount is None or company_amount is None:
                status = "Requires Manual Review"
            elif abs(bank_amount - company_amount) > tolerance:
                status = "Amount Mismatch"
            else:
                status = "Matched"
            rows.append(_result_row(
                status, transaction_id, bank_record, company_record, 1, 1,
                int(bank_group.index[0]), int(company_group.index[0]),
                explain_exception(status, transaction_id, 1, 1, bank_amount, company_amount),
            ))
        elif bank_count:
            bank_record = bank_group.iloc[0]
            rows.append(_result_row(
                "Missing in Company Ledger", transaction_id, bank_record, None, 1, 0,
                int(bank_group.index[0]), None,
                explain_exception("Missing in Company Ledger", transaction_id, 1, 0),
            ))
        else:
            company_record = company_group.iloc[0]
            rows.append(_result_row(
                "Missing in Bank", transaction_id, None, company_record, 0, 1,
                None, int(company_group.index[0]),
                explain_exception("Missing in Bank", transaction_id, 0, 1),
            ))

    suggestions = suggest_missing_id_matches(bank, company, tolerance)
    for source, frame in (("bank", bank), ("company", company)):
        missing_id_records = frame[frame["transaction_id"].isna()]
        for source_row, record in missing_id_records.iterrows():
            candidates = suggestions[
                suggestions[f"{source}_row"] == source_row
            ] if not suggestions.empty else pd.DataFrame()
            best = candidates.iloc[0] if not candidates.empty else None
            if source == "bank":
                bank_record, company_record = record, None
                bank_row, company_row = int(source_row), None
            else:
                bank_record, company_record = None, record
                bank_row, company_row = None, int(source_row)
            explanation = explain_exception("Requires Manual Review", "", 1 if source == "bank" else 0, 0 if source == "bank" else 1)
            if best is not None:
                candidate_row = int(best["company_row"] if source == "bank" else best["bank_row"])
                explanation += (
                    f" Possible counterpart on row {candidate_row + 1} "
                    f"(similarity score {best['score']:.0%}); confirm manually."
                )
            rows.append(_result_row(
                "Requires Manual Review", None, bank_record, company_record,
                1 if source == "bank" else 0, 0 if source == "bank" else 1,
                bank_row, company_row, explanation,
            ))

    result = pd.DataFrame(rows, columns=RESULT_COLUMNS)
    if not suggestions.empty:
        available_bank_rows = set(
            result.loc[
                result["status"].isin(
                    ["Requires Manual Review", "Missing in Company Ledger"]
                ),
                "bank_row",
            ].dropna().astype(int)
        )
        available_company_rows = set(
            result.loc[
                result["status"].isin(["Requires Manual Review", "Missing in Bank"]),
                "company_row",
            ].dropna().astype(int)
        )
        suggestions = suggestions[
            suggestions["bank_row"].isin(available_bank_rows)
            & suggestions["company_row"].isin(available_company_rows)
        ].reset_index(drop=True)
    return result, suggestions


def confirm_suggested_match(
    result: pd.DataFrame, bank_row: int, company_row: int, tolerance: float = 0.01
) -> pd.DataFrame:
    """Combine the selected blank-ID pair only after explicit user confirmation."""
    output = result.copy()
    eligible_statuses = [
        "Requires Manual Review", "Missing in Bank", "Missing in Company Ledger"
    ]
    bank_matches = output.index[
        output["bank_row"].eq(bank_row)
        & output["company_row"].isna()
        & output["status"].isin(eligible_statuses)
    ]
    company_matches = output.index[
        output["company_row"].eq(company_row)
        & output["bank_row"].isna()
        & output["status"].isin(eligible_statuses)
    ]
    if len(bank_matches) != 1 or len(company_matches) != 1:
        raise ValueError("The selected suggestion is no longer available to confirm.")
    bank_index, company_index = bank_matches[0], company_matches[0]
    output.at[bank_index, "company_amount"] = output.at[company_index, "company_amount"]
    output.at[bank_index, "company_date"] = output.at[company_index, "company_date"]
    output.at[bank_index, "company_description"] = output.at[
        company_index, "company_description"
    ]
    output.at[bank_index, "company_reference_id"] = output.at[
        company_index, "company_reference_id"
    ]
    output.at[bank_index, "company_row"] = company_row
    output.at[bank_index, "company_count"] = 1
    output.at[bank_index, "transaction_id"] = (
        output.at[bank_index, "bank_transaction_id"]
        or output.at[company_index, "company_transaction_id"]
        or f"Manual pair {bank_row + 1}-{company_row + 1}"
    )
    bank_amount = output.at[bank_index, "bank_amount"]
    company_amount = output.at[bank_index, "company_amount"]
    output.at[bank_index, "difference"] = round(
        float(bank_amount) - float(company_amount), 2
    )
    output.at[bank_index, "status"] = (
        "Matched" if abs(float(bank_amount) - float(company_amount)) <= tolerance
        else "Amount Mismatch"
    )
    output.at[bank_index, "manual_confirmed"] = True
    output.at[bank_index, "explanation"] = (
        "Suggested missing-ID pair manually confirmed by a user."
    )
    output.at[bank_index, "exception_id"] = hashlib.sha256(
        f"manual|{bank_row}|{company_row}".encode("utf-8")
    ).hexdigest()[:16]
    return output.drop(index=company_index).reset_index(drop=True)
