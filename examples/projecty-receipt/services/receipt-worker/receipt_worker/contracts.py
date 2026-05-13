"""
Shared Data Contract (mealsplit.md §4) — Python mirrors of TypeScript interfaces.

Field names use camelCase in JSON serialization to match the blueprint.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from enum import Enum
from typing import Any, Literal


# --- Meal & receipt enums (§4a) ---


class MealStatus(str, Enum):
    RECEIPT_PENDING = "RECEIPT_PENDING"
    CONTACTING_FRIENDS = "CONTACTING_FRIENDS"
    FRIENDS_SUBMITTING = "FRIENDS_SUBMITTING"
    PROCESSING_RECEIPT = "PROCESSING_RECEIPT"
    MATCHING_DATA = "MATCHING_DATA"
    REQUESTING_PAYMENT = "REQUESTING_PAYMENT"
    COMPLETE = "COMPLETE"
    FAILED = "FAILED"


class ReceiptStatus(str, Enum):
    NOT_UPLOADED = "NOT_UPLOADED"
    UPLOADED = "UPLOADED"
    PROCESSING = "PROCESSING"
    ANALYZED = "ANALYZED"
    FAILED = "FAILED"


class ReceiptProcessingJobStatus(str, Enum):
    PENDING = "PENDING"
    PROCESSING = "PROCESSING"
    ANALYZED = "ANALYZED"
    FAILED = "FAILED"


# --- Events (§4b) ---


@dataclass
class ReceiptSubmittedEvent:
    """Queue: receipt-processing-queue."""

    eventId: str
    occurredAt: str
    mealId: str
    receiptObjectKey: str
    organizerPhoneE164: str
    currency: str


@dataclass
class ReceiptAnalyzedItem:
    receiptItemId: str
    lineNumber: int
    name: str
    quantity: float
    unitCostCents: int
    totalCostCents: int
    confidence: float


@dataclass
class ReceiptAnalyzedEvent:
    """Queue: matching-receipt-analyzed-queue.

    Per §4d, eventId is the canonical id (ReceiptProcessingJob.id), not a fresh UUID per publish.
    """

    eventId: str
    occurredAt: str
    mealId: str
    currency: str
    subtotalCents: int
    totalTaxCents: int
    totalTipCents: int
    totalCents: int
    items: list[ReceiptAnalyzedItem] = field(default_factory=list)


# --- Internal API (§4c) ---


UpdateReceiptStatusReceiptStatus = Literal["PROCESSING", "ANALYZED", "FAILED"]
UpdateReceiptStatusMealStatus = Literal["PROCESSING_RECEIPT", "MATCHING_DATA", "FAILED"]


@dataclass
class UpdateReceiptStatusRequest:
    mealId: str
    receiptStatus: UpdateReceiptStatusReceiptStatus
    mealStatus: UpdateReceiptStatusMealStatus
    errorMessage: str | None


@dataclass
class UpdateReceiptStatusResponse:
    mealId: str
    receiptStatus: str
    status: str
    updatedAt: str


# --- Persistence rows (worker-owned slices of §4a) ---


@dataclass
class ReceiptProcessingJobRecord:
    id: str
    meal_id: str
    receipt_object_key: str
    status: str
    ocr_text: str | None
    subtotal_cents: int | None
    total_tax_cents: int | None
    total_tip_cents: int | None
    total_cents: int | None
    error_message: str | None
    source_event_id: str


@dataclass
class ReceiptItemRecord:
    id: str
    meal_id: str
    receipt_processing_job_id: str
    external_line_number: int
    name: str
    quantity: Decimal
    unit_cost_cents: int
    total_cost_cents: int
    confidence: Decimal


# --- Parser intermediate types ---


@dataclass
class ParsedReceiptTotals:
    subtotal_cents: int | None
    total_tax_cents: int | None
    total_tip_cents: int | None
    total_cents: int | None


@dataclass
class ParsedLineItem:
    external_line_number: int
    name: str
    quantity: Decimal
    unit_cost_cents: int
    total_cost_cents: int
    confidence: Decimal


@dataclass
class ParsedReceipt:
    ocr_text: str | None
    totals: ParsedReceiptTotals
    items: list[ParsedLineItem]


# --- JSON helpers ---


def receipt_submitted_from_body(body: dict[str, Any]) -> ReceiptSubmittedEvent:
    return ReceiptSubmittedEvent(
        eventId=body["eventId"],
        occurredAt=body["occurredAt"],
        mealId=body["mealId"],
        receiptObjectKey=body["receiptObjectKey"],
        organizerPhoneE164=body["organizerPhoneE164"],
        currency=body["currency"],
    )


def receipt_analyzed_to_body(evt: ReceiptAnalyzedEvent) -> dict[str, Any]:
    return {
        "eventId": evt.eventId,
        "occurredAt": evt.occurredAt,
        "mealId": evt.mealId,
        "currency": evt.currency,
        "subtotalCents": evt.subtotalCents,
        "totalTaxCents": evt.totalTaxCents,
        "totalTipCents": evt.totalTipCents,
        "totalCents": evt.totalCents,
        "items": [
            {
                "receiptItemId": i.receiptItemId,
                "lineNumber": i.lineNumber,
                "name": i.name,
                "quantity": i.quantity,
                "unitCostCents": i.unitCostCents,
                "totalCostCents": i.totalCostCents,
                "confidence": i.confidence,
            }
            for i in evt.items
        ],
    }
