"""SQLite persistence, first-boot sample seeding, and ledger balance calculations."""

from __future__ import annotations

import re
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from difflib import SequenceMatcher
from pathlib import Path
from typing import Iterator

from app.config import get_database_path, get_default_credit_limit
from app.models import (
    AgingBucketsOut,
    CustomerLedgerOut,
    DailySeriesPoint,
    DailySummaryOut,
    ExtractedItem,
    LedgerSummaryOut,
    RecoveryItemOut,
    RecoveryOut,
    TransactionItemOut,
    TransactionOut,
    WeeklySummaryOut,
)
from app.whatsapp import (
    build_recovery_reminder_url,
    build_upi_payment_url,
    build_whatsapp_bill_url,
)

_IST = timezone(timedelta(hours=5, minutes=30))
CURRENT_SCHEMA_VERSION = 4
_CUSTOMER_COLS = "id, name, normalized_name, credit_limit, created_at, updated_at"

_HONORIFIC_RE = re.compile(r"\s+(?:ji|bhai|bhaiya|sir|madam|avaru|garu)$", re.IGNORECASE)
_QTY_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*(.*)$")
_IGNORED_MEMORY_ITEMS = {"general udhaar", "opening balance (photo import)", "demo item"}
_UNIT_ALIASES: dict[str, tuple[str, float]] = {
    "": ("unit", 1.0),
    "unit": ("unit", 1.0),
    "units": ("unit", 1.0),
    "pc": ("unit", 1.0),
    "pcs": ("unit", 1.0),
    "piece": ("unit", 1.0),
    "pieces": ("unit", 1.0),
    "kg": ("kilo", 1.0),
    "kgs": ("kilo", 1.0),
    "kilo": ("kilo", 1.0),
    "kilos": ("kilo", 1.0),
    "kilogram": ("kilo", 1.0),
    "kilograms": ("kilo", 1.0),
    "g": ("kilo", 0.001),
    "gm": ("kilo", 0.001),
    "gms": ("kilo", 0.001),
    "gram": ("kilo", 0.001),
    "grams": ("kilo", 0.001),
    "l": ("liter", 1.0),
    "ltr": ("liter", 1.0),
    "litre": ("liter", 1.0),
    "litres": ("liter", 1.0),
    "liter": ("liter", 1.0),
    "liters": ("liter", 1.0),
    "ml": ("liter", 0.001),
    "pack": ("pack", 1.0),
    "packs": ("pack", 1.0),
    "pkt": ("pack", 1.0),
    "pkts": ("pack", 1.0),
    "dozen": ("dozen", 1.0),
}


def normalize_item_name(name: str) -> str:
    """Normalize an item name for case-insensitive price memory lookups."""
    return " ".join(name.strip().lower().split())


def parse_quantity(quantity: str) -> tuple[float, str] | None:
    """Parse quantities like '2 kilo' or '500g' -> (normalized_amount, canonical_unit) or None."""
    cleaned = " ".join((quantity or "").strip().lower().split())
    if not cleaned:
        return (1.0, "unit")
    match = _QTY_RE.match(cleaned)
    if not match:
        return None
    try:
        num = float(match.group(1))
    except ValueError:
        return None
    if num <= 0:
        return None
    raw_unit = match.group(2).strip()
    if raw_unit in _UNIT_ALIASES:
        canon_unit, scale = _UNIT_ALIASES[raw_unit]
        return (num * scale, canon_unit)
    return (num, raw_unit)


def rupees_to_paise(amount: float | int | Decimal) -> int:
    """Convert an INR rupee figure to exact integer paise."""
    return int((Decimal(str(amount)) * Decimal(100)).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def paise_to_rupees(paise: int) -> float:
    """Convert integer paise back to an INR rupee float at API/model boundaries."""
    return int(paise) / 100.0


def normalize_customer_name(name: str) -> str:
    """Normalize customer names for case-insensitive and honorific-tolerant matching."""
    cleaned = " ".join(name.strip().split())
    cleaned = _HONORIFIC_RE.sub("", cleaned).strip()
    return cleaned.lower()


def clean_display_name(name: str) -> str:
    """Format a customer's display name cleanly while preserving casing."""
    cleaned = " ".join(name.strip().split())
    cleaned = _HONORIFIC_RE.sub("", cleaned).strip()
    if not cleaned:
        return ""
    if cleaned.islower() or cleaned.isupper():
        return cleaned.title()
    return cleaned


def _utc_now_iso(offset_minutes: int = 0) -> str:
    dt = datetime.now(timezone.utc) + timedelta(minutes=offset_minutes)
    return dt.replace(microsecond=0).isoformat()


@contextmanager
def get_connection(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    """Yield an initialized SQLite connection with foreign keys enabled."""
    target = db_path or get_database_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=10.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _migrate_to_v2_integer_paise(conn: sqlite3.Connection) -> None:
    """Migrate legacy REAL rupee tables to INTEGER paise tables cleanly."""
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN;")
        conn.execute(
            """
            CREATE TABLE transactions_v2 (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                tx_type TEXT NOT NULL CHECK (tx_type IN ('credit', 'payment')),
                total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
                transcript TEXT NOT NULL DEFAULT '',
                language TEXT NOT NULL DEFAULT 'hinglish',
                spoken_reply TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL
            );
            """
        )
        conn.execute(
            """
            INSERT INTO transactions_v2
                (id, customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at)
            SELECT
                id,
                customer_id,
                tx_type,
                CAST(ROUND(total_amount * 100.0) AS INTEGER),
                transcript,
                language,
                spoken_reply,
                created_at
            FROM transactions;
            """
        )
        conn.execute("ALTER TABLE transaction_items RENAME TO transaction_items_old;")
        conn.execute("DROP TABLE transactions;")
        conn.execute("ALTER TABLE transactions_v2 RENAME TO transactions;")
        conn.execute(
            """
            CREATE TABLE transaction_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                quantity TEXT NOT NULL DEFAULT '1',
                price INTEGER NOT NULL DEFAULT 0
            );
            """
        )
        conn.execute(
            """
            INSERT INTO transaction_items (id, transaction_id, name, quantity, price)
            SELECT
                id,
                transaction_id,
                name,
                quantity,
                CAST(ROUND(price * 100.0) AS INTEGER)
            FROM transaction_items_old;
            """
        )
        conn.execute("DROP TABLE transaction_items_old;")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_tx_customer ON transactions(customer_id, created_at DESC);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_items_tx ON transaction_items(transaction_id);"
        )
        conn.execute(
            "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', '2')"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _upsert_item_price_conn(
    conn: sqlite3.Connection,
    name: str,
    quantity: str,
    price_paise: int,
    now_iso: str,
) -> None:
    norm_name = normalize_item_name(name)
    if not norm_name or norm_name in _IGNORED_MEMORY_ITEMS or price_paise <= 0:
        return
    clean_qty = " ".join((quantity or "1").strip().split()) or "1"
    parsed = parse_quantity(clean_qty)
    if parsed is not None:
        amount_units, unit = parsed
        unit_price_paise = int(round(price_paise / amount_units))
    else:
        unit = ""
        unit_price_paise = price_paise

    conn.execute(
        """
        INSERT INTO item_prices
            (normalized_name, display_name, last_unit_price, unit, last_quantity, last_total_price, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(normalized_name) DO UPDATE SET
            display_name = excluded.display_name,
            last_unit_price = excluded.last_unit_price,
            unit = excluded.unit,
            last_quantity = excluded.last_quantity,
            last_total_price = excluded.last_total_price,
            updated_at = excluded.updated_at
        """,
        (norm_name, name.strip(), unit_price_paise, unit, clean_qty, price_paise, now_iso),
    )


def _ensure_item_prices_schema(conn: sqlite3.Connection) -> None:
    """Create item_prices table & price_source column (v3), backfilling existing items."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(transaction_items)").fetchall()}
    if "price_source" not in cols:
        conn.execute(
            "ALTER TABLE transaction_items ADD COLUMN price_source TEXT NOT NULL DEFAULT 'explicit'"
        )
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS item_prices (
            normalized_name TEXT PRIMARY KEY,
            display_name TEXT NOT NULL,
            last_unit_price INTEGER NOT NULL CHECK (last_unit_price >= 0),
            unit TEXT NOT NULL DEFAULT '',
            last_quantity TEXT NOT NULL DEFAULT '1',
            last_total_price INTEGER NOT NULL CHECK (last_total_price >= 0),
            updated_at TEXT NOT NULL
        );
        """
    )
    rows = conn.execute(
        """
        SELECT ti.name, ti.quantity, ti.price, t.created_at
        FROM transaction_items ti
        JOIN transactions t ON t.id = ti.transaction_id
        WHERE t.tx_type = 'credit' AND ti.price > 0
        ORDER BY t.created_at ASC, ti.id ASC
        """
    ).fetchall()
    for row in rows:
        _upsert_item_price_conn(
            conn,
            row["name"],
            row["quantity"],
            int(row["price"]),
            row["created_at"],
        )
    conn.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', '3')"
    )


def _ensure_credit_limit_schema(conn: sqlite3.Connection) -> None:
    """Add nullable customers.credit_limit INTEGER paise column (v4)."""
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(customers)").fetchall()}
    if "credit_limit" not in cols:
        conn.execute("ALTER TABLE customers ADD COLUMN credit_limit INTEGER")
    conn.execute(
        "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', ?)",
        (str(CURRENT_SCHEMA_VERSION),),
    )


def init_db(db_path: Path | None = None, seed: bool = True) -> None:
    """Create tables if needed, migrate legacy schemas, and pre-seed sample kirana ledger once."""
    with get_connection(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )
        has_tx = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name = 'transactions'"
        ).fetchone() is not None

        if has_tx:
            ver_row = conn.execute(
                "SELECT value FROM app_meta WHERE key = 'schema_version'"
            ).fetchone()
            current_ver = int(ver_row["value"]) if ver_row is not None else 1
            if current_ver < 2:
                _migrate_to_v2_integer_paise(conn)
                current_ver = 2
            if current_ver < 3:
                _ensure_item_prices_schema(conn)
                current_ver = 3
            if current_ver < CURRENT_SCHEMA_VERSION:
                _ensure_credit_limit_schema(conn)
        else:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS customers (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    normalized_name TEXT NOT NULL UNIQUE,
                    credit_limit INTEGER,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
                    tx_type TEXT NOT NULL CHECK (tx_type IN ('credit', 'payment')),
                    total_amount INTEGER NOT NULL CHECK (total_amount >= 0),
                    transcript TEXT NOT NULL DEFAULT '',
                    language TEXT NOT NULL DEFAULT 'hinglish',
                    spoken_reply TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS transaction_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
                    name TEXT NOT NULL,
                    quantity TEXT NOT NULL DEFAULT '1',
                    price INTEGER NOT NULL DEFAULT 0,
                    price_source TEXT NOT NULL DEFAULT 'explicit'
                );

                CREATE TABLE IF NOT EXISTS item_prices (
                    normalized_name TEXT PRIMARY KEY,
                    display_name TEXT NOT NULL,
                    last_unit_price INTEGER NOT NULL CHECK (last_unit_price >= 0),
                    unit TEXT NOT NULL DEFAULT '',
                    last_quantity TEXT NOT NULL DEFAULT '1',
                    last_total_price INTEGER NOT NULL CHECK (last_total_price >= 0),
                    updated_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_customers_norm ON customers(normalized_name);
                CREATE INDEX IF NOT EXISTS idx_tx_customer ON transactions(customer_id, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_items_tx ON transaction_items(transaction_id);
                """
            )
            conn.execute(
                "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('schema_version', ?)",
                (str(CURRENT_SCHEMA_VERSION),),
            )

        if seed:
            seeded = conn.execute(
                "SELECT value FROM app_meta WHERE key = 'initial_seed_done'"
            ).fetchone()
            customer_count = conn.execute("SELECT COUNT(*) AS cnt FROM customers").fetchone()["cnt"]
            if seeded is None and customer_count == 0:
                _seed_sample_data(conn)
                conn.execute(
                    "INSERT OR REPLACE INTO app_meta (key, value) VALUES ('initial_seed_done', '1')"
                )


def _seed_sample_data(conn: sqlite3.Connection) -> None:
    """Populate 3 realistic sample Indian shopkeeper accounts on first boot."""
    samples = [
        {
            "name": "Ramesh",
            "offset_min": -180,
            "transactions": [
                {
                    "tx_type": "credit",
                    "total_amount": 240.0,
                    "transcript": "Ramesh ko 2 kilo aata 90 rupaye aur 1.5 kilo moong dal 150 rupaye udhaar likh do",
                    "language": "hinglish",
                    "spoken_reply": "Ramesh ke khaate mein ₹240 udhaar likh diya.",
                    "offset_min": -180,
                    "items": [
                        ("Aata", "2 kilo", 90.0),
                        ("Moong Dal", "1.5 kilo", 150.0),
                    ],
                },
                {
                    "tx_type": "credit",
                    "total_amount": 340.0,
                    "transcript": "Ramesh ko 2 kilo chini 96, chai patti 94 aur 3 pack biscuit 150 udhaar likh do",
                    "language": "hinglish",
                    "spoken_reply": "Ramesh ke khaate mein ₹340 aur joda gaya.",
                    "offset_min": -60,
                    "items": [
                        ("Chini", "2 kilo", 96.0),
                        ("Chai Patti", "250g", 94.0),
                        ("Biscuit", "3 packs", 150.0),
                    ],
                },
                {
                    "tx_type": "payment",
                    "total_amount": 200.0,
                    "transcript": "Ramesh ne 200 rupaye jama kar diye",
                    "language": "hinglish",
                    "spoken_reply": "Ramesh ke ₹200 jama darj kar liye gaye.",
                    "offset_min": -15,
                    "items": [],
                },
            ],
        },
        {
            "name": "Priya",
            "offset_min": -20160,  # 14 days ago -> 8-30d overdue bucket
            "transactions": [
                {
                    "tx_type": "credit",
                    "total_amount": 525.0,
                    "transcript": "Priya ke naam 5 kilo chawal 325 rupaye aur 2 kilo toor dal 200 rupaye udhaar likh do",
                    "language": "hinglish",
                    "spoken_reply": "Priya ke khaate mein ₹525 udhaar likh diya.",
                    "offset_min": -20160,
                    "items": [
                        ("Basmati Chawal", "5 kilo", 325.0),
                        ("Toor Dal", "2 kilo", 200.0),
                    ],
                },
                {
                    "tx_type": "payment",
                    "total_amount": 100.0,
                    "transcript": "Priya ne 100 rupaye jama kar diye",
                    "language": "hinglish",
                    "spoken_reply": "Priya ka ₹100 jama darj kar liya.",
                    "offset_min": -20000,
                    "items": [],
                },
            ],
        },
        {
            "name": "Suresh",
            "offset_min": -50400,  # 35 days ago -> 30+d overdue bucket
            "transactions": [
                {
                    "tx_type": "credit",
                    "total_amount": 680.0,
                    "transcript": "Suresh ko 10 kilo gehu 340, 2 liter doodh 140 aur masala pack 200 udhaar likho",
                    "language": "hinglish",
                    "spoken_reply": "Suresh ke khaate mein ₹680 udhaar likh diya.",
                    "offset_min": -50400,
                    "items": [
                        ("Gehu", "10 kilo", 340.0),
                        ("Doodh", "2 liter", 140.0),
                        ("Kitchen Masala Pack", "1 pack", 200.0),
                    ],
                },
                {
                    "tx_type": "payment",
                    "total_amount": 500.0,
                    "transcript": "Suresh ne 500 rupaye jama kar diye",
                    "language": "hinglish",
                    "spoken_reply": "Suresh ke ₹500 jama kar liye gaye.",
                    "offset_min": -50000,
                    "items": [],
                },
            ],
        },
    ]

    for sample in samples:
        created_ts = _utc_now_iso(sample["offset_min"])
        latest_ts = _utc_now_iso(sample["transactions"][-1]["offset_min"])
        cur = conn.execute(
            "INSERT INTO customers (name, normalized_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
            (sample["name"], normalize_customer_name(sample["name"]), created_ts, latest_ts),
        )
        customer_id = cur.lastrowid
        for tx in sample["transactions"]:
            tx_ts = _utc_now_iso(tx["offset_min"])
            tx_cur = conn.execute(
                """
                INSERT INTO transactions
                    (customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    customer_id,
                    tx["tx_type"],
                    rupees_to_paise(tx["total_amount"]),
                    tx["transcript"],
                    tx["language"],
                    tx["spoken_reply"],
                    tx_ts,
                ),
            )
            tx_id = tx_cur.lastrowid
            for item_name, qty, price in tx["items"]:
                price_p = rupees_to_paise(price)
                conn.execute(
                    "INSERT INTO transaction_items (transaction_id, name, quantity, price, price_source) VALUES (?, ?, ?, ?, 'explicit')",
                    (tx_id, item_name, qty, price_p),
                )
                _upsert_item_price_conn(conn, item_name, qty, price_p, tx_ts)


def _parse_iso_utc(value: str) -> datetime:
    try:
        dt = datetime.fromisoformat(value)
    except ValueError:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def _compute_fifo_aging(
    tx_rows: list[sqlite3.Row],
    reference_now: datetime | None = None,
) -> tuple[AgingBucketsOut, float]:
    """Apply payments FIFO against oldest credits and return aging buckets + overdue*days score."""
    now = reference_now or datetime.now(timezone.utc)
    chronological = sorted(tx_rows, key=lambda r: (r["created_at"], r["id"]))

    credits: list[list[object]] = []  # [created_dt, remaining_paise]
    for row in chronological:
        amt = int(row["total_amount"])
        if row["tx_type"] == "credit":
            credits.append([_parse_iso_utc(row["created_at"]), amt])
        else:
            pay_rem = amt
            for chunk in credits:
                if pay_rem <= 0:
                    break
                rem = int(chunk[1])
                if rem <= 0:
                    continue
                used = min(rem, pay_rem)
                chunk[1] = rem - used
                pay_rem -= used

    b_0_7 = 0
    b_8_30 = 0
    b_30_plus = 0
    oldest_days = 0
    score_paise_days = 0

    for created_dt, rem_obj in credits:
        rem_paise = int(rem_obj)
        if rem_paise <= 0:
            continue
        age_days = max(0, int((now - created_dt).total_seconds() // 86400))
        oldest_days = max(oldest_days, age_days)
        score_paise_days += rem_paise * age_days
        if age_days <= 7:
            b_0_7 += rem_paise
        elif age_days <= 30:
            b_8_30 += rem_paise
        else:
            b_30_plus += rem_paise

    aging = AgingBucketsOut(
        days_0_7=paise_to_rupees(b_0_7),
        days_8_30=paise_to_rupees(b_8_30),
        days_30_plus=paise_to_rupees(b_30_plus),
        oldest_days=oldest_days,
    )
    priority_score = round(score_paise_days / 100.0, 2)
    return aging, priority_score


def _load_customer_transactions_and_paise(
    conn: sqlite3.Connection, customer_id: int
) -> tuple[list[TransactionOut], int, int, AgingBucketsOut, float]:
    tx_rows = conn.execute(
        """
        SELECT id, customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at
        FROM transactions
        WHERE customer_id = ?
        ORDER BY created_at DESC, id DESC
        """,
        (customer_id,),
    ).fetchall()

    if not tx_rows:
        return [], 0, 0, AgingBucketsOut(), 0.0

    tx_ids = [row["id"] for row in tx_rows]
    placeholders = ",".join("?" for _ in tx_ids)
    item_rows = conn.execute(
        f"""
        SELECT id, transaction_id, name, quantity, price, price_source
        FROM transaction_items
        WHERE transaction_id IN ({placeholders})
        ORDER BY id ASC
        """,
        tx_ids,
    ).fetchall()

    items_by_tx: dict[int, list[TransactionItemOut]] = {}
    for row in item_rows:
        items_by_tx.setdefault(row["transaction_id"], []).append(
            TransactionItemOut(
                id=row["id"],
                name=row["name"],
                quantity=row["quantity"],
                price=paise_to_rupees(row["price"]),
                price_source="remembered" if row["price_source"] == "remembered" else "explicit",
            )
        )

    credit_paise = 0
    paid_paise = 0
    tx_list: list[TransactionOut] = []
    for row in tx_rows:
        amt_paise = int(row["total_amount"])
        if row["tx_type"] == "credit":
            credit_paise += amt_paise
        else:
            paid_paise += amt_paise
        tx_list.append(
            TransactionOut(
                id=row["id"],
                customer_id=row["customer_id"],
                tx_type=row["tx_type"],
                total_amount=paise_to_rupees(amt_paise),
                transcript=row["transcript"],
                language=row["language"],
                spoken_reply=row["spoken_reply"],
                created_at=row["created_at"],
                items=items_by_tx.get(row["id"], []),
            )
        )
    aging, priority_score = _compute_fifo_aging(tx_rows)
    return tx_list, credit_paise, paid_paise, aging, priority_score


def _build_customer_out_and_balance_paise(
    conn: sqlite3.Connection, row: sqlite3.Row
) -> tuple[CustomerLedgerOut, int, float]:
    transactions, credit_paise, paid_paise, aging, priority_score = _load_customer_transactions_and_paise(
        conn, row["id"]
    )
    balance_paise = credit_paise - paid_paise
    total_credit = paise_to_rupees(credit_paise)
    total_paid = paise_to_rupees(paid_paise)
    balance = paise_to_rupees(balance_paise)
    whatsapp_url = build_whatsapp_bill_url(
        customer_name=row["name"],
        balance=balance,
        transactions=transactions,
    )
    upi_url = build_upi_payment_url(balance)
    raw_limit = row["credit_limit"] if "credit_limit" in row.keys() else None
    if raw_limit is not None:
        limit_paise: int | None = int(raw_limit)
    else:
        default_limit = get_default_credit_limit()
        limit_paise = rupees_to_paise(default_limit) if default_limit else None

    credit_limit_rs = paise_to_rupees(limit_paise) if (limit_paise is not None and limit_paise > 0) else None
    over_limit = bool(limit_paise and limit_paise > 0 and balance_paise > limit_paise)
    near_limit = bool(
        limit_paise and limit_paise > 0 and not over_limit and balance_paise >= int(limit_paise * 0.8)
    )

    out = CustomerLedgerOut(
        id=row["id"],
        name=row["name"],
        balance=balance,
        total_credit=total_credit,
        total_paid=total_paid,
        transaction_count=len(transactions),
        updated_at=row["updated_at"],
        whatsapp_url=whatsapp_url,
        upi_url=upi_url,
        credit_limit=credit_limit_rs,
        near_limit=near_limit,
        over_limit=over_limit,
        aging=aging,
        transactions=transactions,
    )
    return out, balance_paise, priority_score


def _build_customer_out(conn: sqlite3.Connection, row: sqlite3.Row) -> CustomerLedgerOut:
    out, _, _ = _build_customer_out_and_balance_paise(conn, row)
    return out


def get_ledger_summary(search: str = "", db_path: Path | None = None) -> LedgerSummaryOut:
    """Return all customers (optionally filtered) and total positive receivables."""
    query = search.strip().lower()
    with get_connection(db_path) as conn:
        all_rows = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers ORDER BY updated_at DESC, id DESC"
        ).fetchall()

        built = [_build_customer_out_and_balance_paise(conn, row) for row in all_rows]
        all_customers = [cust for cust, _, _ in built]
        total_receivable = paise_to_rupees(sum(max(bal_paise, 0) for _, bal_paise, _ in built))

        if query:
            filtered = [
                c
                for c in all_customers
                if query in c.name.lower()
                or any(
                    query in tx.transcript.lower()
                    or any(query in item.name.lower() for item in tx.items)
                    for tx in c.transactions
                )
            ]
        else:
            filtered = all_customers

        return LedgerSummaryOut(
            customers=filtered,
            total_receivable=total_receivable,
            customer_count=len(filtered),
        )


def get_total_receivable(db_path: Path | None = None) -> float:
    """Return total positive udhaar receivable across all customers."""
    return get_ledger_summary(db_path=db_path).total_receivable


def find_customer_by_name(name: str, db_path: Path | None = None) -> CustomerLedgerOut | None:
    """Look up a customer by normalized name without creating a new record."""
    norm = normalize_customer_name(name)
    if not norm:
        return None
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE normalized_name = ?",
            (norm,),
        ).fetchone()
        if row is None:
            return None
        return _build_customer_out(conn, row)


def find_similar_customers(
    name: str,
    threshold: float = 0.8,
    db_path: Path | None = None,
) -> list[CustomerLedgerOut]:
    """Return customers whose normalized names meet the similarity threshold, best match first."""
    norm = normalize_customer_name(name)
    if not norm:
        return []
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers"
        ).fetchall()
        scored: list[tuple[float, sqlite3.Row]] = []
        for row in rows:
            ratio = SequenceMatcher(None, norm, row["normalized_name"]).ratio()
            if ratio >= threshold:
                scored.append((ratio, row))
        scored.sort(key=lambda item: (-item[0], item[1]["name"].lower()))
        return [_build_customer_out(conn, row) for _, row in scored[:5]]


def get_customer_by_id(customer_id: int, db_path: Path | None = None) -> CustomerLedgerOut | None:
    """Look up a customer by primary key."""
    with get_connection(db_path) as conn:
        row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
        if row is None:
            return None
        return _build_customer_out(conn, row)


def _get_or_create_customer_id(conn: sqlite3.Connection, raw_name: str, now_iso: str) -> int:
    display = clean_display_name(raw_name)
    norm = normalize_customer_name(raw_name)
    if not norm:
        raise ValueError("Customer name is required.")

    existing = conn.execute(
        "SELECT id FROM customers WHERE normalized_name = ?",
        (norm,),
    ).fetchone()
    if existing is not None:
        conn.execute("UPDATE customers SET updated_at = ? WHERE id = ?", (now_iso, existing["id"]))
        return int(existing["id"])

    cur = conn.execute(
        "INSERT INTO customers (name, normalized_name, created_at, updated_at) VALUES (?, ?, ?, ?)",
        (display, norm, now_iso, now_iso),
    )
    return int(cur.lastrowid)


def fill_remembered_item_prices(
    items: list[ExtractedItem],
    db_path: Path | None = None,
) -> list[ExtractedItem]:
    """Populate price=0 items from item_prices memory and mark price_source='remembered'."""
    if not items:
        return []
    resolved: list[ExtractedItem] = []
    with get_connection(db_path) as conn:
        for item in items:
            if item.price > 0:
                resolved.append(
                    item.model_copy(update={"price_source": "explicit"})
                )
                continue

            norm = normalize_item_name(item.name)
            row = (
                conn.execute(
                    """
                    SELECT last_unit_price, unit, last_quantity, last_total_price
                    FROM item_prices
                    WHERE normalized_name = ?
                    """,
                    (norm,),
                ).fetchone()
                if norm
                else None
            )
            if row is None:
                resolved.append(item.model_copy())
                continue

            qty_str = (item.quantity or "1").strip() or "1"
            parsed = parse_quantity(qty_str)
            remembered_paise = 0

            if parsed is not None and row["unit"]:
                amount_units, unit = parsed
                if unit == row["unit"]:
                    remembered_paise = int(round(amount_units * int(row["last_unit_price"])))
                elif unit == "unit":
                    remembered_paise = int(round(amount_units * int(row["last_unit_price"])))
            elif qty_str.lower() == str(row["last_quantity"]).strip().lower():
                remembered_paise = int(row["last_total_price"])

            if remembered_paise > 0:
                resolved.append(
                    item.model_copy(
                        update={
                            "price": paise_to_rupees(remembered_paise),
                            "price_source": "remembered",
                        }
                    )
                )
            else:
                resolved.append(item.model_copy())
    return resolved


def record_credit_entry(
    customer_name: str,
    items: list[ExtractedItem],
    total_amount: float,
    transcript: str = "",
    language: str = "hinglish",
    spoken_reply: str = "",
    db_path: Path | None = None,
) -> tuple[CustomerLedgerOut, TransactionOut, float]:
    """Insert a credit (udhaar) transaction and return updated customer, transaction, and total receivables."""
    now_iso = _utc_now_iso()
    item_entries: list[tuple[str, str, int, str]] = []
    for item in items:
        if item.name.strip() or item.price > 0:
            price_paise = max(rupees_to_paise(item.price), 0)
            src = "remembered" if getattr(item, "price_source", "explicit") == "remembered" else "explicit"
            item_entries.append(
                (
                    item.name.strip() or "Item",
                    (item.quantity or "1").strip() or "1",
                    price_paise,
                    src,
                )
            )

    items_sum_paise = sum(price_paise for _, _, price_paise, _ in item_entries)
    resolved_total_paise = rupees_to_paise(total_amount) if total_amount > 0 else items_sum_paise
    if resolved_total_paise <= 0:
        raise ValueError("Credit amount must be greater than zero.")

    if not item_entries:
        item_entries = [("General Udhaar", "1", resolved_total_paise, "explicit")]

    with get_connection(db_path) as conn:
        customer_id = _get_or_create_customer_id(conn, customer_name, now_iso)
        tx_cur = conn.execute(
            """
            INSERT INTO transactions
                (customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at)
            VALUES (?, 'credit', ?, ?, ?, ?, ?)
            """,
            (customer_id, resolved_total_paise, transcript, language, spoken_reply, now_iso),
        )
        tx_id = int(tx_cur.lastrowid)

        for item_name, qty, price_paise, src in item_entries:
            conn.execute(
                "INSERT INTO transaction_items (transaction_id, name, quantity, price, price_source) VALUES (?, ?, ?, ?, ?)",
                (tx_id, item_name, qty, price_paise, src),
            )
            if src == "explicit" and price_paise > 0:
                _upsert_item_price_conn(conn, item_name, qty, price_paise, now_iso)

        row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
        customer_out = _build_customer_out(conn, row)
        tx_out = next(tx for tx in customer_out.transactions if tx.id == tx_id)

    total_receivable = get_total_receivable(db_path=db_path)
    return customer_out, tx_out, total_receivable


def record_payment_entry(
    customer_name: str,
    amount: float,
    transcript: str = "",
    language: str = "hinglish",
    spoken_reply: str = "",
    db_path: Path | None = None,
) -> tuple[CustomerLedgerOut, TransactionOut, float]:
    """Insert a payment (jama) transaction and return updated customer, transaction, and total receivables."""
    resolved_amount_paise = rupees_to_paise(amount)
    if resolved_amount_paise <= 0:
        raise ValueError("Payment amount must be greater than zero.")

    now_iso = _utc_now_iso()
    with get_connection(db_path) as conn:
        customer_id = _get_or_create_customer_id(conn, customer_name, now_iso)
        tx_cur = conn.execute(
            """
            INSERT INTO transactions
                (customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at)
            VALUES (?, 'payment', ?, ?, ?, ?, ?)
            """,
            (customer_id, resolved_amount_paise, transcript, language, spoken_reply, now_iso),
        )
        tx_id = int(tx_cur.lastrowid)

        row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
        customer_out = _build_customer_out(conn, row)
        tx_out = next(tx for tx in customer_out.transactions if tx.id == tx_id)

    total_receivable = get_total_receivable(db_path=db_path)
    return customer_out, tx_out, total_receivable


def delete_transaction(transaction_id: int, db_path: Path | None = None) -> tuple[CustomerLedgerOut | None, float]:
    """Delete a transaction (Undo) and recalculate the customer's running balance."""
    with get_connection(db_path) as conn:
        tx = conn.execute(
            "SELECT id, customer_id FROM transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if tx is None:
            raise KeyError(f"Transaction {transaction_id} not found")

        customer_id = int(tx["customer_id"])
        conn.execute("DELETE FROM transactions WHERE id = ?", (transaction_id,))
        conn.execute(
            "UPDATE customers SET updated_at = ? WHERE id = ?",
            (_utc_now_iso(), customer_id),
        )
        row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
        customer_out = _build_customer_out(conn, row) if row is not None else None

    total_receivable = get_total_receivable(db_path=db_path)
    return customer_out, total_receivable


def delete_customer(customer_id: int, db_path: Path | None = None) -> float:
    """Delete a customer and all their transactions."""
    with get_connection(db_path) as conn:
        cur = conn.execute("DELETE FROM customers WHERE id = ?", (customer_id,))
        if cur.rowcount == 0:
            raise KeyError(f"Customer {customer_id} not found")
    return get_total_receivable(db_path=db_path)


def update_customer_credit_limit(
    customer_id: int,
    credit_limit: float | None,
    db_path: Path | None = None,
) -> CustomerLedgerOut:
    """Set or clear a customer's credit limit (stored as integer paise, nullable)."""
    limit_paise = rupees_to_paise(credit_limit) if (credit_limit is not None and credit_limit > 0) else None
    with get_connection(db_path) as conn:
        cur = conn.execute(
            "UPDATE customers SET credit_limit = ?, updated_at = ? WHERE id = ?",
            (limit_paise, _utc_now_iso(), customer_id),
        )
        if cur.rowcount == 0:
            raise KeyError(f"Customer {customer_id} not found")
        row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
        return _build_customer_out(conn, row)


def update_transaction_amount(
    transaction_id: int,
    new_amount: float,
    db_path: Path | None = None,
) -> tuple[CustomerLedgerOut, TransactionOut, float]:
    """Update a transaction's INR amount (quick inline edit) and recalculate balances."""
    resolved_paise = rupees_to_paise(new_amount)
    if resolved_paise <= 0:
        raise ValueError("Transaction amount must be greater than zero.")

    with get_connection(db_path) as conn:
        tx_row = conn.execute(
            "SELECT id, customer_id, tx_type FROM transactions WHERE id = ?",
            (transaction_id,),
        ).fetchone()
        if tx_row is None:
            raise KeyError(f"Transaction {transaction_id} not found")

        customer_id = int(tx_row["customer_id"])
        now_iso = _utc_now_iso()
        conn.execute(
            "UPDATE transactions SET total_amount = ? WHERE id = ?",
            (resolved_paise, transaction_id),
        )
        # Keep single-item bills synchronized with the edited total
        item_rows = conn.execute(
            "SELECT id FROM transaction_items WHERE transaction_id = ?",
            (transaction_id,),
        ).fetchall()
        if len(item_rows) == 1:
            conn.execute(
                "UPDATE transaction_items SET price = ? WHERE id = ?",
                (resolved_paise, item_rows[0]["id"]),
            )
        conn.execute(
            "UPDATE customers SET updated_at = ? WHERE id = ?",
            (now_iso, customer_id),
        )
        cust_row = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers WHERE id = ?",
            (customer_id,),
        ).fetchone()
        customer_out = _build_customer_out(conn, cust_row)
        tx_out = next(tx for tx in customer_out.transactions if tx.id == transaction_id)

    total_receivable = get_total_receivable(db_path=db_path)
    return customer_out, tx_out, total_receivable


def get_latest_transaction_id(customer_name: str = "", db_path: Path | None = None) -> int | None:
    """Return the most recent transaction id (scoped to customer if matched, else global latest)."""
    norm = normalize_customer_name(customer_name)
    with get_connection(db_path) as conn:
        if norm:
            row = conn.execute(
                """
                SELECT t.id
                FROM transactions t
                JOIN customers c ON c.id = t.customer_id
                WHERE c.normalized_name = ?
                ORDER BY t.created_at DESC, t.id DESC
                LIMIT 1
                """,
                (norm,),
            ).fetchone()
            if row is not None:
                return int(row["id"])
        row = conn.execute(
            "SELECT id FROM transactions ORDER BY created_at DESC, id DESC LIMIT 1"
        ).fetchone()
        return int(row["id"]) if row is not None else None


def get_daily_summary(db_path: Path | None = None) -> DailySummaryOut:
    """Aggregate today's (IST) credit given, payments received, and overall pending receivables."""
    today_ist = datetime.now(_IST).date()
    summary = get_ledger_summary(db_path=db_path)

    total_credit_today_paise = 0
    total_paid_today_paise = 0
    credit_count_today = 0
    payment_count_today = 0

    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT tx_type, total_amount, created_at FROM transactions"
        ).fetchall()
        for row in rows:
            try:
                tx_dt = datetime.fromisoformat(row["created_at"])
                if tx_dt.tzinfo is None:
                    tx_dt = tx_dt.replace(tzinfo=timezone.utc)
                tx_date = tx_dt.astimezone(_IST).date()
            except ValueError:
                continue
            if tx_date != today_ist:
                continue
            amt_paise = int(row["total_amount"])
            if row["tx_type"] == "credit":
                total_credit_today_paise += amt_paise
                credit_count_today += 1
            else:
                total_paid_today_paise += amt_paise
                payment_count_today += 1

    return DailySummaryOut(
        date=today_ist.isoformat(),
        total_credit_today=paise_to_rupees(total_credit_today_paise),
        total_paid_today=paise_to_rupees(total_paid_today_paise),
        credit_count_today=credit_count_today,
        payment_count_today=payment_count_today,
        total_receivable=summary.total_receivable,
        customer_count=summary.customer_count,
    )


def get_weekly_summary(
    db_path: Path | None = None,
    reference_now: datetime | None = None,
) -> WeeklySummaryOut:
    """Aggregate rolling 7-day (IST) credit, payments, daily series, and total pending receivables."""
    now_ist = (reference_now or datetime.now(timezone.utc)).astimezone(_IST)
    end_date = now_ist.date()
    start_date = end_date - timedelta(days=6)
    summary = get_ledger_summary(db_path=db_path)

    day_dates = [start_date + timedelta(days=i) for i in range(7)]
    by_day: dict[str, list[int]] = {d.isoformat(): [0, 0] for d in day_dates}
    credit_week_paise = 0
    paid_week_paise = 0
    credit_count = 0
    payment_count = 0

    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT tx_type, total_amount, created_at FROM transactions").fetchall()
        for row in rows:
            try:
                tx_date = _parse_iso_utc(row["created_at"]).astimezone(_IST).date()
            except Exception:
                continue
            if tx_date < start_date or tx_date > end_date:
                continue
            amt = int(row["total_amount"])
            key = tx_date.isoformat()
            if row["tx_type"] == "credit":
                by_day[key][0] += amt
                credit_week_paise += amt
                credit_count += 1
            else:
                by_day[key][1] += amt
                paid_week_paise += amt
                payment_count += 1

    series = [
        DailySeriesPoint(
            date=d.isoformat(),
            label=d.strftime("%a"),
            credit=paise_to_rupees(by_day[d.isoformat()][0]),
            paid=paise_to_rupees(by_day[d.isoformat()][1]),
        )
        for d in day_dates
    ]
    return WeeklySummaryOut(
        start_date=start_date.isoformat(),
        end_date=end_date.isoformat(),
        total_credit_week=paise_to_rupees(credit_week_paise),
        total_paid_week=paise_to_rupees(paid_week_paise),
        credit_count_week=credit_count,
        payment_count_week=payment_count,
        total_receivable=summary.total_receivable,
        customer_count=summary.customer_count,
        daily_series=series,
    )


def get_recovery_list(
    db_path: Path | None = None,
    reference_now: datetime | None = None,
) -> RecoveryOut:
    """Return customers with positive pending balances sorted by overdue amount x days."""
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT id, name, normalized_name, credit_limit, created_at, updated_at FROM customers"
        ).fetchall()

        candidates: list[tuple[int, float, int, RecoveryItemOut]] = []
        total_pending_paise = 0
        total_8_30_paise = 0
        total_30_plus_paise = 0

        for row in rows:
            tx_rows = conn.execute(
                """
                SELECT id, customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at
                FROM transactions
                WHERE customer_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (row["id"],),
            ).fetchall()
            credit_p = sum(int(r["total_amount"]) for r in tx_rows if r["tx_type"] == "credit")
            paid_p = sum(int(r["total_amount"]) for r in tx_rows if r["tx_type"] == "payment")
            bal_p = credit_p - paid_p
            if bal_p <= 0:
                continue

            aging, priority_score = _compute_fifo_aging(tx_rows, reference_now=reference_now)
            balance_rs = paise_to_rupees(bal_p)
            total_pending_paise += bal_p
            total_8_30_paise += rupees_to_paise(aging.days_8_30)
            total_30_plus_paise += rupees_to_paise(aging.days_30_plus)

            item = RecoveryItemOut(
                customer_id=int(row["id"]),
                name=row["name"],
                balance=balance_rs,
                oldest_days=aging.oldest_days,
                priority_score=priority_score,
                aging=aging,
                whatsapp_reminder_url=build_recovery_reminder_url(
                    customer_name=row["name"],
                    balance=balance_rs,
                    oldest_days=aging.oldest_days,
                ),
                upi_url=build_upi_payment_url(
                    balance_rs,
                    tn=f"{row['name']} Khata Balance",
                    tr=f"ZAB-C{row['id']}",
                ),
            )
            candidates.append((bal_p, priority_score, aging.oldest_days, item))

        # Primary sort: overdue amount x days descending; tie-break: oldest_days, then balance DESC
        candidates.sort(key=lambda entry: (-entry[1], -entry[2], -entry[0], entry[3].name.lower()))
        items = [entry[3] for entry in candidates]
        return RecoveryOut(
            items=items,
            total_pending=paise_to_rupees(total_pending_paise),
            total_8_30=paise_to_rupees(total_8_30_paise),
            total_30_plus=paise_to_rupees(total_30_plus_paise),
        )


def query_top_debtors(limit: int = 5, db_path: Path | None = None) -> list[dict[str, object]]:
    """Read-only allow-listed query: return top positive-balance debtors sorted by balance desc."""
    safe_limit = max(1, min(int(limit), 20))
    summary = get_ledger_summary(db_path=db_path)
    positive = [c for c in summary.customers if c.balance > 0]
    positive.sort(key=lambda c: (-rupees_to_paise(c.balance), c.name.lower()))
    return [
        {
            "name": c.name,
            "balance": c.balance,
            "transaction_count": c.transaction_count,
            "oldest_days": c.aging.oldest_days,
        }
        for c in positive[:safe_limit]
    ]


def query_customer_balance(name: str, db_path: Path | None = None) -> dict[str, object]:
    """Read-only allow-listed query: look up exact or similar customer balances."""
    cust = find_customer_by_name(name, db_path=db_path)
    if cust is None:
        suggestions = [c.name for c in find_similar_customers(name, threshold=0.8, db_path=db_path)]
        return {"found": False, "name": clean_display_name(name) or name, "suggestions": suggestions}
    return {
        "found": True,
        "name": cust.name,
        "balance": cust.balance,
        "total_credit": cust.total_credit,
        "total_paid": cust.total_paid,
        "transaction_count": cust.transaction_count,
    }


def query_total_credit(period: str = "today", db_path: Path | None = None) -> dict[str, object]:
    """Read-only allow-listed query: compute credit/payment totals over 'today', 'week', 'month', or 'all'."""
    norm_period = (period or "today").strip().lower()
    if norm_period not in {"today", "week", "month", "all"}:
        norm_period = "today"

    now_ist = datetime.now(_IST)
    today_date = now_ist.date()
    start_date = (
        today_date
        if norm_period == "today"
        else today_date - timedelta(days=6)
        if norm_period == "week"
        else today_date - timedelta(days=29)
        if norm_period == "month"
        else None
    )

    credit_paise = 0
    paid_paise = 0
    credit_count = 0
    payment_count = 0

    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT tx_type, total_amount, created_at FROM transactions").fetchall()
        for row in rows:
            tx_date = _parse_iso_utc(row["created_at"]).astimezone(_IST).date()
            if start_date is not None and tx_date < start_date:
                continue
            amt = int(row["total_amount"])
            if row["tx_type"] == "credit":
                credit_paise += amt
                credit_count += 1
            else:
                paid_paise += amt
                payment_count += 1

    return {
        "period": norm_period,
        "total_credit": paise_to_rupees(credit_paise),
        "total_paid": paise_to_rupees(paid_paise),
        "credit_count": credit_count,
        "payment_count": payment_count,
        "total_receivable": get_total_receivable(db_path=db_path),
    }


def query_overdue_customers(days: int = 7, db_path: Path | None = None) -> list[dict[str, object]]:
    """Read-only allow-listed query: customers with unpaid balance older than >= days."""
    min_days = max(0, int(days))
    rec = get_recovery_list(db_path=db_path)
    return [
        {
            "name": item.name,
            "balance": item.balance,
            "oldest_days": item.oldest_days,
            "days_0_7": item.aging.days_0_7,
            "days_8_30": item.aging.days_8_30,
            "days_30_plus": item.aging.days_30_plus,
        }
        for item in rec.items
        if item.oldest_days >= min_days
    ]


def _sanitize_csv_text(value: object) -> str:
    """Prevent spreadsheet formula execution on exported text columns."""
    text = str(value or "")
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + text
    return text


def export_ledger_csv(db_path: Path | None = None) -> str:
    """Export all ledger transactions joined with customer names and items as UTF-8 CSV."""
    import csv
    import io

    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "transaction_id",
            "date_ist",
            "customer_id",
            "customer_name",
            "tx_type",
            "amount_inr",
            "items",
            "transcript",
        ]
    )

    with get_connection(db_path) as conn:
        tx_rows = conn.execute(
            """
            SELECT t.id, t.customer_id, c.name AS customer_name, t.tx_type,
                   t.total_amount, t.transcript, t.created_at
            FROM transactions t
            JOIN customers c ON c.id = t.customer_id
            ORDER BY t.created_at ASC, t.id ASC
            """
        ).fetchall()
        item_rows = conn.execute(
            "SELECT transaction_id, name, quantity, price FROM transaction_items ORDER BY id ASC"
        ).fetchall()

    items_by_tx: dict[int, list[str]] = {}
    for ir in item_rows:
        qty = f" ({ir['quantity']})" if ir["quantity"] else ""
        items_by_tx.setdefault(int(ir["transaction_id"]), []).append(
            f"{ir['name']}{qty}: {paise_to_rupees(ir['price']):.2f}"
        )

    for row in tx_rows:
        dt_ist = _parse_iso_utc(row["created_at"]).astimezone(_IST).strftime("%Y-%m-%d %H:%M:%S")
        tx_id = int(row["id"])
        writer.writerow(
            [
                tx_id,
                dt_ist,
                int(row["customer_id"]),
                _sanitize_csv_text(row["customer_name"]),
                row["tx_type"],
                f"{paise_to_rupees(row['total_amount']):.2f}",
                _sanitize_csv_text("; ".join(items_by_tx.get(tx_id, []))),
                _sanitize_csv_text(row["transcript"]),
            ]
        )

    return out.getvalue()


def export_sqlite_backup_bytes(db_path: Path | None = None) -> bytes:
    """Create a consistent SQLite binary snapshot using the online backup API."""
    import tempfile

    source_path = db_path or get_database_path()
    with tempfile.TemporaryDirectory() as tmpdir:
        backup_file = Path(tmpdir) / "zabaani-backup.db"
        with sqlite3.connect(str(source_path), timeout=10.0) as src_conn:
            with sqlite3.connect(str(backup_file), timeout=10.0) as dst_conn:
                src_conn.backup(dst_conn)
        return backup_file.read_bytes()
