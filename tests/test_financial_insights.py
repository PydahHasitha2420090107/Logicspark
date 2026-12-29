import unittest

import pandas as pd

from src.financial_insights import (
    PRIORITIES,
    add_exception_priorities,
    calculate_financial_insights,
    classify_exception_priority,
)
from src.reconciliation import reconcile_transactions


def transactions(rows):
    return pd.DataFrame(
        rows,
        columns=["transaction_id", "date", "description", "amount", "reference_id"],
    )


class FinancialInsightsTests(unittest.TestCase):
    def test_priority_rules_use_amount_and_exception_type(self):
        self.assertIsNone(classify_exception_priority("Matched", 500_000))
        self.assertEqual(classify_exception_priority("Amount Mismatch", 4999.99), "Low")
        self.assertEqual(classify_exception_priority("Amount Mismatch", 5000), "Medium")
        self.assertEqual(classify_exception_priority("Amount Mismatch", 25_000), "High")
        self.assertEqual(classify_exception_priority("Amount Mismatch", 100_000), "Critical")
        self.assertEqual(classify_exception_priority("Duplicate", 100), "High")
        self.assertEqual(classify_exception_priority("Requires Manual Review", None), "High")

    def test_matched_transactions_receive_no_priority(self):
        results, _ = reconcile_transactions(
            transactions([["T1", "2026-01-01", "Rent", 500, "R1"]]),
            transactions([["T1", "2026-01-01", "Rent", 500, "R1"]]),
        )
        prioritized = add_exception_priorities(results)
        self.assertTrue(pd.isna(prioritized.iloc[0]["priority"]))

    def test_metrics_deduplicate_reconciled_amount_and_duplicate_exposure(self):
        bank = transactions([
            ["MATCH", "2026-01-01", "Matched", 500, "R1"],
            ["MISMATCH", "2026-01-02", "Mismatch", 1200, "R2"],
            ["MISSING-COMPANY", "2026-01-03", "Bank only", 400, "R3"],
            ["DUP", "2026-01-04", "Duplicate", 200, "R4"],
            ["DUP", "2026-01-04", "Duplicate copy", 200, "R4"],
        ])
        company = transactions([
            ["MATCH", "2026-01-01", "Matched", 500, "R1"],
            ["MISMATCH", "2026-01-02", "Mismatch", 1000, "R2"],
            ["MISSING-BANK", "2026-01-05", "Company only", 300, "R5"],
            ["DUP", "2026-01-04", "Duplicate", 200, "R4"],
        ])
        results, _ = reconcile_transactions(bank, company)
        exception_ids = results.loc[results["status"] != "Matched", "exception_id"]
        metrics = calculate_financial_insights(
            results, {exception_ids.iloc[0]: {"status": "Resolved"}}
        )

        self.assertEqual(metrics["total_reconciled_amount"], 500)
        self.assertEqual(metrics["total_outstanding_discrepancy_amount"], 1100)
        self.assertEqual(metrics["exception_count"], 5)
        self.assertEqual(metrics["resolved_exception_count"], 1)
        self.assertEqual(metrics["unresolved_exception_count"], 4)
        self.assertEqual(metrics["exception_resolution_percentage"], 20.0)
        self.assertEqual(metrics["most_common_discrepancy_category"], "Duplicate")
        self.assertEqual(metrics["priority_counts"]["High"], 4)
        self.assertEqual(metrics["priority_counts"]["Low"], 1)
        self.assertEqual(set(metrics["priority_counts"]), set(PRIORITIES))

    def test_duplicate_exposure_is_not_summed_from_both_files(self):
        bank = transactions([
            ["DUP", "2026-01-01", "First copy", 500, "R1"],
            ["DUP", "2026-01-01", "Duplicate copy", 500, "R1"],
        ])
        company = transactions([
            ["DUP", "2026-01-01", "First copy", 500, "R1"],
            ["DUP", "2026-01-01", "Duplicate copy", 500, "R1"],
        ])
        results, _ = reconcile_transactions(bank, company)
        metrics = calculate_financial_insights(results)

        self.assertEqual(metrics["total_outstanding_discrepancy_amount"], 500)

    def test_empty_results_are_safe_and_have_zeroed_insights(self):
        metrics = calculate_financial_insights(pd.DataFrame())
        self.assertEqual(metrics["total_reconciled_amount"], 0)
        self.assertEqual(metrics["total_outstanding_discrepancy_amount"], 0)
        self.assertEqual(metrics["exception_resolution_percentage"], 0)
        self.assertIsNone(metrics["most_common_discrepancy_category"])
        self.assertEqual(metrics["resolved_exception_count"], 0)
        self.assertEqual(metrics["unresolved_exception_count"], 0)
        self.assertTrue(all(value == 0 for value in metrics["priority_counts"].values()))

    def test_matched_only_run_has_no_exceptions_or_outstanding_balance(self):
        matched, _ = reconcile_transactions(
            transactions([["T1", "2026-01-01", "Rent", 750, "R1"]]),
            transactions([["T1", "2026-01-01", "Rent", 750, "R1"]]),
        )
        metrics = calculate_financial_insights(matched)
        self.assertEqual(metrics["total_reconciled_amount"], 750)
        self.assertEqual(metrics["total_outstanding_discrepancy_amount"], 0)
        self.assertEqual(metrics["exception_count"], 0)
        self.assertEqual(metrics["exception_resolution_percentage"], 0)
        self.assertIsNone(metrics["most_common_discrepancy_category"])

    def test_matched_amount_is_counted_once_per_transaction_id(self):
        duplicated_match_rows = pd.DataFrame([
            {
                "transaction_id": "T1",
                "status": "Matched",
                "bank_amount": 750,
                "company_amount": 750,
                "exception_id": "row-a",
            },
            {
                "transaction_id": "T1",
                "status": "Matched",
                "bank_amount": 750,
                "company_amount": 750,
                "exception_id": "row-b",
            },
        ])
        metrics = calculate_financial_insights(duplicated_match_rows)
        self.assertEqual(metrics["total_reconciled_amount"], 750)


if __name__ == "__main__":
    unittest.main()
