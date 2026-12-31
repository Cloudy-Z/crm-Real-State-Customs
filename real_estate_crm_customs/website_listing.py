"""Private website eligibility, not a public feed or an upload/download endpoint.

A future connector must re-evaluate live readiness *and* the opt-in. An indexed
flag alone is not proof: a File can disappear before a worker runs. No endpoint
in this module serializes a File, lead, number, price, or evidence URL.
"""

import json
from math import isfinite

import frappe
from frappe import _
from frappe.utils import getdate, nowdate

from real_estate_crm_customs.delivery_policy import DELIVERY_LABELS
from real_estate_crm_customs.inventory_readiness import (
    UNIT, _checked, _commercial_missing, _structural_missing, document_checklist,
)
from real_estate_crm_customs.listing_policy import BUILTIN_KEYS, MAX_DOCUMENTS, ListingPolicyError, get_policy
from real_estate_crm_customs.market_policy import market_rules
from real_estate_crm_customs.readiness_batch import prefetch

SETTINGS = "Real Estate CRM Settings"
PAGE_SIZE = 100
PREVIEW_FIELDS = BUILTIN_KEYS | {
    "name", "physical_unit_type", "unit_category", "is_empty_land", "delivery_date", "handover_confirmed",
    "remaining", "installments_status", "status", "listing_purpose", "website_documents",
}


def _require(*permissions):
    if (not frappe.session.user or frappe.session.user == "Guest"
            or not any(frappe.has_permission(UNIT, ptype=p) for p in permissions)):
        frappe.throw(_("You do not have permission to check Unit website readiness."), frappe.PermissionError)


def _snapshot():
    # One cached Single and one policy revision for the whole request/page. No
    # permission-dependent preview result or File content enters the cache.
    settings = frappe.get_cached_doc(SETTINGS)
    invalid = False
    try:
        policy = get_policy(settings, strict=True)
    except ListingPolicyError:
        # The fallback checklist is informational only; never advertise a Unit
        # against defaults in place of an unreadable manager policy.
        policy = get_policy({})
        invalid = True
    return {
        "policy": policy, "policy_invalid": invalid, "revision": str(settings.get("revision") or "0"),
        "handover_mode": market_rules(settings)["handover_mode"], "today": nowdate(),
    }


@frappe.whitelist()
def get_listing_policy():
    _require("read", "create")
    snapshot = _snapshot()
    snapshot["delivery_labels"] = dict(DELIVERY_LABELS)
    for rule in snapshot["policy"]["documents"]:
        rule["custom"] = rule["key"] not in BUILTIN_KEYS
    return snapshot


def _owner_evidence_gaps(unit):
    """Website publication needs live legal bytes, not just verified File rows."""
    from real_estate_crm_customs.owner_evidence import owner_file_available
    from real_estate_crm_customs.owner_workflow import REQUIRED_OWNERSHIP_DOCUMENTS, REQUIRED_OWNER_ID_DOCUMENT

    verified = []
    for row in unit.get("owner_documents") or []:
        if row.get("document_status") != "Verified" or not row.get("received_on"):
            continue
        try:
            if getdate(row.get("received_on")) <= getdate(nowdate()):
                verified.append(row)
        except (TypeError, ValueError):
            continue
    gaps = []
    for types, reason in ((REQUIRED_OWNERSHIP_DOCUMENTS, "owner_ownership_file_available"),
                          ({REQUIRED_OWNER_ID_DOCUMENT}, "owner_id_file_available")):
        if not any(owner_file_available(unit, row.get("file"), "owner_documents")
                   for row in verified if row.get("document_type") in types):
            gaps.append(reason)
    if not owner_file_available(unit, unit.get("listing_agreement_file"), "listing_agreement_file"):
        gaps.append("owner_agreement_file_available")
    return gaps


def _commercial_gaps(unit, *, inserting=False):
    gaps = _commercial_missing(unit)
    if inserting and "saved_unit" in gaps:
        # Saving an otherwise complete new Unit and claiming its staged Files
        # happen in the same transaction. No other commercial gate is waived.
        gaps.remove("saved_unit")
    if unit.get("owner_lead") and unit.get("listing_purpose") == "For Sale or Rent":
        from real_estate_crm_customs.owner_workflow import _side_price_approved
        # Internal matching may proceed for one approved side. A website flag
        # covers both advertised sides, so neither may be missing or unapproved.
        if not all(_side_price_approved(unit, side) for side in ("Buy", "Rent")):
            gaps.append("owner_price_approvals")
    if unit.get("owner_lead"):
        gaps.extend(_owner_evidence_gaps(unit))
    return gaps


def _result(unit, snapshot, *, allow_staged=False, inserting=False, partial=False):
    if partial:
        # New previews intentionally receive no prices, legal data or ownership
        # claims. Avoid a wall of false 'missing' warnings for fields not sent.
        gaps = ["commercial_review_on_save"]
        if "empty_land_consistency" in _structural_missing(unit):
            gaps.append("empty_land_consistency")
    else:
        gaps = _commercial_gaps(unit, inserting=inserting)
    if snapshot.get("policy_invalid"):
        gaps.append("listing_policy_invalid")
    documents = document_checklist(unit, gaps, policy=snapshot["policy"], mode=snapshot["handover_mode"],
                                   allow_staged=allow_staged)
    missing = [d["label"] for d in documents if not d["attached"] and d["severity"] == "required"]
    warnings = [d["label"] for d in documents if not d["attached"] and d["severity"] == "warning"]
    ready = not (missing or gaps)
    return {
        "documents": documents, "missing": missing, "warnings": warnings, "blockers": gaps,
        "ready": ready, "listed": ready and _checked(unit.get("list_on_website")),
        "revision": snapshot["revision"],
    }


def _invalid():
    frappe.throw(_("Invalid website readiness input. Refresh the form and try again."), frappe.ValidationError)


def _decode(value, expected):
    if isinstance(value, str):
        if len(value) > 150000:
            _invalid()
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            _invalid()
    if not isinstance(value, expected):
        _invalid()
    return value


def _name(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 140 or "\x00" in value:
        _invalid()
    return value


def _preview_fields(values):
    data = dict(_decode(values, dict))
    if set(data) - PREVIEW_FIELDS:
        _invalid()
    if "website_documents" in data:
        rows = data["website_documents"]
        if not isinstance(rows, list) or len(rows) > MAX_DOCUMENTS:
            _invalid()
        for row in rows:
            if (not isinstance(row, dict) or set(row) != {"document_key", "file"}
                    or not isinstance(row["document_key"], str) or len(row["document_key"]) > 60
                    or not isinstance(row["file"], str) or len(row["file"]) > 2048):
                _invalid()
    for key, value in data.items():
        if key == "website_documents" or value is None:
            continue
        if key in ("is_empty_land", "handover_confirmed") and value in (0, 1, "0", "1", ""):
            continue
        if key == "remaining" and type(value) in (int, float) and -1e30 < value < 1e30 and isfinite(value):
            continue
        if not isinstance(value, str) or len(value) > (2048 if key in BUILTIN_KEYS else 140) or "\x00" in value:
            _invalid()
    return data


@frappe.whitelist()
def preview_listing(values):
    """Recompute with a safe overlay, never write a doc or claim an upload."""
    _require("read", "create")
    changes = _preview_fields(values)
    name = changes.pop("name", None)
    if name is not None:
        unit = frappe.get_doc(UNIT, _name(name))
        unit.check_permission("read")
        if unit.get("owner_lead"):
            frappe.get_doc("CRM Lead", unit.owner_lead).check_permission("read")
        values = unit.as_dict()
    else:
        _require("create")
        values = {}
    values.update(changes)
    return _result(values, _snapshot(), allow_staged=True, partial=name is None)


def _readable_units(names):
    rows = frappe.get_list(UNIT, filters={"name": ["in", names]}, fields=["*"], limit_page_length=PAGE_SIZE)
    owners = sorted({u["owner_lead"] for u in rows if u.get("owner_lead")})
    if not owners:
        return rows
    readable = set(frappe.get_list("CRM Lead", filters={"name": ["in", owners]}, pluck="name",
                                   limit_page_length=PAGE_SIZE)) if frappe.has_permission("CRM Lead", "read") else set()
    return [u for u in rows if not u.get("owner_lead") or u["owner_lead"] in readable]


@frappe.whitelist()
def list_readiness(names):
    """One authorized page; absent and inaccessible Units are both omitted."""
    _require("read")
    names = _decode(names, list)
    if len(names) > PAGE_SIZE:
        _invalid()
    if not names:
        return {}
    rows = _readable_units(list(dict.fromkeys(_name(name) for name in names)))
    snapshot = _snapshot()
    results = {}
    with prefetch(rows):
        for unit in rows:
            result = _result(unit, snapshot)
            results[unit["name"]] = {key: result[key] for key in ("missing", "warnings", "blockers", "ready", "listed")}
    return results


def _reason(result):
    details = []
    if result["missing"]:
        details.append(_("Missing website documents: {0}.").format(", ".join(result["missing"])))
    if result["blockers"]:
        details.append(_("Commercial checks: {0}.").format(", ".join(key.replace("_", " ") for key in result["blockers"])))
    return " ".join(details)


def validate_website_listing(unit):
    """Run after pricing/Owner invalidation on Desk, CRM, import and API saves."""
    inserting = unit.is_new()
    before = None if inserting else unit.get_doc_before_save()
    was_listed = bool(before and _checked(before.get("list_on_website")))
    requested = _checked(unit.get("list_on_website"))
    unit.list_on_website = int(requested)
    unit.website_unlisted_reason = before.get("website_unlisted_reason") if before and not was_listed else None
    if not requested and not unit.get("website_documents"):
        return
    snapshot = _snapshot()
    if unit.get("website_documents"):
        from real_estate_crm_customs.listing_evidence import validate_extra_evidence
        validate_extra_evidence(unit, snapshot["policy"])
    if not requested:
        return
    result = _result(unit, snapshot, allow_staged=True, inserting=inserting)
    if result["ready"]:
        unit.website_unlisted_reason = None
        return
    reason = _reason(result)
    if was_listed:
        # Never block a sale, rental, withdrawal or a genuine pricing correction
        # because a formerly complete website listing is no longer valid.
        unit.list_on_website = 0
        unit.website_unlisted_reason = reason
        return
    frappe.throw(_("Cannot list this Unit on the website. {0} Turn off List on Website to save internally.").format(reason),
                 frappe.ValidationError)


def schedule_recheck(*, names=None, after=None):
    """Schedule a fresh check only after the triggering transaction commits."""
    if getattr(frappe.flags, "in_install", False) or getattr(frappe.flags, "in_migrate", False):
        return
    frappe.enqueue("real_estate_crm_customs.website_listing.recheck_listed", queue="long",
                   enqueue_after_commit=True, names=names, after=after)


def on_file_change(doc, method=None):
    if getattr(frappe.flags, "in_install", False) or getattr(frappe.flags, "in_migrate", False):
        return
    before = doc.get_doc_before_save() if callable(getattr(doc, "get_doc_before_save", None)) else None
    names = sorted({row.get("attached_to_name") for row in (doc, before)
                    if row and row.get("attached_to_doctype") == UNIT and row.get("attached_to_name")})
    if names:
        schedule_recheck(names=names)


def recheck_listed(names=None, after=None):
    """Daily repair plus File / policy events. One bounded page per worker.

    Never save a stale Unit snapshot or reprice a historical record. Lock current
    opt-ins in a deterministic order. Only a pause and its audit reason can be
    written by this job; an agent must explicitly opt in again after repair.
    """
    filters = {"list_on_website": 1}
    if names is not None:
        if not names:
            return 0
        filters["name"] = ["in", names]
    elif after:
        filters["name"] = [">", after]
    rows = frappe.db.get_values(UNIT, filters, ["*"], as_dict=True, for_update=True,
                                order_by="name asc", limit=PAGE_SIZE)
    if not rows:
        return 0
    snapshot = _snapshot()
    paused = 0
    with prefetch(rows):
        for unit in rows:
            result = _result(unit, snapshot)
            if result["ready"]:
                continue
            frappe.db.set_value(UNIT, unit["name"], {
                "list_on_website": 0, "website_unlisted_reason": _reason(result),
            })
            paused += 1
    if names is None and len(rows) == PAGE_SIZE:
        schedule_recheck(after=rows[-1]["name"])
    return paused
