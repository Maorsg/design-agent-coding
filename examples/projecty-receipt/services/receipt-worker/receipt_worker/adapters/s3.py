"""S3 receipt object fetch (boto3 in thread pool)."""

from __future__ import annotations

import asyncio
from typing import Any


class MissingReceiptObjectError(Exception):
    """NoSuchKey or 404 — worker must mark job FAILED and notify Meal API."""


class S3ReceiptClient:
    def __init__(self, region: str) -> None:
        self._region = region
        self._client: Any = None

    def _client_sync(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("s3", region_name=self._region)
        return self._client

    async def get_object_bytes(self, bucket: str, key: str) -> bytes:
        client = self._client_sync()

        def _get() -> bytes:
            from botocore.exceptions import ClientError

            try:
                resp = client.get_object(Bucket=bucket, Key=key)
                return resp["Body"].read()
            except ClientError as e:
                code = (e.response.get("Error") or {}).get("Code", "")
                if code in ("404", "NoSuchKey", "NotFound"):
                    raise MissingReceiptObjectError(str(e)) from e
                raise

        return await asyncio.to_thread(_get)
