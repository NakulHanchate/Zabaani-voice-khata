# Zabaani — 3-Minute YouTube Demo Script

> Target duration: **2:30 – 3:00** (under the 3-minute Round 2 limit)

---

## Pre-Recording Checklist

1. Ensure the server is running locally:
   ```bash
   .venv/bin/python -m uvicorn app.main:app --reload --port 8000
   ```
2. Open **http://localhost:8000** in Chrome or Safari (preferably sized to a clean mobile/tablet or desktop split view so the shopkeeper UX shines).
3. Have your local `GEMINI_API_KEY` ready to paste (either in the in-app **Enter Gemini API Key** dialog or in `.env` — **never commit `.env`**).
4. Close unrelated tabs, turn on device volume so `speechSynthesis` voice replies are captured in the screen recording, and enable mic access for `localhost:8000`.

---

## Shot-by-Shot Script

### 0:00 – 0:30 | Hook & Problem
- **Visual:** Show **http://localhost:8000** in **keyless mode** (`key not set` banner + pre-seeded **Ramesh**, **Priya**, **Suresh** accounts totaling ₹985).
- **Narration:**
  > "Meet **Zabaani** — a voice-first digital khata and WhatsApp bill generator built for Indian kirana shops and street vendors. Today, shopkeepers juggle paper udhaar notebooks or slow English apps while their hands are busy packing groceries. Notice Zabaani even boots cleanly with zero API keys—showing a pre-seeded demo ledger and a graceful `key not set` indicator."

### 0:30 – 0:50 | Connect Key Locally (For Live Demo)
- **Visual:** Click **Enter Gemini API Key**, paste your local Google AI Studio key, click **Save & Enable Voice**. Watch the top badge turn green (**✓ Ready**).
- **Narration:**
  > "For live voice processing, we connect a Gemini 2.5 Flash key—and now the microphone is ready."

### 0:50 – 1:35 | Flow 1: Credit Entry in Hinglish + WhatsApp Bill
- **Visual:** Tap **Tap to Speak** and say clearly:
  - *"Ramesh ko 2 kilo aata 90 rupaye aur 1 liter tel 140 rupaye udhaar likh do"*
- Tap **Tap to Stop**.
- **Visual highlights to point out:**
  - Live transcript appears.
  - Itemized table shows `aata (2 kilo) — ₹90` and `tel (1 liter) — ₹140` (`₹230` total).
  - Spoken confirmation plays back via `speechSynthesis`.
  - **Ramesh** updates immediately from `₹380` → `₹610` and **Total Udhaar** updates from `₹985` → `₹1,215`.
  - Click **Send on WhatsApp** (or hover/open preview) to show the pre-filled itemized bill (`wa.me/?text=...`) with remaining balance.

### 1:35 – 2:05 | Flow 2: Payment Received + Quick Undo
- **Visual:** Tap **Tap to Speak** and say:
  - *"Suresh ne 180 rupaye jama kar diye"*
- **Visual highlights:**
  - Suresh's badge immediately updates to **`₹0 Settled`**.
  - Click **Undo Entry** to show instant balance recalculation (`₹0` → `₹180`), then re-test or expand **Priya**'s accordion row to show itemized history and search filtering (`Priya` / `chawal`).

### 2:05 – 2:35 | Flow 3: Multilingual / Balance Check
- **Visual:** Tap **Tap to Speak** and ask:
  - *"Priya ka total baaki kitna hai?"* (or try a Kannada/English phrase like *"Check Priya's pending balance"*).
- **Visual highlights:**
  - Zabaani looks up Priya's exact SQLite balance (`₹425`) and speaks it back aloud.

### 2:35 – 2:55 | Architecture & Closing
- **Visual:** Briefly flash the architecture slide from `docs/Zabaani_Pitch_Deck.pdf` and terminal running `pytest -v` (13 passed).
- **Narration:**
  > "Under the hood, Zabaani streams recorded audio straight to **Gemini 2.5 Flash** with Pydantic structured schemas, persists accounts in **SQLite** via **FastAPI**, and runs anywhere with one command: `docker compose up`. Thank you!"
