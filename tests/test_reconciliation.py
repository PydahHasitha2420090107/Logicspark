import unittest
from pathlib import Path

import pandas as pd

from src.reconciliation import (
    confirm_suggested_match,
    normalize_transactions,
    read_transactions_csv,
    reconcile_transactions,
)


def frame(rows):
    return pd.DataFrame(
        rows,
        columns=["transaction_id", "date", "description", "amount", "reference_id"],
    )


class ReconciliationTests(unittest.TestCase):
    def test_exact_transaction_id_match(self):
        bank = frame([["TX-1", "2026-01-01", "Rent", "100.00", "R1"]])
        company = frame([[" tx-1 ", "2026-01-01", "Rent", "100.00", "R1"]])
        result, suggestions = reconcile_transactions(bank, company)
        self.assertEqual(result.iloc[0]["status"], "Matched")
        self.assertTrue(suggestions.empty)

    def test_amount_mismatch_respects_tolerance(self):
        bank = frame([["T1", "2026-01-01", "Rent", "100.00", "R1"]])
        company = frame([["T1", "2026-01-01", "Rent", "100.02", "R1"]])
        result, _ = reconcile_transactions(bank, company, tolerance=0.01)
        self.assertEqual(result.iloc[0]["status"], "Amount Mismatch")
        self.assertAlmostEqual(result.iloc[0]["difference"], -0.02)

    def test_duplicate_ids_are_flagged_and_every_record_is_preserved(self):
        bank = frame([
            ["T1", "2026-01-01", "A", "100", "R1"],
            ["T1", "2026-01-01", "A duplicate", "100", "R1"],
        ])
        company = frame([["T1", "2026-01-01", "A", "100", "R1"]])
        result, _ = reconcile_transactions(bank, company)
        duplicates = result[result["status"] == "Duplicate"]
        self.assertEqual(len(duplicates), 2)
        self.assertEqual(set(duplicates["bank_row"]), {0, 1})
        self.assertTrue((duplicates["bank_count"] == 2).all())

    def test_missing_bank_and_missing_company_records(self):
        bank = frame([["BANK_ONLY", "2026-01-01", "A", "100", "R1"]])
        company = frame([["BOOK_ONLY", "2026-01-01", "B", "200", "R2"]])
        result, _ = reconcile_transactions(bank, company)
        statuses = dict(zip(result["transaction_id"], result["status"]))
        self.assertEqual(statuses["BANK_ONLY"], "Missing in Company Ledger")
        self.assertEqual(statuses["BOOK_ONLY"], "Missing in Bank")

    def test_invalid_amount_is_manual_review_not_a_match(self):
        bank = frame([["T1", "2026-01-01", "A", "not-a-number", "R1"]])
        company = frame([["T1", "2026-01-01", "A", "100", "R1"]])
        result, _ = reconcile_transactions(bank, company)
        self.assertEqual(result.iloc[0]["status"], "Requires Manual Review")
        self.assertTrue(pd.isna(result.iloc[0]["bank_amount"]))

    def test_missing_ids_are_retained_and_suggestions_are_not_confirmed(self):
        bank = frame([[None, "2026-01-01", "Monthly rent payment", "100", "REF-X"]])
        company = frame([[None, "2026-01-01", "Monthly rent payment", "100", "REF-X"]])
        result, suggestions = reconcile_transactions(bank, company)
        self.assertEqual(len(result), 2)
        self.assertTrue((result["status"] == "Requires Manual Review").all())
        self.assertEqual(len(suggestions), 1)

    def test_blank_id_can_suggest_an_unmatched_record_with_an_id(self):
        bank = frame([[None, "2026-01-01", "Monthly rent payment", "100", "REF-X"]])
        company = frame([["LEDGER-1", "2026-01-01", "Monthly rent payment", "100", "REF-X"]])
        result, suggestions = reconcile_transactions(bank, company)
        self.assertEqual(len(suggestions), 1)
        self.assertEqual(result["status"].tolist(), [
            "Missing in Bank", "Requires Manual Review"
        ])

    def test_manual_confirmation_merges_pair_only_after_request(self):
        bank = frame([[None, "2026-01-01", "Rent payment", "100", "REF-X"]])
        company = frame([["LEDGER-1", "2026-01-01", "Rent payment", "100", "REF-X"]])
        result, suggestions = reconcile_transactions(bank, company)
        candidate = suggestions.iloc[0]
        confirmed = confirm_suggested_match(
            result, int(candidate["bank_row"]), int(candidate["company_row"])
        )
        self.assertEqual(len(confirmed), 1)
        self.assertEqual(confirmed.iloc[0]["status"], "Matched")
        self.assertTrue(confirmed.iloc[0]["manual_confirmed"])
        self.assertEqual(confirmed.iloc[0]["transaction_id"], "LEDGER-1")

    def test_bundled_sample_has_expected_reconciliation_counts(self):
        root = Path(__file__).resolve().parents[1]
        bank = read_transactions_csv(str(root / "data" / "sample_bank.csv"))
        company = read_transactions_csv(str(root / "data" / "sample_company.csv"))
        result, _ = reconcile_transactions(bank, company)
        counts = result["status"].value_counts().to_dict()
        self.assertEqual(len(bank), 17)
        self.assertEqual(len(company), 17)
        self.assertEqual(counts["Matched"], 10)
        self.assertEqual(counts["Amount Mismatch"], 2)
        self.assertEqual(counts["Duplicate"], 4)
        self.assertEqual(counts["Missing in Bank"], 2)
        self.assertEqual(counts["Missing in Company Ledger"], 2)

    def test_empty_csv_and_missing_columns_are_reported(self):
        with self.assertRaisesRegex(ValueError, "empty"):
            read_transactions_csv(pd.io.common.BytesIO(b""))
        with self.assertRaisesRegex(ValueError, "Missing required columns"):
            normalize_transactions(pd.DataFrame({"transaction_id": ["T1"]}))

    def test_header_only_inputs_return_empty_but_well_formed_results(self):
        empty = frame([])
        result, suggestions = reconcile_transactions(empty, empty)
        self.assertTrue(result.empty)
        self.assertIn("status", result.columns)
        self.assertTrue(suggestions.empty)

    def test_column_variations_and_invalid_date_are_normalized(self):
        input_frame = pd.DataFrame({
            "Txn ID": [" txn-1 "], "Transaction Date": ["bad-date"],
            "Narration": ["Office"], "Transaction Amount": ["₹1,250.00"],
            "UTR": [" R1 "],
        })
        result = normalize_transactions(input_frame)
        self.assertEqual(result.iloc[0]["transaction_id"], "TXN-1")
        self.assertEqual(result.iloc[0]["amount"], 1250)
        self.assertTrue(pd.isna(result.iloc[0]["date"]))


if __name__ == "__main__":
    unittest.main()
