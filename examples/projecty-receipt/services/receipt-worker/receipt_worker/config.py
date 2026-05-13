"""Environment-driven configuration (§4e registry, worker subset)."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    aws_region: str
    s3_receipt_bucket: str
    receipt_processing_queue_url: str
    matching_receipt_analyzed_queue_url: str
    internal_api_base_url: str
    internal_api_token: str
    database_url: str
    textract_features: str | None
    log_level: str

    @classmethod
    def from_environ(cls) -> Settings:
        return cls(
            aws_region=os.environ.get("AWS_REGION", "us-east-1"),
            s3_receipt_bucket=os.environ["S3_RECEIPT_BUCKET"],
            receipt_processing_queue_url=os.environ["RECEIPT_PROCESSING_QUEUE_URL"],
            matching_receipt_analyzed_queue_url=os.environ["MATCHING_RECEIPT_ANALYZED_QUEUE_URL"],
            internal_api_base_url=os.environ["INTERNAL_API_BASE_URL"].rstrip("/"),
            internal_api_token=os.environ["INTERNAL_API_TOKEN"],
            database_url=os.environ["DATABASE_URL"],
            textract_features=os.environ.get("TEXTRACT_FEATURES"),
            log_level=os.environ.get("LOG_LEVEL", "INFO"),
        )
