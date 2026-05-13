"""AWS Textract — AnalyzeExpense vs AnalyzeDocument per parser rules."""

from __future__ import annotations

import asyncio
from typing import Any, Iterable

# Throttling: caller should retry with backoff + visibility extension (§5 Receipt Worker).


class TextractClient:
    def __init__(self, region: str) -> None:
        self._region = region
        self._client: Any = None

    def _client_sync(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("textract", region_name=self._region)
        return self._client

    async def analyze_expense(self, bucket: str, key: str) -> dict[str, Any]:
        client = self._client_sync()

        def _call() -> dict[str, Any]:
            return client.analyze_expense(Document={"S3Object": {"Bucket": bucket, "Name": key}})

        return await asyncio.to_thread(_call)

    async def analyze_document(self, bucket: str, key: str, feature_types: Iterable[str]) -> dict[str, Any]:
        client = self._client_sync()

        def _call() -> dict[str, Any]:
            return client.analyze_document(
                Document={"S3Object": {"Bucket": bucket, "Name": key}},
                FeatureTypes=list(feature_types),
            )

        return await asyncio.to_thread(_call)

    @staticmethod
    def is_throttling(exc: BaseException) -> bool:
        resp = getattr(exc, "response", None)
        if not isinstance(resp, dict):
            return False
        code = (resp.get("Error") or {}).get("Code", "")
        return code in ("ThrottlingException", "ProvisionedThroughputExceededException")
