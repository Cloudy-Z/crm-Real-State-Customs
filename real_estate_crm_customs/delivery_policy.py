"""Pure expected-delivery month rules; actual signatures remain exact dates."""
import re
from datetime import date, datetime


class DeliveryError(ValueError):
    pass


def exact_date(value, label="Date"):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        raise DeliveryError(f"{label} must be YYYY-MM-DD, not a timestamp.")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value)
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        raise DeliveryError(f"{label} must be a valid YYYY-MM-DD date.")
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError as exc:
        raise DeliveryError(f"{label} must be a valid YYYY-MM-DD date.") from exc


def delivery_value(value):
    """Accept new YYYY-MM values and retain historical exact dates verbatim."""
    if value in (None, ""):
        return None
    if isinstance(value, date):
        return exact_date(value, "Delivery")
    text = str(value)
    if re.fullmatch(r"\d{4}-\d{2}", text):
        try:
            date.fromisoformat(text + "-01")
        except ValueError as exc:
            raise DeliveryError("Delivery must be a valid YYYY-MM month.") from exc
        return text
    return exact_date(value, "Delivery")


def delivery_month(value):
    normalized = delivery_value(value)
    return normalized[:7] if normalized else None


def within_delivery_deadline(actual, deadline):
    if not deadline:
        return True
    try:
        actual_month, deadline_month = delivery_month(actual), delivery_month(deadline)
        return bool(actual_month and actual_month <= deadline_month)
    except DeliveryError:
        return False


DELIVERY_LABELS = {
    "confirmed": "Ready to Move", "future": "Off Plan", "current": "Due this month",
    "past": "Overdue", "legacy": "Legacy Ready (Unconfirmed)",
}


def delivery_state(expected, today, confirmed=False, mode="Confirmed", legacy_ready=False):
    month, current = delivery_month(expected), delivery_month(today)
    timing = DELIVERY_LABELS["future" if month > current else "current" if month == current else "past"] if month else None
    if confirmed:
        return {"delivery_status": DELIVERY_LABELS["confirmed"], "delivery_timing_status": timing}
    if mode == "Calendar" and month and month <= current:
        status = DELIVERY_LABELS["confirmed"]
    elif legacy_ready:
        status = DELIVERY_LABELS["legacy"]
    else:
        status = timing
    return {"delivery_status": status, "delivery_timing_status": timing}


def handover_mode():
    """Lazy policy read keeps pure tests independent from Frappe/site settings."""
    try:
        from real_estate_crm_customs.market_policy import market_rules
    except ImportError:
        return "Confirmed"
    return market_rules().get("handover_mode", "Confirmed")


def is_handed_over(unit, today, mode=None):
    confirmed = unit.get("handover_confirmed") in (1, True, "1")
    if confirmed:
        return True
    mode = handover_mode() if mode is None else mode
    return mode == "Calendar" and bool(unit.get("delivery_date")) and within_delivery_deadline(unit.get("delivery_date"), today)


def normalize_document_delivery(doc, field="delivery_date"):
    """Project a sortable month while preserving an untouched historical day."""
    value = delivery_value(doc.get(field))
    previous = doc.get_doc_before_save() if not doc.is_new() else None
    old = previous.get(field) if previous else None
    if old and value and len(str(old)) == 10 and delivery_month(old) == delivery_month(value):
        value = old
    setattr(doc, field, value)
    setattr(doc, field.replace("date", "month"), delivery_month(value))
