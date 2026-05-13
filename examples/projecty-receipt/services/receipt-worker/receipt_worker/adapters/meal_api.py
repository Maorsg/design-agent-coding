"""Meal API internal receipt-status client."""

from __future__ import annotations

from typing import Any, cast

from receipt_worker.contracts import (
    UpdateReceiptStatusMealStatus,
    UpdateReceiptStatusReceiptStatus,
    UpdateReceiptStatusRequest,
    UpdateReceiptStatusResponse,
)


class MealApiClient:
    def __init__(self, base_url: str, bearer_token: str, *, timeout_s: float = 30.0) -> None:
        self._base = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {bearer_token}", "Content-Type": "application/json"}
        self._timeout = timeout_s

    async def update_receipt_status(
        self,
        meal_id: str,
        receipt_status: str,
        meal_status: str,
        error_message: str | None,
    ) -> UpdateReceiptStatusResponse:
        import httpx

        req = UpdateReceiptStatusRequest(
            mealId=meal_id,
            receiptStatus=cast(UpdateReceiptStatusReceiptStatus, receipt_status),
            mealStatus=cast(UpdateReceiptStatusMealStatus, meal_status),
            errorMessage=error_message,
        )
        payload: dict[str, Any] = {
            "mealId": req.mealId,
            "receiptStatus": req.receiptStatus,
            "mealStatus": req.mealStatus,
            "errorMessage": req.errorMessage,
        }
        url = f"{self._base}/internal/meals/{meal_id}/receipt-status"
        async with httpx.AsyncClient(timeout=self._timeout) as client:
            resp = await client.post(url, json=payload, headers=self._headers)
        resp.raise_for_status()
        data = resp.json()
        return UpdateReceiptStatusResponse(
            mealId=data["mealId"],
            receiptStatus=data["receiptStatus"],
            status=data["status"],
            updatedAt=data["updatedAt"],
        )
