# Zabaani (ज़बानी) — 90-Second Demo Run-of-Show

**Goal:** Show an authentic, live voice-to-khata transaction flow in under 90 seconds—from a multilingual kirana shopkeeper speaking, to an itemized digital ledger, WhatsApp bill + scannable UPI QR, paper notebook photo import, and smart recovery.

---

## Pre-Flight Checklist (30 seconds before going on stage)

1. Confirm server is running on **http://127.0.0.1:8000** (`docker compose up --build` or `uvicorn app.main:app --port 8000`).
2. Confirm clean demo ledger state (seeded with **Ramesh** ₹380, **Priya** ₹425, **Suresh** ₹180; Total Udhaar **₹985**).
3. Ensure microphone permission is granted on Chrome (`localhost` / `127.0.0.1`) and system audio output is unmuted (`Voice Reply On`) so the audience hears browser speech synthesis.
4. Keep one sample handwritten register photo ready on Desktop for **1:05**.
5. **Fallback safety:** If venue Wi-Fi or Gemini API quota stalls, toggle `DEMO_MODE=1` (offline fixture replay) or tap the 4 built-in example phrase buttons under **Try saying**.

---

## 3-Moment Multimodal Pitch Flow (`0:00` – `1:30`)

Lead with the multimodal combo (**Voice → Vision → Intelligence**):
1. **Voice:** Speak a mixed Hinglish/Kannada entry and show live parsed chips, ledger update, and spoken reply.
2. **Vision:** Upload a handwritten notebook photo into **Import Paper Khata** for zero-friction onboarding.
3. **Intelligence:** Use **Ask Your Khata** (*"Sabse zyada udhaar kisne liya?"*) and trigger a **WhatsApp Reminder** with a UPI link from realistic `8–30d` / `30+d` aging buckets.

| Time | Screen Action | Spoken Presenter Script & Voice Input | What Judges See |
| :--- | :--- | :--- | :--- |
| **0:00 – 0:15** | Start on `#home` showing the seeded Dashboard (**₹985 Total Udhaar**), status **Ready**, and Customer Khata list. | **Presenter:** *"Meet Ramesh—a kirana owner who writes ₹1,000s in credit every week in paper notebooks because billing apps take 12 taps in English. With Zabaani, he just speaks."* | Clean mobile-first UI, Today's KPI cards, 7-day SVG chart, zero setup friction. |
| **0:15 – 0:32** | Tap central **Tap to Speak** mic button, speak Hinglish credit, tap Stop. | **Shopkeeper (mic):** *"Ramesh ko 2 kilo aata 90 rupaye aur 1 liter tel 140 rupaye udhaar likh do."* | Animated itemized bill (`Aata 2 kilo ₹90`, `Sarson Tel 1 liter ₹140`), animated ₹230 total, Ramesh's balance updates `₹380 -> ₹610`, browser speaks Hindi confirmation, Undo toast appears. |
| **0:32 – 0:47** | Tap **Tap to Speak** again and speak in Kannada without switching any language dropdown. | **Shopkeeper (mic):** *"ರಮೇಶ್ ಅವರಿಗೆ 2 ಕೆಜಿ ಅಕ್ಕಿ 120 ರೂಪಾಯಿ ಉದ್ರಿ ಬರೆಯಿರಿ."* (`Ramesh avara khatege 2 kg akki 120 rupayi udri`) | Gemini auto-detects `Kannada (ಕನ್ನಡ)`, appends `₹120` rice to Ramesh (`₹610 -> ₹730`), speaks confirmation via `kn-IN` voice. |
| **0:47 – 1:05** | On the Result card, point out **Send on WhatsApp**, then click **Show UPI QR**. | **Presenter:** *"One tap shares the itemized WhatsApp bill, or shows an instant scannable UPI QR with embedded reference note."* | Crisp high-contrast SVG UPI QR (`upi://pay?...&am=730&cu=INR&tn=Ramesh%20Khata&tr=ZAB-...`) ready for any UPI app camera; click **Copy UPI Link** to show instant status, press `Escape` to close. |
| **1:05 – 1:22** | Open **Import Paper Khata (Photo)** accordion, upload register photo, click **Scan Photo**, tweak one number in the preview table, click **Confirm & Save to Khata**. | **Presenter:** *"Switching from a paper register? Snap a page—Gemini Vision extracts names and balances into an editable preview before a single row touches SQLite."* | Editable preview table renders first (human-in-the-loop safety), then commits cleanly to Khata cards with deterministic avatars and status chips (`Overdue` / `Near limit`). |
| **1:22 – 1:30** | Scroll/tap `#reports` showing **Chase Today · Smart Recovery** (`Remind All`) and **Ask Your Khata**. Tap `#settings` briefly to highlight **PDF Statement / CSV Export / SQLite Backup**. | **Presenter:** *"Zero typing, works across 8 Indian languages, caches offline as a PWA, and exports clean PDF/CSV reports. Zabaani—Bolo aur Bill Banao."* | Prioritized overdue recovery list, grounded read-only Ask queries (zero AI-generated SQL), downloadable CSV/PDF/SQLite backup. |
