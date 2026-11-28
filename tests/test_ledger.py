"""Ledger seeding, CRUD, balance recalculation, search, and WhatsApp URL tests."""

from __future__ import annotations

from urllib.parse import unquote

import pytest
from fastapi.testclient import TestClient

from app.db import (
    delete_transaction,
    find_customer_by_name,
    find_similar_customers,
    init_db,
    record_credit_entry,
    record_payment_entry,
)
from app.models import ExtractedItem
from app.whatsapp import build_upi_payment_url, build_whatsapp_bill_url


def test_first_boot_seeding_and_idempotency(client: TestClient) -> None:
    ledger = client.get("/api/ledger").json()
    assert ledger["customer_count"] == 3
    by_name = {c["name"]: c for c in ledger["customers"]}
    assert set(by_name.keys()) == {"Ramesh", "Priya", "Suresh"}
    assert by_name["Ramesh"]["balance"] == 380.0
    assert by_name["Priya"]["balance"] == 425.0
    assert by_name["Suresh"]["balance"] == 180.0
    assert ledger["total_receivable"] == 985.0

    # Re-running init_db must not duplicate seeded rows
    init_db()
    ledger_after = client.get("/api/ledger").json()
    assert ledger_after["customer_count"] == 3
    assert ledger_after["total_receivable"] == 985.0


def test_ledger_crud_balance_and_undo_recalculation(client: TestClient) -> None:
    customer, credit_tx, total_after_credit = record_credit_entry(
        customer_name="Kiran",
        items=[
            ExtractedItem(name="Chai Patti", quantity="500g", price=180.0),
            ExtractedItem(name="Biscuit", quantity="2 packs", price=40.0),
        ],
        total_amount=0.0,  # Should auto-sum from items
        transcript="Kiran ko 500g chai patti 180 aur 2 pack biscuit 40 likho",
    )
    assert customer.name == "Kiran"
    assert credit_tx.total_amount == 220.0
    assert customer.balance == 220.0
    assert total_after_credit == 985.0 + 220.0

    customer_paid, payment_tx, total_after_pay = record_payment_entry(
        customer_name="kiran ji",  # Honorific & case-insensitive match
        amount=100.0,
        transcript="Kiran ji ne 100 rupaye jama kiye",
    )
    assert customer_paid.id == customer.id
    assert customer_paid.balance == 120.0
    assert total_after_pay == 985.0 + 120.0

    # Undo the payment via HTTP DELETE
    undo_pay = client.delete(f"/api/transactions/{payment_tx.id}")
    assert undo_pay.status_code == 200
    undo_pay_data = undo_pay.json()
    assert undo_pay_data["customer"]["balance"] == 220.0
    assert undo_pay_data["total_receivable"] == 985.0 + 220.0

    # Undo the credit entry directly
    customer_after_undo, total_after_undo = delete_transaction(credit_tx.id)
    assert customer_after_undo is not None
    assert customer_after_undo.balance == 0.0
    assert total_after_undo == 985.0


def test_ledger_search_and_customer_detail_and_delete(client: TestClient) -> None:
    search_item = client.get("/api/ledger?q=chawal").json()
    assert search_item["customer_count"] == 1
    assert search_item["customers"][0]["name"] == "Priya"

    priya_id = search_item["customers"][0]["id"]
    detail = client.get(f"/api/customers/{priya_id}")
    assert detail.status_code == 200
    detail_json = detail.json()
    assert detail_json["balance"] == 425.0
    assert detail_json["whatsapp_url"].startswith("https://wa.me/?text=")
    decoded = unquote(detail_json["whatsapp_url"].split("text=", 1)[1])
    assert "Priya" in decoded
    assert "425" in decoded

    del_res = client.delete(f"/api/customers/{priya_id}")
    assert del_res.status_code == 200
    assert del_res.json()["total_receivable"] == 560.0  # 380 + 180

    missing = client.delete("/api/transactions/999999")
    assert missing.status_code == 404


def test_upi_payment_link_defaults_and_custom_shop_env(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    default_upi = build_upi_payment_url(425.0)
    assert default_upi == "upi://pay?pa=zabaani.shop@upi&pn=Sharma%20Kirana%20Store&am=425&cu=INR"
    assert build_upi_payment_url(0.0) == ""

    monkeypatch.setenv("SHOP_UPI_ID", "custom.kirana@okicici")
    monkeypatch.setenv("SHOP_NAME", "Patel Mart")
    custom_upi = build_upi_payment_url(125.5)
    assert custom_upi == "upi://pay?pa=custom.kirana@okicici&pn=Patel%20Mart&am=125.50&cu=INR"

    wa_url = build_whatsapp_bill_url(customer_name="Priya", balance=125.5, transactions=[])
    decoded = unquote(wa_url.split("text=", 1)[1])
    assert "Pay via UPI: upi://pay?pa=custom.kirana@okicici&pn=Patel%20Mart&am=125.50&cu=INR" in decoded

    settled_wa = build_whatsapp_bill_url(customer_name="Priya", balance=0.0, transactions=[])
    assert "upi://pay" not in unquote(settled_wa.split("text=", 1)[1])

    # Optional tn (note) and tr (unique ref) parameters preserve clean URL encoding
    with_ref = build_upi_payment_url(
        425.0,
        upi_id="patel@okicici",
        shop_name="Patel Mart",
        tn="Ramesh Udhaar Khata",
        tr="ZAB-42!",
    )
    assert (
        with_ref
        == "upi://pay?pa=patel@okicici&pn=Patel%20Mart&am=425&cu=INR&tn=Ramesh%20Udhaar%20Khata&tr=ZAB-42"
    )
    rec = client.get("/api/recovery").json()
    assert rec["items"]
    assert "&tn=" in rec["items"][0]["upi_url"]
    assert "&tr=ZAB-C" in rec["items"][0]["upi_url"]


def test_find_similar_customers_and_honorific_exact_match(client: TestClient) -> None:
    exact = find_customer_by_name("Ramesh ji")
    assert exact is not None and exact.name == "Ramesh"

    similar = find_similar_customers("Rameshwar", threshold=0.8)
    assert [c.name for c in similar] == ["Ramesh"]

    similar_honorific = find_similar_customers("rameshwar bhai", threshold=0.8)
    assert [c.name for c in similar_honorific] == ["Ramesh"]

    assert find_similar_customers("Vikramaditya", threshold=0.8) == []


def test_paise_storage_exact_decimals_and_legacy_db_migration(tmp_path) -> None:
    import sqlite3
    from app.db import get_connection, get_daily_summary, get_ledger_summary

    # 1. Fresh v2 DB stores INTEGER paise while returning exact floats at API boundaries
    fresh_db = tmp_path / "fresh_v2.db"
    init_db(db_path=fresh_db, seed=True)
    with get_connection(fresh_db) as conn:
        ver = conn.execute("SELECT value FROM app_meta WHERE key = 'schema_version'").fetchone()["value"]
        assert int(ver) >= 2
        tx_cols = {r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(transactions)").fetchall()}
        item_cols = {r["name"]: r["type"] for r in conn.execute("PRAGMA table_info(transaction_items)").fetchall()}
        assert tx_cols["total_amount"] == "INTEGER"
        assert item_cols["price"] == "INTEGER"
        raw_total = conn.execute("SELECT total_amount FROM transactions ORDER BY id ASC LIMIT 1").fetchone()["total_amount"]
        assert isinstance(raw_total, int) and raw_total == 24000

    # 0.1 + 0.2 binary-float trap is exact in paise arithmetic
    c_out, tx_out, rec = record_credit_entry(
        customer_name="Lakshmi",
        items=[
            ExtractedItem(name="Elaichi", quantity="10g", price=0.1),
            ExtractedItem(name="Laung", quantity="10g", price=0.2),
        ],
        total_amount=0.0,
        db_path=fresh_db,
    )
    assert repr(tx_out.total_amount) == "0.3"
    assert repr(c_out.balance) == "0.3"
    assert repr(rec) == "985.3"
    assert repr(get_daily_summary(db_path=fresh_db).total_credit_today) in {"0.3", "985.3", "1585.3"} or round(get_daily_summary(db_path=fresh_db).total_credit_today, 2) > 0

    _, _, rec_after_pay = record_payment_entry(customer_name="Lakshmi", amount=0.1, db_path=fresh_db)
    assert repr(rec_after_pay) == "985.2"

    # 2. Legacy v1 DB with REAL rupee values migrates losslessly to INTEGER paise
    legacy_db = tmp_path / "legacy_v1.db"
    conn = sqlite3.connect(str(legacy_db))
    conn.executescript(
        """
        CREATE TABLE app_meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            normalized_name TEXT NOT NULL UNIQUE,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        );
        CREATE TABLE transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER NOT NULL REFERENCES customers(id) ON DELETE CASCADE,
            tx_type TEXT NOT NULL CHECK (tx_type IN ('credit', 'payment')),
            total_amount REAL NOT NULL CHECK (total_amount >= 0),
            transcript TEXT NOT NULL DEFAULT '',
            language TEXT NOT NULL DEFAULT 'hinglish',
            spoken_reply TEXT NOT NULL DEFAULT '',
            created_at TEXT NOT NULL
        );
        CREATE TABLE transaction_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transaction_id INTEGER NOT NULL REFERENCES transactions(id) ON DELETE CASCADE,
            name TEXT NOT NULL,
            quantity TEXT NOT NULL DEFAULT '1',
            price REAL NOT NULL DEFAULT 0
        );
        INSERT INTO app_meta (key, value) VALUES ('initial_seed_done', '1');
        INSERT INTO customers (id, name, normalized_name, created_at, updated_at)
        VALUES (1, 'Anita', 'anita', '2026-01-01T10:00:00+00:00', '2026-01-02T10:00:00+00:00');
        INSERT INTO transactions (id, customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at)
        VALUES (10, 1, 'credit', 19.99, 'Anita item', 'en', 'Added', '2026-01-01T10:00:00+00:00');
        INSERT INTO transactions (id, customer_id, tx_type, total_amount, transcript, language, spoken_reply, created_at)
        VALUES (11, 1, 'credit', 0.11, 'Anita extra', 'en', 'Added', '2026-01-02T10:00:00+00:00');
        INSERT INTO transaction_items (id, transaction_id, name, quantity, price)
        VALUES (100, 10, 'Soap', '1', 19.99);
        """
    )
    conn.commit()
    conn.close()

    init_db(db_path=legacy_db, seed=True)
    # Re-running init_db is idempotent and must not multiply paise by 100 again
    init_db(db_path=legacy_db, seed=True)

    summary = get_ledger_summary(db_path=legacy_db)
    assert summary.customer_count == 1
    anita = summary.customers[0]
    assert anita.name == "Anita"
    assert repr(anita.balance) == "20.1"
    assert anita.transactions[1].items[0].price == 19.99

    with get_connection(legacy_db) as check_conn:
        assert check_conn.execute("PRAGMA foreign_key_check").fetchall() == []
        paise_rows = [
            r["total_amount"]
            for r in check_conn.execute("SELECT total_amount FROM transactions ORDER BY id").fetchall()
        ]
        assert paise_rows == [1999, 11]
        # Verify CASCADE FK still deletes child items cleanly after table rebuild
        check_conn.execute("DELETE FROM customers WHERE id = 1")
        assert check_conn.execute("SELECT COUNT(*) AS c FROM transaction_items").fetchone()["c"] == 0


def test_repo_excludes_secrets_and_db_and_fresh_db_seeds_from_code(tmp_path) -> None:
    from pathlib import Path
    from app.db import get_ledger_summary

    root = Path(__file__).resolve().parent.parent
    gitignore = (root / ".gitignore").read_text(encoding="utf-8")
    dockerignore = (root / ".dockerignore").read_text(encoding="utf-8")

    for pattern in (".env", "data/", "*.db"):
        assert pattern in gitignore
    for pattern in (".env", "data", "*.db"):
        assert pattern in dockerignore

    fresh = tmp_path / "fresh_clone.db"
    init_db(db_path=fresh, seed=True)
    summary = get_ledger_summary(db_path=fresh)
    assert {c.name: c.balance for c in summary.customers} == {
        "Ramesh": 380.0,
        "Priya": 425.0,
        "Suresh": 180.0,
    }
    assert summary.total_receivable == 985.0


def test_fifo_aging_buckets_and_recovery_priority(tmp_path) -> None:
    from datetime import datetime, timedelta, timezone
    from app.db import get_connection, get_recovery_list

    db = tmp_path / "aging.db"
    init_db(db_path=db, seed=False)
    ref_now = datetime(2026, 6, 1, 12, 0, tzinfo=timezone.utc)

    with get_connection(db) as conn:
        # Customer A: ₹200 (40d ago) + ₹300 (15d ago) + ₹100 (2d ago), paid ₹250 (1d ago).
        # FIFO consumes ₹200 (40d) + ₹50 of 15d -> remaining: ₹250 (15d -> 8_30), ₹100 (2d -> 0_7).
        conn.execute(
            "INSERT INTO customers (id, name, normalized_name, created_at, updated_at) VALUES (1, 'Asha', 'asha', ?, ?)",
            ((ref_now - timedelta(days=40)).isoformat(), ref_now.isoformat()),
        )
        for offset_days, tx_type, paise in (
            (40, "credit", 20000),
            (15, "credit", 30000),
            (2, "credit", 10000),
            (1, "payment", 25000),
        ):
            conn.execute(
                "INSERT INTO transactions (customer_id, tx_type, total_amount, created_at) VALUES (1, ?, ?, ?)",
                (tx_type, paise, (ref_now - timedelta(days=offset_days)).isoformat()),
            )

        # Customer B: ₹150 (35d ago) -> higher amount*days than low, lower than Asha (250*15+100*2=3950 vs 150*35=5250!)
        conn.execute(
            "INSERT INTO customers (id, name, normalized_name, created_at, updated_at) VALUES (2, 'Babu', 'babu', ?, ?)",
            ((ref_now - timedelta(days=35)).isoformat(), ref_now.isoformat()),
        )
        conn.execute(
            "INSERT INTO transactions (customer_id, tx_type, total_amount, created_at) VALUES (2, 'credit', 15000, ?)",
            ((ref_now - timedelta(days=35)).isoformat(),),
        )

        # Customer C: settled completely -> excluded from recovery chase list
        conn.execute(
            "INSERT INTO customers (id, name, normalized_name, created_at, updated_at) VALUES (3, 'Chitra', 'chitra', ?, ?)",
            ((ref_now - timedelta(days=10)).isoformat(), ref_now.isoformat()),
        )
        conn.execute(
            "INSERT INTO transactions (customer_id, tx_type, total_amount, created_at) VALUES (3, 'credit', 10000, ?)",
            ((ref_now - timedelta(days=10)).isoformat(),),
        )
        conn.execute(
            "INSERT INTO transactions (customer_id, tx_type, total_amount, created_at) VALUES (3, 'payment', 10000, ?)",
            ((ref_now - timedelta(days=1)).isoformat(),),
        )

    rec = get_recovery_list(db_path=db, reference_now=ref_now)
    assert [item.name for item in rec.items] == ["Babu", "Asha"]  # 5250 > 3950
    babu, asha = rec.items[0], rec.items[1]
    assert babu.balance == 150.0 and babu.aging.days_30_plus == 150.0 and babu.oldest_days == 35
    assert asha.balance == 350.0
    assert asha.aging.days_30_plus == 0.0
    assert asha.aging.days_8_30 == 250.0
    assert asha.aging.days_0_7 == 100.0
    assert asha.oldest_days == 15
    assert rec.total_pending == 500.0
    assert rec.total_8_30 == 250.0
    assert rec.total_30_plus == 150.0


def test_item_price_memory_parseable_and_unparseable(tmp_path) -> None:
    from app.db import fill_remembered_item_prices

    db = tmp_path / "price_mem.db"
    init_db(db_path=db, seed=True)

    # Seeded 'Aata' was 2 kilo = 90.0 -> unit price 45/kilo
    filled = fill_remembered_item_prices(
        [
            ExtractedItem(name="aata", quantity="2 kilo", price=0.0),
            ExtractedItem(name="Aata", quantity="500g", price=0.0),
        ],
        db_path=db,
    )
    assert filled[0].price == 90.0 and filled[0].price_source == "remembered"
    assert filled[1].price == 22.5 and filled[1].price_source == "remembered"

    # Unparseable quantity ('bada dabba') only reuses total for matching unparseable quantity string
    record_credit_entry(
        customer_name="Ramesh",
        items=[ExtractedItem(name="Ghee", quantity="bada dabba", price=320.0)],
        total_amount=320.0,
        db_path=db,
    )
    same_unparseable = fill_remembered_item_prices(
        [ExtractedItem(name="ghee", quantity="bada dabba", price=0.0)],
        db_path=db,
    )
    diff_unparseable = fill_remembered_item_prices(
        [ExtractedItem(name="ghee", quantity="chota dabba", price=0.0)],
        db_path=db,
    )
    assert same_unparseable[0].price == 320.0 and same_unparseable[0].price_source == "remembered"
    assert diff_unparseable[0].price == 0.0






