"""Linked Buyer alternatives shared by forward search, binding and suggestions.

Type rows are OR alternatives, place rows are OR alternatives, and the two
lists are ANDed. Populated fields within a row are ANDed, never cross-joined.
The version marker distinguishes an intentionally cleared list from legacy
scalar-only records. This module has no import-time dependency on Frappe.
"""
import json
from decimal import Decimal, InvalidOperation

from real_estate_crm_customs.requirement_policy import RequirementError

TYPE_FIELDS = ("unit_category", "unit_type")
PLACE_FIELDS = ("destination", "developer", "project")


def minimum_beds(value):
    if value in (None, ""):
        return None
    if isinstance(value, bool):
        raise RequirementError("Minimum beds must be a non-negative whole number.")
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number != number.to_integral_value():
            raise ValueError
        if number > 10000:
            raise ValueError
        return int(number)
    except (InvalidOperation, TypeError, ValueError, OverflowError):
        raise RequirementError("Minimum beds must be a non-negative whole number.")


def nanny_preference(value):
    value = value or "Any"
    if value not in ("Any", "Required"):
        raise RequirementError("Nanny must be Any or Required.")
    return value


def finishing_preference(value):
    if value in (None, ""):
        return None
    if value not in ("Core & Shell", "Semi-Finished", "Fully Finished", "Ultra Super Lux"):
        raise RequirementError("Select a valid Finishing Status.")
    return value


def _rows(value, fields):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError):
            raise RequirementError("Preference choices must be a JSON array of objects.")
    if not isinstance(value, (list, tuple)) or len(value) > 100:
        raise RequirementError("Preference choices must be an array of at most 100 objects.")
    result, seen = [], set()
    for row in value:
        if not callable(getattr(row, "get", None)):
            raise RequirementError("Each preference choice must be an object.")
        normalized = {}
        for field in fields:
            field_value = row.get(field)
            if field_value is not None and not isinstance(field_value, str):
                raise RequirementError("Preference links must be single record names.")
            normalized[field] = str(field_value or "").strip() or None
        if not any(normalized.values()):
            continue
        # Optional explicit retention of an unrestricted parent alternative.
        if row.get("keep_broad") in (True, 1, "1"):
            normalized["keep_broad"] = 1
        key = tuple(normalized.get(field) for field in fields)
        if key in seen:
            if normalized.get("keep_broad"):
                next(item for item in result if tuple(item.get(f) for f in fields) == key)["keep_broad"] = 1
            continue
        seen.add(key)
        result.append(normalized)
    return result


def prune_choices(rows, fields):
    """Replace a broad parent with its selected child, unless explicitly retained."""
    return [row for row in rows if row.get("keep_broad") or not any(
        other is not row and sum(bool(other.get(f)) for f in fields) > sum(bool(row.get(f)) for f in fields)
        and all(not row.get(f) or row.get(f) == other.get(f) for f in fields)
        for other in rows
    )]


def choices(source, dimension):
    """Read normalized alternatives, including a safe legacy singleton fallback."""
    fields = TYPE_FIELDS if dimension == "type" else PLACE_FIELDS
    key = dimension + "_choices"
    raw = source.get(key)
    if raw is not None and (raw or source.get("preference_choices_version")):
        return _rows(raw, fields)
    if source.get("preference_choices_version"):
        return []
    legacy = ({"unit_category": source.get("requested_unit_category") or source.get("unit_category"),
               "unit_type": source.get("requested_unit_type") or source.get("unit_type")}
              if dimension == "type" else {
                  "destination": source.get("requested_destination") or source.get("destination"),
                  "developer": source.get("requested_developer") or source.get("developer"),
                  "project": source.get("requested_project") or source.get("project")})
    return _rows([legacy], fields)


def normalize_snapshot(payload, snapshot):
    """Apply portal choices; explicit [] clears instead of reviving scalar fields."""
    for dimension, fields in (("type", TYPE_FIELDS), ("place", PLACE_FIELDS)):
        key = dimension + "_choices"
        if key in payload:
            rows = _rows(payload[key], fields)
        else:
            rows = choices(snapshot, dimension)
        snapshot[key] = prune_choices(rows, fields)
    snapshot["preference_choices_version"] = 1
    value = minimum_beds(payload.get("min_beds"))
    snapshot["requested_min_beds"] = value
    snapshot["requested_min_beds_set"] = int(value is not None)
    snapshot["requested_nanny"] = nanny_preference(payload.get("nanny"))
    snapshot["requested_finishing_type"] = finishing_preference(snapshot.get("requested_finishing_type"))
    return sync_scalar_projections(snapshot)


def sync_scalar_projections(snapshot):
    """Never choose an arbitrary singleton for an older client from several rows."""
    for dimension, fields in (("type", TYPE_FIELDS), ("place", PLACE_FIELDS)):
        rows = snapshot.get(dimension + "_choices") or []
        for field in fields:
            snapshot["requested_" + field] = rows[0].get(field) if len(rows) == 1 else None
    return snapshot


def validate_preferences(snapshot, require_destination=False, check_permissions=True):
    """Resolve each branch's actual parents without touching any sibling branch."""
    import frappe

    def require_link(doctype, name):
        if not name:
            return
        if not frappe.db.exists(doctype, name):
            raise RequirementError(f"{doctype} {name} was not found.")
        if check_permissions and not frappe.has_permission(doctype, ptype="read", doc=name):
            frappe.throw(f"You cannot read {doctype} {name}.", frappe.PermissionError)

    types, places = choices(snapshot, "type"), choices(snapshot, "place")
    for row in types:
        require_link("Real Estate Unit Type", row.get("unit_type"))
        if row.get("unit_type"):
            actual = frappe.db.get_value("Real Estate Unit Type", row["unit_type"], "unit_category")
            if row.get("unit_category") and actual != row["unit_category"]:
                raise RequirementError("Selected Unit Type does not belong to the selected Unit Category.")
            row["unit_category"] = actual or row.get("unit_category")
        require_link("Real Estate Unit Category", row.get("unit_category"))
    international = snapshot.get("category") == "International" or snapshot.get("interest_category") == "International"
    for row in places:
        require_link("Real Estate Project", row.get("project"))
        if row.get("project"):
            project = frappe.db.get_value("Real Estate Project", row["project"],
                ["destination", "developer", "record_type", "parent_compound"], as_dict=True)
            if not project or not project.get("destination"):
                raise RequirementError("Selected Compound has no verified Destination.")
            for field in ("destination", "developer"):
                if row.get(field) and row[field] != project.get(field):
                    raise RequirementError(f"Selected Compound does not belong to the selected {field.title()}.")
                row[field] = project.get(field)
        if not row.get("destination"):
            raise RequirementError("Each location alternative requires a Destination.")
        require_link("Real Estate Destination", row["destination"])
        if not frappe.db.get_value("Real Estate Destination", row["destination"], "is_active"):
            raise RequirementError("Selected Destination is inactive.")
        require_link("Property Developer", row.get("developer"))
        if row.get("developer") and not row.get("project"):
            getter = frappe.get_list if check_permissions else frappe.get_all
            if not getter("Real Estate Project", filters={"destination": row["destination"], "developer": row["developer"]},
                          fields=["name"], limit_page_length=1):
                raise RequirementError("Developer has no accessible Compound in the selected Destination.")
        if international and snapshot.get("international_type") == "Real Estate":
            country = frappe.db.get_value("Real Estate Destination", row["destination"], "country")
            if not country or country != snapshot.get("international_country"):
                raise RequirementError("International Destination must have the exact selected Country.")
    if require_destination and not places:
        raise RequirementError("A property Interest requires a Destination.")
    snapshot["type_choices"] = prune_choices(types, TYPE_FIELDS)
    snapshot["place_choices"] = prune_choices(places, PLACE_FIELDS)
    snapshot["preference_choices_version"] = 1
    return sync_scalar_projections(snapshot)


def requested_min_beds(source):
    value = source.get("requested_min_beds", source.get("min_beds"))
    flag = source.get("requested_min_beds_set")
    return None if flag in (0, "0", False) else minimum_beds(value)


def _destination_country(unit):
    if not unit.get("destination"):
        return None
    import frappe
    return frappe.db.get_value("Real Estate Destination", unit.get("destination"), "country")


def _project_matches(expected, unit):
    if expected == unit.get("project"):
        return True
    if expected and unit.get("project"):
        import frappe
        return expected == frappe.db.get_value("Real Estate Project", unit.get("project"), "parent_compound")
    return False


def evaluate_candidate(requirement, unit, strict=False):
    """Return {eligible, reasons, gaps, hard_gaps} for explicit HARD constraints.

    Manual Smart Match and automatic matching must both honor alternatives and
    explicit beds/nanny. ``strict`` additionally checks finishing and delivery;
    readiness, permissions, price/currency and lifecycle remain caller gates.
    """
    gaps, reasons = [], []
    category = requirement.get("category") or requirement.get("interest_category")
    if category in ("Outsource",) or (category == "International" and requirement.get("international_type") != "Real Estate"):
        gaps.append("Non-property requests cannot match inventory")
    if category == "International":
        country = requirement.get("international_country")
        if unit.get("inventory_type") != "International" or not country or _destination_country(unit) != country:
            gaps.append("International inventory requires the exact verified Country")
    elif unit.get("inventory_type") == "International":
        gaps.append("Domestic requirements cannot match International inventory")
    types, places = choices(requirement, "type"), choices(requirement, "place")
    if types:
        actual_type = unit.get("physical_unit_type") or unit.get("unit_type")
        actual_category = unit.get("unit_category")
        if not actual_category and actual_type and any(row.get("unit_category") for row in types):
            import frappe
            actual_category = frappe.db.get_value("Real Estate Unit Type", actual_type, "unit_category")
        if not any((not row.get("unit_category") or row["unit_category"] == actual_category)
                   and (not row.get("unit_type") or row["unit_type"] == actual_type) for row in types):
            gaps.append("Unit Type does not match an allowed category/type alternative")
        else:
            reasons.append("Allowed Unit Type alternative matches")
    if places:
        if not any(all(not row.get(field) or ( _project_matches(row[field], unit) if field == "project"
                       else row[field] == unit.get(field)) for field in PLACE_FIELDS) for row in places):
            gaps.append("Destination, Developer and Compound do not match one allowed location alternative")
        else:
            reasons.append("Allowed location alternative matches")
    beds = requested_min_beds(requirement)
    if beds is not None:
        actual = unit.get("bedrooms")
        try:
            confirmed = unit.get("room_counts_confirmed") not in (0, "0", False)
            matches_beds = confirmed and actual not in (None, "") and float(actual) >= beds
        except (ValueError, TypeError):
            matches_beds = False
        if not matches_beds:
            gaps.append("Minimum beds requirement not met or bedroom count unknown")
        else:
            reasons.append("Minimum beds satisfied")
    nanny = nanny_preference(requirement.get("requested_nanny", requirement.get("nanny")))
    if nanny == "Required":
        if unit.get("has_nanny_room") not in (1, True, "1"):
            gaps.append("Required Nanny room missing or unknown")
        else:
            reasons.append("Required Nanny room present")
    hard_gaps = list(gaps)
    if strict:
        finishing = requirement.get("requested_finishing_type") or requirement.get("finishing_type")
        if finishing and finishing != unit.get("finishing_type"):
            gaps.append("Finishing differs")
        deadline = requirement.get("requested_delivery_date") or requirement.get("delivery_date")
        from real_estate_crm_customs.delivery_policy import within_delivery_deadline
        if deadline and not within_delivery_deadline(unit.get("delivery_date"), deadline):
            gaps.append("Delivery deadline not met or unknown")
    return {"eligible": not gaps, "reasons": reasons, "gaps": gaps, "hard_gaps": hard_gaps}


def match_profile(requirement, unit=None):
    """Build the existing explainable score profile without multiplying weights."""
    from real_estate_crm_customs.requirement_policy import requirement_amount
    profile = requirement.as_dict() if callable(getattr(requirement, "as_dict", None)) else dict(requirement)
    mappings = {"destination": "requested_destination", "project": "requested_project", "developer": "requested_developer",
        "unit_category": "requested_unit_category", "unit_type": "requested_unit_type", "finishing_type": "requested_finishing_type",
        "budget": "requested_budget", "rent_budget": "requested_rent_budget", "down_payment_budget": "requested_down_payment_budget",
        "monthly_installment_budget": "requested_monthly_installment_budget", "delivery_date": "requested_delivery_date"}
    for key, field in mappings.items():
        if field in profile:
            profile[key] = requirement_amount(requirement, field) if "budget" in key else requirement.get(field)
    if profile.get("deal_type") == "Rent":
        profile["budget"] = profile.get("rent_budget")
    if unit is not None:
        # Select the matching branch only for scoring. Hard filtering has already
        # verified the lists; each dimension receives its normal weight once.
        types, places = choices(requirement, "type"), choices(requirement, "place")
        for dimension, rows, fields in (("type", types, TYPE_FIELDS), ("place", places, PLACE_FIELDS)):
            matched = next((row for row in rows if all(not row.get(f) or (
                _project_matches(row[f], unit) if f == "project" else row[f] == (
                    unit.get("physical_unit_type") or unit.get("unit_type") if f == "unit_type" else unit.get(f))) for f in fields)), None)
            for field in fields:
                if rows:
                    profile[field] = matched.get(field) if matched else None
    return profile


def score_candidate(requirement, unit):
    """Use the forward score for reverse suggestions: (score, level, reasons, gaps)."""
    import frappe
    from real_estate_crm_customs.api import _effective_unit_price, _score_property_match
    candidate = frappe._dict(unit.as_dict() if callable(getattr(unit, "as_dict", None)) else unit)
    profile = frappe._dict(match_profile(requirement, candidate))
    candidate.effective_price, candidate.price_source = _effective_unit_price(candidate, profile.get("deal_type"))
    candidate.price_comparison_available = bool(profile.get("budget_currency") and candidate.get("budget_currency") == profile["budget_currency"])
    return _score_property_match(candidate, profile)
