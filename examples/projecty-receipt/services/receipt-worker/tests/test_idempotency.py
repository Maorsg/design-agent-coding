import unittest

from receipt_worker.idempotency import should_skip_processing
from receipt_worker.contracts import ReceiptProcessingJobRecord


class TestIdempotency(unittest.TestCase):
    def test_terminal_analyzed_skips(self) -> None:
        job = ReceiptProcessingJobRecord(
            id="j",
            meal_id="m",
            receipt_object_key="k",
            status="ANALYZED",
            ocr_text=None,
            subtotal_cents=0,
            total_tax_cents=0,
            total_tip_cents=0,
            total_cents=0,
            error_message=None,
            source_event_id="e",
        )
        self.assertTrue(should_skip_processing(job))

    def test_failed_skips(self) -> None:
        job = ReceiptProcessingJobRecord(
            id="j",
            meal_id="m",
            receipt_object_key="k",
            status="FAILED",
            ocr_text=None,
            subtotal_cents=None,
            total_tax_cents=None,
            total_tip_cents=None,
            total_cents=None,
            error_message="x",
            source_event_id="e",
        )
        self.assertTrue(should_skip_processing(job))

    def test_pending_not_skipped(self) -> None:
        job = ReceiptProcessingJobRecord(
            id="j",
            meal_id="m",
            receipt_object_key="k",
            status="PENDING",
            ocr_text=None,
            subtotal_cents=None,
            total_tax_cents=None,
            total_tip_cents=None,
            total_cents=None,
            error_message=None,
            source_event_id="e",
        )
        self.assertFalse(should_skip_processing(job))


if __name__ == "__main__":
    unittest.main()
