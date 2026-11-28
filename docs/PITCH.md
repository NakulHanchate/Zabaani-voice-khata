# Zabaani (ज़बानी) — Product & Hackathon Pitch

> **"Bolo aur Bill Banao"** — Voice-First Digital Khata & Bill Generator for Small Merchants  
> Track: *Build for Bharat — Livelihoods and Small Business*

---

## 1. The Problem

Across India, millions of kirana stores, vegetable vendors, tea stalls, and neighborhood service shops track customer credit (*udhaar*) on informal paper notebooks (*kaccha khata*) or WhatsApp scraps:

- **Typing friction in busy shops:** During rush hours, merchants weighing flour or pouring cooking oil cannot pause to tap through multi-screen English billing forms (`[VERIFY: cite kirana usability/time-study source]`).
- **Silent revenue leakage:** Overdue *udhaar* entries mix into dog-eared pages; forgetting a customer balance or undercharging by memory erodes working capital (`[VERIFY: cite MSME/kirana credit default statistic]`).
- **Digitization barrier:** Existing khata apps still require typing customer names, item lines, and rupee amounts manually on a tiny keyboard, excluding merchants more comfortable speaking naturally in regional languages or code-mixed Hinglish.

---

## 2. Our Solution: Zabaani (`ज़बानी`)

**Zabaani** replaces 10+ keyboard taps with a single voice button:

1. **Speak Naturally in 8 Indian Languages:** Hindi, Hinglish, Kannada (`ಕನ್ನಡ`), Tamil (`தமிழ்`), Telugu (`తెలుగు`), Marathi (`मराठी`), Bengali (`বাংলা`), and Indian English (`en`). No manual language picker required.
2. **Instant Structured Bookkeeping:** Directly processes raw shop audio via **Gemini 2.5 Flash** (`google-genai`) using strict Pydantic schema outputs (`VoiceExtraction`)—no separate brittle STT-then-LLM pipeline. Supports:
   - Itemized credit (`add_credit`) with automatic **Item Price Memory** (`₹/kg`, `₹/liter`)
   - Payments (`record_payment`) and quick voice corrections (`correct_last`: *"nahi, 350 tha"*)
   - Customer balance lookup (`check_balance`), daily (`daily_summary`), and 7-day summaries (`weekly_summary`)
3. **Human-in-the-Loop Accuracy & Safety:**
   - **Fuzzy customer matching** (*"Did you mean Ramesh?"* vs creating duplicate misspelled accounts)
   - **Integer paise SQLite accounting** (zero floating-point rounding drift)
   - **One-tap Undo toast**, **inline Amount Edit**, and **native modal confirmation** before deleting customers
   - **Photo-to-Khata Import** (`POST /api/import/photo`) with mandatory editable preview before committing any row to SQLite
4. **Actionable Collections & Analytics:**
   - **WhatsApp itemized bill** deep links + **zero-dependency offline SVG UPI QR** codes (`tn` note + `tr` reference verified end-to-end against ISO-18004 QR decoders)
   - **Chase Today** FIFO aging engine (`0–7`, `8–30`, `30+` days) prioritizing collections by `overdue_amount × days` with 1-by-1 **Remind All**
   - **Per-customer credit limits** (`80% Near limit` chip + non-blocking spoken warning)
   - **Ask Your Khata**: natural-language analytics grounded strictly on 4 read-only allow-listed query functions (AI never generates raw SQL)
5. **Shop-Ready Offline PWA & Exports:** Installs as a standalone PWA, caches ledger reads and queues offline voice memos in IndexedDB cleanly, supports optional `SHOP_PIN` protection, high-contrast Light/Dark/Large-Text display modes, and downloads itemized **A4 PDF Statements**, **CSV Exports**, and consistent **SQLite Backups**.

---

## 3. Architecture & Technology Stack

- **Backend:** Python, FastAPI (`run_in_threadpool` wrapping blocking Gemini SDK calls so concurrent dashboard/ledger traffic never stalls), SQLite with explicit schema versioning (`schema_version = 4`), ReportLab PDF engine.
- **AI Layer:** Google Gemini 2.5 Flash (`google-genai`) structured JSON extraction + Vision photo parsing + allow-listed read-only function calling. Clean keyless boot (`"key not set"`) and deterministic offline `DEMO_MODE=1` fixtures.
- **Frontend:** Mobile-first semantic HTML5 SPA, compiled offline Tailwind CSS v4 (zero external CSS runtime CDN), accessible native `<dialog>` & `<details>` disclosures, inline Lucide SVG icon sprite (zero `.innerHTML` sinks), browser `MediaRecorder` + Web Speech `speechSynthesis` TTS, Service Worker + IndexedDB offline queue.

---

## 4. Cost, Availability & Operational Risk Analysis

| Component | Usage Cost Profile | Risk / Dependency | Mitigation Implemented in Zabaani |
| :--- | :--- | :--- | :--- |
| **Gemini 2.5 Flash API (`google-genai`)** | Pay-per-token audio/vision/text usage (`[VERIFY: insert exact Google AI pricing tier]`) | Requires internet & valid API quota; billing or rate-limit spikes | Keyless startup (`key_not_set`), `X-Gemini-Api-Key` session mode, `DEMO_MODE=1` offline fixtures, clean 429/401 error messages |
| **Browser Audio & Speech (`MediaRecorder` / `speechSynthesis`)** | Free, zero-API client-side execution | Requires HTTPS or `localhost`; OS voice packs vary across phones | Multi-MIME codec fallback (`webm`/`ogg`/`mp4`), mute toggle, clickable visual card & transcript |
| **Offline PWA & Local SQLite** | Free (`₹0` cloud database hosting on device/container) | Single-node SQLite file storage needs backups | IndexedDB offline voice replay queue + `/api/backup` online SQLite backup & `/api/export.csv` |
| **WhatsApp & UPI Deep Links** | Free URL schemes (`wa.me/?text=`, `upi://pay?...`) | Requires WhatsApp / UPI app installed on device | Client-side SVG UPI QR modal + one-tap Copy UPI Link fallback |
| **Tailwind CSS & Fonts** | Free open-source / OFL assets | Initial CDN fetch for optional Indic webfonts | Precompiled local `static/tailwind.css`; `display=swap` system Indic fallback + Service Worker font caching (`zabaani-fonts-v1`) |

---

## 5. Target Impact

- **Merchant Accessibility:** Designed for one-handed mobile use (`min-h-[44px]`/`[48px]` touch targets, raised center mic button, high-contrast dark mode, Large Text `112.5%` mode, full screen-reader & forced-colors support).
- **Measurable Field Outcomes to Validate in Pilot:**
  - Time per credit entry vs handwritten register + manual billing app (`[VERIFY: run timed shopkeeper pilot]`)
  - Reduction in uncollected `30+` day *udhaar* after weekly **Chase Today** reminders (`[VERIFY: track 30-day pilot recovery rate]`)
  - Noisy-environment voice extraction accuracy across bazaar ambient noise (`[VERIFY: run scripts/bench.py with field WAV clips]`)
