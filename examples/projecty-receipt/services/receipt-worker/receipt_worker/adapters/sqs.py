"""SQS long-poll consumer + publisher for receipt queues."""

from __future__ import annotations

import asyncio
import json
from typing import Any


class SqsClient:
    def __init__(self, region: str) -> None:
        self._region = region
        self._client: Any = None

    def _client_sync(self) -> Any:
        if self._client is None:
            import boto3

            self._client = boto3.client("sqs", region_name=self._region)
        return self._client

    async def receive_messages(
        self,
        queue_url: str,
        *,
        max_number: int = 10,
        wait_time_seconds: int = 20,
        visibility_timeout: int = 60,
    ) -> list[dict[str, Any]]:
        client = self._client_sync()

        def _recv() -> dict[str, Any]:
            return client.receive_message(
                QueueUrl=queue_url,
                MaxNumberOfMessages=max_number,
                WaitTimeSeconds=wait_time_seconds,
                VisibilityTimeout=visibility_timeout,
                AttributeNames=["ApproximateReceiveCount"],
            )

        return list((await asyncio.to_thread(_recv)).get("Messages", []))

    async def delete_message(self, queue_url: str, receipt_handle: str) -> None:
        client = self._client_sync()

        def _del() -> None:
            client.delete_message(QueueUrl=queue_url, ReceiptHandle=receipt_handle)

        await asyncio.to_thread(_del)

    async def publish_json(self, queue_url: str, body: dict[str, Any]) -> str | None:
        """Publish ReceiptAnalyzedEvent; retries must reuse the same eventId (§4d)."""

        client = self._client_sync()

        def _send() -> dict[str, Any]:
            return client.send_message(QueueUrl=queue_url, MessageBody=json.dumps(body))

        resp = await asyncio.to_thread(_send)
        return resp.get("MessageId")
