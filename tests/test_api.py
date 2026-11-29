"""API endpoint tests covering keyless startup, page load, and mocked Gemini flows."""

from __future__ import annotations

from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

import app.main as main_module
from app.models import ExtractedItem, VoiceExtraction


def test_health_and_status_without_env_key(client: TestClient) -> None:
    health_res = client.get("/health")
    assert health_res.status_code == 200
    health_data = health_res.json()
    assert health_data["status"] == "ok"
    assert health_data["api_key_configured"] is False
    assert health_data["key_status"] == "key not set"

    status_res = client.get("/api/status")
    assert status_res.status_code == 200
    status_data = status_res.json()
    assert status_data["status"] == "key not set"
    assert status_data["api_key_configured"] is False


def test_placeholder_api_key_treated_as_key_not_set(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "your_gemini_api_key_here")
    res = client.get("/api/status")
    assert res.status_code == 200
    assert res.json()["status"] == "key not set"
    assert res.json()["api_key_configured"] is False


def test_main_page_and_static_assets_load_200_without_env(client: TestClient) -> None:
    page = client.get("/")
    assert page.status_code == 200
    assert "Zabaani" in page.text
    assert "Tap to Speak" in page.text
    assert "X-Content-Type-Options" in page.headers

    css = client.get("/static/styles.css")
    assert css.status_code == 200

    js = client.get("/static/app.js")
    assert js.status_code == 200


def test_voice_endpoint_returns_key_not_set_cleanly_when_missing(client: TestClient) -> None:
    res = client.post(
        "/api/voice",
        files={"audio": ("sample.webm", b"dummy-audio-bytes", "audio/webm")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "key_not_set"
    assert body["message"] == "key not set"
    assert body["api_key_configured"] is False


def test_voice_phrase_endpoint_returns_key_not_set_cleanly_when_missing(
    client: TestClient,
) -> None:
    res = client.post(
        "/api/voice/text",
        json={"text": "Priya ka total baaki kitna hai?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "key_not_set"
    assert body["message"] == "key not set"


def test_voice_audio_end_to_end_with_mocked_gemini(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaMockedKeyForUnitTests12345")

    def fake_extract_audio(_audio_bytes: bytes, mime_type: str | None = None) -> VoiceExtraction:
        assert mime_type == "audio/webm;codecs=opus"
        return VoiceExtraction(
            transcript="Ramesh ko 2 kilo aata 90 rupaye aur 1 liter tel 140 rupaye udhaar likh do",
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name="Ramesh",
            items=[
                ExtractedItem(name="aata", quantity="2 kilo", price=90.0),
                ExtractedItem(name="tel", quantity="1 liter", price=140.0),
            ],
            total_amount=230.0,
            spoken_reply="Ramesh ke khaate mein ₹230 udhaar likh diya.",
        )

    monkeypatch.setattr(main_module, "extract_from_audio", fake_extract_audio)

    res = client.post(
        "/api/voice",
        files={"audio": ("clip.webm", b"\x1a\x45\xdf\xa3mock", "audio/webm")},
        data={"mime_type": "audio/webm;codecs=opus"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["status"] == "success"
    assert body["intent"] == "add_credit"
    assert body["customer_name"] == "Ramesh"
    assert body["total_amount"] == 230.0
    # Seeded Ramesh had 380 -> now 380 + 230 = 610
    assert body["customer"]["balance"] == 610.0
    # Total seeded receivable was 985 -> now 985 + 230 = 1215
    assert body["total_receivable"] == 1215.0
    assert body["whatsapp_url"].startswith("https://wa.me/?text=")
    decoded_wa = unquote(body["whatsapp_url"].split("text=", 1)[1])
    assert "Ramesh" in decoded_wa
    assert "aata" in decoded_wa
    assert "610" in decoded_wa


def test_voice_phrase_check_balance_reads_exact_sqlite_balance(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaMockedKeyForUnitTests12345")

    def fake_extract_text(phrase: str) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="check_balance",
            customer_name="Priya",
            items=[],
            total_amount=0.0,
            spoken_reply="Priya ka balance check ho raha hai.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_extract_text)

    res = client.post(
        "/api/voice/text",
        json={"text": "Priya ka total baaki kitna hai?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["intent"] == "check_balance"
    assert body["total_amount"] == 425.0
    assert "425" in body["spoken_reply"]


def test_voice_payment_flow_and_gemini_service_client_call(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types as py_types
    from app import gemini_service

    assert gemini_service.normalize_audio_mime_type("audio/webm;codecs=opus") == "audio/webm"
    assert gemini_service.normalize_audio_mime_type("audio/mp4;codecs=mp4a.40.2") == "audio/mp4"
    assert gemini_service.normalize_audio_mime_type(None) == "audio/webm"

    monkeypatch.setenv("GEMINI_API_KEY", "AIzaMockedKeyForUnitTests12345")

    captured_calls: list[dict[str, object]] = []

    class FakeModels:
        def generate_content(self, **kwargs):
            captured_calls.append(kwargs)
            parsed = VoiceExtraction(
                transcript="Suresh ne 180 rupaye jama kar diye",
                detected_language="hinglish",
                tts_locale="hi-IN",
                intent="record_payment",
                customer_name="Suresh",
                items=[],
                total_amount=180.0,
                spoken_reply="Suresh ke ₹180 jama ho gaye.",
            )
            return py_types.SimpleNamespace(parsed=parsed, text=parsed.model_dump_json())

    class FakeClient:
        def __init__(self, api_key: str):
            self.api_key = api_key
            self.models = FakeModels()

    monkeypatch.setattr(gemini_service.genai, "Client", FakeClient)

    res = client.post(
        "/api/voice",
        files={"audio": ("pay.ogg", b"fake-ogg-bytes", "audio/ogg;codecs=opus")},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["intent"] == "record_payment"
    # Seeded Suresh had 180 -> 180 - 180 = 0
    assert body["customer"]["balance"] == 0.0
    assert body["total_receivable"] == 805.0  # 380 (Ramesh) + 425 (Priya)
    assert len(captured_calls) == 1
    assert captured_calls[0]["model"] == "gemini-2.5-flash"


def test_header_api_key_override_and_icon_routes(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    icon = client.get("/favicon.ico")
    assert icon.status_code == 200
    assert "image/svg+xml" in icon.headers["content-type"]

    # Without header or env, still key not set
    assert client.get("/api/status").json()["status"] == "key not set"

    # With X-Gemini-Api-Key header, status reports ready
    res = client.get("/api/status", headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"})
    assert res.status_code == 200
    assert res.json()["status"] == "ready"
    assert res.json()["api_key_configured"] is True

    def fake_extract_with_override(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        assert api_key_override == "AIzaSessionOverrideKey12345"
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="check_balance",
            customer_name="Ramesh",
            spoken_reply="Ramesh ka kul baaki ₹380 hai.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_extract_with_override)
    phrase_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Ramesh ka baaki kitna hai?"},
    )
    assert phrase_res.status_code == 200
    assert phrase_res.json()["ok"] is True
    assert phrase_res.json()["total_amount"] == 380.0


def test_invalid_gemini_api_error_returns_clean_message(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from google.genai import errors as genai_errors

    def fake_bad_key(*_args, **_kwargs):
        raise genai_errors.ClientError(
            400,
            {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key.", "status": "INVALID_ARGUMENT"}},
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_bad_key)
    res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaInvalidKey12345"},
        json={"text": "Priya ka baaki kitna hai?"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "error"
    assert "Invalid or unauthorized Gemini API key" in body["message"]


def test_voice_daily_summary_intent_and_endpoint(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from datetime import datetime, timedelta, timezone

    ist = timezone(timedelta(hours=5, minutes=30))
    today_ist = datetime.now(ist).date()
    ledger = client.get("/api/ledger").json()
    expected_credit_today = 0.0
    expected_paid_today = 0.0
    for c in ledger["customers"]:
        for tx in c["transactions"]:
            tx_dt = datetime.fromisoformat(tx["created_at"]).astimezone(ist)
            if tx_dt.date() == today_ist:
                if tx["tx_type"] == "credit":
                    expected_credit_today += tx["total_amount"]
                else:
                    expected_paid_today += tx["total_amount"]

    # Add a fresh credit & payment right now so today's totals are always > 0 even at 00:01 IST
    def fake_credit_now(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name="Ramesh",
            items=[ExtractedItem(name="Chini", quantity="1 kilo", price=50.0)],
            total_amount=50.0,
            spoken_reply="Ramesh ke ₹50 likh diye.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_credit_now)
    client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Ramesh ko 1 kilo chini 50 likho"},
    )
    expected_credit_today += 50.0

    summary_res = client.get("/api/summary/today")
    assert summary_res.status_code == 200
    summary_data = summary_res.json()
    assert summary_data["total_credit_today"] == expected_credit_today
    assert summary_data["total_paid_today"] == expected_paid_today
    assert summary_data["total_receivable"] == 1035.0

    def fake_daily_summary(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="daily_summary",
            customer_name="",
            spoken_reply="Aaj ka hisaab nikaal rahe hain.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_daily_summary)
    res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Aaj ka total hisaab batao"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["intent"] == "daily_summary"
    assert body["daily_summary"]["total_credit_today"] == expected_credit_today
    assert body["daily_summary"]["total_paid_today"] == expected_paid_today
    assert body["daily_summary"]["total_receivable"] == 1035.0
    assert "1,035" in body["spoken_reply"]


def test_inline_edit_transaction_amount_and_upi_refresh(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_misheard_credit(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name="Meera",
            items=[ExtractedItem(name="Rice", quantity="5 kilo", price=250.0)],
            total_amount=250.0,
            spoken_reply="Meera ke khaate mein ₹250 likh diya.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_misheard_credit)
    voice_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Meera ko 5 kilo rice 350 rupaye udhaar likho"},
    ).json()

    tx_id = voice_res["transaction"]["id"]
    assert voice_res["upi_url"] == "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=250&cu=INR"

    # Shopkeeper fixes misheard 250 -> 350 inline
    patch_res = client.patch(f"/api/transactions/{tx_id}", json={"total_amount": 350.0})
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["transaction"]["total_amount"] == 350.0
    assert patched["customer"]["balance"] == 350.0
    assert patched["total_receivable"] == 985.0 + 350.0
    assert patched["upi_url"] == "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=350&cu=INR"
    decoded_wa = unquote(patched["whatsapp_url"].split("text=", 1)[1])
    assert "upi://pay?pa=zabaani.shop@upi" in decoded_wa
    assert "am=350" in decoded_wa

    assert client.patch("/api/transactions/999999", json={"total_amount": 100.0}).status_code == 404
    assert client.patch(f"/api/transactions/{tx_id}", json={"total_amount": 0}).status_code == 422


def test_concurrent_voice_requests_do_not_block_event_loop(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio
    import time
    import httpx

    # Legacy 1-arg signature ensures TypeError compatibility shim stays intact inside threadpool
    def fake_slow_extract(phrase: str) -> VoiceExtraction:
        time.sleep(1.0)
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="check_balance",
            customer_name="Ramesh",
            spoken_reply="Ramesh ka balance ₹380 hai.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_slow_extract)

    async def _run_pair():
        transport = httpx.ASGITransport(app=main_module.app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as ac:
            t0 = time.perf_counter()
            r1, r2 = await asyncio.gather(
                ac.post(
                    "/api/voice/text",
                    headers={"X-Gemini-Api-Key": "AIzaConcurrentKey12345"},
                    json={"text": "Ramesh ka baaki"},
                ),
                ac.post(
                    "/api/voice/text",
                    headers={"X-Gemini-Api-Key": "AIzaConcurrentKey12345"},
                    json={"text": "Ramesh balance"},
                ),
            )
            elapsed = time.perf_counter() - t0
            return r1, r2, elapsed

    r1, r2, elapsed = asyncio.run(_run_pair())
    assert r1.status_code == 200 and r1.json()["ok"] is True
    assert r2.status_code == 200 and r2.json()["ok"] is True
    assert elapsed < 1.6, f"Expected concurrent requests ~1s, took {elapsed:.2f}s"


def test_fuzzy_customer_matching_suggestions_and_confirm_new(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 1. Near-miss payment ("Rameshwar") returns suggestion "Ramesh" without creating a customer
    def fake_payment_rameshwar(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="record_payment",
            customer_name="Rameshwar",
            total_amount=100.0,
            spoken_reply="Rameshwar ke ₹100 jama kiye.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_payment_rameshwar)
    res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Rameshwar ne 100 jama kiye"},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "needs_clarification"
    assert body["suggestions"] == ["Ramesh"]
    assert body["can_confirm_new"] is False
    assert client.get("/api/ledger").json()["customer_count"] == 3

    # 2. Exact honorific payment ("Ramesh ji") still works cleanly
    def fake_payment_ramesh_ji(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="record_payment",
            customer_name="Ramesh ji",
            total_amount=80.0,
            spoken_reply="Ramesh ke ₹80 jama ho gaye.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_payment_ramesh_ji)
    ok_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Ramesh ji ne 80 jama kiye"},
    ).json()
    assert ok_res["ok"] is True
    assert ok_res["customer"]["name"] == "Ramesh"
    assert ok_res["customer"]["balance"] == 300.0

    # 3. Near-miss check_balance returns suggestions and creates no customer
    def fake_balance_rameshwar(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="en",
            tts_locale="en-IN",
            intent="check_balance",
            customer_name="Rameshwar",
            spoken_reply="Checking balance for Rameshwar.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_balance_rameshwar)
    bal_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "What is Rameshwar's balance?"},
    ).json()
    assert bal_res["status"] == "needs_clarification"
    assert bal_res["suggestions"] == ["Ramesh"]
    assert client.get("/api/ledger").json()["customer_count"] == 3

    # 4. Near-miss add_credit asks confirmation unless confirm_new=True
    def fake_credit_rameshwar(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name="Rameshwar",
            items=[ExtractedItem(name="Atta", quantity="1 kilo", price=50.0)],
            total_amount=50.0,
            spoken_reply="Rameshwar ke ₹50 udhaar likh diye.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_credit_rameshwar)
    unconfirmed = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Rameshwar ko 1 kilo atta 50 udhaar"},
    ).json()
    assert unconfirmed["ok"] is False
    assert unconfirmed["status"] == "needs_clarification"
    assert unconfirmed["suggestions"] == ["Ramesh"]
    assert unconfirmed["can_confirm_new"] is True
    assert client.get("/api/ledger").json()["customer_count"] == 3

    confirmed = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaSessionOverrideKey12345"},
        json={"text": "Rameshwar ko 1 kilo atta 50 udhaar", "confirm_new": True},
    ).json()
    assert confirmed["ok"] is True
    assert confirmed["customer"]["name"] == "Rameshwar"
    assert confirmed["customer"]["balance"] == 50.0
    assert client.get("/api/ledger").json()["customer_count"] == 4

    # Frontend renders suggestion chips without innerHTML sinks
    assert 'id="result-suggestions-container"' in client.get("/").text
    assert "Did you mean" in client.get("/static/app.js").text


def test_delete_customer_confirmation_dialog_contract(client: TestClient) -> None:
    html = client.get("/").text
    js = client.get("/static/app.js").text

    assert 'id="delete-customer-dialog"' in html
    assert 'closedby="any"' in html
    assert 'id="delete-customer-name"' in html
    assert 'id="delete-customer-summary"' in html
    assert 'id="cancel-delete-customer-btn"' in html
    assert 'id="confirm-delete-customer-btn"' in html

    assert "window.confirm" not in js
    assert ".innerHTML" not in js
    assert "openDeleteCustomerDialog" in js
    assert "deleteCustomerBtn" in js
    assert "result === 'confirm'" in js
    assert "trigger.focus()" in js


def test_recovery_endpoint_and_chase_today_ui(client: TestClient) -> None:
    res = client.get("/api/recovery")
    assert res.status_code == 200
    data = res.json()

    # Realistic seeded aging: Suresh 180 (35d -> 30+d, score=6300), Priya 425 (14d -> 8-30d, score=5950), Ramesh 380 (0d -> 0-7d, score=0)
    assert [item["name"] for item in data["items"]] == ["Suresh", "Priya", "Ramesh"]
    assert data["total_pending"] == 985.0
    assert data["total_8_30"] == 425.0
    assert data["total_30_plus"] == 180.0

    suresh = data["items"][0]
    assert suresh["balance"] == 180.0
    assert suresh["aging"]["days_30_plus"] == 180.0
    assert suresh["aging"]["oldest_days"] >= 30

    priya = data["items"][1]
    assert priya["balance"] == 425.0
    assert priya["aging"]["days_0_7"] == 0.0
    assert priya["aging"]["days_8_30"] == 425.0
    assert priya["aging"]["days_30_plus"] == 0.0
    decoded_msg = unquote(priya["whatsapp_reminder_url"].split("text=", 1)[1])
    assert "Priya" in decoded_msg
    assert "425" in decoded_msg
    assert "upi://pay?pa=" in decoded_msg

    # Verify UI markup & single-step Remind All logic
    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert 'id="recovery-section"' in html
    assert 'id="remind-all-btn"' in html
    assert "Chase Today" in html
    assert ".innerHTML" not in js
    assert "state.recoveryCursor += 1" in js


def test_mobile_bottom_nav_hash_routes_and_accessibility_intact(client: TestClient) -> None:
    html = client.get("/").text
    css = client.get("/static/styles.css").text
    js = client.get("/static/app.js").text

    # Skip link, live regions, focus-visible, reduced motion, and forced-colors preserved
    assert 'class="skip-link visually-hidden"' in html
    assert 'id="live-polite"' in html and 'aria-live="polite"' in html
    assert 'id="live-assertive"' in html and 'aria-live="assertive"' in html
    assert ":focus-visible" in css
    assert "prefers-reduced-motion" in css
    assert "forced-colors: active" in css

    # Bottom nav with ASCII hash routes (#home, #khata, #reports, #settings) & central mobile mic
    assert 'id="primary-nav"' in html
    for route in ("#home", "#khata", "#reports", "#settings"):
        assert f'href="{route}"' in html
    assert 'id="mobile-center-mic-btn"' in html
    assert 'id="settings-section"' in html
    assert "aria-current" in css and "aria-current" in js
    assert ".innerHTML" not in js


def test_demo_mode_offline_fixtures_never_calls_gemini(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app import gemini_service

    # By default demo_mode is False
    assert client.get("/api/status").json()["demo_mode"] is False

    # Enable DEMO_MODE=1 without any GEMINI_API_KEY and forbid any genai.Client call
    monkeypatch.setenv("DEMO_MODE", "1")
    monkeypatch.setattr(
        gemini_service.genai,
        "Client",
        lambda *_a, **_kw: (_ for _ in ()).throw(AssertionError("Gemini must not be called in DEMO_MODE")),
    )

    status = client.get("/api/status").json()
    assert status["demo_mode"] is True
    assert status["api_key_configured"] is False

    # Text phrases demo end-to-end
    r1 = client.post("/api/voice/text", json={"text": "Priya ka total baaki kitna hai?"}).json()
    assert r1["ok"] is True and r1["demo_mode"] is True and r1["total_amount"] == 425.0

    r2 = client.post("/api/voice/text", json={"text": "Suresh ne 500 rupaye jama kar diye"}).json()
    assert r2["ok"] is True and r2["customer"]["balance"] == -320.0  # 180 - 500 = -320 advance

    # Audio clip matched by stem offline
    r3 = client.post(
        "/api/voice",
        files={"audio": ("kannada_credit.webm", b"fake-clip-bytes", "audio/webm")},
    ).json()
    assert r3["ok"] is True and r3["detected_language"] == "kn"
    assert r3["customer"]["name"] == "Ramesh"
    assert r3["customer"]["balance"] == 500.0  # 380 + 120

    # Fallback audio clip
    r4 = client.post(
        "/api/voice",
        files={"audio": ("mic_note.webm", b"fake-mic-bytes", "audio/webm")},
    ).json()
    assert r4["ok"] is True and r4["customer"]["balance"] == 730.0  # 500 + 230

    assert 'id="demo-mode-banner"' in client.get("/").text
    assert "Demo mode" in client.get("/static/app.js").text


def test_shop_pin_optional_auth_cookie_and_rate_limit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Unset SHOP_PIN keeps existing behavior unchanged
    st_open = client.get("/api/status").json()
    assert st_open["pin_required"] is False
    assert st_open["pin_authenticated"] is True

    monkeypatch.setenv("SHOP_PIN", "2468")
    main_module._auth_failures.clear()

    # /health and /api/status remain reachable cleanly
    assert client.get("/health").status_code == 200
    st_locked = client.get("/api/status").json()
    assert st_locked["pin_required"] is True
    assert st_locked["pin_authenticated"] is False

    # Protected /api/* endpoints fail closed with 401 when unauthenticated
    for method, path, kwargs in (
        ("get", "/api/ledger", {}),
        ("get", "/api/recovery", {}),
        ("get", "/api/summary/today", {}),
        ("post", "/api/voice/text", {"json": {"text": "Ramesh balance"}}),
        ("delete", "/api/customers/1", {}),
    ):
        res = getattr(client, method)(path, **kwargs)
        assert res.status_code == 401
        assert "X-Content-Type-Options" in res.headers

    # Tampered cookie must also return 401
    client.cookies.set("zabaani_session", "9999999999.nonce.deadbeef")
    assert client.get("/api/ledger").status_code == 401
    client.cookies.clear()

    # Rate limit triggers 429 after 5 failed attempts
    for _ in range(5):
        bad = client.post("/api/auth", json={"pin": "0000"})
        assert bad.status_code == 401
    limited = client.post("/api/auth", json={"pin": "2468"})
    assert limited.status_code == 429
    assert "Retry-After" in limited.headers

    # Fresh window unlocks cleanly and sets signed HttpOnly cookie
    main_module._auth_failures.clear()
    ok_auth = client.post("/api/auth", json={"pin": "2468"})
    assert ok_auth.status_code == 200
    assert ok_auth.json()["authenticated"] is True
    assert "zabaani_session=" in ok_auth.headers.get("set-cookie", "")
    assert "httponly" in ok_auth.headers.get("set-cookie", "").lower()

    assert client.get("/api/status").json()["pin_authenticated"] is True
    assert client.get("/api/ledger").status_code == 200

    # Logout re-locks API access
    client.post("/api/auth/logout")
    assert client.get("/api/ledger").status_code == 401
    assert 'id="pin-lock-section"' in client.get("/").text


def test_photo_to_khata_import_preview_and_commit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.models import ImportExtraction, ImportedCustomer, ImportedEntry

    # 1. Keyless mode returns key_not_set cleanly
    keyless = client.post(
        "/api/import/photo",
        files={"photo": ("page.jpg", b"\xff\xd8\xff\xe0fake-jpeg", "image/jpeg")},
    )
    assert keyless.status_code == 200
    assert keyless.json()["status"] == "key_not_set"
    assert keyless.json()["ok"] is False

    # 2. Mocked Gemini photo preview extracts rows WITHOUT writing to DB yet
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaMockedVisionKey12345")

    def fake_photo_extract(
        image_bytes: bytes, mime_type: str | None = None, api_key_override: str | None = None
    ) -> ImportExtraction:
        assert mime_type == "image/png"
        assert image_bytes.startswith(b"\x89PNG")
        return ImportExtraction(
            customers=[
                ImportedCustomer(
                    name="Geeta",
                    balance=320.0,
                    entries=[ImportedEntry(description="Notebook carry forward", amount=320.0)],
                ),
                ImportedCustomer(name="Manoj", balance=150.0, entries=[]),
            ],
            notes="2 customers scanned clearly.",
        )

    monkeypatch.setattr(main_module, "extract_import_from_photo", fake_photo_extract)

    # Non-image file rejected cleanly
    bad_mime = client.post(
        "/api/import/photo",
        files={"photo": ("notes.txt", b"hello", "text/plain")},
    ).json()
    assert bad_mime["ok"] is False and bad_mime["status"] == "error"

    preview_res = client.post(
        "/api/import/photo",
        files={"photo": ("khata.png", b"\x89PNG\r\n\x1a\nmock", "image/png")},
    ).json()
    assert preview_res["ok"] is True
    assert preview_res["status"] == "preview"
    assert [c["name"] for c in preview_res["customers"]] == ["Geeta", "Manoj"]

    # Nothing persisted before explicit commit!
    assert client.get("/api/ledger").json()["customer_count"] == 3
    assert client.get("/api/ledger").json()["total_receivable"] == 985.0

    # 3. User edits preview (e.g., changes Manoj 150 -> 175) and confirms commit
    edited_rows = [
        preview_res["customers"][0],
        {"name": "Manoj", "balance": 175.0, "entries": []},
    ]
    commit_res = client.post("/api/import/commit", json={"customers": edited_rows})
    assert commit_res.status_code == 200
    commit_body = commit_res.json()
    assert commit_body["ok"] is True
    assert commit_body["imported_count"] == 2
    assert commit_body["total_receivable"] == 985.0 + 320.0 + 175.0

    ledger_after = client.get("/api/ledger").json()
    assert ledger_after["customer_count"] == 5
    by_name = {c["name"]: c["balance"] for c in ledger_after["customers"]}
    assert by_name["Geeta"] == 320.0
    assert by_name["Manoj"] == 175.0

    # UI upload & editable preview elements present without innerHTML
    html = client.get("/").text
    assert 'id="photo-import-details"' in html
    assert 'id="photo-import-preview"' in html
    assert 'id="confirm-photo-import-btn"' in html


def test_ask_ledger_allow_listed_tools_and_unknown_function_rejection(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import types as py_types
    from app import gemini_service

    # 1. Keyless returns key_not_set cleanly
    keyless = client.post("/api/ask", json={"question": "Sabse zyada udhaar kisne liya?"})
    assert keyless.status_code == 200
    assert keyless.json()["status"] == "key_not_set"

    monkeypatch.setenv("GEMINI_API_KEY", "AIzaMockedAskKey12345")

    # 2. Mock Gemini returning allow-listed top_debtors function call
    class FakeModelsTopDebtor:
        def generate_content(self, **_kwargs):
            return py_types.SimpleNamespace(
                function_calls=[py_types.SimpleNamespace(name="top_debtors", args={"limit": 3})],
                text="",
            )

    class FakeClientTop:
        def __init__(self, api_key: str):
            self.models = FakeModelsTopDebtor()

    monkeypatch.setattr(gemini_service.genai, "Client", FakeClientTop)
    res = client.post("/api/ask", json={"question": "Sabse zyada udhaar kisne liya?"}).json()
    assert res["ok"] is True
    assert res["function_name"] == "top_debtors"
    assert res["data"][0]["name"] == "Priya"
    assert res["data"][0]["balance"] == 425.0
    assert "Priya" in res["spoken_reply"] and "425" in res["spoken_reply"]

    # 3. Unknown / arbitrary SQL function call MUST be rejected without altering DB
    class FakeModelsUnsafe:
        def generate_content(self, **_kwargs):
            return py_types.SimpleNamespace(
                function_calls=[
                    py_types.SimpleNamespace(name="execute_sql", args={"sql": "DROP TABLE customers;"})
                ],
                text="",
            )

    class FakeClientUnsafe:
        def __init__(self, api_key: str):
            self.models = FakeModelsUnsafe()

    monkeypatch.setattr(gemini_service.genai, "Client", FakeClientUnsafe)
    bad = client.post("/api/ask", json={"question": "Delete everything"}).json()
    assert bad["ok"] is False
    assert bad["status"] == "error"
    assert client.get("/api/ledger").json()["customer_count"] == 3

    # 4. Direct allow-listed function tests
    assert gemini_service.execute_allowed_ledger_tool("customer_balance", {"name": "Ramesh"})["balance"] == 380.0
    assert gemini_service.execute_allowed_ledger_tool("total_credit", {"period": "all"})["total_receivable"] == 985.0
    assert isinstance(gemini_service.execute_allowed_ledger_tool("overdue_customers", {"days": 0}), list)
    with pytest.raises(ValueError):
        gemini_service.execute_allowed_ledger_tool("raw_sql", {"query": "SELECT 1"})

    # 5. UI exposes Ask Your Khata text & voice entry
    html = client.get("/").text
    assert 'id="ask-ledger-section"' in html
    assert 'id="ask-ledger-input"' in html
    assert 'id="ask-ledger-mic-btn"' in html


def test_voice_credit_fills_remembered_item_price_and_allows_edit(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fake_unpriced_aata(phrase: str, api_key_override: str | None = None) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name="Ramesh",
            items=[ExtractedItem(name="aata", quantity="2 kilo", price=0.0)],
            total_amount=0.0,
            spoken_reply="Ramesh ke khaate mein 2 kilo aata likh diya.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_unpriced_aata)
    res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaMockedKey12345"},
        json={"text": "Ramesh ko 2 kilo aata"},
    ).json()

    assert res["ok"] is True
    assert res["total_amount"] == 90.0  # Filled from seeded '2 kilo Aata = 90'
    assert res["items"][0]["price"] == 90.0
    assert res["items"][0]["price_source"] == "remembered"
    assert res["transaction"]["items"][0]["price_source"] == "remembered"
    assert res["customer"]["balance"] == 470.0  # 380 + 90

    # User can edit the remembered amount via inline edit PATCH endpoint
    tx_id = res["transaction"]["id"]
    patched = client.patch(f"/api/transactions/{tx_id}", json={"total_amount": 100.0}).json()
    assert patched["customer"]["balance"] == 480.0
    assert "remembered" in client.get("/static/app.js").text


def test_pwa_manifest_service_worker_icons_and_offline_queue(client: TestClient) -> None:
    manifest_res = client.get("/manifest.webmanifest")
    assert manifest_res.status_code == 200
    manifest = manifest_res.json()
    assert manifest["start_url"] == "/"
    assert manifest["display"] == "standalone"
    sizes = {icon["sizes"]: icon["src"] for icon in manifest["icons"]}
    assert "192x192" in sizes and "512x512" in sizes

    for src in sizes.values():
        icon_res = client.get(src)
        assert icon_res.status_code == 200
        assert icon_res.content.startswith(b"\x89PNG\r\n\x1a\n")

    sw_res = client.get("/sw.js")
    assert sw_res.status_code == 200
    assert sw_res.headers.get("service-worker-allowed") == "/"
    assert "/api/ledger" in sw_res.text
    assert "/static/tailwind.css" in sw_res.text

    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert 'href="/manifest.json"' in html
    assert 'id="offline-status-badge"' in html
    assert "serviceWorker.register('/sw.js'" in js
    assert "zabaani_offline_db" in js
    assert "window.addEventListener('online'" in js


def test_more_languages_tamil_telugu_marathi_bengali(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    cases = [
        ("ta", "ta-IN", "check_balance", "Priya", "425"),
        ("te", "te-IN", "add_credit", "Ramesh", "480"),
        ("mr", "mr-IN", "daily_summary", "", "1,085"),
        ("bn", "bn-IN", "record_payment", "Suresh", "80"),
    ]
    for lang, locale, intent, cust, expected_substr in cases:
        def fake_lang(phrase: str, _l=lang, _loc=locale, _int=intent, _c=cust) -> VoiceExtraction:
            return VoiceExtraction(
                transcript=phrase,
                detected_language=_l,
                tts_locale=_loc,
                intent=_int,
                customer_name=_c,
                items=[ExtractedItem(name="Item", quantity="1", price=100.0)] if _int == "add_credit" else [],
                total_amount=100.0 if _int in {"add_credit", "record_payment"} else 0.0,
                spoken_reply=f"Sample reply in {_l}.",
            )

        monkeypatch.setattr(main_module, "extract_from_text", fake_lang)
        res = client.post(
            "/api/voice/text",
            headers={"X-Gemini-Api-Key": "AIzaLangTestKey12345"},
            json={"text": f"test phrase {lang}"},
        ).json()
        assert res["ok"] is True
        assert res["detected_language"] == lang
        assert res["tts_locale"] == locale
        assert expected_substr in res["spoken_reply"]

    html = client.get("/").text
    js = client.get("/static/app.js").text
    for label in ("தமிழ்", "తెలుగు", "मराठी", "বাংলা"):
        assert label in html and label in js


def test_per_customer_credit_limits_near_limit_and_non_blocking_warning(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    ledger = client.get("/api/ledger").json()
    by_name = {c["name"]: c for c in ledger["customers"]}
    ramesh_id = by_name["Ramesh"]["id"]  # balance 380.0

    # Set limit to 450.0 -> 380 / 450 = 84.4% (>= 80% triggers near_limit=True)
    patch_res = client.patch(f"/api/customers/{ramesh_id}", json={"credit_limit": 450.0})
    assert patch_res.status_code == 200
    ramesh_patched = patch_res.json()
    assert ramesh_patched["credit_limit"] == 450.0
    assert ramesh_patched["near_limit"] is True

    # Verify below 80% clears near_limit (set limit 600 -> 380/600 = 63%)
    patch_high = client.patch(f"/api/customers/{ramesh_id}", json={"credit_limit": 600.0}).json()
    assert patch_high["near_limit"] is False

    # Re-set limit to 450 and cross it with +200 credit -> succeeds (non-blocking) + warns
    client.patch(f"/api/customers/{ramesh_id}", json={"credit_limit": 450.0})

    def fake_over_limit(phrase: str) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="en",
            tts_locale="en-IN",
            intent="add_credit",
            customer_name="Ramesh",
            items=[ExtractedItem(name="Oil", quantity="2 liter", price=200.0)],
            total_amount=200.0,
            spoken_reply="Added ₹200 for Ramesh.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_over_limit)
    voice_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaLimitKey12345"},
        json={"text": "Add 200 oil for Ramesh"},
    ).json()
    assert voice_res["ok"] is True
    assert voice_res["customer"]["balance"] == 580.0
    assert voice_res["customer"]["over_limit"] is True
    assert voice_res["customer"]["near_limit"] is False
    assert "450" in voice_res["limit_warning"]
    assert "limit" in voice_res["spoken_reply"].lower()

    # Global DEFAULT_CREDIT_LIMIT applies to customers without explicit per-customer limit (Priya 425 / 500 = 85%)
    monkeypatch.setenv("DEFAULT_CREDIT_LIMIT", "500")
    priya = [c for c in client.get("/api/ledger").json()["customers"] if c["name"] == "Priya"][0]
    assert priya["credit_limit"] == 500.0
    assert priya["near_limit"] is True
    assert priya["over_limit"] is False

    # Unknown customer PATCH returns 404
    assert client.patch("/api/customers/999999", json={"credit_limit": 500.0}).status_code == 404
    js_text = client.get("/static/app.js").text
    assert "Near limit" in js_text and "Over limit" in js_text


def test_correct_last_voice_intent_updates_latest_and_handles_empty_ledger(
    client: TestClient, monkeypatch: pytest.MonkeyPatch, tmp_path
) -> None:
    from app.db import init_db

    # 1. Seeded Ramesh's latest credit is ₹140 (total balance 380). Voice says "nahi, 350 tha"
    def fake_correct_last(phrase: str) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="correct_last",
            customer_name="",
            total_amount=350.0,
            spoken_reply="Theek hai, rakam ₹350 kar di.",
        )

    # First ensure deterministic latest transaction belongs to a known entry we just added
    def fake_add(phrase: str) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="add_credit",
            customer_name="Ramesh",
            items=[ExtractedItem(name="Rice", quantity="5 kilo", price=250.0)],
            total_amount=250.0,
            spoken_reply="Ramesh ke ₹250 likh diye.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_add)
    added = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaCorrectKey12345"},
        json={"text": "Ramesh ko 5 kilo rice 250 likho"},
    ).json()
    assert added["customer"]["balance"] == 630.0  # 380 + 250

    monkeypatch.setattr(main_module, "extract_from_text", fake_correct_last)
    corrected = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaCorrectKey12345"},
        json={"text": "nahi, 350 tha"},
    ).json()
    assert corrected["ok"] is True
    assert corrected["intent"] == "correct_last"
    assert corrected["transaction"]["id"] == added["transaction"]["id"]
    assert corrected["transaction"]["total_amount"] == 350.0
    assert corrected["customer"]["balance"] == 730.0  # 380 + 350
    assert corrected["total_receivable"] == 1335.0  # 985 + 350

    # 2. Empty ledger (no transactions) -> needs_clarification cleanly
    empty_db = tmp_path / "empty_correct.db"
    init_db(db_path=empty_db, seed=False)
    monkeypatch.setenv("DATABASE_PATH", str(empty_db))
    empty_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaCorrectKey12345"},
        json={"text": "nahi, 350 tha"},
    ).json()
    assert empty_res["ok"] is False
    assert empty_res["status"] == "needs_clarification"


def test_weekly_summary_endpoint_and_voice_intent(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    res = client.get("/api/summary/week")
    assert res.status_code == 200
    data = res.json()
    # Seeded data: Ramesh 290+290=580 credit & 200 paid in last 7 days; Priya (14d) & Suresh (35d) are older
    assert data["total_credit_week"] == 580.0
    assert data["total_paid_week"] == 200.0
    assert data["total_receivable"] == 985.0
    assert len(data["daily_series"]) == 7

    def fake_weekly(phrase: str) -> VoiceExtraction:
        return VoiceExtraction(
            transcript=phrase,
            detected_language="hinglish",
            tts_locale="hi-IN",
            intent="weekly_summary",
            customer_name="",
            spoken_reply="Is hafte ka hisaab.",
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_weekly)
    voice_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaWeeklyKey12345"},
        json={"text": "Is hafte ka hisaab batao"},
    ).json()
    assert voice_res["ok"] is True
    assert voice_res["intent"] == "weekly_summary"
    assert voice_res["weekly_summary"]["total_credit_week"] == 580.0
    assert "580" in voice_res["spoken_reply"]
    assert "200" in voice_res["spoken_reply"]
    assert "985" in voice_res["spoken_reply"]
    assert 'id="weekly-summary-section"' in client.get("/").text


def test_dashboard_kpi_series_top_debtors_and_svg_chart(client: TestClient) -> None:
    dash = client.get("/api/dashboard")
    assert dash.status_code == 200
    data = dash.json()
    assert data["today"]["total_credit_today"] == 580.0
    assert data["today"]["total_paid_today"] == 200.0
    assert data["today"]["total_receivable"] == 985.0
    assert len(data["daily_series"]) == 7
    # Top debtors ordered by highest pending balance
    assert [d["name"] for d in data["top_debtors"]] == ["Priya", "Ramesh", "Suresh"]
    assert data["top_debtors"][0]["balance"] == 425.0

    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert 'id="dashboard-section"' in html
    assert 'id="kpi-credit-today"' in html
    assert 'id="kpi-paid-today"' in html
    assert 'id="kpi-total-pending"' in html
    assert 'id="dashboard-svg-chart"' in html
    assert 'id="top-debtors-list"' in html
    assert 'min-h-[78px]' in html and 'h-[180px]' in html  # Reserved dimensions prevent CLS
    assert "renderDashboardSvgChart" in js
    assert ".innerHTML" not in js


def test_svg_icon_sprite_replaces_ui_emojis(client: TestClient) -> None:
    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert 'id="zabaani-icon-sprite"' in html
    assert "Lucide Icons" in html and "ISC License" in html
    for symbol in ("#icon-mic", "#icon-home", "#icon-book-open", "#icon-bar-chart-2", "#icon-settings", "#icon-qr-code", "#icon-message-circle", "#icon-x"):
        assert symbol in html
    for legacy_emoji in ("🎙", "🔊", "🔇", "🏠", "📒", "📊", "⚙", "💬", "📱", "↩", "📅"):
        assert legacy_emoji not in html
        assert legacy_emoji not in js
    assert "createSpriteIcon" in js
    assert ".innerHTML" not in js


def test_customer_cards_include_deterministic_avatars_and_status_chips(client: TestClient) -> None:
    js = client.get("/static/app.js").text
    css = client.get("/static/styles.css").text
    assert "getCustomerInitials" in js
    assert "getAvatarPaletteIndex" in js
    assert "customer-avatar--" in js
    assert "status-chip--overdue" in js and "Overdue" in js
    assert "status-chip--settled" in js and "Settled" in js
    assert "status-chip--near-limit" in js and "Near limit" in js
    for idx in range(6):
        assert f".customer-avatar--{idx}" in css
    assert ".innerHTML" not in js


def test_typography_fonts_fallback_stack_and_sw_caching(client: TestClient) -> None:
    html = client.get("/").text
    css = client.get("/static/styles.css").text
    sw = client.get("/sw.js").text
    assert "family=Inter" in html
    assert "Noto+Sans+Devanagari" in html
    assert "Noto+Sans+Kannada" in html
    assert "display=swap" in html
    assert '"Inter", "Noto Sans Devanagari", "Noto Sans Kannada", system-ui' in css
    assert "line-height: 1.5;" in css
    assert "text-wrap: balance;" in css
    assert "zabaani-fonts-v1" in sw
    assert "fonts.gstatic.com" in sw


def test_skeletons_undo_toast_and_empty_state_illustration(client: TestClient) -> None:
    html = client.get("/").text
    js = client.get("/static/app.js").text
    css = client.get("/static/styles.css").text
    assert 'id="toast-snackbar"' in html
    assert 'role="status"' in html and 'aria-live="polite"' in html
    assert 'id="toast-undo-btn"' in html
    assert "No matching khata accounts found" in html
    assert "<svg" in html.split('id="ledger-empty"')[1].split("No matching khata accounts found")[0]
    assert "renderLedgerSkeletons" in js
    assert "showToast" in js
    assert ".ledger-skeleton-card" in css
    assert ".toast-snackbar" in css
    # Alert roles remain intact on error/warning banners
    assert 'id="key-warning-banner" role="alert"' in html
    assert 'id="feedback-banner" role="alert"' in html
    assert 'id="pin-error-text" role="alert"' in html


def test_dark_mode_meta_css_tokens_and_large_text_toggle(client: TestClient) -> None:
    html = client.get("/").text
    css = client.get("/static/styles.css").text
    js = client.get("/static/app.js").text
    assert '<meta name="color-scheme" content="light dark">' in html
    assert 'id="theme-toggle-group"' in html
    assert 'data-theme-choice="dark"' in html
    assert 'id="large-text-toggle-btn"' in html
    assert "zabaani_theme" in html and "zabaani_large_text" in html
    assert "prefers-color-scheme: dark" in css
    assert "light-dark(" in css
    assert "html.text-large" in css
    assert "font-size: 112.5%;" in css
    assert "applyThemePreference" in js
    assert "applyLargeTextPreference" in js
    assert ".innerHTML" not in js


def test_statements_pdf_csv_export_and_sqlite_backup(client: TestClient, tmp_path) -> None:
    import csv
    import io
    import sqlite3

    # 1. CSV export covers seeded transactions with exact INR formatting
    csv_res = client.get("/api/export.csv")
    assert csv_res.status_code == 200
    assert "text/csv" in csv_res.headers["content-type"]
    rows = list(csv.DictReader(io.StringIO(csv_res.text)))
    assert len(rows) == 7
    names = {r["customer_name"] for r in rows}
    assert {"Ramesh", "Priya", "Suresh"}.issubset(names)

    # 2. Consistent SQLite backup opens cleanly and preserves exact customer totals
    bak_res = client.get("/api/backup")
    assert bak_res.status_code == 200
    assert bak_res.content.startswith(b"SQLite format 3\x00")
    bak_file = tmp_path / "downloaded_backup.db"
    bak_file.write_bytes(bak_res.content)
    with sqlite3.connect(str(bak_file)) as conn:
        cust_count = conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0]
    assert cust_count == 3

    # 3. Per-customer PDF statement via ReportLab
    priya_id = [c for c in client.get("/api/ledger").json()["customers"] if c["name"] == "Priya"][0]["id"]
    pdf_res = client.get(f"/api/customers/{priya_id}/statement.pdf")
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"] == "application/pdf"
    assert pdf_res.content.startswith(b"%PDF-1.")
    assert len(pdf_res.content) > 800

    # Unknown customer PDF returns 404
    assert client.get("/api/customers/999999/statement.pdf").status_code == 404

    # UI surfaces export & statement links cleanly
    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert "/api/export.csv" in html and "/api/backup" in html
    assert "/statement.pdf" in js


def test_handsfree_feature_flag_off_by_default_and_gated_when_enabled(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    default_status = client.get("/api/status").json()
    assert default_status["handsfree"] is False

    monkeypatch.setenv("HANDSFREE", "1")
    enabled_status = client.get("/api/status").json()
    assert enabled_status["handsfree"] is True

    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert 'id="handsfree-controls" hidden' in html
    assert 'id="handsfree-toggle-btn"' in html
    assert "startHandsfreeLoop" in js
    assert "stopHandsfreeLoop" in js
    assert ".innerHTML" not in js


def test_branding_logo_devanagari_wordmark_and_theme_colors(client: TestClient) -> None:
    html = client.get("/").text
    logo = client.get("/static/icons/logo.svg")
    manifest = client.get("/manifest.webmanifest").json()
    assert logo.status_code == 200 and "#C2410C" in logo.text
    assert 'id="zabaani-brand-mark"' in html
    assert 'lang="hi"' in html and "ज़बानी" in html
    assert '<meta name="theme-color" content="#C2410C">' in html
    assert "/static/zabaani-icon.png" in html
    assert manifest["theme_color"] == "#C2410C"
    assert any(icon["sizes"] == "192x192" for icon in manifest["icons"])


def test_extracted_item_stagger_and_amount_count_animations_respect_reduced_motion(client: TestClient) -> None:
    css = client.get("/static/styles.css").text
    js = client.get("/static/app.js").text
    assert "@keyframes item-reveal" in css
    assert ".bill-item-row" in css
    assert "sibling-index()" in css and "@supports" in css
    assert "prefers-reduced-motion: reduce" in css
    assert "animateAmountDisplay" in js
    assert "--sibling-index" in js
    assert "(prefers-reduced-motion: reduce)" in js


def test_benchmark_harness_runs_cleanly_in_process(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:
    import asyncio
    from scripts.bench import parse_args, run_benchmark

    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "isolated_bench.db"))
    monkeypatch.setenv("DEMO_MODE", "0")
    rc = asyncio.run(run_benchmark(parse_args(["--in-process", "--runs", "2"])))
    assert rc == 0


def test_chat_intent_any_language_history_and_tts_fallback(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json
    from types import SimpleNamespace
    import app.gemini_service as gemini_svc

    # 1. General question -> intent="chat" returns ok=True with multi-sentence reply and no DB mutation
    before_count = client.get("/api/ledger").json()["customer_count"]
    captured_histories: list[object] = []

    def fake_chat(phrase: str, api_key_override: str | None = None, history=None) -> VoiceExtraction:
        captured_histories.append(history)
        return VoiceExtraction(
            transcript=phrase,
            detected_language="Malayalam",
            tts_locale="ml-IN",
            intent="chat",
            spoken_reply=(
                "UPI is an instant bank-to-bank payment system in India. "
                "Customers scan your shop QR code using any UPI app to pay directly. "
                "There is no cash handling needed."
            ),
        )

    monkeypatch.setattr(main_module, "extract_from_text", fake_chat)
    chat_res = client.post(
        "/api/voice/text",
        headers={"X-Gemini-Api-Key": "AIzaChatTestKey12345"},
        json={
            "text": "What is UPI?",
            "history": [
                {"role": "user", "text": "Namaste"},
                {"role": "assistant", "text": "Namaste, main kaise madad kar sakta hoon?"},
            ],
        },
    )
    assert chat_res.status_code == 200
    body = chat_res.json()
    assert body["ok"] is True
    assert body["status"] == "success"
    assert body["intent"] == "chat"
    assert body["detected_language"] == "Malayalam"
    assert body["tts_locale"] == "ml-IN"
    assert "bank-to-bank" in body["spoken_reply"]
    assert "no cash handling" in body["spoken_reply"]
    assert client.get("/api/ledger").json()["customer_count"] == before_count
    assert captured_histories[-1] == [
        {"role": "user", "text": "Namaste"},
        {"role": "assistant", "text": "Namaste, main kaise madad kar sakta hoon?"},
    ]

    # 2. Invalid tts_locale falls back cleanly to "en-IN", while Tamil/Telugu pass
    ta_model = VoiceExtraction(detected_language="ta", tts_locale="ta-in", intent="chat", spoken_reply="Vanakkam.")
    assert ta_model.tts_locale == "ta-IN"
    invalid_model = VoiceExtraction(detected_language="Custom", tts_locale="invalid_locale_123", intent="chat")
    assert invalid_model.tts_locale == "en-IN"

    # 3. Multipart /api/voice forwards JSON-encoded history cleanly
    def fake_audio_chat(audio_bytes: bytes, mime_type: str | None = None, history=None) -> VoiceExtraction:
        captured_histories.append(history)
        return VoiceExtraction(
            transcript="Explain more",
            detected_language="te",
            tts_locale="te-IN",
            intent="chat",
            spoken_reply="Idhi chala sulabham. Mee QR code scan cheyandi.",
        )

    monkeypatch.setattr(main_module, "extract_from_audio", fake_audio_chat)
    aud_res = client.post(
        "/api/voice",
        headers={"X-Gemini-Api-Key": "AIzaChatTestKey12345"},
        files={"audio": ("q.webm", b"OggS-mock-audio-bytes", "audio/webm")},
        data={"history": json.dumps([{"role": "user", "text": "What is UPI?"}])},
    )
    assert aud_res.status_code == 200
    assert aud_res.json()["tts_locale"] == "te-IN"
    assert captured_histories[-1] == [{"role": "user", "text": "What is UPI?"}]

    # 4. POST /api/tts returns 503 key_not_set without key, and valid WAV bytes when mocked
    no_key_tts = client.post("/api/tts", json={"text": "Hello shopkeeper", "locale": "en-IN"})
    assert no_key_tts.status_code == 503
    assert no_key_tts.json()["status"] == "key_not_set"

    class FakeTtsClient:
        def __init__(self, api_key: str) -> None:
            self.models = self

        def generate_content(self, **kwargs):
            inline = SimpleNamespace(data=b"\x00\x00" * 480, mime_type="audio/L16;rate=24000")
            return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=[SimpleNamespace(inline_data=inline)]))])

    monkeypatch.setattr(gemini_svc.genai, "Client", FakeTtsClient)
    tts_ok = client.post(
        "/api/tts",
        headers={"X-Gemini-Api-Key": "AIzaTtsKey123456"},
        json={"text": "Namaste Ramesh ji", "locale": "hi-IN"},
    )
    assert tts_ok.status_code == 200
    assert tts_ok.headers["content-type"] == "audio/wav"
    assert tts_ok.content.startswith(b"RIFF")

    # 5. Frontend typed chat UI, history, voiceschanged & /api/tts fallback contract
    html = client.get("/").text
    js = client.get("/static/app.js").text
    assert 'id="voice-chat-form"' in html
    assert 'id="voice-chat-input"' in html
    assert 'id="chat-thread-list"' in html
    assert "voiceschanged" in js
    assert "splitSpeechChunks" in js
    assert "/api/tts" in js
    assert ".innerHTML" not in js


def test_judge_polish_nav_nowrap_parsed_chips_and_qr_mark_paid(client: TestClient) -> None:
    html = client.get("/").text
    css = client.get("/static/styles.css").text
    js = client.get("/static/app.js").text
    assert "flex-wrap: nowrap;" in css
    assert 'id="result-parsed-chips"' in html
    assert 'id="upi-mark-paid-btn"' in html
    assert "Over limit" in js and "status-chip--over-limit" in js
    assert "Type:" in js and "pb-24" in html
    assert client.get("/manifest.json").status_code == 200
    assert client.get("/static/zabaani-icon.png").content.startswith(b"\x89PNG\r\n\x1a\n")
    assert "route === 'home'" in js and "mobileCenterMicBtn.hidden" in js
    assert "Type a khata command in any language" in html
    assert "Pre-loaded sample khata" in js
    assert "/pay" in js and "upiMarkPaidBtn" in js

    priya = [c for c in client.get("/api/ledger").json()["customers"] if c["name"] == "Priya"][0]
    pay_res = client.post(f"/api/customers/{priya['id']}/pay")
    assert pay_res.status_code == 200
    paid = pay_res.json()
    assert paid["ok"] is True
    assert paid["customer"]["balance"] == 0.0
    assert paid["total_receivable"] == 560.0  # 985 - 425












def test_compiled_tailwind_replaces_cdn_offline(client: TestClient) -> None:
    html = client.get("/").text
    assert "cdn.tailwindcss.com" not in html
    assert '/static/tailwind.css' in html
    assert '/static/styles.css' in html

    tw_res = client.get("/static/tailwind.css")
    assert tw_res.status_code == 200
    css_body = tw_res.text
    # Ensure utility classes from index.html, app.js, and qr.js were compiled cleanly
    for snippet in (".w-56", ".bg-indigo-50", ".min-h-\\[44px\\]", ".rounded-3xl"):
        assert snippet in css_body









