"""Generate the deterministic sample datasets used for the ReconAI demo."""

import csv
from pathlib import Path

FIELDS = ["transaction_id", "date", "description", "amount", "reference_id"]
OUTPUT = Path(__file__).resolve().parent


def build_rows():
    bank = []
    company = []
    descriptions = [
        "Office supplies - Metro Stationers", "Cloud hosting - Nimbus Tech",
        "Monthly electricity - Tata Power", "Staff travel reimbursement",
        "Office rent - Skyline Properties", "Courier charges - SwiftShip",
        "Software subscription - LedgerPro", "Client refund - Acme Retail",
        "Internet services - Airtel Business", "Equipment purchase - TechHub",
        "Consulting fee - Northstar Advisors", "Annual insurance premium",
    ]
    for index, description in enumerate(descriptions, start=1):
        transaction_id = f"TXN{index:03d}"
        date = f"2026-11-{index + 1:02d}"
        amount = 1250 + index * 487.5
        reference = f"REF{index:03d}"
        bank_amount = amount
        company_amount = amount
        if index == 11:
            bank_amount += 500
        elif index == 12:
            company_amount -= 275
        bank.append([transaction_id, date, description, f"{bank_amount:.2f}", reference])
        company.append([transaction_id, date, description, f"{company_amount:.2f}", reference])

    bank.extend([
        ["TXN013", "2026-11-18", "Vendor payment - GreenLeaf Foods", "8450.00", "REF013"],
        ["TXN013", "2026-11-18", "Vendor payment - GreenLeaf Foods (duplicate)", "8450.00", "REF013"],
        ["TXN014", "2026-11-19", "Marketing campaign - Bright Media", "12800.00", "REF014"],
        ["TXN017", "2026-11-22", "Fuel card settlement - Indian Oil", "6300.00", "REF017"],
        ["TXN018", "2026-11-23", "Packaging material - BoxWorks", "4725.00", "REF018"],
    ])
    company.extend([
        ["TXN013", "2026-11-18", "Vendor payment - GreenLeaf Foods", "8450.00", "REF013"],
        ["TXN014", "2026-11-19", "Marketing campaign - Bright Media", "12800.00", "REF014"],
        ["TXN014", "2026-11-19", "Marketing campaign - Bright Media (duplicate)", "12800.00", "REF014"],
        ["TXN015", "2026-11-20", "Client dinner - Spice Route", "3850.00", "REF015"],
        ["TXN016", "2026-11-21", "Printer maintenance - CopyCare", "2190.00", "REF016"],
    ])
    return bank, company


def write_csv(path: Path, rows):
    with path.open("w", newline="", encoding="utf-8") as output:
        writer = csv.writer(output)
        writer.writerow(FIELDS)
        writer.writerows(rows)


if __name__ == "__main__":
    bank_rows, company_rows = build_rows()
    write_csv(OUTPUT / "sample_bank.csv", bank_rows)
    write_csv(OUTPUT / "sample_company.csv", company_rows)
    print(f"Wrote {len(bank_rows)} bank and {len(company_rows)} company rows to {OUTPUT}")
