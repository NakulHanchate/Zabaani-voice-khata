"""WhatsApp bill and udhaar reminder link generator."""

from __future__ import annotations

from urllib.parse import quote

from app.config import get_shop_name, get_shop_upi_id
from app.models import TransactionOut


def format_inr(amount: float) -> str:
    """Format an INR amount cleanly without unnecessary .00 decimals."""
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return f"₹{int(rounded):,}"
    return f"₹{rounded:,.2f}"


def _format_upi_amount(amount: float) -> str:
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return str(int(rounded))
    return f"{rounded:.2f}"


def build_upi_payment_url(
    amount: float,
    upi_id: str | None = None,
    shop_name: str | None = None,
) -> str:
    """Build a standard upi://pay deep link for pending balances."""
    rounded = round(float(amount), 2)
    if rounded <= 0:
        return ""
    resolved_upi = (upi_id or get_shop_upi_id()).strip()
    resolved_shop = (shop_name or get_shop_name()).strip()
    if not resolved_upi:
        return ""
    return (
        f"upi://pay?pa={quote(resolved_upi, safe='@._-')}"
        f"&pn={quote(resolved_shop, safe='')}"
        f"&am={_format_upi_amount(rounded)}&cu=INR"
    )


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
