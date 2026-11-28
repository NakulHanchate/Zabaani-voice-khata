"""Gemini 2.5 Flash audio and natural-language extraction service."""

from __future__ import annotations

import json
import re
from pathlib import Path

from google import genai
from google.genai import types

from app.config import get_gemini_model, is_demo_mode, is_valid_api_key, resolve_gemini_api_key
from app.models import (
    ExtractedItem,
    ImportExtraction,
    ImportedCustomer,
    ImportedEntry,
    VoiceExtraction,
)

_DEMO_FIXTURES_PATH = Path(__file__).resolve().parent.parent / "static" / "demo" / "fixtures.json"

_SYSTEM_INSTRUCTION = """You are Zabaani, an expert voice ledger assistant for Indian kirana shopkeepers, street vendors, and small merchants.
The speaker may speak in Hindi, Hinglish (Hindi+English code-mixing), Kannada, or Indian English, often with regional accents or background shop noise.

Your job is to:
1. Accurately transcribe the speech into `transcript` (preserving Indian product names like aata, tel, chawal, dal, chini, doodh, chai patti).
2. Identify `detected_language`: one of "hi", "hinglish", "kn", or "en".
3. Choose `tts_locale`: "hi-IN" for Hindi/Hinglish, "kn-IN" for Kannada, or "en-IN" for English.
4. Classify `intent`:
   - "add_credit": Shopkeeper is recording goods given on credit (udhaar / udri / saala / khata likh do / bill add).
   - "record_payment": Customer paid or deposited money (jama / diya / paid / settled / kottidare).
   - "check_balance": Shopkeeper asks how much a specific customer owes (baaki kitna hai / total balance / hisaab / baki eshtu).
   - "daily_summary": Shopkeeper asks for today's overall shop summary across all customers (e.g. "Aaj ka total hisaab batao", "How much udhaar today?", "Aaj kitna jama aur udhaar hua?", "Ivattu ottu hisab helu").
   - "unknown": Speech is silent, too noisy/unclear to be sure of customer/amount, or unrelated to shop accounts.
5. Extract `customer_name` cleanly (e.g. "Ramesh", "Priya", "Suresh"), omitting honorifics like "ji", "bhai", "avaru". For "daily_summary", leave `customer_name` empty.
6. For "add_credit", extract every itemized product into `items` (name, quantity, price in INR). Compute `total_amount` as the sum of item prices (or the stated total if items have no individual prices).
7. For "record_payment", extract the paid `total_amount` in INR and leave `items` empty.
8. If background shop noise makes a name or price ambiguous, do NOT guess—set `intent="unknown"` while still writing whatever you heard in `transcript` and asking politely to repeat in `spoken_reply`.
9. Write a short, warm 1-sentence `spoken_reply` in the SAME language the shopkeeper spoke (e.g., Hinglish/Hindi for Hindi/Hinglish speakers, Kannada for Kannada speakers, English for English speakers).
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
