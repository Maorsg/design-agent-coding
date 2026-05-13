"""Long-polling asyncio worker loop for RECEIPT_PROCESSING_QUEUE_URL."""

from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

from receipt_worker.adapters.meal_api import MealApiClient
from receipt_worker.adapters.postgres import PostgresReceiptStore
from receipt_worker.adapters.s3 import S3ReceiptClient
from receipt_worker.adapters.sqs import SqsClient
from receipt_worker.adapters.textract import TextractClient
from receipt_worker.config import Settings
from receipt_worker.handler import handle_receipt_submitted_body

logger = logging.getLogger(__name__)


async def run_forever(settings: Settings, *, shutdown: asyncio.Event | None = None) -> None:
    stop = shutdown or asyncio.Event()
    store = PostgresReceiptStore(settings.database_url)
    await store.connect()
    s3 = S3ReceiptClient(settings.aws_region)
    textract = TextractClient(settings.aws_region)
    meal = MealApiClient(settings.internal_api_base_url, settings.internal_api_token)
    sqs = SqsClient(settings.aws_region)

    try:
        while not stop.is_set():
            try:
                messages = await sqs.receive_messages(settings.receipt_processing_queue_url)
            except Exception:
                logger.exception("sqs receive failed")
                await asyncio.sleep(2.0)
                continue

            if not messages:
                continue

            for msg in messages:
                handle = msg["ReceiptHandle"]
                try:
                    body: dict[str, Any] = json.loads(msg["Body"])
                    await handle_receipt_submitted_body(
                        body,
                        settings=settings,
                        store=store,
                        s3=s3,
                        textract=textract,
                        meal=meal,
                        sqs=sqs,
                    )
                except Exception:
                    logger.exception("message handling failed; leaving for retry")
                    continue
                try:
                    await sqs.delete_message(settings.receipt_processing_queue_url, handle)
                except Exception:
                    logger.exception("delete_message failed — message may be redelivered")
    finally:
        await store.close()


def configure_logging(level: str) -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO))
