#!/usr/bin/env python3
"""Latency and audio pipeline benchmark harness for Zabaani Digital Khata.

Runs reproducible latency checks against a live Zabaani server (--url) or in-process
FastAPI ASGI transport (--in-process, defaults to DEMO_MODE=1 on an isolated temp DB).
Never fabricates Gemini API or acoustic WER numbers: reports actual measured harness
latencies and leaves [VERIFY] placeholders when live GEMINI_API_KEY / team clips are absent.
"""

from __future__ import annotations

import argparse
import asyncio
import io
import math
import os
import statistics
import struct
import sys
import tempfile
import time
import wave
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

DEFAULT_PHRASES = [
    "Ramesh ko 2 kilo aata 90 rupaye aur 1 liter tel 140 rupaye udhaar likh do",
    "Suresh ne 500 rupaye jama kar diye",
    "Priya ka total baaki kitna hai?",
    "Aaj ka total hisaab batao",
]


def build_synthetic_wav_bytes(duration_sec: float = 0.5, sample_rate: int = 16000) -> bytes:
    """Create a minimal 16-bit PCM WAV clip solely for transport/upload pipeline timing."""
    n_frames = int(duration_sec * sample_rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for i in range(n_frames):
            sample = int(2000 * math.sin(2.0 * math.pi * 440.0 * i / sample_rate))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return buf.getvalue()


def summarize_ms(samples_ms: list[float]) -> dict[str, float]:
    ordered = sorted(samples_ms)
    if not ordered:
        return {"min": 0.0, "p50": 0.0, "p95": 0.0, "max": 0.0, "mean": 0.0}
    p95_idx = min(len(ordered) - 1, max(0, math.ceil(0.95 * len(ordered)) - 1))
    return {
        "min": round(ordered[0], 2),
        "p50": round(statistics.median(ordered), 2),
        "p95": round(ordered[p95_idx], 2),
        "max": round(ordered[-1], 2),
        "mean": round(statistics.fmean(ordered), 2),
    }


async def run_benchmark(args: argparse.Namespace) -> int:
    runs = max(1, args.runs)
    status_ms: list[float] = []
    dashboard_ms: list[float] = []
    text_ms: list[float] = []
    audio_ms: list[float] = []
    errors = 0

    tmpdir_ctx = None
    client_ctx = None

    if args.in_process:
        tmpdir_ctx = tempfile.TemporaryDirectory()
        tmp_db = Path(tmpdir_ctx.name) / "bench.db"
        os.environ["DATABASE_PATH"] = str(tmp_db)
        os.environ["ZABAANI_DISABLE_DOTENV"] = "1"
        if args.demo_mode:
            os.environ["DEMO_MODE"] = "1"
        from app.db import init_db
        from app.main import app

        init_db(db_path=tmp_db, seed=True)
        transport = httpx.ASGITransport(app=app)
        client_ctx = httpx.AsyncClient(transport=transport, base_url="http://bench.local", timeout=60.0)
        target_desc = f"in-process ASGI (DEMO_MODE={'1' if args.demo_mode else '0'})"
    else:
        headers = {}
        if args.api_key:
            headers["X-Gemini-Api-Key"] = args.api_key
        client_ctx = httpx.AsyncClient(base_url=args.url.rstrip("/"), headers=headers, timeout=60.0)
        target_desc = args.url

    try:
        async with client_ctx as client:
            # Optional PIN auth if configured
            if args.pin:
                auth_res = await client.post("/api/auth", json={"pin": args.pin})
                if auth_res.status_code != 200:
                    print(f"PIN authentication failed: {auth_res.status_code} {auth_res.text}", file=sys.stderr)
                    return 1

            # Warmup call
            await client.get("/api/status")

            for i in range(runs):
                t0 = time.perf_counter()
                r = await client.get("/api/status")
                status_ms.append((time.perf_counter() - t0) * 1000.0)
                if r.status_code != 200:
                    errors += 1

                t0 = time.perf_counter()
                r_dash = await client.get("/api/dashboard")
                dashboard_ms.append((time.perf_counter() - t0) * 1000.0)
                if r_dash.status_code != 200:
                    errors += 1

                phrase = DEFAULT_PHRASES[i % len(DEFAULT_PHRASES)]
                t0 = time.perf_counter()
                r_txt = await client.post("/api/voice/text", json={"text": phrase})
                text_ms.append((time.perf_counter() - t0) * 1000.0)
                if r_txt.status_code != 200:
                    errors += 1

            # Audio multipart upload benchmark (real clips if supplied, else synthetic transport clip)
            clips: list[tuple[str, bytes, str]] = []
            if args.audio_dir:
                audio_root = Path(args.audio_dir)
                for p in sorted(audio_root.iterdir()):
                    if p.suffix.lower() in {".wav", ".webm", ".ogg", ".mp3", ".m4a"}:
                        mime = {
                            ".wav": "audio/wav",
                            ".webm": "audio/webm",
                            ".ogg": "audio/ogg",
                            ".mp3": "audio/mpeg",
                            ".m4a": "audio/mp4",
                        }[p.suffix.lower()]
                        clips.append((p.name, p.read_bytes(), mime))

            audio_label = f"{len(clips)} team clip(s) from {args.audio_dir}"
            if not clips:
                clips = [("hinglish_credit.wav", build_synthetic_wav_bytes(), "audio/wav")]
                audio_label = "synthetic 0.5s 16kHz PCM WAV (transport/harness only)"

            for i in range(runs):
                fname, raw, mime = clips[i % len(clips)]
                t0 = time.perf_counter()
                r_aud = await client.post(
                    "/api/voice",
                    files={"audio": (fname, raw, mime)},
                )
                audio_ms.append((time.perf_counter() - t0) * 1000.0)
                if r_aud.status_code != 200:
                    errors += 1
    finally:
        if tmpdir_ctx is not None:
            tmpdir_ctx.cleanup()

    print(f"Zabaani Benchmark Target: {target_desc}")
    print(f"Runs per endpoint: {runs} | HTTP errors: {errors}")
    print(f"Audio source: {audio_label}")
    for name, data in (
        ("GET /api/status", status_ms),
        ("GET /api/dashboard", dashboard_ms),
        ("POST /api/voice/text", text_ms),
        ("POST /api/voice", audio_ms),
    ):
        stats = summarize_ms(data)
        print(
            f"- {name:22s}: min={stats['min']:.2f}ms  p50={stats['p50']:.2f}ms  "
            f"p95={stats['p95']:.2f}ms  max={stats['max']:.2f}ms"
        )
    return 0 if errors == 0 else 2


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Benchmark Zabaani HTTP and audio extraction pipelines.")
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Running Zabaani base URL.")
    parser.add_argument("--in-process", action="store_true", help="Run against in-process FastAPI ASGI app.")
    parser.add_argument("--demo-mode", action="store_true", default=True, help="Set DEMO_MODE=1 for in-process runs.")
    parser.add_argument("--no-demo-mode", dest="demo_mode", action="store_false", help="Disable DEMO_MODE during in-process run.")
    parser.add_argument("--runs", type=int, default=10, help="Iterations per endpoint.")
    parser.add_argument("--audio-dir", default="", help="Optional folder containing WAV/WebM/OGG shop audio clips.")
    parser.add_argument("--api-key", default="", help="Optional X-Gemini-Api-Key header for live runs.")
    parser.add_argument("--pin", default="", help="Optional SHOP_PIN if enabled on target.")
    return parser.parse_args(argv)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_benchmark(parse_args())))
