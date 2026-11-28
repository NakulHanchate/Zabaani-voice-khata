"""Gemini 2.5 Flash audio and natural-language extraction service."""

from __future__ import annotations

from google import genai
from google.genai import types

from app.config import get_gemini_model, is_valid_api_key, resolve_gemini_api_key
from app.models import VoiceExtraction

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


def extract_from_audio(
    audio_bytes: bytes,
    mime_type: str | None = None,
    api_key_override: str | None = None,
) -> VoiceExtraction:
    """Send raw audio bytes directly to Gemini 2.5 Flash for transcription and JSON extraction."""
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
