# ReconAI

ReconAI is a lightweight Streamlit tool for comparing a bank statement with a
company ledger. It highlights matches, amount differences, duplicates, missing
records, invalid data, and uncertain missing-ID pairs that need human review.
It runs locally and does not use external services or paid APIs.

## Run locally

From the project directory:

```powershell
pip install -r requirements.txt
streamlit run app.py
```

The application opens on **Upload & Data**, where you can upload both CSV files
or select the bundled sample data. Use the always-visible sidebar buttons to
navigate between the reconciliation dashboard, exceptions, audit history, and
reports. The sidebar's **Dark mode** toggle switches the application theme.

## Exception priorities and financial insights

The exception table assigns each non-matched result a rule-based priority;
matched transactions have no priority. Amount mismatches use the absolute
difference, missing transactions use the amount on the available side, and
duplicates/manual-review cases use the available transaction amount. Critical
starts at ₹100,000, High at ₹25,000, and Medium at ₹5,000. Duplicate, missing
side, and manual-review exceptions are at least High; smaller remaining
exceptions are Low.

The dashboard reports matched transaction volume once per transaction, and
outstanding discrepancy exposure from amount differences, missing-side
transactions, and excess duplicate copies. Duplicate copies are valued once
from one source, not both bank and company totals. Unverified manual-review
records are excluded from monetary exposure until confirmed. Exception
resolution percentage is based on exception rows marked **Resolved** and is
0% when there are no exceptions.

## CSV format

Each file needs columns for transaction ID, date, description, amount, and
reference ID. Common alternatives such as `Txn ID`, `Narration`, `Value`,
`UTR`, and `Invoice ID` are recognized. Blank transaction IDs are allowed and
kept for manual review. Unreadable/invalid amounts are flagged rather than
treated as zero. The amount tolerance defaults to ₹0.01.

## Sample data

Two generated sample files are in `data/`. The deterministic generator is:

```powershell
python data\generate_sample_data.py
```

The fixture has 17 bank and 17 company records: ten clean matches, two amount
mismatches, duplicate IDs on both sides, two records missing from each source,
and deliberately varied descriptions and references.

## Tests

```powershell
python -m unittest discover -s tests -v
```

## Local data and reports

Reconciliation history, exception resolutions, and audit events are stored in
`data/reconai.db`. Downloadable CSVs are generated per run in the browser;
nothing is sent to a service. `reports/` is reserved for optional user-saved
exports.

## Known scope limits

Missing-ID matching is a conservative suggestion based on amount, reference,
date, and description; it never auto-confirms. The user must explicitly confirm
a suggested pair. Date parsing uses Pandas' supported date formats and
unparseable dates remain flagged/visible. This demo does not connect to a bank,
accounting platform, or payment gateway.
