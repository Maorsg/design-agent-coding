"""
Postgres persistence for receipt_processing_jobs and receipt_items.

Idempotency:
- UNIQUE(source_event_id) on jobs — replays must not insert a second job.
- UNIQUE(meal_id, external_line_number) on items — line upserts must be safe on retry.

Published ReceiptAnalyzedEvent.eventId must equal receipt_processing_jobs.id (§4d).
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from receipt_worker.contracts import ReceiptProcessingJobRecord


class PostgresReceiptStore:
    def __init__(self, dsn: str) -> None:
        self._dsn = dsn
        self._pool: Any = None

    async def connect(self) -> None:
        import asyncpg

        self._pool = await asyncpg.create_pool(self._dsn, min_size=1, max_size=10)

    async def close(self) -> None:
        if self._pool:
            await self._pool.close()

    @asynccontextmanager
    async def transaction(self) -> AsyncIterator[Any]:
        assert self._pool is not None
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                yield conn

    async def fetch_job_by_source_event(self, source_event_id: str) -> ReceiptProcessingJobRecord | None:
        assert self._pool is not None
        row = await self._pool.fetchrow(
            """
            SELECT id, meal_id, receipt_object_key, status, ocr_text,
                   subtotal_cents, total_tax_cents, total_tip_cents, total_cents,
                   error_message, source_event_id
            FROM receipt_processing_jobs
            WHERE source_event_id = $1::uuid
            """,
            source_event_id,
        )
        if not row:
            return None
        return ReceiptProcessingJobRecord(
            id=str(row["id"]),
            meal_id=str(row["meal_id"]),
            receipt_object_key=row["receipt_object_key"],
            status=row["status"],
            ocr_text=row["ocr_text"],
            subtotal_cents=row["subtotal_cents"],
            total_tax_cents=row["total_tax_cents"],
            total_tip_cents=row["total_tip_cents"],
            total_cents=row["total_cents"],
            error_message=row["error_message"],
            source_event_id=str(row["source_event_id"]),
        )

    async def create_job_pending(
        self,
        *,
        job_id: str,
        meal_id: str,
        receipt_object_key: str,
        source_event_id: str,
    ) -> str:
        """Insert PENDING job; on conflict return existing id (idempotent replay)."""
        assert self._pool is not None
        row = await self._pool.fetchrow(
            """
            INSERT INTO receipt_processing_jobs (
                id, meal_id, receipt_object_key, status, ocr_text,
                subtotal_cents, total_tax_cents, total_tip_cents, total_cents,
                error_message, source_event_id, created_at, updated_at
            ) VALUES (
                $1::uuid, $2::uuid, $3, 'PENDING', NULL,
                NULL, NULL, NULL, NULL,
                NULL, $4::uuid, now(), now()
            )
            ON CONFLICT (source_event_id) DO NOTHING
            RETURNING id
            """,
            job_id,
            meal_id,
            receipt_object_key,
            source_event_id,
        )
        if row is not None:
            return str(row["id"])
        row2 = await self._pool.fetchrow(
            """
            SELECT id FROM receipt_processing_jobs
            WHERE source_event_id = $1::uuid
            """,
            source_event_id,
        )
        assert row2 is not None
        return str(row2["id"])

    async def mark_job_processing(self, job_id: str) -> None:
        assert self._pool is not None
        await self._pool.execute(
            """
            UPDATE receipt_processing_jobs
            SET status = 'PROCESSING', updated_at = now()
            WHERE id = $1::uuid
            """,
            job_id,
        )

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
        """Atomically replace line items for this job and mark ANALYZED."""
        assert self._pool is not None
        inserted: list[dict[str, Any]] = []
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    """
                    DELETE FROM receipt_items WHERE receipt_processing_job_id = $1::uuid
                    """,
                    job_id,
                )
                for it in items:
                    row = await conn.fetchrow(
                        """
                        INSERT INTO receipt_items (
                            id, meal_id, receipt_processing_job_id, external_line_number,
                            name, quantity, unit_cost_cents, total_cost_cents, confidence,
                            created_at
                        ) VALUES (
                            gen_random_uuid(), $1::uuid, $2::uuid, $3,
                            $4, $5, $6, $7, $8,
                            now()
                        )
                        ON CONFLICT (meal_id, external_line_number)
                        DO UPDATE SET
                            name = EXCLUDED.name,
                            quantity = EXCLUDED.quantity,
                            unit_cost_cents = EXCLUDED.unit_cost_cents,
                            total_cost_cents = EXCLUDED.total_cost_cents,
                            confidence = EXCLUDED.confidence
                        RETURNING id, external_line_number
                        """,
                        meal_id,
                        job_id,
                        it["external_line_number"],
                        it["name"],
                        it["quantity"],
                        it["unit_cost_cents"],
                        it["total_cost_cents"],
                        it["confidence"],
                    )
                    assert row is not None
                    inserted.append({"id": str(row["id"]), "external_line_number": int(row["external_line_number"])})
                await conn.execute(
                    """
                    UPDATE receipt_processing_jobs
                    SET status = 'ANALYZED', ocr_text = $2,
                        subtotal_cents = $3, total_tax_cents = $4, total_tip_cents = $5,
                        total_cents = $6, error_message = NULL, updated_at = now()
                    WHERE id = $1::uuid
                    """,
                    job_id,
                    ocr_text,
                    subtotal_cents,
                    total_tax_cents,
                    total_tip_cents,
                    total_cents,
                )
        return inserted

    async def mark_job_failed(self, job_id: str, error_message: str) -> None:
        assert self._pool is not None
        await self._pool.execute(
            """
            UPDATE receipt_processing_jobs
            SET status = 'FAILED', error_message = $2, updated_at = now()
            WHERE id = $1::uuid
            """,
            job_id,
            error_message,
        )
