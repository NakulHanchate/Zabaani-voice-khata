"""Pydantic models for Gemini extraction, ledger records, and API responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ExtractedItem(BaseModel):
    """Single line item parsed from a shopkeeper's voice note."""

    name: str = Field(description="Item name, e.g. 'aata', 'tel', 'chawal'.")
    quantity: str = Field(default="1", description="Quantity and unit, e.g. '2 kilo', '1 liter'.")
    price: float = Field(default=0.0, ge=0.0, description="Item total price in INR.")


class VoiceExtraction(BaseModel):
    """Structured output returned by Gemini 2.5 Flash for a shopkeeper utterance."""

    transcript: str = Field(
        default="",
        description="Accurate verbatim transcript preserving Hindi, Hinglish, Kannada, or English.",
    )
    detected_language: Literal["hi", "hinglish", "kn", "en"] = Field(
        default="hinglish",
        description="Primary language or code-mix spoken.",
    )
    tts_locale: Literal["hi-IN", "kn-IN", "en-IN"] = Field(
        default="hi-IN",
        description="Best BCP-47 locale for browser speechSynthesis confirmation.",
    )
    intent: Literal["add_credit", "record_payment", "check_balance", "unknown"] = Field(
        default="unknown",
        description="Shopkeeper action intent.",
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
        description="Short natural 1-sentence confirmation in the user's spoken language.",
    )


class TransactionItemOut(BaseModel):
    """Persisted item attached to a ledger transaction."""

    id: int
    name: str
    quantity: str
    price: float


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
    transactions: list[TransactionOut] = Field(default_factory=list)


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


class TextVoiceRequest(BaseModel):
    """Text phrase payload for testing example phrases or typed fallback."""

    text: str = Field(min_length=1, max_length=500)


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
    total_receivable: float = 0.0
