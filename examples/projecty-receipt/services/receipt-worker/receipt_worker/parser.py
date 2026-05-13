"""
Receipt parser rules (mealsplit.md §4d).

- TEXTRACT_FEATURES: default unset or EXPENSE → AnalyzeExpense path.
- Comma-separated TABLES,FORMS (case-insensitive) → AnalyzeDocument path with those FeatureTypes; do not use AnalyzeExpense for that run.
- Exclude subtotal, tax, tip, total, balance, payment, change, discounts, and negative lines from ReceiptItem rows.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import Any

from receipt_worker.contracts import ParsedLineItem, ParsedReceipt, ParsedReceiptTotals


class TextractMode(str, Enum):
    ANALYZE_EXPENSE = "ANALYZE_EXPENSE"
    ANALYZE_DOCUMENT = "ANALYZE_DOCUMENT"


@dataclass(frozen=True)
class TextractInvocation:
    mode: TextractMode
    document_feature_types: tuple[str, ...]


_EXCLUSION_TERMS = frozenset(
    {
        "subtotal",
        "tax",
        "tip",
        "gratuity",
        "total",
        "balance",
        "payment",
        "change",
        "discount",
        "amount due",
        "visa",
        "mastercard",
        "amex",
        "credit",
        "debit",
    }
)


def resolve_textract_invocation(raw: str | None) -> TextractInvocation:
    """Map TEXTRACT_FEATURES env to AnalyzeExpense vs AnalyzeDocument (§4d)."""
    if raw is None or raw.strip() == "":
        return TextractInvocation(TextractMode.ANALYZE_EXPENSE, ())
    parts = [p.strip().upper() for p in raw.split(",") if p.strip()]
    if not parts or parts == ["EXPENSE"]:
        return TextractInvocation(TextractMode.ANALYZE_EXPENSE, ())
    if "EXPENSE" in parts and any(p in ("TABLES", "FORMS") for p in parts):
        raise ValueError("TEXTRACT_FEATURES must not mix EXPENSE with TABLES/FORMS in one run (§4d).")
    feats = tuple(sorted({p for p in parts if p in ("TABLES", "FORMS")}))
    if feats:
        return TextractInvocation(TextractMode.ANALYZE_DOCUMENT, feats)
    if parts == ["EXPENSE"]:
        return TextractInvocation(TextractMode.ANALYZE_EXPENSE, ())
    # Unknown flags → default to expense for skeleton resilience
    return TextractInvocation(TextractMode.ANALYZE_EXPENSE, ())


def _normalize_label(name: str) -> str:
    return re.sub(r"\s+", " ", name.lower().strip())


def should_exclude_line(name: str, amount_cents: int | None) -> bool:
    if amount_cents is not None and amount_cents < 0:
        return True
    n = _normalize_label(name)
    if not n:
        return True
    return any(term in n for term in _EXCLUSION_TERMS)


def cents_from_expense_field(field: dict[str, Any] | None) -> int | None:
    """Best-effort money extraction from Textract Expense field-shaped dict."""
    if not field:
        return None
    # Real boto3 responses use nested structures; skeleton accepts common keys.
    if "Amount" in field and isinstance(field["Amount"], dict):
        amt = field["Amount"]
        if "ValueDetection" in amt and isinstance(amt["ValueDetection"], dict):
            text = amt["ValueDetection"].get("Text")
            return _parse_money_text(text)
    if isinstance(field.get("Value"), (int, float)):
        return int(round(float(field["Value"]) * 100))
    return _parse_money_text(field.get("Text"))


def _parse_money_text(text: str | None) -> int | None:
    if not text:
        return None
    t = text.strip().replace(",", "")
    m = re.search(r"-?\d+(\.\d+)?", t)
    if not m:
        return None
    sign = -1 if t.strip().startswith("-") else 1
    return sign * int(round(float(m.group(0)) * 100))


def parse_expense_skeleton(
    expense_document: dict[str, Any],
    ocr_text: str | None = None,
) -> ParsedReceipt:
    """
    Minimal AnalyzeExpense parse: LineItem groups first, then summary fields for totals.

    Real implementation would walk `LineItemGroups`, `SummaryFields`, etc. from boto3 response.
    This stub documents expected structure and exclusion filtering.
    """
    items: list[ParsedLineItem] = []
    line_no = 1
    for group in expense_document.get("LineItemGroups", []) or []:
        for line in group.get("LineItems", []) or []:
            desc = _line_description(line)
            amt = _line_amount_cents(line)
            if should_exclude_line(desc, amt):
                continue
            q = Decimal("1")
            unit = amt if amt is not None else 0
            total = amt if amt is not None else 0
            raw_conf = line.get("Confidence", 0.9)
            if raw_conf is None:
                conf = 0.9
            elif float(raw_conf) > 1.0:
                conf = float(raw_conf) / 100.0
            else:
                conf = float(raw_conf)
            items.append(
                ParsedLineItem(
                    external_line_number=line_no,
                    name=desc or "item",
                    quantity=q,
                    unit_cost_cents=unit,
                    total_cost_cents=total,
                    confidence=Decimal(str(min(1, max(0, conf)))),
                )
            )
            line_no += 1

    summary = expense_document.get("SummaryFields", {}) or {}
    totals = ParsedReceiptTotals(
        subtotal_cents=cents_from_expense_field(summary.get("SUBTOTAL")),
        total_tax_cents=cents_from_expense_field(summary.get("TAX")),
        total_tip_cents=cents_from_expense_field(summary.get("TIP")),
        total_cents=cents_from_expense_field(summary.get("TOTAL")),
    )
    return ParsedReceipt(ocr_text=ocr_text, totals=totals, items=items)


def _line_description(line: dict[str, Any]) -> str:
    for key in ("LineItemExpenseFields", "ExpenseFields"):
        fields = line.get(key) or []
        for f in fields:
            if f.get("Type", {}).get("Text") in ("ITEM", "PRODUCT_CODE", "OTHER"):
                vd = f.get("ValueDetection") or {}
                if isinstance(vd, dict) and vd.get("Text"):
                    return str(vd["Text"])
    return str(line.get("Description", "") or "")


def _line_amount_cents(line: dict[str, Any]) -> int | None:
    fields = line.get("LineItemExpenseFields") or line.get("ExpenseFields") or []
    for f in fields:
        if f.get("Type", {}).get("Text") == "PRICE":
            return _parse_money_text((f.get("ValueDetection") or {}).get("Text"))
    return None


def parse_document_table_skeleton(blocks: list[dict[str, Any]]) -> ParsedReceipt:
    """
    AnalyzeDocument path: prefer table rows with description + positive currency amount.

    Stub: scans LINE blocks paired by geometry row; real impl would use block relationships.
    """
    lines = [b for b in blocks if b.get("BlockType") == "LINE" and b.get("Text")]
    items: list[ParsedLineItem] = []
    for idx, b in enumerate(lines, start=1):
        text = str(b["Text"])
        amount = _parse_money_text(text)
        if amount is None:
            continue
        name_part = re.sub(r"[\d$.,]+", "", text).strip()
        if should_exclude_line(name_part or text, amount):
            continue
        items.append(
            ParsedLineItem(
                external_line_number=idx,
                name=name_part or text,
                quantity=Decimal("1"),
                unit_cost_cents=amount,
                total_cost_cents=amount,
                confidence=Decimal("0.85"),
            )
        )
    return ParsedReceipt(ocr_text=None, totals=ParsedReceiptTotals(None, None, None, None), items=items)


def textract_features_from_env() -> str | None:
    return os.environ.get("TEXTRACT_FEATURES")
