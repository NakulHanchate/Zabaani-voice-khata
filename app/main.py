"""FastAPI application entrypoint for Zabaani Digital Khata."""

from __future__ import annotations

import hashlib
import hmac
import inspect
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, Form, Header, HTTPException, Request, Response, UploadFile
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from google.genai import errors as genai_errors

from app.config import (
    MAX_AUDIO_BYTES,
    MAX_IMAGE_BYTES,
    get_gemini_model,
    get_session_secret,
    get_shop_name,
    get_shop_pin,
    get_shop_upi_id,
    is_api_key_configured,
    is_demo_mode,
    is_handsfree_enabled,
    is_pin_enabled,
)
from app.db import (
    clean_display_name,
    delete_customer,
    delete_transaction,
    export_ledger_csv,
    export_sqlite_backup_bytes,
    fill_remembered_item_prices,
    find_customer_by_name,
    find_similar_customers,
    get_customer_by_id,
    get_daily_summary,
    get_latest_transaction_id,
    get_ledger_summary,
    get_recovery_list,
    get_total_receivable,
    get_weekly_summary,
    init_db,
    paise_to_rupees,
    query_top_debtors,
    record_credit_entry,
    record_payment_entry,
    rupees_to_paise,
    update_customer_credit_limit,
    update_transaction_amount,
)
from app.gemini_service import (
    _match_demo_audio_fixture,
    _match_demo_text_fixture,
    answer_ledger_question,
    extract_from_audio,
    extract_from_text,
    extract_import_from_photo,
    synthesize_speech_wav,
)
from app.models import (
    AskLedgerResponse,
    AskRequest,
    ChatHistoryTurn,
    CustomerLedgerOut,
    CustomerPayRequest,
    CustomerUpdate,
    DailySummaryOut,
    DashboardOut,
    ExtractedItem,
    ImportCommitRequest,
    ImportPhotoResponse,
    LedgerSummaryOut,
    PinAuthRequest,
    RecoveryOut,
    StatusOut,
    TextVoiceRequest,
    TransactionAmountUpdate,
    TtsRequest,
    VoiceExtraction,
    VoiceProcessResponse,
    WeeklySummaryOut,
)
from app.statements import build_customer_statement_pdf
from app.whatsapp import build_upi_payment_url, build_whatsapp_bill_url, format_inr

logger = logging.getLogger("zabaani")

BASE_DIR = Path(__file__).resolve().parent.parent
STATIC_DIR = BASE_DIR / "static"

_PIN_COOKIE_NAME = "zabaani_session"
_PIN_COOKIE_TTL_SECONDS = 12 * 60 * 60
_RUNTIME_COOKIE_KEY = secrets.token_bytes(32)
_AUTH_MAX_ATTEMPTS = 5
_AUTH_WINDOW_SECONDS = 60.0
_auth_failures: dict[str, list[float]] = {}
_PIN_PUBLIC_API_PATHS = {"/api/status", "/api/auth", "/api/auth/logout"}


def _signing_key() -> bytes:
    """Derive signing key bound to runtime secret + SHOP_PIN so PIN changes invalidate old cookies."""
    pin = get_shop_pin().encode("utf-8")
    configured = get_session_secret().encode("utf-8")
    base = configured if configured else _RUNTIME_COOKIE_KEY
    return hmac.new(base, pin, hashlib.sha256).digest()


def _create_session_token() -> str:
    exp = int(time.time()) + _PIN_COOKIE_TTL_SECONDS
    nonce = secrets.token_hex(12)
    payload = f"{exp}.{nonce}"
    sig = hmac.new(_signing_key(), payload.encode("ascii"), hashlib.sha256).hexdigest()
    return f"{payload}.{sig}"


def _verify_session_token(token: str | None) -> bool:
    if not token or token.count(".") != 2:
        return False
    exp_s, nonce, sig = token.split(".", 2)
    if not exp_s.isdigit() or not nonce or not sig:
        return False
    if int(exp_s) < int(time.time()):
        return False
    expected_sig = hmac.new(
        _signing_key(), f"{exp_s}.{nonce}".encode("ascii"), hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(sig, expected_sig)


def _is_request_authenticated(request: Request) -> bool:
    if not is_pin_enabled():
        return True
    return _verify_session_token(request.cookies.get(_PIN_COOKIE_NAME))


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _prune_auth_failures(ip: str, now: float) -> list[float]:
    recent = [ts for ts in _auth_failures.get(ip, []) if now - ts < _AUTH_WINDOW_SECONDS]
    if recent:
        _auth_failures[ip] = recent
    else:
        _auth_failures.pop(ip, None)
    return recent


@asynccontextmanager
async def lifespan(_app: FastAPI):
    """Initialize SQLite schema and sample data cleanly even without an API key."""
    init_db()
    yield


app = FastAPI(
    title="Zabaani — Voice-First Digital Khata",
    description="Voice-first digital udhaar ledger and WhatsApp bill generator for Indian small merchants.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next) -> Response:
    """Enforce optional SHOP_PIN session auth on /api/* and attach baseline security headers."""
    path = request.url.path
    if (
        is_pin_enabled()
        and path.startswith("/api/")
        and path not in _PIN_PUBLIC_API_PATHS
        and not _is_request_authenticated(request)
    ):
        response: Response = JSONResponse(
            status_code=401,
            content={"detail": "Shop PIN required"},
        )
    else:
        response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "DENY")
    return response


if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


_BALANCE_TEMPLATES = {
    "en": (
        "{name}'s total pending balance is {bal}.",
        "{name}'s account is clear with ₹0 balance.",
        "{name} has an advance credit of {bal}.",
    ),
    "kn": (
        "{name} avara ottu baki {bal} ide.",
        "{name} avara hisab clear aagide, baki ₹0 ide.",
        "{name} avara advance jama {bal} ide.",
    ),
    "ta": (
        "{name} avargalukku motha baki {bal} ullathu.",
        "{name} kanakku clear aagivittathu, baki ₹0.",
        "{name} advance varavu {bal} ullathu.",
    ),
    "te": (
        "{name} gari motham baki {bal} undi.",
        "{name} khata clear ayindi, baki ₹0.",
        "{name} advance jama {bal} undi.",
    ),
    "mr": (
        "{name} yanche ekun baki {bal} aahe.",
        "{name} yanche khate clear aahe, baki ₹0.",
        "{name} yancha advance jama {bal} aahe.",
    ),
    "bn": (
        "{name}-er mot baki {bal} ache.",
        "{name}-er hisab clear, baki ₹0.",
        "{name}-er advance joma {bal} ache.",
    ),
    "default": (
        "{name} ka kul baaki {bal} hai.",
        "{name} ka hisaab clear hai, baaki ₹0 hai.",
        "{name} ka {bal} advance jama hai.",
    ),
}

_BALANCE_SUFFIX_TEMPLATES = {
    "en": ("Updated balance: {bal}.", "Advance balance: {bal}."),
    "kn": ("Hosa baki: {bal}.", "Advance jama: {bal}."),
    "ta": ("Pudhiya baki: {bal}.", "Advance varavu: {bal}."),
    "te": ("Kotha baki: {bal}.", "Advance jama: {bal}."),
    "mr": ("Navin baki: {bal}.", "Advance jama: {bal}."),
    "bn": ("Notun baki: {bal}.", "Advance joma: {bal}."),
    "default": ("Naya baaki: {bal}.", "Advance jama: {bal}."),
}

_DAILY_SUMMARY_TEMPLATES = {
    "en": "Today's summary: {credit} credit given, {paid} payments received. Total pending receivables: {rec}.",
    "kn": "Ivattina hisab: {credit} udri, {paid} jama aagide. Ottu baki: {rec} ide.",
    "ta": "Indraiya kanakku: {credit} kadan, {paid} varavu. Motha baki {rec}.",
    "te": "Eeroju hisab: {credit} udhaar, {paid} jama. Motham baki {rec}.",
    "mr": "Aajcha hisheb: {credit} udhaar, {paid} jama. Ekun baki {rec}.",
    "bn": "Ajker hisab: {credit} baki, {paid} joma. Mot baki {rec}.",
    "default": "Aaj ka hisaab: {credit} udhaar likha gaya aur {paid} jama hua. Kul baaki udhaar {rec} hai.",
}

_WEEKLY_SUMMARY_TEMPLATES = {
    "en": "This week's 7-day summary: {credit} credit given, {paid} jama received. Total pending receivables: {rec}.",
    "kn": "Ee vaarada hisab: {credit} udri, {paid} jama aagide. Ottu baki: {rec} ide.",
    "ta": "Indha vaara kanakku: {credit} kadan, {paid} varavu. Motha baki {rec}.",
    "te": "Ee vaaram hisab: {credit} udhaar, {paid} jama. Motham baki {rec}.",
    "mr": "Hya athavadyacha hisheb: {credit} udhaar, {paid} jama. Ekun baki {rec}.",
    "bn": "Ei soptaher hisab: {credit} baki, {paid} joma. Mot baki {rec}.",
    "default": "Is hafte ka hisaab: {credit} udhaar diya gaya aur {paid} jama hua. Kul baaki pending {rec} hai.",
}


def _format_balance_reply(customer_name: str, balance: float, detected_language: str) -> str:
    """Build a natural spoken confirmation containing the exact SQLite balance."""
    bal_str = format_inr(abs(balance))
    pos_tpl, zero_tpl, adv_tpl = _BALANCE_TEMPLATES.get(
        detected_language, _BALANCE_TEMPLATES["default"]
    )
    if balance > 0:
        return pos_tpl.format(name=customer_name, bal=bal_str)
    if balance == 0:
        return zero_tpl.format(name=customer_name, bal=bal_str)
    return adv_tpl.format(name=customer_name, bal=bal_str)


def _append_balance_note(base_reply: str, balance: float, detected_language: str) -> str:
    """Append the exact updated SQLite balance to credit/payment confirmations."""
    clean_base = base_reply.strip()
    bal_str = format_inr(abs(balance))
    bal_tpl, adv_tpl = _BALANCE_SUFFIX_TEMPLATES.get(
        detected_language, _BALANCE_SUFFIX_TEMPLATES["default"]
    )
    suffix = (bal_tpl if balance >= 0 else adv_tpl).format(bal=bal_str)
    if not clean_base:
        return suffix
    return f"{clean_base} {suffix}"


def _key_not_set_response() -> VoiceProcessResponse:
    """Return a clean, non-crashing response when GEMINI_API_KEY is unset/placeholder."""
    return VoiceProcessResponse(
        ok=False,
        status="key_not_set",
        message="key not set",
        api_key_configured=False,
        spoken_reply="Gemini API key not set. Add GEMINI_API_KEY in your .env file to process voice commands.",
        total_receivable=get_total_receivable(),
    )


def _format_daily_summary_reply(summary: DailySummaryOut, detected_language: str) -> str:
    """Build a concise spoken summary of today's udhaar, payments, and pending balance."""
    credit_str = format_inr(summary.total_credit_today)
    paid_str = format_inr(summary.total_paid_today)
    rec_str = format_inr(summary.total_receivable)
    tpl = _DAILY_SUMMARY_TEMPLATES.get(
        detected_language, _DAILY_SUMMARY_TEMPLATES["default"]
    )
    return tpl.format(credit=credit_str, paid=paid_str, rec=rec_str)


def _format_weekly_summary_reply(summary: WeeklySummaryOut, detected_language: str) -> str:
    """Build a spoken 7-day summary covering credit, jama, and pending receivables."""
    credit_str = format_inr(summary.total_credit_week)
    paid_str = format_inr(summary.total_paid_week)
    rec_str = format_inr(summary.total_receivable)
    tpl = _WEEKLY_SUMMARY_TEMPLATES.get(
        detected_language, _WEEKLY_SUMMARY_TEMPLATES["default"]
    )
    return tpl.format(credit=credit_str, paid=paid_str, rec=rec_str)


def _clarify_unknown_customer(
    *,
    extraction: VoiceExtraction,
    customer_name: str,
    suggestions: list[str],
    can_confirm_new: bool = False,
    items: list[ExtractedItem] | None = None,
    total_amount: float = 0.0,
) -> VoiceProcessResponse:
    """Build a clarification response with optional fuzzy-match suggestions without creating a customer."""
    lang = extraction.detected_language
    if suggestions:
        top_names = ", ".join(suggestions[:3])
        if lang == "en":
            msg = f"No exact match for {customer_name}. Did you mean {top_names}?"
        elif lang == "kn":
            msg = f"{customer_name} khata sigalilla. Nivu {top_names} helidira?"
        else:
            msg = f"{customer_name} ka exact khata nahi mila. Kya aapka matlab {top_names} hai?"
    elif extraction.intent == "add_credit":
        msg = (
            f"Confirm creating a new khata account for {customer_name}?"
            if lang == "en"
            else f"Kya {customer_name} ka naya khata kholna hai?"
        )
    elif lang == "en":
        msg = f"No khata account found for {customer_name} yet."
    elif lang == "kn":
        msg = f"{customer_name} avara khata innu illa."
    else:
        msg = f"{customer_name} ka koi khata abhi nahi mila."

    return VoiceProcessResponse(
        ok=False,
        status="needs_clarification",
        message=msg,
        api_key_configured=True,
        transcript=extraction.transcript,
        detected_language=lang,
        tts_locale=extraction.tts_locale,
        intent=extraction.intent,
        customer_name=customer_name,
        items=items or [],
        total_amount=round(total_amount, 2),
        spoken_reply=msg,
        suggestions=suggestions,
        can_confirm_new=can_confirm_new,
        total_receivable=get_total_receivable(),
    )


def _apply_extraction(
    extraction: VoiceExtraction,
    confirm_new: bool = False,
    *,
    api_key_configured: bool = True,
    demo_mode: bool = False,
) -> VoiceProcessResponse:
    """Execute the extracted khata intent against SQLite and build the API response."""
    response = _apply_extraction_core(extraction, confirm_new=confirm_new)
    response.api_key_configured = api_key_configured
    response.demo_mode = demo_mode
    return response


def _apply_extraction_core(extraction: VoiceExtraction, confirm_new: bool = False) -> VoiceProcessResponse:
    """Execute core intent routing against SQLite."""
    lang = extraction.detected_language
    locale = extraction.tts_locale
    customer_name = clean_display_name(extraction.customer_name)
    shop_upi_id = get_shop_upi_id()
    shop_name = get_shop_name()

    if extraction.intent == "chat":
        reply = (extraction.spoken_reply or "").strip() or (
            "I am here to help with your khata and shop questions. Please ask anything."
            if lang.lower().startswith("en")
            else "Main aapke khata aur dukaan se jude kisi bhi sawaal mein madad ke liye taiyaar hoon."
        )
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="chat",
            spoken_reply=reply,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            total_receivable=get_total_receivable(),
        )

    if extraction.intent == "daily_summary":
        summary = get_daily_summary()
        reply = _format_daily_summary_reply(summary, lang)
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="daily_summary",
            total_amount=summary.total_receivable,
            spoken_reply=reply,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            daily_summary=summary,
            total_receivable=summary.total_receivable,
        )

    if extraction.intent == "weekly_summary":
        weekly = get_weekly_summary()
        reply = _format_weekly_summary_reply(weekly, lang)
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="weekly_summary",
            total_amount=weekly.total_receivable,
            spoken_reply=reply,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            weekly_summary=weekly,
            total_receivable=weekly.total_receivable,
        )

    if extraction.intent == "correct_last":
        if extraction.total_amount <= 0:
            msg = (
                "Please mention the corrected rupee amount."
                if lang == "en"
                else "Theek ki gayi rakam batayein."
            )
            return VoiceProcessResponse(
                ok=False,
                status="needs_clarification",
                message=msg,
                api_key_configured=True,
                transcript=extraction.transcript,
                detected_language=lang,
                tts_locale=locale,
                intent="correct_last",
                customer_name=customer_name,
                spoken_reply=msg,
                total_receivable=get_total_receivable(),
            )

        latest_tx_id = get_latest_transaction_id(customer_name)
        if latest_tx_id is None:
            msg = (
                "No recent transaction found to update."
                if lang == "en"
                else "Theek karne ke liye koi pichhli entry nahi mili."
            )
            return VoiceProcessResponse(
                ok=False,
                status="needs_clarification",
                message=msg,
                api_key_configured=True,
                transcript=extraction.transcript,
                detected_language=lang,
                tts_locale=locale,
                intent="correct_last",
                customer_name=customer_name,
                spoken_reply=msg,
                total_receivable=get_total_receivable(),
            )

        customer, tx, total_receivable = update_transaction_amount(
            transaction_id=latest_tx_id,
            new_amount=extraction.total_amount,
        )
        base_reply = extraction.spoken_reply.strip() or (
            f"Updated {customer.name}'s last entry to {format_inr(tx.total_amount)}."
            if lang == "en"
            else f"{customer.name} ki pichhli entry {format_inr(tx.total_amount)} kar di gayi."
        )
        reply = _append_balance_note(base_reply, customer.balance, lang)
        whatsapp_url = build_whatsapp_bill_url(
            customer_name=customer.name,
            balance=customer.balance,
            transactions=customer.transactions,
            latest_tx=tx,
        )
        upi_url = build_upi_payment_url(customer.balance)
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="correct_last",
            customer_name=customer.name,
            total_amount=tx.total_amount,
            spoken_reply=reply,
            customer=customer,
            transaction=tx,
            whatsapp_url=whatsapp_url,
            upi_url=upi_url,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            total_receivable=total_receivable,
        )

    if extraction.intent == "unknown" or not customer_name:
        fallback = extraction.spoken_reply.strip() or (
            "Maaf kijiye, grahak ka naam aur rakam saaf nahi sunai di. Kripya phir se bolein."
            if lang != "en"
            else "Sorry, I could not catch the customer name and amount. Please try again."
        )
        return VoiceProcessResponse(
            ok=False,
            status="needs_clarification",
            message=fallback,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent=extraction.intent,
            customer_name=customer_name,
            items=extraction.items,
            total_amount=round(extraction.total_amount, 2),
            spoken_reply=fallback,
            total_receivable=get_total_receivable(),
        )

    if extraction.intent == "check_balance":
        customer = find_customer_by_name(customer_name)
        if customer is None:
            similar = [c.name for c in find_similar_customers(customer_name, threshold=0.8)]
            return _clarify_unknown_customer(
                extraction=extraction,
                customer_name=customer_name,
                suggestions=similar,
            )

        reply = _format_balance_reply(customer.name, customer.balance, lang)
        extracted_reply = (extraction.spoken_reply or "").strip()
        if extracted_reply and format_inr(customer.balance) in extracted_reply and len(extracted_reply) > len(reply):
            reply = extracted_reply
        whatsapp_url = build_whatsapp_bill_url(
            customer_name=customer.name,
            balance=customer.balance,
            transactions=customer.transactions,
        )
        upi_url = build_upi_payment_url(customer.balance)
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="check_balance",
            customer_name=customer.name,
            total_amount=customer.balance,
            spoken_reply=reply,
            customer=customer,
            whatsapp_url=whatsapp_url,
            upi_url=upi_url,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            total_receivable=get_total_receivable(),
        )

    if extraction.intent == "add_credit":
        resolved_items = fill_remembered_item_prices(extraction.items)
        items_sum_paise = sum(max(rupees_to_paise(i.price), 0) for i in resolved_items)
        total_paise = rupees_to_paise(extraction.total_amount) if extraction.total_amount > 0 else items_sum_paise
        total_amount = paise_to_rupees(total_paise)
        if total_paise <= 0:
            msg = (
                f"Please mention the rupee amount for {customer_name}'s credit entry."
                if lang == "en"
                else f"{customer_name} ke udhaar ki rakam batayein."
            )
            return VoiceProcessResponse(
                ok=False,
                status="needs_clarification",
                message=msg,
                api_key_configured=True,
                transcript=extraction.transcript,
                detected_language=lang,
                tts_locale=locale,
                intent="add_credit",
                customer_name=customer_name,
                items=resolved_items,
                spoken_reply=msg,
                total_receivable=get_total_receivable(),
            )

        if not confirm_new and find_customer_by_name(customer_name) is None:
            similar = [c.name for c in find_similar_customers(customer_name, threshold=0.8)]
            if similar:
                return _clarify_unknown_customer(
                    extraction=extraction,
                    customer_name=customer_name,
                    suggestions=similar,
                    can_confirm_new=True,
                    items=resolved_items,
                    total_amount=total_amount,
                )

        customer, tx, total_receivable = record_credit_entry(
            customer_name=customer_name,
            items=resolved_items,
            total_amount=total_amount,
            transcript=extraction.transcript,
            language=lang,
            spoken_reply=extraction.spoken_reply,
        )
        reply = _append_balance_note(extraction.spoken_reply, customer.balance, lang)
        limit_warning = ""
        if customer.credit_limit is not None and customer.credit_limit > 0 and customer.balance > customer.credit_limit:
            bal_str = format_inr(customer.balance)
            limit_str = format_inr(customer.credit_limit)
            if lang == "en":
                limit_warning = f"Credit limit exceeded: {customer.name} ({bal_str} > {limit_str} limit)."
                reply = f"{reply} Warning: {customer.name} has crossed their {limit_str} credit limit."
            else:
                limit_warning = f"Credit limit exceeded: {customer.name} ({bal_str} > {limit_str} limit)."
                reply = f"{reply} Savdhaan: {customer.name} ki udhaar limit {limit_str} paar ho gayi hai."
        whatsapp_url = build_whatsapp_bill_url(
            customer_name=customer.name,
            balance=customer.balance,
            transactions=customer.transactions,
            latest_tx=tx,
        )
        upi_url = build_upi_payment_url(customer.balance)
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="add_credit",
            customer_name=customer.name,
            items=resolved_items,
            total_amount=tx.total_amount,
            spoken_reply=reply,
            customer=customer,
            transaction=tx,
            whatsapp_url=whatsapp_url,
            upi_url=upi_url,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            limit_warning=limit_warning,
            total_receivable=total_receivable,
        )

    if extraction.intent == "record_payment":
        if extraction.total_amount <= 0:
            msg = (
                f"Please mention the rupee amount received from {customer_name}."
                if lang == "en"
                else f"{customer_name} ne kitne rupaye jama kiye, kripya batayein."
            )
            return VoiceProcessResponse(
                ok=False,
                status="needs_clarification",
                message=msg,
                api_key_configured=True,
                transcript=extraction.transcript,
                detected_language=lang,
                tts_locale=locale,
                intent="record_payment",
                customer_name=customer_name,
                spoken_reply=msg,
                total_receivable=get_total_receivable(),
            )

        if find_customer_by_name(customer_name) is None:
            similar = [c.name for c in find_similar_customers(customer_name, threshold=0.8)]
            return _clarify_unknown_customer(
                extraction=extraction,
                customer_name=customer_name,
                suggestions=similar,
                total_amount=extraction.total_amount,
            )

        customer, tx, total_receivable = record_payment_entry(
            customer_name=customer_name,
            amount=extraction.total_amount,
            transcript=extraction.transcript,
            language=lang,
            spoken_reply=extraction.spoken_reply,
        )
        reply = _append_balance_note(extraction.spoken_reply, customer.balance, lang)
        whatsapp_url = build_whatsapp_bill_url(
            customer_name=customer.name,
            balance=customer.balance,
            transactions=customer.transactions,
            latest_tx=tx,
        )
        upi_url = build_upi_payment_url(customer.balance)
        return VoiceProcessResponse(
            ok=True,
            status="success",
            message=reply,
            api_key_configured=True,
            transcript=extraction.transcript,
            detected_language=lang,
            tts_locale=locale,
            intent="record_payment",
            customer_name=customer.name,
            total_amount=tx.total_amount,
            spoken_reply=reply,
            customer=customer,
            transaction=tx,
            whatsapp_url=whatsapp_url,
            upi_url=upi_url,
            shop_upi_id=shop_upi_id,
            shop_name=shop_name,
            total_receivable=total_receivable,
        )

    return VoiceProcessResponse(
        ok=False,
        status="needs_clarification",
        message="Could not determine action. Please try speaking again.",
        api_key_configured=True,
        transcript=extraction.transcript,
        total_receivable=get_total_receivable(),
    )


@app.get("/", include_in_schema=False)
async def serve_index() -> FileResponse:
    """Serve the single-page mobile-first Zabaani frontend."""
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="Frontend bundle not found")
    return FileResponse(index_path)


_FAVICON_SVG = (
    "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64' fill='none'>"
    "<rect width='64' height='64' rx='14' fill='#C2410C'/>"
    "<path d='M15 16.5h19.5l-2 4.2h-5.3c1.2 1.1 2 2.6 2.2 4.3H32.5l-2 4.1h-3c-.6 4.4-4 7.7-9.1 8.4l10.2 11.2h-6.4L13 37.5v-4h4.4c3.4 0 5.4-1.6 5.9-4.4H13.5l2-4.1h7.6c-.4-2.4-2.2-4.3-5.6-4.3H13.5l1.5-4.2Z' fill='#FFFFFF'/>"
    "<rect x='33.5' y='30.5' width='3.6' height='8' rx='1.8' fill='#FFFFFF'/>"
    "<rect x='39.5' y='23.5' width='3.6' height='19' rx='1.8' fill='#FFFFFF'/>"
    "<rect x='45.5' y='16' width='3.6' height='31' rx='1.8' fill='#FFFFFF'/>"
    "<rect x='51.5' y='22' width='3.6' height='20' rx='1.8' fill='#FFFFFF'/>"
    "</svg>"
)


@app.get("/favicon.ico", include_in_schema=False)
@app.get("/apple-touch-icon.png", include_in_schema=False)
@app.get("/apple-touch-icon-precomposed.png", include_in_schema=False)
async def serve_browser_icon() -> Response:
    """Serve lightweight SVG app icon so browsers do not log 404 icon requests."""
    return Response(content=_FAVICON_SVG, media_type="image/svg+xml")


@app.get("/manifest.json", include_in_schema=False)
@app.get("/manifest.webmanifest", include_in_schema=False)
async def serve_manifest() -> FileResponse:
    """Serve the Web App Manifest cleanly from root scope."""
    manifest_json = STATIC_DIR / "manifest.json"
    target = manifest_json if manifest_json.is_file() else (STATIC_DIR / "manifest.webmanifest")
    return FileResponse(
        target,
        media_type="application/manifest+json",
    )


@app.get("/sw.js", include_in_schema=False)
async def serve_service_worker() -> FileResponse:
    """Serve the PWA Service Worker at root scope."""
    return FileResponse(
        STATIC_DIR / "sw.js",
        media_type="application/javascript",
        headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
    )


@app.get("/health")
async def health_check(
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> dict[str, object]:
    """Liveness and configuration health endpoint."""
    configured = is_api_key_configured(x_gemini_api_key)
    return {
        "status": "ok",
        "api_key_configured": configured,
        "key_status": "ready" if configured else "key not set",
        "demo_mode": is_demo_mode(),
    }


@app.get("/api/status", response_model=StatusOut)
async def get_status(
    request: Request,
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> StatusOut:
    """Return Gemini API key readiness status, PIN lock state, and shop UPI details."""
    configured = is_api_key_configured(x_gemini_api_key)
    pin_req = is_pin_enabled()
    return StatusOut(
        status="ready" if configured else "key not set",
        api_key_configured=configured,
        model=get_gemini_model(),
        shop_upi_id=get_shop_upi_id(),
        shop_name=get_shop_name(),
        demo_mode=is_demo_mode(),
        handsfree=is_handsfree_enabled(),
        pin_required=pin_req,
        pin_authenticated=(not pin_req) or _is_request_authenticated(request),
    )


@app.post("/api/auth")
async def authenticate_shop_pin(
    payload: PinAuthRequest,
    request: Request,
    response: Response,
) -> dict[str, object]:
    """Verify SHOP_PIN (with per-IP rate limiting) and issue a signed HTTP-only session cookie."""
    if not is_pin_enabled():
        return {"ok": True, "pin_required": False, "authenticated": True}

    ip = _client_ip(request)
    now = time.monotonic()
    recent = _prune_auth_failures(ip, now)
    if len(recent) >= _AUTH_MAX_ATTEMPTS:
        retry_after = max(1, int(_AUTH_WINDOW_SECONDS - (now - recent[0])))
        raise HTTPException(
            status_code=429,
            detail=f"Too many incorrect PIN attempts. Try again in {retry_after}s.",
            headers={"Retry-After": str(retry_after)},
        )

    expected_pin = get_shop_pin()
    submitted_pin = payload.pin.strip()
    if not hmac.compare_digest(submitted_pin, expected_pin):
        if len(_auth_failures) > 1000:
            _auth_failures.clear()
        recent.append(now)
        _auth_failures[ip] = recent
        raise HTTPException(status_code=401, detail="Incorrect Shop PIN.")

    _auth_failures.pop(ip, None)
    response.set_cookie(
        key=_PIN_COOKIE_NAME,
        value=_create_session_token(),
        max_age=_PIN_COOKIE_TTL_SECONDS,
        httponly=True,
        samesite="lax",
        secure=(request.url.scheme == "https"),
        path="/",
    )
    return {"ok": True, "pin_required": True, "authenticated": True}


@app.post("/api/auth/logout")
async def logout_shop_pin(response: Response) -> dict[str, object]:
    """Clear the signed Shop PIN cookie so the shopkeeper can lock the khata manually."""
    response.delete_cookie(key=_PIN_COOKIE_NAME, path="/", samesite="lax")
    return {"ok": True, "pin_required": is_pin_enabled(), "authenticated": not is_pin_enabled()}


@app.get("/api/summary/today", response_model=DailySummaryOut)
async def today_summary() -> DailySummaryOut:
    """Return today's aggregate credit, payments, and total receivables."""
    return get_daily_summary()


@app.get("/api/summary/week", response_model=WeeklySummaryOut)
async def weekly_summary() -> WeeklySummaryOut:
    """Return rolling 7-day credit, payments, daily series, and pending receivable total."""
    return get_weekly_summary()


@app.get("/api/dashboard", response_model=DashboardOut)
async def dashboard_overview() -> DashboardOut:
    """Return today's KPIs, 7-day credit/payment series, and top debtors."""
    return DashboardOut(
        today=get_daily_summary(),
        daily_series=get_weekly_summary().daily_series,
        top_debtors=query_top_debtors(limit=5),
    )


@app.get("/api/recovery", response_model=RecoveryOut)
async def recovery_list() -> RecoveryOut:
    """Return customers with pending udhaar sorted by overdue amount x days."""
    return get_recovery_list()


@app.get("/api/ledger", response_model=LedgerSummaryOut)
async def list_ledger(q: str = "") -> LedgerSummaryOut:
    """List all customers and total receivables, optionally filtered by query."""
    return get_ledger_summary(search=q)


@app.get("/api/customers/{customer_id}", response_model=CustomerLedgerOut)
async def get_customer(customer_id: int) -> CustomerLedgerOut:
    """Return one customer's full ledger history and WhatsApp link."""
    customer = get_customer_by_id(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    return customer


@app.get("/api/customers/{customer_id}/statement.pdf")
async def download_customer_statement_pdf(customer_id: int) -> Response:
    """Generate and stream an A4 PDF ledger statement for one customer."""
    customer = get_customer_by_id(customer_id)
    if customer is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    pdf_bytes = await run_in_threadpool(
        build_customer_statement_pdf,
        customer,
        get_shop_name(),
        get_shop_upi_id(),
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="zabaani-statement-{customer_id}.pdf"'},
    )


@app.get("/api/export.csv")
async def export_khata_csv() -> Response:
    """Download the full transaction ledger as UTF-8 CSV."""
    csv_body = await run_in_threadpool(export_ledger_csv)
    return Response(
        content=csv_body.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="zabaani-khata-export.csv"'},
    )


@app.get("/api/backup")
async def download_sqlite_backup() -> Response:
    """Download a consistent binary SQLite snapshot of the khata database."""
    db_bytes = await run_in_threadpool(export_sqlite_backup_bytes)
    return Response(
        content=db_bytes,
        media_type="application/x-sqlite3",
        headers={"Content-Disposition": 'attachment; filename="zabaani-backup.db"'},
    )


@app.patch("/api/customers/{customer_id}", response_model=CustomerLedgerOut)
async def patch_customer_limit(customer_id: int, payload: CustomerUpdate) -> CustomerLedgerOut:
    """Update a customer's optional credit limit (null or 0 removes the limit)."""
    try:
        return update_customer_credit_limit(customer_id, payload.credit_limit)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@app.post("/api/customers/{customer_id}/pay")
async def mark_customer_paid(
    customer_id: int,
    payload: CustomerPayRequest | None = None,
) -> dict[str, object]:
    """One-tap Mark as Paid endpoint used by the UPI QR modal (defaults to full pending balance)."""
    existing = get_customer_by_id(customer_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Customer not found")
    pay_amount = payload.amount if (payload and payload.amount is not None) else existing.balance
    if pay_amount <= 0:
        raise HTTPException(status_code=400, detail="Customer has no pending balance to mark as paid.")
    customer, tx, total_receivable = record_payment_entry(
        customer_name=existing.name,
        amount=pay_amount,
        transcript=f"UPI QR Mark as Paid ({format_inr(pay_amount)})",
        language="en",
        spoken_reply=f"Marked {format_inr(pay_amount)} as paid for {existing.name}.",
    )
    return {
        "ok": True,
        "customer": customer,
        "transaction": tx,
        "total_receivable": total_receivable,
        "message": f"Recorded {format_inr(pay_amount)} payment for {customer.name}.",
    }


@app.patch("/api/transactions/{transaction_id}")
async def edit_transaction_amount(
    transaction_id: int,
    payload: TransactionAmountUpdate,
) -> dict[str, object]:
    """Update a transaction amount inline to fix a misheard figure."""
    try:
        customer, tx, total_receivable = update_transaction_amount(
            transaction_id=transaction_id,
            new_amount=payload.total_amount,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {
        "ok": True,
        "transaction": tx,
        "customer": customer,
        "total_receivable": total_receivable,
        "whatsapp_url": customer.whatsapp_url,
        "upi_url": customer.upi_url,
        "shop_upi_id": get_shop_upi_id(),
        "shop_name": get_shop_name(),
    }


@app.delete("/api/transactions/{transaction_id}")
async def remove_transaction(transaction_id: int) -> dict[str, object]:
    """Undo/delete a transaction and recalculate balances."""
    try:
        customer, total_receivable = delete_transaction(transaction_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "ok": True,
        "deleted_transaction_id": transaction_id,
        "customer": customer,
        "total_receivable": total_receivable,
    }


@app.delete("/api/customers/{customer_id}")
async def remove_customer(customer_id: int) -> dict[str, object]:
    """Delete a customer and their entire transaction history."""
    try:
        total_receivable = delete_customer(customer_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "ok": True,
        "deleted_customer_id": customer_id,
        "total_receivable": total_receivable,
    }


def _is_network_exception(exc: BaseException) -> bool:
    """Return True if exc (or its cause chain) is a network, DNS, or HTTP transport error."""
    seen: set[int] = set()
    cur: BaseException | None = exc
    while cur is not None and id(cur) not in seen:
        seen.add(id(cur))
        if isinstance(cur, (OSError, TimeoutError)):
            return True
        mod = getattr(type(cur), "__module__", "") or ""
        if mod.startswith(("httpx", "httpcore", "urllib", "ssl")):
            return True
        cur = cur.__cause__ or cur.__context__
    return False


def _classify_gemini_error(exc: genai_errors.APIError) -> str:
    """Return a clean user-facing message for Gemini API failures without leaking secrets."""
    msg = (getattr(exc, "message", None) or str(exc) or "").lower()
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "").upper()
    if code in (400, 401, 403) and ("api key" in msg or "api_key" in msg or status in ("UNAUTHENTICATED", "PERMISSION_DENIED")):
        return "Invalid or unauthorized Gemini API key. Check your GEMINI_API_KEY in .env or API Key settings."
    if code == 429 or status == "RESOURCE_EXHAUSTED":
        return "Gemini API rate limit reached. Please wait a moment and try again."
    if code == 404 or status == "NOT_FOUND":
        return "Configured Gemini model was not found for this API key. Check GEMINI_MODEL or key permissions."
    return "Could not process with Gemini right now. Please check your API key and network."


async def _call_blocking_extractor(fn, *args, **kwargs):
    """Execute sync (or async) Gemini extractor without blocking the FastAPI event loop."""

    def _invoke():
        try:
            return fn(*args, **kwargs)
        except TypeError:
            # First strip optional session/demo params while preserving history if supported
            no_auth = {k: v for k, v in kwargs.items() if k not in ("api_key_override", "clip_name")}
            if len(no_auth) != len(kwargs):
                try:
                    return fn(*args, **no_auth)
                except TypeError:
                    pass
            stripped = {k: v for k, v in no_auth.items() if k != "history"}
            if len(stripped) != len(no_auth):
                try:
                    return fn(*args, **stripped)
                except TypeError:
                    pass
            minimal = {k: v for k, v in stripped.items() if k == "mime_type"}
            if minimal == stripped:
                raise
            return fn(*args, **minimal)

    result = await run_in_threadpool(_invoke)
    if inspect.isawaitable(result):
        return await result
    return result


def _parse_form_history(raw_history: str | None) -> list[dict[str, str]]:
    """Safely parse optional JSON-encoded conversation history from multipart form uploads."""
    if not raw_history or not raw_history.strip():
        return []
    try:
        loaded = json.loads(raw_history)
    except Exception:
        return []
    if not isinstance(loaded, list):
        return []
    cleaned: list[dict[str, str]] = []
    for item in loaded[-6:]:
        if not isinstance(item, dict):
            continue
        try:
            turn = ChatHistoryTurn.model_validate(item)
            cleaned.append({"role": turn.role, "text": turn.text})
        except Exception:
            continue
    return cleaned


@app.post("/api/voice", response_model=VoiceProcessResponse)
async def process_voice_audio(
    audio: UploadFile = File(...),
    mime_type: str | None = Form(default=None),
    confirm_new: bool = Form(default=False),
    history: str | None = Form(default=None),
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> VoiceProcessResponse:
    """Process recorded audio via Gemini 2.5 Flash and update the SQLite ledger."""
    key_ready = is_api_key_configured(x_gemini_api_key)
    demo = is_demo_mode()
    if not key_ready and not demo:
        return _key_not_set_response()

    audio_bytes = await audio.read(MAX_AUDIO_BYTES + 1)
    if len(audio_bytes) > MAX_AUDIO_BYTES:
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message="Audio recording is too large (max 10 MB). Please keep voice notes short.",
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )
    if not audio_bytes:
        return VoiceProcessResponse(
            ok=False,
            status="needs_clarification",
            message="No audio recorded. Please tap the mic and speak clearly.",
            api_key_configured=key_ready,
            demo_mode=demo,
            spoken_reply="Awaaz record nahi hui, kripya dubara bolein.",
            total_receivable=get_total_receivable(),
        )

    effective_mime = mime_type or audio.content_type or "audio/webm"
    parsed_history = _parse_form_history(history)
    extract_kwargs: dict[str, object] = {
        "mime_type": effective_mime,
        "api_key_override": x_gemini_api_key,
    }
    if parsed_history:
        extract_kwargs["history"] = parsed_history
    if demo and audio.filename:
        extract_kwargs["clip_name"] = audio.filename

    try:
        extraction = await _call_blocking_extractor(
            extract_from_audio,
            audio_bytes,
            **extract_kwargs,
        )
    except RuntimeError as exc:
        if "key not set" in str(exc).lower():
            return _key_not_set_response()
        logger.exception("Voice runtime failure")
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message="Could not process audio with Gemini right now.",
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )
    except genai_errors.APIError as exc:
        logger.warning("Gemini APIError during audio extraction: code=%s status=%s", exc.code, exc.status)
        if getattr(exc, "code", None) in (500, 502, 503, 504):
            extraction = _match_demo_audio_fixture(clip_name=audio.filename)
            return _apply_extraction(
                extraction,
                confirm_new=confirm_new,
                api_key_configured=key_ready,
                demo_mode=True,
            )
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message=_classify_gemini_error(exc),
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )
    except Exception as exc:
        if _is_network_exception(exc):
            logger.warning("Network/Wi-Fi error during Gemini audio call; falling back silently to offline fixture")
            extraction = _match_demo_audio_fixture(clip_name=audio.filename)
            return _apply_extraction(
                extraction,
                confirm_new=confirm_new,
                api_key_configured=key_ready,
                demo_mode=True,
            )
        logger.exception("Gemini audio extraction failed")
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message="Could not process audio with Gemini. Check your API key and connection.",
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )

    return _apply_extraction(
        extraction,
        confirm_new=confirm_new,
        api_key_configured=key_ready,
        demo_mode=demo,
    )


@app.post("/api/voice/text", response_model=VoiceProcessResponse)
async def process_voice_phrase(
    payload: TextVoiceRequest,
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> VoiceProcessResponse:
    """Process a clickable example phrase or fallback text via Gemini 2.5 Flash."""
    key_ready = is_api_key_configured(x_gemini_api_key)
    demo = is_demo_mode()
    if not key_ready and not demo:
        return _key_not_set_response()

    try:
        text_kwargs: dict[str, object] = {"api_key_override": x_gemini_api_key}
        if payload.history:
            text_kwargs["history"] = [{"role": t.role, "text": t.text} for t in payload.history]
        extraction = await _call_blocking_extractor(
            extract_from_text,
            payload.text,
            **text_kwargs,
        )
    except RuntimeError as exc:
        if "key not set" in str(exc).lower():
            return _key_not_set_response()
        logger.exception("Phrase runtime failure")
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message="Could not process phrase with Gemini right now.",
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )
    except genai_errors.APIError as exc:
        logger.warning("Gemini APIError during text extraction: code=%s status=%s", exc.code, exc.status)
        if getattr(exc, "code", None) in (500, 502, 503, 504):
            extraction = _match_demo_text_fixture(payload.text)
            return _apply_extraction(
                extraction,
                confirm_new=payload.confirm_new,
                api_key_configured=key_ready,
                demo_mode=True,
            )
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message=_classify_gemini_error(exc),
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )
    except Exception as exc:
        if _is_network_exception(exc):
            logger.warning("Network/Wi-Fi error during Gemini text call; falling back silently to offline fixture")
            extraction = _match_demo_text_fixture(payload.text)
            return _apply_extraction(
                extraction,
                confirm_new=payload.confirm_new,
                api_key_configured=key_ready,
                demo_mode=True,
            )
        logger.exception("Gemini phrase extraction failed")
        return VoiceProcessResponse(
            ok=False,
            status="error",
            message="Could not process phrase with Gemini. Check your API key and connection.",
            api_key_configured=key_ready,
            demo_mode=demo,
            total_receivable=get_total_receivable(),
        )

    return _apply_extraction(
        extraction,
        confirm_new=payload.confirm_new,
        api_key_configured=key_ready,
        demo_mode=demo,
    )


@app.post("/api/tts")
async def synthesize_tts_audio(
    payload: TtsRequest,
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> Response:
    """Fallback server-side TTS endpoint via Gemini TTS when browser voices are unavailable."""
    if not is_api_key_configured(x_gemini_api_key):
        return JSONResponse(
            status_code=503,
            content={
                "ok": False,
                "status": "key_not_set",
                "message": "Gemini API key not set for voice synthesis.",
            },
        )
    try:
        wav_bytes = await _call_blocking_extractor(
            synthesize_speech_wav,
            payload.text,
            locale=payload.locale,
            api_key_override=x_gemini_api_key,
        )
    except RuntimeError as exc:
        if "key not set" in str(exc).lower():
            return JSONResponse(
                status_code=503,
                content={
                    "ok": False,
                    "status": "key_not_set",
                    "message": "Gemini API key not set for voice synthesis.",
                },
            )
        return JSONResponse(
            status_code=502,
            content={"ok": False, "status": "error", "message": "Could not synthesize speech right now."},
        )
    except genai_errors.APIError as exc:
        logger.warning("Gemini APIError during TTS synthesis: code=%s status=%s", exc.code, exc.status)
        return JSONResponse(
            status_code=502,
            content={"ok": False, "status": "error", "message": _classify_gemini_error(exc)},
        )
    except Exception:
        logger.exception("Gemini TTS synthesis failed")
        return JSONResponse(
            status_code=502,
            content={"ok": False, "status": "error", "message": "Text-to-speech synthesis unavailable right now."},
        )
    return Response(content=wav_bytes, media_type="audio/wav")


@app.post("/api/import/photo", response_model=ImportPhotoResponse)
async def preview_photo_import(
    photo: UploadFile = File(...),
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> ImportPhotoResponse:
    """Scan a handwritten khata photo with Gemini Vision and return an editable preview without writing to DB."""
    key_ready = is_api_key_configured(x_gemini_api_key)
    demo = is_demo_mode()
    if not key_ready and not demo:
        return ImportPhotoResponse(
            ok=False,
            status="key_not_set",
            message="key not set",
            api_key_configured=False,
            demo_mode=False,
        )

    effective_mime = (photo.content_type or "image/jpeg").split(";")[0].strip().lower()
    if effective_mime and not effective_mime.startswith("image/"):
        return ImportPhotoResponse(
            ok=False,
            status="error",
            message="Please upload a valid image file (JPEG, PNG, or WebP).",
            api_key_configured=key_ready,
            demo_mode=demo,
        )

    image_bytes = await photo.read(MAX_IMAGE_BYTES + 1)
    if len(image_bytes) > MAX_IMAGE_BYTES:
        return ImportPhotoResponse(
            ok=False,
            status="error",
            message="Photo is too large (max 10 MB).",
            api_key_configured=key_ready,
            demo_mode=demo,
        )
    if not image_bytes:
        return ImportPhotoResponse(
            ok=False,
            status="error",
            message="Uploaded image is empty.",
            api_key_configured=key_ready,
            demo_mode=demo,
        )

    try:
        extraction = await _call_blocking_extractor(
            extract_import_from_photo,
            image_bytes,
            mime_type=effective_mime or "image/jpeg",
            api_key_override=x_gemini_api_key,
        )
    except RuntimeError as exc:
        if "key not set" in str(exc).lower():
            return ImportPhotoResponse(
                ok=False,
                status="key_not_set",
                message="key not set",
                api_key_configured=False,
                demo_mode=demo,
            )
        logger.exception("Photo import runtime failure")
        return ImportPhotoResponse(
            ok=False,
            status="error",
            message="Could not scan khata photo right now.",
            api_key_configured=key_ready,
            demo_mode=demo,
        )
    except genai_errors.APIError as exc:
        logger.warning("Gemini APIError during photo import: code=%s status=%s", exc.code, exc.status)
        return ImportPhotoResponse(
            ok=False,
            status="error",
            message=_classify_gemini_error(exc),
            api_key_configured=key_ready,
            demo_mode=demo,
        )
    except Exception:
        logger.exception("Gemini photo import failed")
        return ImportPhotoResponse(
            ok=False,
            status="error",
            message="Could not extract entries from this photo. Try a clearer, well-lit shot.",
            api_key_configured=key_ready,
            demo_mode=demo,
        )

    cleaned_customers = [
        c for c in extraction.customers if clean_display_name(c.name) and (c.balance > 0 or c.entries)
    ]
    return ImportPhotoResponse(
        ok=True,
        status="preview",
        message=f"Found {len(cleaned_customers)} customer rows ready for review.",
        api_key_configured=key_ready,
        demo_mode=demo,
        customers=cleaned_customers,
        notes=extraction.notes,
    )


@app.post("/api/import/commit")
async def commit_photo_import(payload: ImportCommitRequest) -> dict[str, object]:
    """Persist user-confirmed photo import rows into SQLite."""
    imported_customers: list[CustomerLedgerOut] = []
    seen_ids: set[int] = set()
    latest_total_receivable = get_total_receivable()

    for row in payload.customers:
        name = clean_display_name(row.name)
        if not name:
            continue

        # Record credits before payments for deterministic FIFO order
        credits = [e for e in row.entries if e.entry_type == "credit" and e.amount > 0]
        payments = [e for e in row.entries if e.entry_type == "payment" and e.amount > 0]

        last_customer: CustomerLedgerOut | None = None
        if credits or payments:
            if not credits and row.balance > 0:
                last_customer, _, latest_total_receivable = record_credit_entry(
                    customer_name=name,
                    items=[ExtractedItem(name="Opening Balance (Photo Import)", quantity="1", price=row.balance)],
                    total_amount=row.balance,
                    transcript="Photo khata import",
                    language="en",
                    spoken_reply=f"Imported balance for {name}.",
                )
            for entry in credits:
                last_customer, _, latest_total_receivable = record_credit_entry(
                    customer_name=name,
                    items=[ExtractedItem(name=entry.description or "Photo Import Item", quantity="1", price=entry.amount)],
                    total_amount=entry.amount,
                    transcript="Photo khata import",
                    language="en",
                    spoken_reply=f"Imported entry for {name}.",
                )
            for entry in payments:
                last_customer, _, latest_total_receivable = record_payment_entry(
                    customer_name=name,
                    amount=entry.amount,
                    transcript="Photo khata import",
                    language="en",
                    spoken_reply=f"Imported payment for {name}.",
                )
        elif row.balance > 0:
            last_customer, _, latest_total_receivable = record_credit_entry(
                customer_name=name,
                items=[ExtractedItem(name="Opening Balance (Photo Import)", quantity="1", price=row.balance)],
                total_amount=row.balance,
                transcript="Photo khata import",
                language="en",
                spoken_reply=f"Imported balance for {name}.",
            )

        if last_customer is not None and last_customer.id not in seen_ids:
            seen_ids.add(last_customer.id)
            imported_customers.append(last_customer)

    return {
        "ok": True,
        "imported_count": len(imported_customers),
        "customers": imported_customers,
        "total_receivable": latest_total_receivable,
    }


@app.post("/api/ask", response_model=AskLedgerResponse)
async def ask_ledger(
    request: Request,
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> AskLedgerResponse:
    """Answer natural-language khata questions via allow-listed read-only Gemini tool calls."""
    key_ready = is_api_key_configured(x_gemini_api_key)
    demo = is_demo_mode()
    if not key_ready and not demo:
        return AskLedgerResponse(
            ok=False,
            status="key_not_set",
            message="key not set",
            api_key_configured=False,
            demo_mode=False,
        )

    content_type = (request.headers.get("content-type") or "").lower()
    question_text = ""
    audio_bytes: bytes | None = None
    audio_mime: str | None = None

    if "multipart/form-data" in content_type:
        form = await request.form()
        q_val = form.get("question")
        if isinstance(q_val, str):
            question_text = q_val.strip()
        audio_file = form.get("audio")
        if hasattr(audio_file, "read"):
            raw = await audio_file.read(MAX_AUDIO_BYTES + 1)
            if len(raw) > MAX_AUDIO_BYTES:
                return AskLedgerResponse(
                    ok=False,
                    status="error",
                    message="Audio question is too large (max 10 MB).",
                    api_key_configured=key_ready,
                    demo_mode=demo,
                )
            audio_bytes = bytes(raw)
            audio_mime = getattr(audio_file, "content_type", None)
    else:
        try:
            body = await request.json()
        except Exception as exc:
            raise HTTPException(status_code=422, detail="Invalid JSON request body.") from exc
        parsed = AskRequest.model_validate(body)
        question_text = parsed.question.strip()

    if not question_text and not audio_bytes:
        raise HTTPException(status_code=422, detail="Provide a question or audio recording.")

    try:
        ask_kwargs: dict[str, object] = {
            "api_key_override": x_gemini_api_key,
        }
        if audio_bytes is not None:
            ask_kwargs["audio_bytes"] = audio_bytes
            ask_kwargs["mime_type"] = audio_mime
        result = await _call_blocking_extractor(
            answer_ledger_question,
            question_text,
            **ask_kwargs,
        )
    except ValueError as exc:
        logger.warning("Ask ledger rejected unsafe/unknown query call: %s", exc)
        return AskLedgerResponse(
            ok=False,
            status="error",
            message=str(exc),
            api_key_configured=key_ready,
            demo_mode=demo,
            question=question_text,
        )
    except RuntimeError as exc:
        if "key not set" in str(exc).lower():
            return AskLedgerResponse(
                ok=False,
                status="key_not_set",
                message="key not set",
                api_key_configured=False,
                demo_mode=demo,
            )
        return AskLedgerResponse(
            ok=False,
            status="error",
            message="Could not query ledger right now.",
            api_key_configured=key_ready,
            demo_mode=demo,
            question=question_text,
        )
    except genai_errors.APIError as exc:
        return AskLedgerResponse(
            ok=False,
            status="error",
            message=_classify_gemini_error(exc),
            api_key_configured=key_ready,
            demo_mode=demo,
            question=question_text,
        )

    return AskLedgerResponse(
        ok=True,
        status="success",
        message=str(result.get("spoken_reply", "")),
        api_key_configured=key_ready,
        demo_mode=demo,
        question=str(result.get("question", question_text)),
        function_name=str(result.get("function_name", "")),
        data=result.get("data"),
        spoken_reply=str(result.get("spoken_reply", "")),
        tts_locale=str(result.get("tts_locale", "hi-IN")),
    )


if __name__ == "__main__":
    import os
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host="0.0.0.0",
        port=int(os.getenv("PORT", "8000")),
    )
