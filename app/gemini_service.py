"""Gemini 2.5 Flash audio and natural-language extraction service."""

from __future__ import annotations

import json
import re
from pathlib import Path

from google import genai
from google.genai import types

from app.config import get_gemini_model, is_demo_mode, is_valid_api_key, resolve_gemini_api_key
from app.db import (
    query_customer_balance,
    query_overdue_customers,
    query_top_debtors,
    query_total_credit,
)
from app.models import (
    ExtractedItem,
    ImportExtraction,
    ImportedCustomer,
    ImportedEntry,
    VoiceExtraction,
)
from app.whatsapp import format_inr

_DEMO_FIXTURES_PATH = Path(__file__).resolve().parent.parent / "static" / "demo" / "fixtures.json"

_SYSTEM_INSTRUCTION = """You are Zabaani, an expert voice ledger assistant for Indian kirana shopkeepers, street vendors, and small merchants.
The speaker may speak in Hindi, Hinglish (Hindi+English code-mixing), Kannada, Tamil, Telugu, Marathi, Bengali, or Indian English, often with regional accents or background shop noise.

Your job is to:
1. Accurately transcribe the speech into `transcript` (preserving Indian product names like aata, tel, chawal, dal, chini, doodh, chai patti).
2. Identify `detected_language`: one of "hi", "hinglish", "kn", "en", "ta", "te", "mr", or "bn".
3. Choose `tts_locale`: "hi-IN" (hi/hinglish), "kn-IN" (kn), "en-IN" (en), "ta-IN" (ta), "te-IN" (te), "mr-IN" (mr), or "bn-IN" (bn).
4. Classify `intent`:
   - "add_credit": Shopkeeper is recording goods given on credit (udhaar / udri / saala / kadan / baki / khata likh do).
   - "record_payment": Customer paid or deposited money (jama / diya / varavu / kottidare / paid / settled).
   - "check_balance": Shopkeeper asks how much a specific customer owes (baaki kitna hai / total balance / hisaab / baki eshtu / evvalavu).
   - "daily_summary": Shopkeeper asks for today's overall shop summary across all customers (e.g. "Aaj ka total hisaab batao", "How much udhaar today?", "Ivattu ottu hisab helu").
   - "weekly_summary": Shopkeeper asks for the 7-day / weekly shop summary across all customers (e.g. "Is hafte ka hisaab batao", "This week's summary", "7 din ka total").
   - "correct_last": Shopkeeper is fixing a misheard amount on the last entry (e.g. "nahi, 350 tha", "sorry 200 nahi 250 karo", "change last amount to 400"). Set `total_amount` to the corrected rupee value; `customer_name` may be empty.
   - "unknown": Speech is silent, too noisy/unclear to be sure of customer/amount, or unrelated to shop accounts.
5. Extract `customer_name` cleanly (e.g. "Ramesh", "Priya", "Suresh"), omitting honorifics like "ji", "bhai", "avaru", "garu". For "daily_summary", leave `customer_name` empty.
6. For "add_credit", extract every itemized product into `items` (name, quantity, price in INR). Compute `total_amount` as the sum of item prices (or the stated total if items have no individual prices; set price=0 for any item without a stated price).
7. For "record_payment", extract the paid `total_amount` in INR and leave `items` empty.
8. If background shop noise makes a name or price ambiguous, do NOT guess—set `intent="unknown"` while still writing whatever you heard in `transcript` and asking politely to repeat in `spoken_reply`.
9. Write a short, warm 1-sentence `spoken_reply` in the SAME language the shopkeeper spoke.
"""


def normalize_audio_mime_type(mime_type: str | None) -> str:
    """Strip codec parameters and normalize browser MediaRecorder MIME types for Gemini."""
    if not mime_type:
        return "audio/webm"
    base = mime_type.split(";")[0].strip().lower()
    mapping = {
        "audio/webm": "audio/webm",
        "video/webm": "audio/webm",
        "audio/ogg": "audio/ogg",
        "audio/opus": "audio/ogg",
        "audio/mp4": "audio/mp4",
        "audio/m4a": "audio/mp4",
        "audio/x-m4a": "audio/mp4",
        "audio/mpeg": "audio/mp3",
        "audio/mp3": "audio/mp3",
        "audio/wav": "audio/wav",
        "audio/x-wav": "audio/wav",
        "audio/wave": "audio/wav",
        "audio/aac": "audio/aac",
        "audio/flac": "audio/flac",
    }
    return mapping.get(base, "audio/webm")


def _parse_response(response: types.GenerateContentResponse) -> VoiceExtraction:
    """Safely extract VoiceExtraction from SDK response."""
    if getattr(response, "parsed", None) is not None:
        parsed = response.parsed
        if isinstance(parsed, VoiceExtraction):
            return parsed
        return VoiceExtraction.model_validate(parsed)

    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        raise ValueError("Gemini returned an empty response.")
    return VoiceExtraction.model_validate_json(raw_text)


def _load_demo_fixtures() -> dict[str, object]:
    if not _DEMO_FIXTURES_PATH.is_file():
        return {}
    return json.loads(_DEMO_FIXTURES_PATH.read_text(encoding="utf-8"))


def _match_demo_audio_fixture(clip_name: str | None = None) -> VoiceExtraction:
    """Return a canned offline extraction for recorded clips when DEMO_MODE=1."""
    data = _load_demo_fixtures()
    clips = data.get("clips", {})
    if isinstance(clips, dict):
        if clip_name:
            stem = Path(clip_name).stem.lower()
            if stem in clips and isinstance(clips[stem], dict):
                return VoiceExtraction.model_validate(clips[stem])
        default_key = data.get("default_audio", "hinglish_credit")
        if isinstance(default_key, str) and default_key in clips and isinstance(clips[default_key], dict):
            return VoiceExtraction.model_validate(clips[default_key])
    return VoiceExtraction(
        transcript="Ramesh ko 2 kilo aata 90 rupaye udhaar likh do",
        detected_language="hinglish",
        tts_locale="hi-IN",
        intent="add_credit",
        customer_name="Ramesh",
        items=[ExtractedItem(name="Aata", quantity="2 kilo", price=90.0)],
        total_amount=90.0,
        spoken_reply="Ramesh ke khaate mein ₹90 udhaar likh diya.",
    )


def _match_demo_text_fixture(phrase: str) -> VoiceExtraction:
    """Resolve an offline fixture cleanly from phrase text when DEMO_MODE=1 (never calls Gemini)."""
    cleaned = " ".join(phrase.strip().split())
    lowered = cleaned.lower()
    data = _load_demo_fixtures()
    clips = data.get("clips", {})

    if isinstance(clips, dict):
        if lowered in clips and isinstance(clips[lowered], dict):
            return VoiceExtraction.model_validate(clips[lowered])
        for entry in clips.values():
            if not isinstance(entry, dict):
                continue
            tx_lower = str(entry.get("transcript", "")).strip().lower()
            if tx_lower and (tx_lower == lowered or lowered in tx_lower or tx_lower in lowered):
                return VoiceExtraction.model_validate(entry)

    # Lightweight offline heuristic fallback so arbitrary typed demo phrases still work
    if any(tok in lowered for tok in ("hafte", "week", "7 din", "seven days")):
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="en" if ("week" in lowered or "seven" in lowered) else "hinglish",
            tts_locale="en-IN" if ("week" in lowered or "seven" in lowered) else "hi-IN",
            intent="weekly_summary",
            customer_name="",
            spoken_reply="Fetching this week's shop summary.",
        )
    if any(tok in lowered for tok in ("hisaab batao", "summary", "ottu hisab", "today")):
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="en" if "today" in lowered or "summary" in lowered else "hinglish",
            tts_locale="en-IN" if "today" in lowered or "summary" in lowered else "hi-IN",
            intent="daily_summary",
            customer_name="",
            spoken_reply="Fetching today's shop summary.",
        )

    nums = [float(m) for m in re.findall(r"\d+(?:\.\d+)?", lowered)]
    amount = nums[-1] if nums else 0.0
    words = [w.strip("?,!.₹") for w in cleaned.split() if w.strip("?,!.₹")]
    candidate_name = "Ramesh"
    for w in words:
        wl = w.lower()
        if wl not in {"ko", "ka", "ke", "ki", "ne", "se", "aaj", "total", "baaki", "kitna", "hai"} and not wl.isdigit():
            candidate_name = w
            break

    if any(tok in lowered for tok in ("baaki", "balance", "kitna", "eshtu")):
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="check_balance",
            customer_name=candidate_name,
            spoken_reply=f"{candidate_name} ka baaki check kar rahe hain.",
        )
    if any(tok in lowered for tok in ("nahi,", "nahi ", "tha", "correct", "theek")):
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="correct_last",
            customer_name="",
            total_amount=amount,
            spoken_reply=f"Pichhli entry {amount:g} rupaye kar di gayi.",
        )
    if any(tok in lowered for tok in ("jama", "paid", "diya", "diye", "received")):
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="record_payment",
            customer_name=candidate_name,
            total_amount=amount,
            spoken_reply=f"{candidate_name} ke ₹{amount:g} jama darj kiye.",
        )
    if amount > 0:
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name=candidate_name,
            items=[ExtractedItem(name="Demo Item", quantity="1", price=amount)],
            total_amount=amount,
            spoken_reply=f"{candidate_name} ke khaate mein ₹{amount:g} likh diya.",
        )
    return _match_demo_audio_fixture()


def extract_from_audio(
    audio_bytes: bytes,
    mime_type: str | None = None,
    api_key_override: str | None = None,
    clip_name: str | None = None,
) -> VoiceExtraction:
    """Send raw audio bytes directly to Gemini 2.5 Flash for transcription and JSON extraction."""
    if is_demo_mode():
        return _match_demo_audio_fixture(clip_name=clip_name)

    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    clean_mime = normalize_audio_mime_type(mime_type)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=get_gemini_model(),
        contents=[
            types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
            "Transcribe this shopkeeper voice note and extract the structured khata JSON.",
        ],
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=VoiceExtraction,
            temperature=0.1,
        ),
    )
    return _parse_response(response)


def extract_from_text(
    phrase: str,
    api_key_override: str | None = None,
) -> VoiceExtraction:
    """Extract structured khata intent from a spoken-style phrase using Gemini 2.5 Flash."""
    if is_demo_mode():
        return _match_demo_text_fixture(phrase)

    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=get_gemini_model(),
        contents=[
            f"Shopkeeper utterance: {phrase.strip()}\n"
            "Keep `transcript` faithful to the utterance and extract the structured khata JSON."
        ],
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=VoiceExtraction,
            temperature=0.1,
        ),
    )
    result = _parse_response(response)
    if not result.transcript:
        result.transcript = phrase.strip()
    return result


def normalize_image_mime_type(mime_type: str | None) -> str:
    """Normalize uploaded image MIME types for Gemini Vision."""
    if not mime_type:
        return "image/jpeg"
    base = mime_type.split(";")[0].strip().lower()
    allowed = {
        "image/jpeg": "image/jpeg",
        "image/jpg": "image/jpeg",
        "image/png": "image/png",
        "image/webp": "image/webp",
        "image/heic": "image/heic",
        "image/heif": "image/heif",
    }
    return allowed.get(base, base if base.startswith("image/") else "image/jpeg")


def extract_import_from_photo(
    image_bytes: bytes,
    mime_type: str | None = None,
    api_key_override: str | None = None,
) -> ImportExtraction:
    """Extract customer balances and optional line items from a paper khata photo via Gemini Vision."""
    if is_demo_mode():
        return ImportExtraction(
            customers=[
                ImportedCustomer(
                    name="Geeta",
                    balance=320.0,
                    entries=[ImportedEntry(description="Paper khata carried forward", amount=320.0)],
                ),
                ImportedCustomer(
                    name="Manoj",
                    balance=150.0,
                    entries=[ImportedEntry(description="Grocery balance", amount=150.0)],
                ),
            ],
            notes="Offline demo sample extracted from register preview.",
        )

    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    clean_mime = normalize_image_mime_type(mime_type)
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=get_gemini_model(),
        contents=[
            types.Part.from_bytes(data=image_bytes, mime_type=clean_mime),
            "Read this Indian paper khata / udhaar notebook page and extract each customer's name, net pending INR balance, and optional line entries as JSON.",
        ],
        config=types.GenerateContentConfig(
            system_instruction=(
                "You transcribe handwritten Indian paper khata ledgers (Hindi, Hinglish, Kannada, English). "
                "Return clean capitalized customer names, numeric INR balances >= 0, and any legible line entries."
            ),
            response_mime_type="application/json",
            response_schema=ImportExtraction,
            temperature=0.1,
        ),
    )

    parsed = getattr(response, "parsed", None)
    if parsed is not None:
        if isinstance(parsed, ImportExtraction):
            return parsed
        return ImportExtraction.model_validate(parsed)

    raw_text = (getattr(response, "text", None) or "").strip()
    if not raw_text:
        raise ValueError("Gemini returned an empty vision response.")
    return ImportExtraction.model_validate_json(raw_text)


_ALLOWED_ASK_TOOLS = {
    "top_debtors",
    "customer_balance",
    "total_credit",
    "overdue_customers",
}


def execute_allowed_ledger_tool(name: str, args: dict[str, object] | None = None) -> object:
    """Strictly execute only allow-listed read-only ledger queries (never raw SQL)."""
    fn_name = (name or "").strip()
    if fn_name not in _ALLOWED_ASK_TOOLS:
        raise ValueError(f"Unsupported or unsafe ledger tool requested: {fn_name!r}")

    safe_args = args or {}
    if fn_name == "top_debtors":
        raw_limit = safe_args.get("limit", 5)
        return query_top_debtors(limit=int(raw_limit) if raw_limit is not None else 5)
    if fn_name == "customer_balance":
        return query_customer_balance(name=str(safe_args.get("name", "") or ""))
    if fn_name == "total_credit":
        return query_total_credit(period=str(safe_args.get("period", "today") or "today"))
    raw_days = safe_args.get("days", 7)
    return query_overdue_customers(days=int(raw_days) if raw_days is not None else 7)


def _format_grounded_ask_reply(fn_name: str, args: dict[str, object], result: object) -> str:
    """Turn deterministic query results into a short natural spoken reply."""
    if fn_name == "top_debtors":
        rows = result if isinstance(result, list) else []
        if not rows:
            return "Abhi kisi bhi grahak ka udhaar baaki nahi hai."
        first = rows[0]
        parts = [f"{r['name']} ({format_inr(float(r['balance']))})" for r in rows[:3]]
        return f"Sabse zyada udhaar {first['name']} ka {format_inr(float(first['balance']))} hai. Top: {', '.join(parts)}."

    if fn_name == "customer_balance":
        data = result if isinstance(result, dict) else {}
        if data.get("found"):
            bal = float(data.get("balance", 0.0))
            return f"{data['name']} ka kul baaki {format_inr(bal)} hai."
        suggestions = data.get("suggestions") or []
        if suggestions:
            return f"{data.get('name', 'Customer')} ka exact khata nahi mila. Kya aapka matlab {', '.join(suggestions)} hai?"
        return f"{data.get('name', 'Customer')} ka koi khata abhi nahi mila."

    if fn_name == "total_credit":
        data = result if isinstance(result, dict) else {}
        period = data.get("period", "today")
        credit_s = format_inr(float(data.get("total_credit", 0.0)))
        paid_s = format_inr(float(data.get("total_paid", 0.0)))
        rec_s = format_inr(float(data.get("total_receivable", 0.0)))
        return f"Period ({period}) mein {credit_s} udhaar aur {paid_s} jama hua. Kul baaki {rec_s} hai."

    rows = result if isinstance(result, list) else []
    min_days = args.get("days", 7)
    if not rows:
        return f"{min_days} din se zyada purana koi baaki udhaar nahi hai."
    top = rows[0]
    return f"{len(rows)} grahak {min_days}+ din se baaki hain; sabse pehle {top['name']} ({format_inr(float(top['balance']))}, {top['oldest_days']} din)."


def _demo_ask_route(question: str) -> tuple[str, dict[str, object]]:
    q = (question or "").lower()
    if any(k in q for k in ("zyada", "sabse", "top", "most", "highest", "kisne")):
        return "top_debtors", {"limit": 5}
    if any(k in q for k in ("overdue", "purana", "days", "din")):
        return "overdue_customers", {"days": 7}
    if any(k in q for k in ("total", "aaj", "today", "week", "month", "hafta", "mahina")):
        period = "week" if ("week" in q or "hafta" in q) else ("month" if ("month" in q or "mahina" in q) else "today")
        return "total_credit", {"period": period}
    # Check if any known token appears, default top_debtors
    words = [w.strip("?,.!") for w in question.split() if len(w.strip("?,.!")) >= 3]
    for w in words:
        if w.lower() not in {"how", "much", "what", "who", "owes", "kitna", "baaki", "hai", "balance"}:
            return "customer_balance", {"name": w}
    return "top_debtors", {"limit": 5}


def _ask_function_declarations() -> list[types.FunctionDeclaration]:
    return [
        types.FunctionDeclaration(
            name="top_debtors",
            description="Return top customers ranked by highest pending credit balance.",
            parameters_json_schema={
                "type": "object",
                "properties": {"limit": {"type": "integer", "description": "Max customers to return (1-20)"}},
            },
        ),
        types.FunctionDeclaration(
            name="customer_balance",
            description="Look up a customer's current balance and totals by name.",
            parameters_json_schema={
                "type": "object",
                "properties": {"name": {"type": "string", "description": "Customer name"}},
                "required": ["name"],
            },
        ),
        types.FunctionDeclaration(
            name="total_credit",
            description="Get total credit given and payments collected in period 'today', 'week', 'month', or 'all'.",
            parameters_json_schema={
                "type": "object",
                "properties": {"period": {"type": "string", "enum": ["today", "week", "month", "all"]}},
            },
        ),
        types.FunctionDeclaration(
            name="overdue_customers",
            description="List customers with unpaid credit older than or equal to a threshold in days.",
            parameters_json_schema={
                "type": "object",
                "properties": {"days": {"type": "integer", "description": "Minimum overdue age in days"}},
            },
        ),
    ]


def answer_ledger_question(
    question: str = "",
    *,
    audio_bytes: bytes | None = None,
    mime_type: str | None = None,
    api_key_override: str | None = None,
) -> dict[str, object]:
    """Answer natural-language ledger queries using ONLY allow-listed read-only functions."""
    if is_demo_mode():
        effective_q = question.strip() or "Sabse zyada udhaar kisne liya?"
        fn_name, fn_args = _demo_ask_route(effective_q)
        data = execute_allowed_ledger_tool(fn_name, fn_args)
        return {
            "question": effective_q,
            "function_name": fn_name,
            "data": data,
            "spoken_reply": _format_grounded_ask_reply(fn_name, fn_args, data),
            "tts_locale": "hi-IN",
        }

    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    client = genai.Client(api_key=api_key)
    contents: list[object] = []
    if audio_bytes:
        contents.append(types.Part.from_bytes(data=audio_bytes, mime_type=normalize_audio_mime_type(mime_type)))
        contents.append("Listen to this shopkeeper's ledger question and call the best read-only query tool.")
    else:
        contents.append(question.strip())

    tool = types.Tool(function_declarations=_ask_function_declarations())
    response = client.models.generate_content(
        model=get_gemini_model(),
        contents=contents,
        config=types.GenerateContentConfig(
            system_instruction=(
                "You answer shopkeeper khata ledger questions strictly by calling one of the provided "
                "read-only functions (top_debtors, customer_balance, total_credit, overdue_customers). "
                "Never output SQL."
            ),
            tools=[tool],
            automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
            temperature=0.0,
        ),
    )

    function_calls = list(getattr(response, "function_calls", None) or [])
    if not function_calls:
        # Check candidate parts if SDK wrapper omitted top-level function_calls
        for cand in getattr(response, "candidates", None) or []:
            content = getattr(cand, "content", None)
            for part in getattr(content, "parts", None) or []:
                fc = getattr(part, "function_call", None)
                if fc is not None:
                    function_calls.append(fc)

    if not function_calls:
        fn_name, fn_args = _demo_ask_route(question or "")
        data = execute_allowed_ledger_tool(fn_name, fn_args)
        reply = (getattr(response, "text", None) or "").strip() or _format_grounded_ask_reply(fn_name, fn_args, data)
        return {
            "question": question.strip(),
            "function_name": fn_name,
            "data": data,
            "spoken_reply": reply,
            "tts_locale": "hi-IN",
        }

    first_call = function_calls[0]
    fn_name = str(getattr(first_call, "name", "") or "").strip()
    raw_args = getattr(first_call, "args", None) or {}
    fn_args = dict(raw_args) if isinstance(raw_args, dict) else {}
    data = execute_allowed_ledger_tool(fn_name, fn_args)
    return {
        "question": question.strip() or "(voice question)",
        "function_name": fn_name,
        "data": data,
        "spoken_reply": _format_grounded_ask_reply(fn_name, fn_args, data),
        "tts_locale": "hi-IN",
    }
