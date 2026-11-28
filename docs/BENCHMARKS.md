# Zabaani Latency & Noisy-Audio Benchmarks

This document records latency and robustness measurements produced by [`scripts/bench.py`](../scripts/bench.py).

## 1. Observed Local Harness Overhead (`DEMO_MODE=1`, Offline Fixtures)

**Important scope note:** The measurements below were captured in-process via `httpx.ASGITransport` with `DEMO_MODE=1` and a synthetic 0.5 s 16 kHz PCM WAV payload on Apple Silicon macOS. They measure **FastAPI + SQLite (paise math + FIFO aging) + multipart upload + JSON serialization overhead only**—they make zero network calls to Gemini and do **not** represent live Gemini 2.5 Flash inference latency or acoustic speech recognition accuracy.

Command run:

```bash
.venv/bin/python scripts/bench.py --in-process --runs 10
```

| Endpoint | Min (ms) | p50 (ms) | p95 (ms) | Max (ms) | HTTP Errors |
| :--- | ---: | ---: | ---: | ---: | ---: |
| `GET /api/status` | 0.34 | 0.36 | 0.46 | 0.46 | 0 |
| `GET /api/dashboard` | 1.55 | 1.66 | 2.54 | 2.54 | 0 |
| `POST /api/voice/text` | 1.21 | 1.94 | 2.96 | 2.96 | 0 |
| `POST /api/voice` | 2.66 | 2.76 | 3.95 | 3.95 | 0 |

## 2. Live Gemini 2.5 Flash & Noisy Kirana Audio Matrix

Because live Gemini network inference and field-recorded noisy Indian retail clips were not available in this keyless sandbox environment, live metrics remain to be measured with the team's clips and active key:

| Scenario | Sample Size | Language / Mix | p50 Latency | p95 Latency | Intent & Amount Accuracy |
| :--- | :--- | :--- | :--- | :--- | :--- |
| Live text extraction (`POST /api/voice/text`) | `[VERIFY: >= 20 runs]` | Hinglish / Kannada / Tamil | `[VERIFY]` | `[VERIFY]` | `[VERIFY]` |
| Live audio extraction — quiet room (`POST /api/voice`) | `[VERIFY: >= 10 clips]` | Hinglish / Regional | `[VERIFY]` | `[VERIFY]` | `[VERIFY]` |
| Live audio extraction — ambient fan / traffic / bell noise (`POST /api/voice`) | `[VERIFY: >= 10 clips]` | Hinglish / Kannada | `[VERIFY]` | `[VERIFY]` | `[VERIFY]` |
| Gemini Vision paper register scan (`POST /api/import/photo`) | `[VERIFY: >= 5 pages]` | Handwritten khata photo | `[VERIFY]` | `[VERIFY]` | `[VERIFY]` |

## 3. Running Live Benchmarks Yourself

1. Start Zabaani with a valid `GEMINI_API_KEY` (`DEMO_MODE=0`):

   ```bash
   uvicorn app.main:app --port 8000
   ```

2. Place team-recorded WAV/WebM/OGG clips (quiet + noisy shop background) into `./clips/`.
3. Run the benchmark against the live server:

   ```bash
   .venv/bin/python scripts/bench.py --url http://127.0.0.1:8000 --audio-dir ./clips --runs 10
   ```

4. Concurrency note: FastAPI wraps synchronous `google-genai` extraction calls inside `run_in_threadpool` (`app/main.py:_call_blocking_extractor`), so slow external Gemini inference does not block concurrent `/health`, `/api/ledger`, or `/api/dashboard` requests.
