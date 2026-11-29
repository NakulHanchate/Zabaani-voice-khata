"""Gemini 2.5 Flash audio and natural-language extraction service."""

from __future__ import annotations

import io
import json
import re
import wave
from pathlib import Path

from google import genai
from google.genai import errors as genai_errors
from google.genai import types

from app.config import (
    get_gemini_model,
    get_gemini_tts_model,
    is_demo_mode,
    is_valid_api_key,
    resolve_gemini_api_key,
)
from app.db import (
    get_ledger_summary,
    get_recovery_list,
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

_SYSTEM_INSTRUCTION = """You are Zabaani, a warm, knowledgeable voice assistant and digital khata helper for Indian shopkeepers and everyday users.
The user may speak or type in ANY language (Hindi, Hinglish, Kannada, Tamil, Telugu, Marathi, Bengali, Malayalam, Punjabi, Gujarati, English, or any other language), often with regional accents or background shop noise.

Your job is to:
1. Accurately transcribe the speech into `transcript` (preserving Indian product names like aata, tel, chawal, dal, chini, doodh, chai patti).
2. Identify `detected_language`: BCP-47 code or language name matching what the user used (e.g. "hi", "hinglish", "kn", "ta", "te", "mr", "bn", "ml", "pa", "gu", "en", etc.).
3. Choose `tts_locale`: valid BCP-47 locale for spoken playback (e.g. "hi-IN", "kn-IN", "ta-IN", "te-IN", "mr-IN", "bn-IN", "ml-IN", "en-IN", "fr-FR"). Fall back to "en-IN" if unsure.
4. Classify `intent`:
   - "add_credit": User is recording goods given on credit (udhaar / udri / saala / kadan / baki / khata likh do).
   - "record_payment": Customer paid or deposited money (jama / diya / varavu / kottidare / paid / settled).
   - "check_balance": User asks specifically how much one customer owes (e.g. "Priya ka total baaki kitna hai?"). If they also ask a follow-up question like how to collect it, answer BOTH using the provided ledger snapshot in 2-4 helpful sentences.
   - "daily_summary": User asks for today's overall shop summary across all customers.
   - "weekly_summary": User asks for the 7-day / weekly shop summary across all customers.
   - "correct_last": User is fixing a misheard amount on the last entry (e.g. "nahi, 350 tha"). Set `total_amount` to the corrected rupee value; `customer_name` may be empty.
   - "chat": General questions, explanations (e.g. "What is UPI?"), business/collection advice, follow-up questions, ledger questions not covered above, or small talk. Leave `items` empty and `total_amount` as 0 unless quoting a specific amount.
   - "unknown": ONLY when the audio is silent, blank, or completely unintelligible due to noise. Never use "unknown" for valid questions or general conversation.
5. Extract `customer_name` cleanly for khata actions (omitting honorifics like "ji", "bhai", "avaru", "garu"). Leave empty for summaries or general "chat".
6. For "add_credit", extract every itemized product into `items` (name, quantity, price in INR). Compute `total_amount` as the sum of item prices (or stated total; set price=0 for any item without a stated price).
7. For "record_payment", extract the paid `total_amount` in INR and leave `items` empty.
8. Never invent ledger numbers or balances. If the user asks about their customers, balances, or overdue accounts, rely strictly on the real Ledger Snapshot provided in the prompt. Never output SQL.
9. Write `spoken_reply` in the SAME language and script style the user used:
   - For "chat" and compound questions: write a helpful, complete, natural reply of 2-4 short sentences in plain spoken style (NO markdown, NO bullet points, NO asterisks, NO emoji).
   - For simple khata entries: write a warm, clear 2-sentence confirmation stating what was recorded and any helpful next detail.
"""


def _build_ledger_context_snapshot() -> str:
    """Build a compact read-only snapshot of real SQLite ledger numbers for grounded replies."""
    try:
        ledger = get_ledger_summary()
        recovery = get_recovery_list()
    except Exception:
        return ""
    lines = [
        f"Total receivable: {format_inr(ledger.total_receivable)} across {ledger.customer_count} customers."
    ]
    for cust in ledger.customers[:10]:
        limit_note = f", limit {format_inr(cust.credit_limit)}" if cust.credit_limit else ""
        overdue_days = cust.aging.oldest_days if cust.aging else 0
        lines.append(
            f"- {cust.name}: balance {format_inr(cust.balance)} (credit {format_inr(cust.total_credit)}, paid {format_inr(cust.total_paid)}, oldest unpaid {overdue_days}d{limit_note})"
        )
    if recovery.items:
        top = ", ".join(f"{r.name} ({format_inr(r.balance)}, {r.oldest_days}d)" for r in recovery.items[:3])
        lines.append(f"Top overdue to chase: {top}.")
    return "\n".join(lines)


def _format_history_block(history: list[dict[str, str]] | None) -> str:
    """Format up to the last 6 conversation turns cleanly for prompt context."""
    if not history:
        return ""
    turns = history[-6:]
    formatted = []
    for turn in turns:
        role = "User" if str(turn.get("role", "")).lower() == "user" else "Assistant"
        text = " ".join(str(turn.get("text", "")).split())
        if text:
            formatted.append(f"{role}: {text}")
    return "\n".join(formatted)


_FALLBACK_FLASH_MODELS = ("gemini-flash-latest", "gemini-3.6-flash", "gemini-2.0-flash")


def _generate_content_with_fallback(
    client: genai.Client,
    *,
    contents: object,
    config: types.GenerateContentConfig,
    model: str | None = None,
) -> types.GenerateContentResponse:
    """Call Gemini generate_content and fall back across Flash aliases if a model returns 404."""
    primary = (model or get_gemini_model()).strip() or "gemini-2.5-flash"
    candidates = [primary]
    for candidate in _FALLBACK_FLASH_MODELS:
        if candidate not in candidates:
            candidates.append(candidate)

    last_exc: Exception | None = None
    for idx, candidate in enumerate(candidates):
        try:
            return client.models.generate_content(
                model=candidate,
                contents=contents,
                config=config,
            )
        except genai_errors.APIError as exc:
            code = getattr(exc, "code", None)
            status = str(getattr(exc, "status", "") or "").upper()
            if (code == 404 or status == "NOT_FOUND") and idx < len(candidates) - 1:
                last_exc = exc
                continue
            raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("No Gemini model candidates configured")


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
    if amount > 0 and any(tok in lowered for tok in ("udhaar", "likh", "aata", "tel", "chawal", "sugar", "dal", "credit", "udri")):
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
    if "upi" in lowered:
        return VoiceExtraction(
            transcript=cleaned,
            detected_language="en",
            tts_locale="en-IN",
            intent="chat",
            spoken_reply=(
                "UPI stands for Unified Payments Interface, an instant bank-to-bank payment system in India. "
                "Customers can scan your Zabaani UPI QR code with any app like PhonePe, Google Pay, or Paytm to pay directly into your bank account. "
                "It works 24 hours a day with zero cash handling."
            ),
        )
    is_ascii = all(ord(c) < 128 for c in cleaned)
    return VoiceExtraction(
        transcript=cleaned,
        detected_language="en" if is_ascii else "hinglish",
        tts_locale="en-IN" if is_ascii else "hi-IN",
        intent="chat",
        spoken_reply=(
            "I am running in offline demo mode right now, so I can log sample khata entries, check balances, and explain basic shop topics. "
            "For full live answers in any language, add your Gemini API key in Settings. "
            "You can also tap any example phrase below to test credit, payment, or summary entries."
            if is_ascii
            else "Abhi main offline demo mode mein hoon, isliye main sample khata entries aur basic sawaalon ka jawab de sakta hoon. "
            "Kisi bhi bhasha mein poora live jawab paane ke liye Settings mein apna Gemini API key daalein. "
            "Aap neeche diye gaye example phrases bhi dabakar test kar sakte hain."
        ),
    )


def extract_from_audio(
    audio_bytes: bytes,
    mime_type: str | None = None,
    api_key_override: str | None = None,
    clip_name: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> VoiceExtraction:
    """Send raw audio bytes directly to Gemini 2.5 Flash for transcription and JSON extraction."""
    if is_demo_mode() and not is_valid_api_key(api_key_override):
        return _match_demo_audio_fixture(clip_name=clip_name)

    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    clean_mime = normalize_audio_mime_type(mime_type)
    client = genai.Client(api_key=api_key)
    prompt_parts: list[object] = [
        types.Part.from_bytes(data=audio_bytes, mime_type=clean_mime),
    ]
    ledger_ctx = _build_ledger_context_snapshot()
    hist_ctx = _format_history_block(history)
    ctx_lines = ["Listen to the user's audio and extract the structured JSON response."]
    if ledger_ctx:
        ctx_lines.append(f"Real Ledger Snapshot (use only these real figures if asked):\n{ledger_ctx}")
    if hist_ctx:
        ctx_lines.append(f"Recent Conversation:\n{hist_ctx}")
    prompt_parts.append("\n\n".join(ctx_lines))

    response = _generate_content_with_fallback(
        client,
        contents=prompt_parts,
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=VoiceExtraction,
            temperature=0.2,
        ),
    )
    return _parse_response(response)


def extract_from_text(
    phrase: str,
    api_key_override: str | None = None,
    history: list[dict[str, str]] | None = None,
) -> VoiceExtraction:
    """Extract structured khata intent or conversational answer using Gemini 2.5 Flash."""
    if is_demo_mode() and not is_valid_api_key(api_key_override):
        return _match_demo_text_fixture(phrase)

    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    client = genai.Client(api_key=api_key)
    ledger_ctx = _build_ledger_context_snapshot()
    hist_ctx = _format_history_block(history)
    prompt_sections = [
        f"User utterance: {phrase.strip()}\nKeep `transcript` faithful to the utterance and return the structured JSON response."
    ]
    if ledger_ctx:
        prompt_sections.append(f"Real Ledger Snapshot (use only these real figures if asked):\n{ledger_ctx}")
    if hist_ctx:
        prompt_sections.append(f"Recent Conversation:\n{hist_ctx}")

    response = _generate_content_with_fallback(
        client,
        contents=["\n\n".join(prompt_sections)],
        config=types.GenerateContentConfig(
            system_instruction=_SYSTEM_INSTRUCTION,
            response_mime_type="application/json",
            response_schema=VoiceExtraction,
            temperature=0.2,
        ),
    )
    result = _parse_response(response)
    if not result.transcript:
        result.transcript = phrase.strip()
    return result


def synthesize_speech_wav(
    text: str,
    locale: str = "en-IN",
    api_key_override: str | None = None,
) -> bytes:
    """Synthesize spoken WAV audio via Gemini TTS model for browsers lacking a local voice."""
    api_key = resolve_gemini_api_key(api_key_override)
    if not is_valid_api_key(api_key):
        raise RuntimeError("key not set")

    clean_text = " ".join((text or "").split())[:1200]
    if not clean_text:
        raise ValueError("Text is required for speech synthesis.")

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=get_gemini_tts_model(),
        contents=f"Read aloud naturally in {locale}: {clean_text}",
        config=types.GenerateContentConfig(
            response_modalities=["AUDIO"],
            speech_config=types.SpeechConfig(
                voice_config=types.VoiceConfig(
                    prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name="Kore")
                )
            ),
        ),
    )

    raw_audio: bytes | None = None
    mime_type = ""
    for cand in getattr(response, "candidates", None) or []:
        content = getattr(cand, "content", None)
        for part in getattr(content, "parts", None) or []:
            inline = getattr(part, "inline_data", None)
            if inline is not None and getattr(inline, "data", None):
                raw_audio = bytes(inline.data)
                mime_type = str(getattr(inline, "mime_type", "") or "").lower()
                break
        if raw_audio:
            break

    if not raw_audio:
        raise ValueError("Gemini TTS returned no audio data.")

    if raw_audio.startswith(b"RIFF") or "wav" in mime_type:
        return raw_audio

    # Gemini TTS emits raw 24 kHz 16-bit mono linear PCM (audio/L16 or audio/pcm)
    sample_rate = 24000
    rate_match = re.search(r"rate=(\d+)", mime_type)
    if rate_match:
        sample_rate = int(rate_match.group(1))
    wav_buf = io.BytesIO()
    with wave.open(wav_buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(raw_audio)
    return wav_buf.getvalue()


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
    response = _generate_content_with_fallback(
        client,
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
    response = _generate_content_with_fallback(
        client,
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
