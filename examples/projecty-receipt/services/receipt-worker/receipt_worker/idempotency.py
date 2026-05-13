"""Idempotency: ReceiptSubmittedEvent.eventId → receipt_processing_jobs.source_event_id (unique)."""

from __future__ import annotations

from receipt_worker.contracts import ReceiptProcessingJobRecord


class DuplicateReceiptJobError(Exception):
    """Raised when a job for source_event_id already exists in a non-replay-safe state."""


def is_terminal_replay(existing: ReceiptProcessingJobRecord | None) -> bool:
    """Redelivery is a no-op when job already reached terminal success or failure."""
    if existing is None:
        return False
    return existing.status in ("ANALYZED", "FAILED")


def should_skip_processing(existing: ReceiptProcessingJobRecord | None) -> bool:
    """Skip OCR if we already finished or failed for this source_event_id."""
    return is_terminal_replay(existing)
