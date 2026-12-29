"""Rule-based, human-readable discrepancy explanations."""


def explain_exception(
    status: str,
    transaction_id: str,
    bank_count: int,
    company_count: int,
    bank_amount: float | None = None,
    company_amount: float | None = None,
) -> str:
    label = transaction_id or "A transaction with no ID"
    if status == "Duplicate":
        sides = []
        if bank_count > 1:
            sides.append(f"{bank_count} times in the bank statement")
        if company_count > 1:
            sides.append(f"{company_count} times in the company ledger")
        return f"{label} appears more than once ({' and '.join(sides)})."
    if status == "Missing in Bank":
        return f"{label} exists in the company ledger but is missing from the bank statement."
    if status == "Missing in Company Ledger":
        return f"{label} exists in the bank statement but is missing from the company ledger."
    if status == "Amount Mismatch":
        difference = abs((bank_amount or 0) - (company_amount or 0))
        return f"{label} has an amount discrepancy of ₹{difference:,.2f}."
    if status == "Requires Manual Review":
        return f"{label} needs manual review (missing ID or invalid amount)."
    return ""
