import unittest

from receipt_worker.parser import (
    TextractMode,
    parse_expense_skeleton,
    resolve_textract_invocation,
    should_exclude_line,
)


class TestTextractInvocation(unittest.TestCase):
    def test_default_is_analyze_expense(self) -> None:
        inv = resolve_textract_invocation(None)
        self.assertEqual(inv.mode, TextractMode.ANALYZE_EXPENSE)
        self.assertEqual(inv.document_feature_types, ())

    def test_tables_forms_uses_analyze_document(self) -> None:
        inv = resolve_textract_invocation("TABLES,FORMS")
        self.assertEqual(inv.mode, TextractMode.ANALYZE_DOCUMENT)
        self.assertEqual(set(inv.document_feature_types), {"FORMS", "TABLES"})

    def test_mixed_expense_and_tables_rejected(self) -> None:
        with self.assertRaises(ValueError):
            resolve_textract_invocation("EXPENSE,TABLES")


class TestExclusions(unittest.TestCase):
    def test_excludes_subtotal_label(self) -> None:
        self.assertTrue(should_exclude_line("Subtotal", 500))

    def test_excludes_negative_amount(self) -> None:
        self.assertTrue(should_exclude_line("Refund", -100))

    def test_keeps_normal_item(self) -> None:
        self.assertFalse(should_exclude_line("Burger", 900))


class TestExpenseSkeleton(unittest.TestCase):
    def test_line_item_parsed_and_totals_optional(self) -> None:
        doc = {
            "LineItemGroups": [
                {
                    "LineItems": [
                        {
                            "Confidence": 95.0,
                            "LineItemExpenseFields": [
                                {"Type": {"Text": "ITEM"}, "ValueDetection": {"Text": "Coffee"}},
                                {"Type": {"Text": "PRICE"}, "ValueDetection": {"Text": "3.50"}},
                            ],
                        }
                    ]
                }
            ],
            "SummaryFields": {"TAX": {"Amount": {"ValueDetection": {"Text": "0.28"}}}},
        }
        parsed = parse_expense_skeleton(doc)
        self.assertEqual(len(parsed.items), 1)
        self.assertEqual(parsed.items[0].name, "Coffee")
        self.assertEqual(parsed.items[0].total_cost_cents, 350)


if __name__ == "__main__":
    unittest.main()
