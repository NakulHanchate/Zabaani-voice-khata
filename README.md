# Zabaani (ज़बानी) — Voice-First Digital Khata & Bill Generator

> **Build for Bharat Hackathon** · Theme: *Livelihoods and Small Business*  
> *"Bolo aur Bill Banao"* — turning verbal *zabaani hisaab* into an instant digital udhaar ledger, itemized WhatsApp bill, and scannable UPI QR.

Indian kirana shopkeepers, street vendors, and small merchants often manage customer credit (*udhaar*) in paper notebooks or struggle with tap-heavy English billing apps while their hands are busy. **Zabaani** lets a merchant tap or hold a single microphone button, speak naturally across **8 Indian languages (Hindi, Hinglish, Kannada, Tamil, Telugu, Marathi, Bengali, and English)**, and immediately update customer balances, hear spoken confirmation, and share a one-tap WhatsApp bill or UPI QR code.

---

## Features

- **Single-Tap / Hold Voice Flow (+ Experimental Hands-Free Flag):** Browser `MediaRecorder` captures WebM/OGG/MP4 audio with live timer and audio-reactive waveform bars. Setting `HANDSFREE=1` unlocks an experimental Web Audio RMS silence-detection continuous listening toggle.
- **Direct Audio Understanding via Gemini 2.5 Flash:** Uses the official `google-genai` SDK (`gemini-2.5-flash`) wrapped in `run_in_threadpool` so concurrent dashboard/ledger requests never block. Extracts `intent` (`add_credit`, `record_payment`, `check_balance`, `daily_summary`, `weekly_summary`, `correct_last`), `customer_name`, itemized goods (`name`, `quantity`, `price`), and `spoken_reply` in the customer's detected language.
- **Exact Integer-Paise SQLite Ledger & Migrations:** Stores money in exact integer paise (`DECIMAL` / `ROUND_HALF_UP` conversion) with schema versioning (`schema_version = 4`), fuzzy customer-name suggestions (*"Did you mean ...?"*) preventing accidental duplicate accounts, and accessible native `<dialog>` delete confirmation.
- **Item Price Memory & Per-Customer Credit Limits:** Remembers prior unit rates (`₹/kg`, `₹/liter`, pack/exact units) to auto-fill spoken items when price is omitted (tagged `remembered`), supports per-customer & global `DEFAULT_CREDIT_LIMIT` alerts (`80% Near limit` chip + non-blocking spoken warning), and voice corrections (*"nahi, 350 tha"*).
- **Smart Recovery (`Chase Today`), Weekly Summary & Shop Dashboard:** FIFO payment allocation computes `0–7`, `8–30`, and `30+` day aging buckets sorted by `overdue_amount × days`, offers 1-by-1 WhatsApp **Remind All**, displays fixed-height Today KPI cards, a zero-library 7-day inline SVG Udhaar/Jama chart, and Top Debtors.
- **Photo-to-Khata Import & Grounded "Ask Your Khata":** Scan handwritten paper registers (`POST /api/import/photo`) into an editable preview table before saving (`POST /api/import/commit`), or ask ledger questions (`POST /api/ask`) backed strictly by 4 allow-listed read-only query functions (zero AI-generated SQL).
- **Vendored UPI QR (`tn`/`tr`), Statements & Backups:** Generates WhatsApp deep links (`wa.me/?text=`), high-contrast offline client-side SVG UPI QR codes with `tn` note and `tr` reference via MIT `qrcode-generator`, downloadable **Customer A4 PDF Statements** (`/api/customers/{id}/statement.pdf`), formula-safe **CSV Export** (`/api/export.csv`), and consistent **SQLite Backups** (`/api/backup`).
- **Offline-First PWA, Dark Mode & Accessibility:** Works offline with compiled Tailwind CSS v4 (zero runtime CDN), Service Worker caching app shell + `/api/ledger` + Noto webfonts, IndexedDB voice queue replay on reconnect, optional `SHOP_PIN` lock, Light/Dark/System theme toggle, Large Text (`112.5%`) mode, Undo toast snackbar, Lucide SVG icon sprite (zero `.innerHTML`), and full `forced-colors` support.
- **Keyless Boot & Offline Demo Fixtures:** Boots cleanly without `.env` or `GEMINI_API_KEY`, pre-seeding **Ramesh** (₹380), **Priya** (₹425), and **Suresh** (₹180) — Total **₹985**. Set `DEMO_MODE=1` to run deterministic offline voice/photo fixtures with zero external Gemini API calls.

---

## Quick Start with Docker Compose

### Option 1: Keyless Startup (Zero Configuration)

Verify the full UI, sample ledger, dashboard charts, PDF/CSV/backup downloads, and graceful `"key not set"` handling without any API key or `.env` file:

```bash
docker compose up --build
```

Open **http://localhost:8000** in your browser.
- The top bar displays `key not set`, and a clear alert banner explains that keyless sample ledger mode is active.
- The ledger is pre-seeded with **Ramesh** (₹380), **Priya** (₹425), and **Suresh** (₹180) — Total Udhaar: **₹985**.

### Option 2: Offline Fixture Demo Mode (`DEMO_MODE=1`)

Run full interactive voice & photo demos locally without internet or API quota:

```bash
DEMO_MODE=1 docker compose up --build
```

### Option 3: Full Voice AI Mode (With `.env`)

1. Copy `.env.example` to `.env` and add your Gemini API key (plus any optional shop flags like `SHOP_PIN`, `SHOP_UPI_ID`, `DEFAULT_CREDIT_LIMIT`, or `HANDSFREE`):

   ```bash
   cp .env.example .env
   ```

2. Build and start the container:

   ```bash
   docker compose up --build
   ```

3. Open **http://localhost:8000**, allow microphone permissions, and speak naturally (or paste your key into **Enter Gemini API Key** for session-only use without touching disk).

To stop the container:

```bash
docker compose down
```

---

## Local Python Setup, CSS Build & Benchmarks

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Optional: rebuild precompiled Tailwind CSS after UI class changes
npm install && npm run build:css

# Run the full test suite (no API key or external CDN required)
pytest -v

# Run local latency benchmark harness (in-process DEMO_MODE=1)
python scripts/bench.py --in-process --runs 10

# Start local dev server
uvicorn app.main:app --reload --port 8000
```

---

## Architecture & Project Structure

```text
┌────────────────────────────────────┐
│  Offline-First Mobile PWA (static/)│
│  • Compiled Tailwind CSS v4        │
│  • MediaRecorder & Web Speech TTS  │
│  • IndexedDB queue + Service Worker│
│  • Vendored QR SVG + Lucide Sprite │
└──────────────┬─────────────────────┘
               │ /api/* (optional SHOP_PIN HMAC cookie)
               ▼
┌────────────────────────────────────┐      ┌───────────────────────────────┐
│     FastAPI (app/main.py)          │─────▶│  Gemini 2.5 Flash (google-genai)│
│  • Keyless guard & DEMO_MODE=1     │◀─────│  • Threadpool audio/text/vision│
│  • Allow-listed Ask tool dispatcher│      │  • Pydantic response_schema   │
│  • ReportLab PDF + CSV + Backup    │      └───────────────────────────────┘
└──────────────┬─────────────────────┘
               │
               ▼
┌────────────────────────────────────┐
│   SQLite Paise Ledger (app/db.py)  │
│  • customers, transactions, items  │
│  • item_prices, app_meta           │
└────────────────────────────────────┘
```

### Repository Map

```text
Zabaani/
├── app/
│   ├── __init__.py
│   ├── config.py                  # Env config, placeholder key detection, feature flags
│   ├── db.py                      # Paise SQLite schema/migrations (v1->v4), FIFO aging, exports
│   ├── gemini_service.py          # Gemini 2.5 Flash audio/text/vision/ask & DEMO_MODE fixtures
│   ├── main.py                    # FastAPI routes, PIN lock middleware, security headers
│   ├── models.py                  # Pydantic schemas for Gemini extraction & REST payloads
│   ├── statements.py              # ReportLab A4 customer PDF statement renderer
│   └── whatsapp.py                # INR formatting, wa.me/?text= bills, upi://pay?tn=&tr= builder
├── docs/
│   ├── BENCHMARKS.md              # Observed harness latencies & live [VERIFY] matrix
│   ├── DEMO.md                    # 90-second live pitch/demo run-of-show script
│   ├── PITCH.md                   # Problem, solution, architecture, cost/risk, impact
│   └── TASKS.md                   # Tracked 34-task execution checklist
├── scripts/
│   └── bench.py                   # Async latency & audio benchmark runner
├── static/
│   ├── demo/                      # Offline demo fixtures JSON & audio clip README
│   ├── icons/                     # Brand logo SVG & PWA 192/512 PNG icons
│   ├── vendor/                    # Vendored MIT qrcode-generator v2.0.4 ESM
│   ├── app.js                     # Voice capture, safe DOM UI, IndexedDB queue, VAD mode
│   ├── index.html                 # Semantic HTML5 SPA + inline Lucide SVG sprite
│   ├── input.css                  # Tailwind CLI v4 entry stylesheet
│   ├── manifest.webmanifest       # PWA Web App Manifest
│   ├── qr.js                      # Client-side scannable UPI QR SVG generator
│   ├── styles.css                 # Tokens, Light/Dark mode, animations, reduced-motion & a11y
│   ├── sw.js                      # Root-scoped Service Worker (shell, /api/ledger, fonts)
│   └── tailwind.css               # Precompiled offline Tailwind utility stylesheet
├── tests/
│   ├── conftest.py                # Isolated temp SQLite & keyless test fixture
│   ├── test_api.py                # API, PIN lock, import, ask, export, accessibility & UI contracts
│   ├── test_ledger.py             # Paise precision, seeding, FIFO aging, price memory, fuzzy match
│   └── test_qr.py                 # Pure-Python ISO-18004 QR decoding across UPI lengths
├── Dockerfile                     # Python 3.11 slim image shipping precompiled static assets
├── docker-compose.yml             # One-command container startup & persistent volume
├── package.json                   # Tailwind CLI v4 build script
├── requirements.txt               # FastAPI, google-genai, reportlab, httpx, pytest
└── .env.example
```

---

## Documentation Links

- [Execution Tracker (`docs/TASKS.md`)](docs/TASKS.md)
- [90-Second Demo Run-of-Show (`docs/DEMO.md`)](docs/DEMO.md)
- [Latency & Audio Benchmarks (`docs/BENCHMARKS.md`)](docs/BENCHMARKS.md)
- [Product Pitch & Impact (`docs/PITCH.md`)](docs/PITCH.md)

---

## Third-Party Dependencies, Cost & Availability Risks

| Dependency | Purpose | Cost & Availability Notes |
| :--- | :--- | :--- |
| **Google Gemini 2.5 Flash (`google-genai`)** | Audio transcription + structured JSON + register Vision + grounded queries | Pay-per-token billing on Google AI / Vertex quotas; requires internet unless running offline `DEMO_MODE=1`. Missing keys and HTTP errors fail gracefully without crashing. |
| **Browser `MediaRecorder` & `Web Audio API`** | Microphone capture (`webm`/`ogg`/`mp4`) & experimental `HANDSFREE=1` VAD | Free client-side APIs; require HTTPS or `localhost`/`127.0.0.1` and explicit mic permission. |
| **Browser `Web Speech API` (`speechSynthesis`)** | Multilingual confirmation playback | Free, client-side; OS voice availability varies by device with graceful fallback & mute toggle. |
| **Tailwind CSS v4 (`@tailwindcss/cli`)** | Precompiled utility styles | Compiled at build time into `static/tailwind.css` — **zero external CDN required at runtime**. |
| **`qrcode-generator` v2.0.4 (MIT) & Lucide Icons (ISC)** | Client-side UPI QR SVG & UI icon sprite | Vendored/inlined locally; zero runtime third-party requests. |
| **ReportLab (`reportlab`)** | A4 customer PDF statement generation (`/api/customers/{id}/statement.pdf`) | Apache/BSD-style Python library running locally server-side; ASCII-safe English statement labels ensure clean font rendering without tofu glyphs. |
| **WhatsApp & UPI Schemes (`wa.me/`, `upi://pay`)** | One-tap itemized bills, chase reminders & QR payment | Free URL schemes requiring WhatsApp / UPI apps on device. |
