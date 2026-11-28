# Zabaani — Voice-First Digital Khata & Bill Generator

> **Build for Bharat Hackathon** · Theme: *Livelihoods and Small Business*  
> *"Bolo aur Bill Banao"* — turning verbal *zabaani hisaab* into an instant digital udhaar ledger and WhatsApp bill.

Indian kirana shopkeepers, street vendors, and small merchants often manage customer credit (*udhaar*) in paper notebooks or struggle with tap-heavy English billing apps while their hands are busy. **Zabaani** lets a merchant tap or hold a single microphone button, speak naturally in **Hindi, Hinglish, Kannada, or English**, and immediately update customer balances, hear spoken confirmation, and share a one-tap WhatsApp bill.

---

## Features

- **Single-Tap / Hold Voice Flow:** Browser `MediaRecorder` captures WebM/OGG/MP4 audio with live timer and audio-reactive waveform bars.
- **Direct Audio Understanding via Gemini 2.5 Flash:** Uses the official `google-genai` SDK (`gemini-2.5-flash`) with Pydantic `response_schema` to transcribe Indian accents/code-mixing and extract `intent` (`add_credit`, `record_payment`, `check_balance`, `daily_summary`), `customer_name`, itemized goods (`name`, `quantity`, `price`), `total_amount`, and a natural `spoken_reply` in the speaker's language.
- **SQLite Digital Khata & Running Balances:** Persists customers, transactions, and line items in SQLite, recalculating customer balances and total receivables cleanly on every credit, payment, inline amount edit, or undo/delete.
- **Spoken Audio Confirmation:** Plays back confirmation via browser `speechSynthesis` (`hi-IN`, `kn-IN`, `en-IN` voice selection) with a mute toggle and replay button.
- **One-Tap WhatsApp Bill & UPI QR Modal:** Generates pre-filled `https://wa.me/?text=...` links containing itemized entries, remaining balance (`Kul Baaki`), and a `upi://pay?...` payment link—plus a zero-dependency client-side SVG **Show UPI QR** modal (`SHOP_UPI_ID` / `SHOP_NAME` configurable in `.env`, defaulting to `zabaani.shop@upi` / `Sharma Kirana Store`).
- **Noisy-Shop Recovery:** Always displays the raw transcript alongside parsed fields with one-tap **Undo** and inline **Edit Amount** to fix any misheard number instantly.
- **Keyless Startup & Pre-Seeded Demo Ledger:** Boots cleanly without `.env` or `GEMINI_API_KEY`, pre-seeding 3 sample customer accounts (**Ramesh**, **Priya**, **Suresh**) and showing a clear `"key not set"` status banner if voice processing is attempted without a key.

---

## Quick Start with Docker Compose

### Option 1: Keyless Startup (Zero Configuration)

Verify the full UI, sample customer ledger, search, expandable history, undo/delete, WhatsApp link generation, and graceful `"key not set"` handling without any API key or `.env` file:

```bash
docker compose up --build
```

Open **http://localhost:8000** in your browser.
- The top bar displays `key not set`, and a clear warning banner explains that offline demo ledger mode is active.
- The ledger is pre-seeded with **Ramesh** (₹380), **Priya** (₹425), and **Suresh** (₹180) — Total Udhaar: **₹985**.
- Tapping the mic or any example phrase returns `"key not set"` cleanly without crashing or returning HTTP 500.

### Option 2: Full Voice AI Mode (With `.env`)

1. Copy `.env.example` to `.env` and add your Gemini API key:

   ```bash
   cp .env.example .env
   ```

   Edit `.env`:

   ```dotenv
   GEMINI_API_KEY=your_actual_gemini_api_key
   GEMINI_MODEL=gemini-2.5-flash
   ```

2. Build and start the container:

   ```bash
   docker compose up --build
   ```

3. Open **http://localhost:8000**, allow microphone permissions, and try speaking:
   - *"Ramesh ko 2 kilo aata 90 rupaye aur 1 liter tel 140 rupaye udhaar likh do"* (Credit entry)
   - *"Suresh ne 500 rupaye jama kar diye"* (Payment received)
   - *"Priya ka total baaki kitna hai?"* (Balance check)

> **Tip for Recording Demos:** You can also leave `.env` absent and click **Enter Gemini API Key** directly in the UI to test your key for the current browser session without writing keys to disk.

To stop the container:

```bash
docker compose down
```

---

## Local Python Setup & Tests

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Run the full test suite (no API key required)
pytest -v

# Start local dev server
uvicorn app.main:app --reload --port 8000
```

---

## Architecture Overview

```text
┌──────────────────────────────┐
│  Mobile-First SPA (static/)  │
│  • MediaRecorder (WebM/MP4)  │
│  • speechSynthesis (TTS)     │
│  • Safe DOM + Tailwind CDN   │
└──────────────┬───────────────┘
               │ POST /api/voice (audio) or /api/voice/text
               ▼
┌──────────────────────────────┐      ┌───────────────────────────────┐
│     FastAPI (app/main.py)    │─────▶│  Gemini 2.5 Flash (google-genai)│
│  • Keyless guard ("key not   │◀─────│  • Direct audio transcription │
│    set" when unset)          │      │  • Structured JSON extraction │
│  • Intent execution          │      └───────────────────────────────┘
│  • WhatsApp wa.me builder    │
└──────────────┬───────────────┘
               │
               ▼
┌──────────────────────────────┐
│   SQLite (app/db.py)         │
│  • customers                 │
│  • transactions              │
│  • transaction_items         │
└──────────────────────────────┘
```

### Project Structure

```text
Zabaani/
├── app/
│   ├── __init__.py
│   ├── config.py          # Environment config & placeholder API key detection
│   ├── db.py              # SQLite schema, sample seeding, CRUD, balance calculations
│   ├── gemini_service.py  # Gemini 2.5 Flash audio & text extraction via google-genai
│   ├── main.py            # FastAPI routes, security headers, static serving
│   ├── models.py          # Pydantic schemas for Gemini structured output & REST responses
│   └── whatsapp.py        # INR formatting & wa.me/?text= bill builder
├── static/
│   ├── index.html         # Semantic HTML5 single-page app
│   ├── styles.css         # High-contrast styles, reduced-motion animations, disclosure UI
│   ├── qr.js              # Zero-dependency client-side UPI QR SVG generator
│   └── app.js             # MediaRecorder, waveform, speechSynthesis, safe DOM updates
├── tests/
│   ├── conftest.py        # Isolated temp SQLite fixture
│   ├── test_api.py        # Health, 200 load without .env, keyless voice checks, mocked E2E
│   └── test_ledger.py     # Seeding idempotency, balance math, search, undo/delete, WhatsApp links
├── Dockerfile
├── .dockerignore
├── docker-compose.yml
├── requirements.txt
├── .env.example
├── .gitignore
└── README.md
```

---

## Third-Party Dependencies, Cost & Availability Risks

| Dependency | Purpose | Cost & Availability Notes |
| :--- | :--- | :--- |
| **Google Gemini 2.5 Flash (`google-genai`)** | Direct audio transcription + multilingual structured JSON extraction | Usage-billed per audio/text token on Google AI / Vertex quotas. Subject to internet connectivity, API rate limits, and service availability. App handles missing keys and API errors gracefully without crashing. |
| **Browser `MediaRecorder` API** | Captures microphone audio (`audio/webm`, `audio/ogg`, or `audio/mp4`) | Free, client-side standard, but **requires a secure context** (`https://` or `http://localhost` / `127.0.0.1`) and explicit user microphone permission. |
| **Browser `Web Speech API` (`speechSynthesis`)** | Plays back spoken confirmations (`hi-IN`, `kn-IN`, `en-IN`) | Free, client-side, zero API cost. Available voice packs depend on the user's OS/browser; Zabaani gracefully falls back across `hi-IN`, `kn-IN`, and `en-IN` and lets users mute or read the text card. |
| **Tailwind CSS CDN** | Utility styling without a Node build step | Free CDN load; requires internet on initial page fetch (core layout/accordion/focus rules also work from `static/styles.css`). |
| **WhatsApp URL Scheme (`wa.me/?text=`)** | One-tap itemized bill & udhaar reminder sharing | Free, zero-API deep link; opens WhatsApp / WhatsApp Web on the user's device and requires WhatsApp installed or logged in. |
