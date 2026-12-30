"""Final-save Interest field policy; deliberately not used by matching/search.

Policy controls the six shared criteria. It never creates per-type preferences,
rewrites saved values, or accepts a caller-supplied context/schema.
"""
from contextlib import contextmanager
from contextvars import ContextVar

from real_estate_crm_customs.preference_policy import choices, requested_min_beds
from real_estate_crm_customs.requirement_policy import RequirementError, is_property_requirement

LABELS = {
    "developer": "Developer",
    "project": "Compound / Phase",
    "finishing_type": "Finishing Status",
    "delivery_date": "Delivery Month",
    "min_beds": "Minimum Beds",
    "nanny": "Nanny",
}
CLASSIFICATION_FIELDS = (
    "category", "deal_type", "international_type", "international_country", "inventory_search_scope",
)


_SOURCE = ContextVar("interest_form_policy_source", default=None)


@contextmanager
def interest_policy_source(source):
    """Server-only provenance for atomic Match Requested Unit promotion."""
    token = _SOURCE.set(source)
    try:
        yield
    finally:
        _SOURCE.reset(token)


def schema_arguments(source):
    rows = choices(source, "type")
    specific_categories = {row.get("unit_category") for row in rows if row.get("unit_type")}
    types = list(dict.fromkeys(row["unit_type"] for row in rows if row.get("unit_type")))
    categories = list(dict.fromkeys(row["unit_category"] for row in rows
        if row.get("unit_category") and not row.get("unit_type")
        and (row["unit_category"] not in specific_categories or row.get("keep_broad"))))
    category = source.get("category")
    scope = source.get("inventory_search_scope")
    inventory = ("Resale" if source.get("deal_type") == "Rent" else
        "International" if category == "International" else
        "" if scope == "Both" else scope if scope in ("Resale", "Primary") else
        category if source.get("name") and category in ("Resale", "Primary") else "")
    return {"context": "Interest", "unit_types": types, "unit_categories": categories,
            "inventory_type": inventory}


def _values(source):
    places = choices(source, "place")
    # Compound's actual Developer is a derived parent, not an independently
    # introduced hidden Developer filter. Preserve the normal relation rules.
    return {
        "developer": sorted((row.get("destination") or "", row["developer"])
            for row in places if row.get("developer") and not row.get("project")),
        "project": sorted((row.get("destination") or "", row.get("developer") or "", row["project"])
            for row in places if row.get("project")),
        "finishing_type": source.get("requested_finishing_type") or None,
        "delivery_date": str(source.get("requested_delivery_date") or "") or None,
        "min_beds": requested_min_beds(source),
        "nanny": "Required" if source.get("requested_nanny") == "Required" else None,
    }


def validate_interest_form_policy(source, previous=None):
    """Enforce published settings at a requirement save, never on Next Action.

    Caller has already checked permission, workflow guards and canonical links.
    Untouched workflow-only saves and migration are excluded by the controller.
    """
    if not is_property_requirement(source.get("category"), source.get("international_type")):
        return
    from real_estate_crm_customs.form_policy import resolve

    schema = resolve(**schema_arguments(source))
    fields = schema.get("fields") or {}
    values = _values(source)
    historical_source = previous or _SOURCE.get()
    if historical_source and historical_source.get("lead") != source.get("lead"):
        historical_source = None
    old_values = _values(historical_source) if historical_source else None
    classification_changed = bool(previous) and (
        any(source.get(key) != previous.get(key) for key in CLASSIFICATION_FIELDS)
        or choices(source, "type") != choices(previous, "type")
    )
    places = choices(source, "place")
    present = {**{key: value is not None and value != [] for key, value in values.items()},
        "developer": bool(places) and all(row.get("developer") for row in places),
        "project": bool(places) and all(row.get("project") for row in places)}
    for key, default_label in LABELS.items():
        field = fields.get(key) or {}
        label = field.get("label") or default_label
        if field.get("mode") == "Required" and not present[key]:
            raise RequirementError(f"{label} is required for every shared location alternative."
                if key in ("developer", "project") else f"{label} is required.")
        if field.get("mode") != "Hidden":
            continue
        if old_values is not None:
            if values[key] == old_values[key]:
                continue  # Metadata changes never erase or invalidate history.
            if classification_changed and values[key] in (None, []):
                continue  # Explicit clear after a classification change.
            raise RequirementError(f"{label} is hidden. Retain the saved preference, or change classification and explicitly clear it.")
        if values[key] not in (None, []):
            raise RequirementError(f"{label} is hidden and cannot be introduced on a new requirement.")
