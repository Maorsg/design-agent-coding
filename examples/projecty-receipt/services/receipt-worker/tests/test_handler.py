import unittest
from unittest.mock import AsyncMock, MagicMock

from receipt_worker.config import Settings
from receipt_worker.handler import handle_receipt_submitted_body


class TestHandlerHappyPath(unittest.IsolatedAsyncioTestCase):
    """Documents: successful OCR persists items, publishes ReceiptAnalyzedEvent with eventId == job id."""

    async def test_publishes_analyzed_event_using_db_job_id(self) -> None:
        settings = Settings(
            aws_region="us-east-1",
            s3_receipt_bucket="b",
            receipt_processing_queue_url="https://sqs/in",
            matching_receipt_analyzed_queue_url="https://sqs/out",
            internal_api_base_url="https://meal.test",
            internal_api_token="tok",
            database_url="postgres:///",
            textract_features=None,
            log_level="INFO",
        )
        body = {
            "eventId": "00000000-0000-4000-8000-000000000001",
            "occurredAt": "2026-01-01T00:00:00Z",
            "mealId": "00000000-0000-4000-8000-000000000002",
            "receiptObjectKey": "receipts/x/y.jpg",
            "organizerPhoneE164": "+10000000000",
            "currency": "USD",
        }

        store = MagicMock()
        store.fetch_job_by_source_event = AsyncMock(return_value=None)
        store.create_job_pending = AsyncMock(return_value="job-uuid-1")
        store.mark_job_processing = AsyncMock()
        store.complete_job_analyzed = AsyncMock(
            return_value=[{"id": "item-uuid-1", "external_line_number": 1}]
        )

        s3 = MagicMock()
        s3.get_object_bytes = AsyncMock(return_value=b"png-bytes")

        textract = MagicMock()
        textract.analyze_expense = AsyncMock(
            return_value={
                "ExpenseDocuments": [
                    {
                        "LineItemGroups": [
                            {
                                "LineItems": [
                                    {
                                        "LineItemExpenseFields": [
                                            {
                                                "Type": {"Text": "ITEM"},
                                                "ValueDetection": {"Text": "Burger"},
                                            },
                                            {
                                                "Type": {"Text": "PRICE"},
                                                "ValueDetection": {"Text": "9.00"},
                                            },
                                        ]
                                    }
                                ]
                            }
                        ],
                        "SummaryFields": {},
                    }
                ]
            }
        )

        meal = MagicMock()
        meal.update_receipt_status = AsyncMock(
            return_value=MagicMock(mealId=body["mealId"], receiptStatus="ANALYZED", status="MATCHING_DATA", updatedAt="t")
        )

        published: list[dict] = []

        sqs = MagicMock()

        async def _pub(url: str, d: dict) -> str:
            published.append({"url": url, "body": d})
            return "mid"

        sqs.publish_json = AsyncMock(side_effect=_pub)

        await handle_receipt_submitted_body(
            body,
            settings=settings,
            store=store,
            s3=s3,
            textract=textract,
            meal=meal,
            sqs=sqs,
        )

        self.assertEqual(len(published), 1)
        self.assertEqual(published[0]["body"]["eventId"], "job-uuid-1")
        self.assertEqual(published[0]["body"]["mealId"], body["mealId"])
        self.assertEqual(len(published[0]["body"]["items"]), 1)
        meal.update_receipt_status.assert_awaited()


class TestHandlerMissingS3(unittest.IsolatedAsyncioTestCase):
    """Documents: missing object marks job FAILED and notifies Meal API (§5 acceptance criteria)."""

    async def test_missing_s3_marks_failed(self) -> None:
        from receipt_worker.adapters.s3 import MissingReceiptObjectError

        settings = Settings(
            aws_region="us-east-1",
            s3_receipt_bucket="b",
            receipt_processing_queue_url="in",
            matching_receipt_analyzed_queue_url="out",
            internal_api_base_url="https://meal.test",
            internal_api_token="tok",
            database_url="postgres:///",
            textract_features=None,
            log_level="INFO",
        )
        body = {
            "eventId": "00000000-0000-4000-8000-000000000010",
            "occurredAt": "2026-01-01T00:00:00Z",
            "mealId": "00000000-0000-4000-8000-000000000020",
            "receiptObjectKey": "receipts/missing.jpg",
            "organizerPhoneE164": "+1",
            "currency": "USD",
        }

        store = MagicMock()
        store.fetch_job_by_source_event = AsyncMock(return_value=None)
        store.create_job_pending = AsyncMock(return_value="job-x")
        store.mark_job_processing = AsyncMock()
        store.mark_job_failed = AsyncMock()

        s3 = MagicMock()
        s3.get_object_bytes = AsyncMock(side_effect=MissingReceiptObjectError("404"))

        meal = MagicMock()
        meal.update_receipt_status = AsyncMock(return_value=MagicMock())

        sqs = MagicMock()
        sqs.publish_json = AsyncMock()

        await handle_receipt_submitted_body(
            body,
            settings=settings,
            store=store,
            s3=s3,
            textract=MagicMock(),
            meal=meal,
            sqs=sqs,
        )

        store.mark_job_failed.assert_awaited()
        args = meal.update_receipt_status.await_args_list
        self.assertTrue(any(a[0][1] == "FAILED" and a[0][2] == "FAILED" for a in args))
        sqs.publish_json.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
