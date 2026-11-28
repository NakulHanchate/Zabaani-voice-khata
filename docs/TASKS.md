# Zabaani Execution Tracker (34 Tasks)

| Order | Task | Priority | Category | Status | Agent Notes |
| ---: | :--- | :--- | :--- | :--- | :--- |
| 1 | Task 1: Verify UPI QR scans; replace encoder if not | P0 | A Stabilize | done | Vendored MIT `qrcode-generator` v2.0.4 into `static/vendor/` after `jsQR` failed Version 7+ (114B+ `tn`/`tr` payloads) on custom encoder; kept `createQrSvgElement(text, label)`; `jsQR` + pure-Python `tests/test_qr.py` decoded all URLs cleanly. |
| 2 | Task 2: Stop Gemini calls blocking the event loop | P0 | A Stabilize | done | Wrapped sync `extract_from_audio`/`extract_from_text` calls in `fastapi.concurrency.run_in_threadpool` via `_call_blocking_extractor`, keeping `api_key_override` TypeError fallback intact; added concurrent 1s timing test (`< 1.6s`). |
| 3 | Task 3: Fuzzy customer-name matching with confirmation | P0 | A Stabilize | done | Added `find_similar_customers(name, threshold=0.8)` (`difflib.SequenceMatcher`), prevented unintended customer creation on near-miss payments/balance/credit without `confirm_new`, added `suggestions`/`can_confirm_new` + UI chips (`Did you mean ...?`), and tests. |
| 4 | Task 4: Confirm before deleting a customer | P0 | A Stabilize | done | Added Delete Customer button in card body (`44px`), native `<dialog id="delete-customer-dialog">` showing name, entry count & balance (no `window.confirm`), Escape/Cancel restore focus to trigger, and contract test. |
| 5 | Task 5: Store money as integer paise | P0 | A Stabilize | done | Converted SQLite `total_amount` & `price` to `INTEGER` paise with exact `Decimal` conversion helpers, `schema_version=2` in `app_meta`, lossless REAL->INTEGER migration preserving FKs, exact `0.1+0.2` arithmetic, and migration tests. |
| 6 | Task 8: Keep the database and secrets out of git | P0 | A Stabilize | done | Verified zero `.db`/`.env` files tracked in git, hardened `.gitignore`/`.dockerignore` with `.env.*` (keeping `!.env.example`) & WAL/SHM patterns, and added fresh-boot code-seed hygiene test. |
| 7 | Task 11: Smart recovery: overdue aging and chase list | P0 | B Features | done | Depends on 5; implemented FIFO credit-payment aging (`0-7`, `8-30`, `30+` days), `GET /api/recovery` sorted by overdue amount x days, reminder links with balance + UPI deep link, 'Chase Today' UI with 1-by-1 'Remind All', and deterministic tests. |
| 8 | Task 21: Mobile layout: bottom nav and central mic | P0 | C UI | done | Added sticky responsive bottom nav (`#home`, `#khata`, `#reports`, `#settings`), raised centered mobile mic button (`#mobile-center-mic-btn`) synced with recording state, Settings view panel, `aria-current="page"` non-color indicator, preserved skip link / live regions / focus / forced-colors, and tests. |
| 9 | Task 31: Demo mode with offline fixtures | P0 | D Demo | done | Implemented `DEMO_MODE=1` offline fixture matching in `app/gemini_service.py` + `static/demo/fixtures.json` + `static/demo/clips/README.md` (zero Gemini API calls), non-dismissible `#demo-mode-banner` (`Demo mode`), `/api/status` disclosure, and end-to-end offline tests. |
| 10 | Task 6: Compile Tailwind; remove the CDN script | P1 | A Stabilize | done | Added `package.json` (`tailwindcss` v4 + `@tailwindcss/cli`), `static/input.css`, compiled offline `static/tailwind.css` (26 KB), removed `cdn.tailwindcss.com` from `static/index.html`, documented precompiled CSS in `Dockerfile`, and added offline CSS tests. |
| 11 | Task 7: Optional PIN lock | P1 | A Stabilize | done | Added optional `SHOP_PIN` enforcement on `/api/*` (exempting `/health`, `/api/status`, `/api/auth`), HMAC-SHA256 signed HTTP-only cookie (`POST /api/auth`, `/api/auth/logout`), 5-attempt/60s IP rate limit (`429`), PIN unlock UI screen + Lock button, and auth/rate-limit tests. |
| 12 | Task 9: Photo-to-khata import | P1 | B Features | done | Depends on 1,2,3,5; added `ImportExtraction` Gemini Vision extraction + offline `DEMO_MODE` support, `POST /api/import/photo` (10MB cap, MIME validation, keyless `key_not_set`), `POST /api/import/commit`, upload + editable preview UI in `#ledger-section`, and tests proving nothing saves before confirm. |
| 13 | Task 10: Ask your ledger (natural-language queries) | P1 | B Features | done | Depends on 2,5; added 4 allow-listed read-only query functions (`top_debtors`, `customer_balance`, `total_credit`, `overdue_customers` — zero SQL generation), Gemini function calling dispatcher rejecting unknown tools, `POST /api/ask` (JSON + voice upload), UI Ask panel, and mocked tests. |
| 14 | Task 12: Item price memory | P1 | B Features | done | Depends on 5; added `item_prices` table + `price_source` column (`schema_version=3` with v2 backfill), quantity parser scaling `kg`/`g`/`liter`/`ml`/exact unparseable fallback, `price=0` fill tagging `'remembered'` in UI & API + inline editability, and unit/API tests. |
| 15 | Task 13: Offline-first PWA | P1 | B Features | done | Depends on 6; added `static/manifest.webmanifest` + 192/512 PNG icons, root-scoped `/sw.js` caching app shell & last `GET /api/ledger`, IndexedDB offline audio queue with `'online'` replay inside `try/catch`, Offline badge, and PWA tests. |
| 16 | Task 14: More languages (ta, te, mr, bn) | P1 | B Features | done | Extended `VoiceExtraction` Literals & system prompt for `ta`/`ta-IN`, `te`/`te-IN`, `mr`/`mr-IN`, `bn`/`bn-IN`, added balance/note/summary reply templates without altering existing languages, updated header & JS language badges, and added tests. |
| 17 | Task 15: Per-customer credit limits | P1 | B Features | done | Depends on 5; added `customers.credit_limit` (`INTEGER` paise, nullable, `schema_version=4`), `DEFAULT_CREDIT_LIMIT` fallback, `PATCH /api/customers/{id}`, non-blocking `limit_warning` + spoken warning on over-limit credit, 80% `'Near limit'` card chip + limit input UI, and tests. |
| 18 | Task 16: Voice correction of the last entry | P1 | B Features | done | Added `'correct_last'` intent, `get_latest_transaction_id`, system instruction example (`nahi, 350 tha`), `update_transaction_amount` routing returning `needs_clarification` when empty, UI badge, and tests. |
| 19 | Task 20: Weekly spoken summary | P2 | B Features | pending | Depends on 5 (needed by Task 22) |
| 20 | Task 22: Dashboard: KPI cards, 7-day chart, top debtors | P0 | C UI | pending | Depends on 20, 21 |
| 21 | Task 24: Replace emoji with one SVG icon set | P1 | C UI | pending | Needed by Task 28 |
| 22 | Task 23: Customer cards: avatars and status chips | P1 | C UI | pending | Depends on 11, 15 |
| 23 | Task 25: Typography: Inter + Noto Devanagari/Kannada | P1 | C UI | pending | |
| 24 | Task 26: Skeletons, toasts with Undo, empty states | P1 | C UI | pending | |
| 25 | Task 28: Dark mode and large-text toggle | P1 | C UI | pending | Depends on 24 |
| 26 | Task 17: Statements and export | P2 | B Features | pending | Depends on 5 |
| 27 | Task 18: UPI note (tn) and reference (tr) parameters | P2 | B Features | pending | Depends on 1 |
| 28 | Task 19: Hands-free mode (experimental, flagged) | P2 | B Features | pending | Depends on 2 |
| 29 | Task 27: Branding: logo, wordmark, theme colour | P2 | C UI | pending | |
| 30 | Task 29: Animate extracted items into the bill | P2 | C UI | pending | |
| 31 | Task 30: 90-second demo script | P0 | D Demo | pending | Depends on 9 |
| 32 | Task 32: Latency and noisy-audio benchmark | P1 | D Demo | pending | Depends on 2 |
| 33 | Task 33: Pitch document | P1 | D Demo | pending | |
| 34 | Task 34: Tests, README and final regression | P0 | D Demo | pending | Depends on 1-33 |
