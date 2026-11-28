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


def test_find_similar_customers_and_honorific_exact_match(client: TestClient) -> None:
    exact = find_customer_by_name("Ramesh ji")
    assert exact is not None and exact.name == "Ramesh"

    similar = find_similar_customers("Rameshwar", threshold=0.8)
    assert [c.name for c in similar] == ["Ramesh"]

    similar_honorific = find_similar_customers("rameshwar bhai", threshold=0.8)
    assert [c.name for c in similar_honorific] == ["Ramesh"]

    assert find_similar_customers("Vikramaditya", threshold=0.8) == []


