"""Protocol-style adapters; concrete implementations call AWS / HTTP / Postgres."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class S3ReceiptAdapter(Protocol):
    async def get_object_bytes(self, bucket: str, key: str) -> bytes:
        """Raises FileNotFoundError-like error if object missing (map to job FAILED)."""


@runtime_checkable
class TextractAdapter(Protocol):
    async def analyze_expense(self, bucket: str, key: str) -> dict[str, Any]:
        ...

    async def analyze_document(self, bucket: str, key: str, feature_types: list[str]) -> dict[str, Any]:
        ...


@runtime_checkable
class MealApiAdapter(Protocol):
    async def update_receipt_status(
        self,
        meal_id: str,
        receipt_status: str,
        meal_status: str,
        error_message: str | None,
    ) -> dict[str, Any]:
        ...


@runtime_checkable
class PostgresReceiptStore(Protocol):
    async def fetch_job_by_source_event(self, source_event_id: str) -> Any | None:
        ...

    async def create_job_pending(
        self,
        *,
        job_id: str,
        meal_id: str,
        receipt_object_key: str,
        source_event_id: str,
    ) -> None:
        ...

    async def mark_job_processing(self, job_id: str) -> None: ...

    async def complete_job_analyzed(
        self,
        *,
        job_id: str,
        meal_id: str,
        ocr_text: str | None,
        subtotal_cents: int | None,
        total_tax_cents: int | None,
        total_tip_cents: int | None,
        total_cents: int | None,
        items: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Persist items; returns inserted rows with ids for ReceiptAnalyzedEvent."""

    async def mark_job_failed(self, job_id: str, error_message: str) -> None: ...


@runtime_checkable
class SqsAdapter(Protocol):
    async def publish_receipt_analyzed(self, body: dict[str, Any]) -> str | None:
        """Returns MessageId; retries must reuse same ReceiptAnalyzedEvent.eventId (§4d)."""
