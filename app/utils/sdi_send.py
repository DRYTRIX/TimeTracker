"""Guards for SDI invoice sends."""

from __future__ import annotations

SDI_SUCCESS_STATUSES = frozenset(
    {"pending", "sent", "delivered", "not_delivered", "accepted", "refused", "expired"}
)


def invoice_already_sent_via_sdi(invoice) -> bool:
    transmissions = getattr(invoice, "sdi_transmissions", None)
    if transmissions is None:
        return False
    for tx in transmissions:
        if getattr(tx, "status", None) in SDI_SUCCESS_STATUSES:
            return True
    return False


def sdi_resend_requested(data=None, args=None) -> bool:
    payload = data or {}
    query = args or {}
    raw = payload.get("resend")
    if raw is None:
        raw = query.get("resend")
    if isinstance(raw, bool):
        return raw
    return str(raw or "").strip().lower() in {"1", "true", "yes", "on"}
