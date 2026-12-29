"""Conservative suggestions for records that have no transaction ID."""

from difflib import SequenceMatcher

import pandas as pd


def _text(value: object) -> str:
    if pd.isna(value):
        return ""
    return str(value).strip().lower()


def _date_distance(left: object, right: object) -> int | None:
    left_date = pd.to_datetime(left, errors="coerce")
    right_date = pd.to_datetime(right, errors="coerce")
    if pd.isna(left_date) or pd.isna(right_date):
        return None
    return abs((left_date.normalize() - right_date.normalize()).days)


def suggest_missing_id_matches(
    bank: pd.DataFrame,
    company: pd.DataFrame,
    tolerance: float = 0.01,
    minimum_score: float = 0.65,
) -> pd.DataFrame:
    """Suggest likely pairs among blank-ID records; never confirms them automatically."""
    suggestions = []
    pairs = set()
    for bank_row in bank.index[bank["transaction_id"].isna()]:
        pairs.update((int(bank_row), int(company_row)) for company_row in company.index)
    for company_row in company.index[company["transaction_id"].isna()]:
        pairs.update((int(bank_row), int(company_row)) for bank_row in bank.index)

    for bank_row, company_row in sorted(pairs):
        bank_record = bank.loc[bank_row]
        company_record = company.loc[company_row]
        score = 0.0
        reasons = []
        bank_amount = bank_record["amount"]
        company_amount = company_record["amount"]
        if pd.notna(bank_amount) and pd.notna(company_amount):
            if abs(float(bank_amount) - float(company_amount)) <= tolerance:
                score += 0.45
                reasons.append("amount matches")
        bank_reference = _text(bank_record["reference_id"])
        company_reference = _text(company_record["reference_id"])
        if bank_reference and company_reference and bank_reference == company_reference:
            score += 0.30
            reasons.append("reference matches")
        days = _date_distance(bank_record["date"], company_record["date"])
        if days is not None and days <= 3:
            score += 0.15 if days == 0 else 0.10
            reasons.append("date is close")
        bank_description = _text(bank_record["description"])
        company_description = _text(company_record["description"])
        similarity = SequenceMatcher(
            None, bank_description, company_description
        ).ratio()
        if bank_description and company_description and similarity >= 0.55:
            score += 0.10 * similarity
            reasons.append("description is similar")

        if score >= minimum_score:
            suggestions.append(
                {
                    "bank_row": int(bank_row),
                    "company_row": int(company_row),
                    "bank_amount": bank_amount,
                    "company_amount": company_amount,
                    "bank_date": bank_record["date"],
                    "company_date": company_record["date"],
                    "bank_description": bank_record["description"],
                    "company_description": company_record["description"],
                    "score": round(score, 2),
                    "reason": ", ".join(reasons),
                }
            )

    if not suggestions:
        return pd.DataFrame(
            columns=[
                "bank_row", "company_row", "bank_amount", "company_amount",
                "bank_date", "company_date", "bank_description",
                "company_description", "score", "reason",
            ]
        )
    return pd.DataFrame(suggestions).sort_values(
        ["score", "bank_row", "company_row"], ascending=[False, True, True]
    ).reset_index(drop=True)
