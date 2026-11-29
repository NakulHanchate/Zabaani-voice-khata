"""Pydantic models for Gemini extraction, ledger records, and API responses."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field, field_validator

_BCP47_LOCALE_RE = re.compile(r"^[a-z]{2,3}(?:-[A-Z]{2})?$")


def normalize_tts_locale(value: object, fallback: str = "en-IN") -> str:
    """Validate and normalize a BCP-47 locale (^[a-z]{2,3}(-[A-Z]{2})?$), falling back safely."""
    raw = str(value or "").strip().replace("_", "-")
    if not raw:
        return fallback
    parts = raw.split("-")
    if len(parts) == 1:
        candidate = parts[0].lower()
    elif len(parts) == 2:
        candidate = f"{parts[0].lower()}-{parts[1].upper()}"
    else:
        return fallback
    return candidate if _BCP47_LOCALE_RE.match(candidate) else fallback


class ExtractedItem(BaseModel):
    """Single line item parsed from a shopkeeper's voice note."""

    name: str = Field(description="Item name, e.g. 'aata', 'tel', 'chawal'.")
    quantity: str = Field(default="1", description="Quantity and unit, e.g. '2 kilo', '1 liter'.")
    price: float = Field(default=0.0, ge=0.0, description="Item total price in INR.")
    price_source: Literal["explicit", "remembered"] = Field(
        default="explicit",
        description="Whether price was spoken directly ('explicit') or filled from item price memory ('remembered').",
    )


class VoiceExtraction(BaseModel):
    """Structured output returned by Gemini 2.5 Flash for a shopkeeper utterance."""

    transcript: str = Field(
        default="",
        description="Accurate verbatim transcript preserving Hindi, Hinglish, Kannada, Tamil, Telugu, Marathi, Bengali, or English.",
    )
    detected_language: str = Field(
        default="en",
        description="Primary language or code-mix spoken (BCP-47 code or language name, any language).",
    )
    tts_locale: str = Field(
        default="en-IN",
        description="Best BCP-47 locale for speech playback, e.g. 'hi-IN', 'kn-IN', 'ta-IN', 'ml-IN', 'en-IN'.",
    )
    intent: Literal[
        "add_credit",
        "record_payment",
        "check_balance",
        "daily_summary",
        "weekly_summary",
        "correct_last",
        "chat",
        "unknown",
    ] = Field(
        default="unknown",
        description="Shopkeeper action or general conversational 'chat' intent.",
    )
    customer_name: str = Field(
        default="",
        description="Cleanly capitalized customer name, e.g. 'Ramesh', 'Priya', 'Suresh'.",
    )
    items: list[ExtractedItem] = Field(
        default_factory=list,
        description="Itemized goods for credit entries.",
    )
    total_amount: float = Field(
        default=0.0,
        ge=0.0,
        description="Total transaction amount in INR.",
    )
    spoken_reply: str = Field(
        default="",
        description="Natural 2-4 sentence spoken reply in the SAME language and script style the user used (plain spoken style, no markdown or emoji).",
    )

    @field_validator("detected_language", mode="before")
    @classmethod
    def _clean_detected_language(cls, value: object) -> str:
        cleaned = str(value or "").strip()
        return cleaned or "en"

    @field_validator("tts_locale", mode="before")
    @classmethod
    def _validate_tts_locale(cls, value: object) -> str:
        return normalize_tts_locale(value, fallback="en-IN")


class TransactionItemOut(BaseModel):
    """Persisted item attached to a ledger transaction."""

    id: int
    name: str
    quantity: str
    price: float
    price_source: Literal["explicit", "remembered"] = "explicit"


class TransactionOut(BaseModel):
    """Persisted ledger transaction record."""

    id: int
    customer_id: int
    tx_type: Literal["credit", "payment"]
    total_amount: float
    transcript: str
    language: str
    spoken_reply: str
    created_at: str
    items: list[TransactionItemOut] = Field(default_factory=list)


class AgingBucketsOut(BaseModel):
    """FIFO overdue aging buckets in INR for a customer's unpaid credits."""

    days_0_7: float = 0.0
    days_8_30: float = 0.0
    days_30_plus: float = 0.0
    oldest_days: int = 0


class CustomerLedgerOut(BaseModel):
    """Customer summary with running balance and transaction history."""

    id: int
    name: str
    balance: float
    total_credit: float
    total_paid: float
    transaction_count: int
    updated_at: str
    whatsapp_url: str = ""
    upi_url: str = ""
    credit_limit: float | None = None
    near_limit: bool = False
    over_limit: bool = False
    aging: AgingBucketsOut = Field(default_factory=AgingBucketsOut)
    transactions: list[TransactionOut] = Field(default_factory=list)


class CustomerUpdate(BaseModel):
    """Patch payload for per-customer settings such as credit limit."""

    credit_limit: float | None = Field(
        default=None,
        ge=0.0,
        description="Per-customer credit limit in INR (null or 0 removes limit).",
    )


class CustomerPayRequest(BaseModel):
    """One-tap payment payload from the UPI QR modal (defaults to full pending balance)."""

    amount: float | None = Field(
        default=None,
        gt=0.0,
        description="Optional payment amount in INR; defaults to customer's full pending balance.",
    )


class RecoveryItemOut(BaseModel):
    """Prioritized overdue collection target for the 'Chase today' view."""

    customer_id: int
    name: str
    balance: float
    oldest_days: int
    priority_score: float
    aging: AgingBucketsOut
    whatsapp_reminder_url: str
    upi_url: str = ""


class RecoveryOut(BaseModel):
    """Prioritized overdue recovery response payload."""

    items: list[RecoveryItemOut]
    total_pending: float
    total_8_30: float
    total_30_plus: float


class DailySummaryOut(BaseModel):
    """Today's aggregate credit, payments, and total pending receivables."""

    date: str
    total_credit_today: float
    total_paid_today: float
    credit_count_today: int
    payment_count_today: int
    total_receivable: float
    customer_count: int


class DailySeriesPoint(BaseModel):
    """Single day credit vs payment point for weekly analytics chart."""

    date: str
    label: str
    credit: float
    paid: float


class WeeklySummaryOut(BaseModel):
    """7-day rolling (IST) credit, payment, daily breakdown, and pending balance."""

    start_date: str
    end_date: str
    total_credit_week: float
    total_paid_week: float
    credit_count_week: int
    payment_count_week: int
    total_receivable: float
    customer_count: int
    daily_series: list[DailySeriesPoint] = Field(default_factory=list)


class DashboardOut(BaseModel):
    """Unified dashboard metrics: today's KPIs, 7-day series, and top debtors."""

    today: DailySummaryOut
    daily_series: list[DailySeriesPoint] = Field(default_factory=list)
    top_debtors: list[dict[str, object]] = Field(default_factory=list)


class TransactionAmountUpdate(BaseModel):
    """Inline amount edit payload for fixing a misheard transaction figure."""

    total_amount: float = Field(gt=0, description="Corrected transaction amount in INR.")


class LedgerSummaryOut(BaseModel):
    """Complete ledger dashboard payload."""

    customers: list[CustomerLedgerOut]
    total_receivable: float
    customer_count: int


class StatusOut(BaseModel):
    """Backend health and Gemini API key readiness status."""

    status: Literal["ready", "key not set"]
    api_key_configured: bool
    model: str
    shop_upi_id: str = "zabaani.shop@upi"
    shop_name: str = "Sharma Kirana Store"
    demo_mode: bool = False
    handsfree: bool = False
    pin_required: bool = False
    pin_authenticated: bool = True


class PinAuthRequest(BaseModel):
    """Shopkeeper PIN unlock payload."""

    pin: str = Field(min_length=1, max_length=64)


class ImportedEntry(BaseModel):
    """Optional itemized line parsed from a handwritten khata register photo."""

    description: str = "Opening balance"
    amount: float = Field(default=0.0, ge=0.0)
    entry_type: Literal["credit", "payment"] = "credit"


class ImportedCustomer(BaseModel):
    """Single customer row extracted from a paper khata page."""

    name: str
    balance: float = Field(default=0.0, ge=0.0)
    entries: list[ImportedEntry] = Field(default_factory=list)


class ImportExtraction(BaseModel):
    """Structured Gemini vision output for photo-to-khata import."""

    customers: list[ImportedCustomer] = Field(default_factory=list)
    notes: str = ""


class ImportCommitRequest(BaseModel):
    """Confirmed customer rows submitted from the editable preview table."""

    customers: list[ImportedCustomer] = Field(min_length=1)


class ImportPhotoResponse(BaseModel):
    """Preview payload returned by POST /api/import/photo (nothing written yet)."""

    ok: bool
    status: Literal["preview", "key_not_set", "error"]
    message: str = ""
    api_key_configured: bool = False
    demo_mode: bool = False
    customers: list[ImportedCustomer] = Field(default_factory=list)
    notes: str = ""


class AskRequest(BaseModel):
    """Natural-language question about the khata ledger."""

    question: str = Field(min_length=1, max_length=500)


class AskLedgerResponse(BaseModel):
    """Grounded natural-language answer from allow-listed read-only ledger queries."""

    ok: bool
    status: Literal["success", "key_not_set", "error"]
    message: str = ""
    api_key_configured: bool = False
    demo_mode: bool = False
    question: str = ""
    function_name: str = ""
    data: object | None = None
    spoken_reply: str = ""
    tts_locale: str = "hi-IN"


class ChatHistoryTurn(BaseModel):
    """Single recent conversation turn sent for multi-turn voice/chat context."""

    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=1500)


class TextVoiceRequest(BaseModel):
    """Text phrase payload for testing example phrases, typed questions, or follow-ups."""

    text: str = Field(min_length=1, max_length=500)
    confirm_new: bool = False
    history: list[ChatHistoryTurn] = Field(default_factory=list)

    @field_validator("history", mode="after")
    @classmethod
    def _cap_history(cls, value: list[ChatHistoryTurn]) -> list[ChatHistoryTurn]:
        return value[-6:]


class TtsRequest(BaseModel):
    """Server-side Gemini TTS fallback synthesis request."""

    text: str = Field(min_length=1, max_length=1200)
    locale: str = Field(default="en-IN", max_length=24)

    @field_validator("locale", mode="before")
    @classmethod
    def _validate_locale(cls, value: object) -> str:
        return normalize_tts_locale(value, fallback="en-IN")


class VoiceProcessResponse(BaseModel):
    """Unified response returned by voice and phrase processing endpoints."""

    ok: bool
    status: Literal["success", "key_not_set", "needs_clarification", "error"]
    message: str
    api_key_configured: bool
    transcript: str = ""
    detected_language: str = "hinglish"
    tts_locale: str = "hi-IN"
    intent: str = "unknown"
    customer_name: str = ""
    items: list[ExtractedItem] = Field(default_factory=list)
    total_amount: float = 0.0
    spoken_reply: str = ""
    customer: CustomerLedgerOut | None = None
    transaction: TransactionOut | None = None
    whatsapp_url: str = ""
    upi_url: str = ""
    shop_upi_id: str = ""
    shop_name: str = ""
    daily_summary: DailySummaryOut | None = None
    weekly_summary: WeeklySummaryOut | None = None
    suggestions: list[str] = Field(default_factory=list)
    can_confirm_new: bool = False
    limit_warning: str = ""
    demo_mode: bool = False
    total_receivable: float = 0.0
