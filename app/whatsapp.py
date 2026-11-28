"""WhatsApp bill and udhaar reminder link generator."""

from __future__ import annotations

from urllib.parse import quote

from app.models import TransactionOut


def format_inr(amount: float) -> str:
    """Format an INR amount cleanly without unnecessary .00 decimals."""
    rounded = round(float(amount), 2)
    if rounded.is_integer():
        return f"₹{int(rounded):,}"
    return f"₹{rounded:,.2f}"


def build_whatsapp_message(
    customer_name: str,
    balance: float,
    transactions: list[TransactionOut],
    latest_tx: TransactionOut | None = None,
) -> str:
    """Build a friendly, itemized WhatsApp bill/reminder message in Hinglish."""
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
