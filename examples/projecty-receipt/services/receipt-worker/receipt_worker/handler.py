"""
Single-message handler: ReceiptSubmittedEvent → OCR → Postgres → ReceiptAnalyzedEvent.

Idempotency: source_event_id equals inbound eventId; terminal ANALYZED/FAILED short-circuits.
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Coroutine, TypeVar

from receipt_worker.adapters.meal_api import MealApiClient
from receipt_worker.adapters.postgres import PostgresReceiptStore
from receipt_worker.adapters.s3 import MissingReceiptObjectError, S3ReceiptClient
from receipt_worker.adapters.sqs import SqsClient
from receipt_worker.adapters.textract import TextractClient
from receipt_worker.config import Settings
from receipt_worker.contracts import (
    ParsedLineItem,
    ReceiptAnalyzedEvent,
    ReceiptAnalyzedItem,
    receipt_analyzed_to_body,
    receipt_submitted_from_body,
)
from receipt_worker.idempotency import should_skip_processing
from receipt_worker.parser import (
    ParsedReceipt,
    TextractMode,
    parse_document_table_skeleton,
    parse_expense_skeleton,
    resolve_textract_invocation,
)

logger = logging.getLogger(__name__)

T = TypeVar("T")


async def _retry_throttle(
    fn: Callable[[], Coroutine[Any, Any, T]],
    *,
    is_throttle: Callable[[BaseException], bool],
    max_attempts: int = 6,
    initial_delay_s: float = 0.5,
) -> T:
    delay = initial_delay_s
    last: BaseException | None = None
    for attempt in range(max_attempts):
        try:
            return await fn()
        except Exception as e:
            last = e
            if not is_throttle(e) or attempt == max_attempts - 1:
                raise
            await asyncio.sleep(delay)
            delay = min(delay * 2, 30.0)
    assert last is not None
    raise last


def _occurred_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _coerce_totals(parsed: ParsedReceipt) -> tuple[int, int, int, int]:
    sum_lines = sum(p.total_cost_cents for p in parsed.items)
    sub = parsed.totals.subtotal_cents if parsed.totals.subtotal_cents is not None else sum_lines
    tax = parsed.totals.total_tax_cents if parsed.totals.total_tax_cents is not None else 0
    tip = parsed.totals.total_tip_cents if parsed.totals.total_tip_cents is not None else 0
    tot = parsed.totals.total_cents if parsed.totals.total_cents is not None else sub + tax + tip
    return int(sub), int(tax), int(tip), int(tot)


def _items_for_db(parsed: ParsedLineItem) -> dict[str, Any]:
    return {
        "external_line_number": parsed.external_line_number,
        "name": parsed.name,
        "quantity": parsed.quantity,
        "unit_cost_cents": parsed.unit_cost_cents,
        "total_cost_cents": parsed.total_cost_cents,
        "confidence": parsed.confidence,
    }


async def handle_receipt_submitted_body(
    body: dict[str, Any],
    *,
    settings: Settings,
    store: PostgresReceiptStore,
    s3: S3ReceiptClient,
    textract: TextractClient,
    meal: MealApiClient,
    sqs: SqsClient,
) -> None:
    evt = receipt_submitted_from_body(body)
    existing = await store.fetch_job_by_source_event(evt.eventId)
    if should_skip_processing(existing):
        logger.info("skipping terminal replay for source_event_id=%s", evt.eventId)
        return

    job_id = str(uuid.uuid4())
    job_id = await store.create_job_pending(
        job_id=job_id,
        meal_id=evt.mealId,
        receipt_object_key=evt.receiptObjectKey,
        source_event_id=evt.eventId,
    )

    await meal.update_receipt_status(evt.mealId, "PROCESSING", "PROCESSING_RECEIPT", None)
    await store.mark_job_processing(job_id)

    try:
        await _retry_throttle(
            lambda: s3.get_object_bytes(settings.s3_receipt_bucket, evt.receiptObjectKey),
            is_throttle=lambda e: False,
        )
    except MissingReceiptObjectError:
        err = "receipt object missing in S3"
        logger.warning("missing receipt: bucket=%s key=%s", settings.s3_receipt_bucket, evt.receiptObjectKey)
        await store.mark_job_failed(job_id, err)
        await meal.update_receipt_status(evt.mealId, "FAILED", "FAILED", err)
        return

    inv = resolve_textract_invocation(settings.textract_features)

    async def _textract_call() -> dict[str, Any]:
        if inv.mode is TextractMode.ANALYZE_EXPENSE:
            return await textract.analyze_expense(settings.s3_receipt_bucket, evt.receiptObjectKey)
        return await textract.analyze_document(
            settings.s3_receipt_bucket,
            evt.receiptObjectKey,
            list(inv.document_feature_types),
        )

    try:
        raw = await _retry_throttle(_textract_call, is_throttle=TextractClient.is_throttling)
    except Exception as e:  # noqa: BLE001
        err = f"textract failed: {e}"
        logger.exception("textract error for job %s", job_id)
        await store.mark_job_failed(job_id, err)
        await meal.update_receipt_status(evt.mealId, "FAILED", "FAILED", err)
        return

    if inv.mode is TextractMode.ANALYZE_EXPENSE:
        docs = raw.get("ExpenseDocuments") or [{}]
        parsed = parse_expense_skeleton(docs[0] if docs else {}, ocr_text=None)
    else:
        blocks = raw.get("Blocks") or []
        parsed = parse_document_table_skeleton(blocks)

    items_db = [_items_for_db(p) for p in parsed.items]
    try:
        inserted_rows = await store.complete_job_analyzed(
            job_id=job_id,
            meal_id=evt.mealId,
            ocr_text=parsed.ocr_text,
            subtotal_cents=parsed.totals.subtotal_cents,
            total_tax_cents=parsed.totals.total_tax_cents,
            total_tip_cents=parsed.totals.total_tip_cents,
            total_cents=parsed.totals.total_cents,
            items=items_db,
        )
    except Exception as e:  # noqa: BLE001
        err = f"persist failed: {e}"
        logger.exception("db error for job %s", job_id)
        await store.mark_job_failed(job_id, err)
        await meal.update_receipt_status(evt.mealId, "FAILED", "FAILED", err)
        return

    id_by_line = {r["external_line_number"]: r["id"] for r in inserted_rows}

    sub_c, tax_c, tip_c, tot_c = _coerce_totals(parsed)
    analyzed_items: list[ReceiptAnalyzedItem] = []
    for p in parsed.items:
        rid = id_by_line.get(p.external_line_number)
        if not rid:
            continue
        analyzed_items.append(
            ReceiptAnalyzedItem(
                receiptItemId=rid,
                lineNumber=p.external_line_number,
                name=p.name,
                quantity=float(p.quantity),
                unitCostCents=p.unit_cost_cents,
                totalCostCents=p.total_cost_cents,
                confidence=float(p.confidence),
            )
        )

    out = ReceiptAnalyzedEvent(
        eventId=job_id,
        occurredAt=_occurred_now_iso(),
        mealId=evt.mealId,
        currency=evt.currency,
        subtotalCents=sub_c,
        totalTaxCents=tax_c,
        totalTipCents=tip_c,
        totalCents=tot_c,
        items=analyzed_items,
    )
    await sqs.publish_json(settings.matching_receipt_analyzed_queue_url, receipt_analyzed_to_body(out))
    await meal.update_receipt_status(evt.mealId, "ANALYZED", "MATCHING_DATA", None)
