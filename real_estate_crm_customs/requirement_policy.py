"""Pure requirement normalization shared by workflow submission and matching."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation


class RequirementError(ValueError):
    pass


DEAL_BUY = "Buy"
DEAL_RENT = "Rent"
DEAL_TYPES = (DEAL_BUY, DEAL_RENT)
# Renting is a Resale (owner-listed) activity; Brokerage requests may also be rentals.
RENT_CATEGORIES = ("Resale", "Brokerage Request")


LISTING_FOR_SALE = "For Sale"
LISTING_FOR_RENT = "For Rent"
LISTING_FOR_SALE_OR_RENT = "For Sale or Rent"


def listing_purposes_for_deal(deal):
    """Unit Listing Purposes that a Buy or Rent requirement may match."""
    if deal == DEAL_RENT:
        return [LISTING_FOR_RENT, LISTING_FOR_SALE_OR_RENT]
    return [LISTING_FOR_SALE, LISTING_FOR_SALE_OR_RENT]


def deal_type(value, category=None):
    """Return the canonical Deal Type; blank means Buy for historical requirements."""
    resolved = str(value or "").strip() or DEAL_BUY
    if resolved not in DEAL_TYPES:
        raise RequirementError("Deal Type must be Buy or Rent.")
    if resolved == DEAL_RENT and category and category not in RENT_CATEGORIES:
        raise RequirementError("Rent is available only for Resale or Brokerage Request interests.")
    return resolved


def money(value, label="Budget", required=False):
    if value in (None, ""):
        if required:
            raise RequirementError(f"{label} is required.")
        return None
    if isinstance(value, bool):
        raise RequirementError(f"{label} must be a valid non-negative amount.")
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError):
        raise RequirementError(f"{label} must be a valid non-negative amount.")
    if not amount.is_finite() or amount < 0:
        raise RequirementError(f"{label} must be a valid non-negative amount.")
    try:
        return float(amount.quantize(Decimal("0.01")))
    except (InvalidOperation, OverflowError):
        raise RequirementError(f"{label} exceeds the supported monetary range.")


def delivery_date(value):
    from real_estate_crm_customs.delivery_policy import DeliveryError, delivery_value
    try:
        return delivery_value(value)
    except DeliveryError as exc:
        raise RequirementError(str(exc)) from exc


def signature_date(value):
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        raise RequirementError("Signature date must be YYYY-MM-DD, not a timestamp.")
    if isinstance(value, date):
        return value.isoformat()
    try:
        parsed = date.fromisoformat(str(value))
    except (ValueError, TypeError):
        raise RequirementError("Signature date must be a valid YYYY-MM-DD date.")
    if parsed.isoformat() != str(value):
        raise RequirementError("Signature date must be a valid YYYY-MM-DD date.")
    return parsed.isoformat()


def inventory_categories(scope=None, category="Resale", deal=None):
    if deal == DEAL_RENT:
        # Only owner-listed Resale Units can be rented.
        return ["Resale"]
    if category == "International":
        if scope not in (None, "", "International"):
            raise RequirementError("International requirements search International inventory only.")
        return ["International"]
    resolved = scope or (category if category in ("Resale", "Primary") else "Both")
    if resolved not in ("Resale", "Primary", "Both"):
        raise RequirementError("Inventory search scope must be Resale, Primary, or Both.")
    return ["Resale", "Primary"] if resolved == "Both" else [resolved]


def is_property_requirement(category, international_type=None):
    return category in ("Resale", "Primary", "Rent", "Brokerage Request") or (
        category == "International" and international_type == "Real Estate"
    )


def requirement_snapshot(payload, currency=None, required_total=False):
    """Normalize requirement input. ``required_total`` means the deal's main budget is required:
    the total budget for Buy, or the monthly rent for Rent."""
    from real_estate_crm_customs.preference_policy import normalize_snapshot
    category = payload.get("interest_category")
    if category == "Rent":
        category = "Resale"
        if payload.get("deal_type") not in (None, "", "Rent"):
            raise RequirementError("Rent inventory requires Category Rent.")
    deal = deal_type("Rent" if payload.get("interest_category") == "Rent" else payload.get("deal_type"), category)
    renting = deal == DEAL_RENT
    categories = inventory_categories(None if category == "International" else (payload.get("inventory_search_scope") or "Both"), category, deal)
    snapshot = {
        "deal_type": deal,
        "international_type": payload.get("international_type") if category == "International" else None,
        "international_country": payload.get("international_country") if category == "International" else None,
        "requested_destination": payload.get("preferred_destination") or None,
        "requested_unit_category": payload.get("preferred_unit_category") or None,
        "requested_unit_type": payload.get("preferred_unit_type") or None,
        # Purchase budgets do not apply to a rental; they are cleared rather than kept stale.
        "requested_budget": None if renting else money(payload.get("buyer_budget"), "Maximum Total Budget", required_total),
        "requested_down_payment_budget": None if renting else money(payload.get("down_payment_budget"), "Down Payment Budget"),
        "requested_monthly_installment_budget": None if renting else money(payload.get("monthly_installment_budget"), "Monthly Installment Budget"),
        "requested_rent_budget": money(payload.get("rent_budget"), "Maximum Monthly Rent", required_total) if renting else None,
        "requested_delivery_date": delivery_date(payload.get("preferred_delivery_date")),
        "requested_project": payload.get("preferred_compound") or None,
        "requested_developer": payload.get("preferred_developer") or None,
        "requested_finishing_type": payload.get("preferred_finishing_type") or None,
        "inventory_search_scope": "Both" if len(categories) == 2 else categories[0],
        "budget_currency": payload.get("budget_currency") or currency,
    }

    for field in BUDGET_AMOUNT_FIELDS:
        snapshot[field + "_set"] = int(snapshot[field] is not None)
    snapshot["requirement_budget_presence_version"] = 1
    return normalize_snapshot(payload, snapshot)


BUDGET_AMOUNT_FIELDS = (
    "requested_budget",
    "requested_down_payment_budget",
    "requested_monthly_installment_budget",
    "requested_rent_budget",
)


def requirement_amount(source, field):
    """Read an optional Currency using explicit presence, never its SQL zero default."""
    present = source.get(field + "_set")
    return source.get(field) if present is None or bool(int(present)) else None
