# Pre-recorded Demo Audio Clips

Place team-recorded demo voice clips (`.webm`, `.ogg`, `.wav`, or `.m4a`) in this folder when running with `DEMO_MODE=1`.

Matching clip stems against `static/demo/fixtures.json`:
- `hinglish_credit.*` -> Adds ₹230 itemized credit to Ramesh
- `payment_suresh.*` -> Records ₹500 payment from Suresh
- `balance_priya.*` -> Reads Priya's exact SQLite balance
- `daily_summary.*` -> Reads today's credit/payment summary
- `kannada_credit.*` -> Adds ₹120 credit in Kannada to Ramesh
- `fuzzy_payment.*` -> Triggers fuzzy name clarification for Rameshwar -> Ramesh

Any uploaded clip whose filename does not match a specific key uses `default_audio` (`hinglish_credit`) without calling Gemini.
