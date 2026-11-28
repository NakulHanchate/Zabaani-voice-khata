"""WhatsApp bill and udhaar reminder link generator."""

from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from urllib.parse import quote

from app.config import get_shop_name, get_shop_upi_id
from app.models import TransactionOut


def _round_display_decimal(amount: float) -> Decimal:
    return Decimal(str(amount)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def format_inr(amount: float) -> str:
    """Format an INR amount cleanly without unnecessary .00 decimals."""
    dec = _round_display_decimal(float(amount))
    if dec == dec.to_integral_value():
        return f"₹{int(dec):,}"
    return f"₹{float(dec):,.2f}"


def _format_upi_amount(amount: float) -> str:
    dec = _round_display_decimal(float(amount))
    if dec == dec.to_integral_value():
        return str(int(dec))
    return f"{dec:.2f}"


def build_upi_payment_url(
    amount: float,
    upi_id: str | None = None,
    shop_name: str | None = None,
    tn: str = "",
    tr: str = "",
) -> str:
    """Build a standard upi://pay deep link for pending balances with optional note (tn) and ref (tr)."""
    dec = _round_display_decimal(float(amount))
    if dec <= 0:
        return ""
    resolved_upi = (upi_id or get_shop_upi_id()).strip()
    resolved_shop = (shop_name or get_shop_name()).strip()
    if not resolved_upi:
        return ""
    url = (
        f"upi://pay?pa={quote(resolved_upi, safe='@._-')}"
        f"&pn={quote(resolved_shop, safe='')}"
        f"&am={_format_upi_amount(float(dec))}&cu=INR"
    )
    cleaned_tn = " ".join((tn or "").strip().split())[:80]
    if cleaned_tn:
        url += f"&tn={quote(cleaned_tn, safe='')}"
    cleaned_tr = "".join(ch for ch in (tr or "").strip() if ch.isalnum() or ch in "-_")[:35]
    if cleaned_tr:
        url += f"&tr={quote(cleaned_tr, safe='')}"
    return url


def build_whatsapp_message(
    customer_name: str,
    balance: float,
    transactions: list[TransactionOut],
    latest_tx: TransactionOut | None = None,
) -> str:
    """Build a friendly, itemized WhatsApp bill/reminder message with UPI payment link."""
    lines: list[str] = [f"Namaste {customer_name} ji,", ""]

    target_tx = latest_tx or (transactions[0] if transactions else None)
    if target_tx:
        if target_tx.tx_type == "credit":
            lines.append("Aaj ka Udhaar Bill:")
            if target_tx.items:
                for item in target_tx.items:
                    qty = f" ({item.quantity})" if item.quantity else ""
                    lines.append(f"• {item.name}{qty}: {format_inr(item.price)}")
            lines.append(f"Total Entry: {format_inr(target_tx.total_amount)}")
            lines.append("")
        else:
            lines.append(f"Payment Received (Jama): {format_inr(target_tx.total_amount)}")
            lines.append("")

    if balance > 0:
        lines.append(f"*Kul Baaki (Total Balance): {format_inr(balance)}*")
        upi_link = build_upi_payment_url(balance)
        if upi_link:
            lines.append(f"Pay via UPI: {upi_link}")
        lines.append("Kripya suvidha anusar bhugtan karein. Dhanyavaad!")
    elif balance == 0:
        lines.append("*Kul Baaki (Total Balance): ₹0 (Hisaab Clear)*")
        lines.append("Dhanyavaad!")
    else:
        lines.append(f"*Advance Jama Balance: {format_inr(abs(balance))}*")
        lines.append("Dhanyavaad!")

    lines.append("")
    lines.append("— Zabaani Digital Khata")
    return "\n".join(lines)


def build_whatsapp_bill_url(
    customer_name: str,
    balance: float,
    transactions: list[TransactionOut],
    latest_tx: TransactionOut | None = None,
) -> str:
    """Return a pre-filled https://wa.me/?text=... URL."""
    message = build_whatsapp_message(
        customer_name=customer_name,
        balance=balance,
        transactions=transactions,
        latest_tx=latest_tx,
    )
    return f"https://wa.me/?text={quote(message, safe='')}"


def build_recovery_reminder_message(
    customer_name: str,
    balance: float,
    oldest_days: int = 0,
) -> str:
    """Build a polite overdue recovery reminder including pending balance and UPI link."""
    lines: list[str] = [f"Namaste {customer_name} ji,", ""]
    if oldest_days > 0:
        lines.append(f"Friendly reminder: aapka udhaar khata {oldest_days} din se baaki hai.")
    else:
        lines.append("Friendly reminder: aapke udhaar khaate ka bhugtan baaki hai.")
    lines.append(f"*Kul Baaki (Total Balance): {format_inr(balance)}*")
    upi_link = build_upi_payment_url(balance)
    if upi_link:
        lines.append(f"Pay via UPI: {upi_link}")
    lines.append("Kripya suvidha anusar bhugtan karein. Dhanyavaad!")
    lines.append("")
    lines.append("— Zabaani Digital Khata")
    return "\n".join(lines)


def build_recovery_reminder_url(
    customer_name: str,
    balance: float,
    oldest_days: int = 0,
) -> str:
    """Return a https://wa.me/?text=... overdue reminder link with balance and UPI URL."""
    msg = build_recovery_reminder_message(
        customer_name=customer_name,
        balance=balance,
        oldest_days=oldest_days,
    )
    return f"https://wa.me/?text={quote(msg, safe='')}"
