"""Internal suggestions only: no Interest, Lead, status, counter or offer writes.

Unit events cover new/changed inventory after commit. A durable keyset scan repairs
covered inventory even after direct SQL, File changes or time-based expiry. Old
inventory is silently observed, not backfilled into suggestions on install/migrate.
All ranking is delegated to the forward match policy.
"""
from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import math

import frappe
from frappe import _
from frappe.utils import now_datetime

from real_estate_crm_customs.party_roles import is_buyer_role
from real_estate_crm_customs.requirement_policy import inventory_categories, listing_purposes_for_deal

UNIT = "Real Estate Unit"
INTEREST = "Lead Interest"
SUGGESTION = "Real Estate Match Suggestion"
STATE = "Real Estate Matching State"
CONTROL = "reverse-matching-control"
BATCH_SIZE = 100
REPAIR_BATCH_SIZE = 25
MINIMUM_SCORE = 65
_write_allowed = ContextVar("reverse_matching_write_allowed", default=False)
# Deliberately excludes views/counters/modified so background projections do not
# activate historical inventory. Include evidence identities, not their contents.
MATCH_FIELDS = (
    "unit_number", "inventory_type", "listing_purpose", "status", "owner_lead",
    "closing_interest", "sold_interest", "listing_status", "next_verification_due",
    "last_verified_on", "listing_agreement_type", "listing_agreement_signed_on",
    "listing_agreement_expires_on", "listing_agreement_file", "physical_unit_type", "is_empty_land",
    "unit_type", "unit_category", "destination", "developer", "project", "master_compound",
    "finishing_type", "delivery_date", "delivery_month", "handover_confirmed", "bedrooms", "room_counts_confirmed", "has_nanny_room",
    "sale_price_set", "total_selling_price", "total_gross", "price", "rental_monthly_rate",
    "rental_daily_rate", "paid", "over_price", "remaining", "installments_status",
    "unit_layout", "payment_sheet", "unit_photo", "budget_currency",
    "area_uom", "bua", "land_area", "bathrooms",
)


@contextmanager
def suggestion_write_context():
    token = _write_allowed.set(True)
    try:
        yield
    finally:
        _write_allowed.reset(token)


def suggestion_write_allowed():
    return _write_allowed.get()


def pair_key(interest, unit):
    return "rms-" + hashlib.sha256(json.dumps([interest, unit], ensure_ascii=False).encode()).hexdigest()


def _state_name(unit):
    return "rmu-" + hashlib.sha256(str(unit).encode()).hexdigest()


def _fingerprint(unit):
    values = {key: unit.get(key) for key in MATCH_FIELDS}
    # Keep existing signatures stable until an agent confirms or clears empty land.
    if values.get("is_empty_land") in (1, "1", True):
        values["is_empty_land"] = 1
    else:
        values.pop("is_empty_land", None)
    values["owner_documents"] = sorted(
        ((row.get("document_type"), row.get("document_status"), row.get("file"))
         for row in (unit.get("owner_documents") or [])), key=str
    )
    return hashlib.sha256(json.dumps(values, sort_keys=True, default=str).encode()).hexdigest()


def _maintenance():
    flags = frappe.flags
    return any(flags.get(key) for key in ("in_install", "in_migrate", "in_patch", "in_setup_wizard"))


def _installed():
    return frappe.db.exists("DocType", STATE) and frappe.db.exists("DocType", SUGGESTION)


def initialize_matching():
    """Install/migrate boundary only. Never enumerate inventory or queue matches."""
    if not _installed():
        return
    # Additive, idempotent access paths. No Interest/Lead data is modified.
    for doctype, fields, name in (
        (INTEREST, ["workflow_status", "is_active", "name"], "reverse_open_request_cursor"),
        (SUGGESTION, ["unit", "name"], "reverse_unit_cursor"),
        (SUGGESTION, ["lead", "is_active", "name"], "reverse_lead_cursor"),
        (STATE, ["kind", "covered", "name"], "reverse_covered_cursor"),
    ):
        frappe.db.add_index(doctype, fields, index_name=name)
    if not frappe.db.exists(STATE, CONTROL):
        _insert_state({"name": CONTROL, "kind": "Control", "enabled_since": now_datetime(),
                       "baseline_epoch": str(now_datetime())})
    else:
        # Baselines observed before a migration must not interpret additive
        # schema/repair changes as an agent's deliberate inventory edit.
        frappe.db.set_value(STATE, CONTROL, {"baseline_epoch": str(now_datetime())}, update_modified=False)


def _insert_state(values):
    # The primary key serializes simultaneous first observations. A savepoint is
    # needed on PostgreSQL as well as MariaDB before recovering a duplicate.
    savepoint = "matching_state_insert"
    frappe.db.savepoint(savepoint)
    try:
        return frappe.get_doc(dict(values, doctype=STATE)).insert(ignore_permissions=True)
    except frappe.DuplicateEntryError:
        frappe.db.rollback(save_point=savepoint)
        return frappe.get_doc(STATE, values["name"])


def _lock_state(name):
    rows = frappe.db.sql(f"SELECT name FROM `tab{STATE}` WHERE name=%s FOR UPDATE", (name,))
    return frappe.get_doc(STATE, name) if rows else None


def _boundary():
    return frappe.db.get_value(STATE, CONTROL, "enabled_since")


def _queue(method, **kwargs):
    """Rollback-safe queueing; checkpoints let the scheduler retry lost jobs."""
    if not _maintenance():
        frappe.enqueue("real_estate_crm_customs.reverse_matching." + method,
                       queue="long", enqueue_after_commit=True, **kwargs)


def _event_once(kind, name):
    key = (kind, name)
    seen = frappe.flags.get("reverse_matching_events")
    if seen is None:
        seen = set()
        frappe.flags.reverse_matching_events = seen
    if key in seen:
        return False
    seen.add(key)
    return True


def on_unit_change(doc, method=None):
    """after_insert/on_update/on_change; db_set invokes on_change in Frappe."""
    if _maintenance() or not _installed() or not _boundary():
        return
    previous = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    # on_change from db_set may have no before-save snapshot: repair/refresh it.
    if previous and _fingerprint(previous) == _fingerprint(doc):
        return
    _invalidate({"unit": doc.name})
    if _event_once("unit", doc.name):
        _queue("process_unit", unit=doc.name, activate=bool(previous or method != "on_change"))


def on_unit_delete(doc, method=None):
    if not _maintenance() and _installed():
        _invalidate({"unit": doc.name})


def on_interest_change(doc, method=None):
    """Invalidate immediately in this transaction, then reconcile covered Units."""
    if _maintenance() or not _installed() or not _boundary():
        return
    _invalidate({"interest": doc.name})
    if doc.get("lead"):
        # A new inventory binding excludes this Unit for every request on the
        # same Buyer/deal. Reconciliation also handles reversal/deletion.
        if doc.get("unit"):
            _invalidate({"lead": doc.lead, "unit": doc.unit})
    if _event_once("interest", doc.name):
        _queue("reconcile_request", interest=doc.name)


def on_lead_change(doc, method=None):
    if _maintenance() or not _installed() or not _boundary():
        return
    previous = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if previous and all(previous.get(key) == doc.get(key) for key in ("party_type", "interest_status")):
        return
    _invalidate({"lead": doc.name})
    if _event_once("lead", doc.name):
        _queue("reconcile_lead", lead=doc.name)


def on_file_change(doc, method=None):
    """Attached File changes are immediate; detached/aliased URLs get repaired."""
    if _maintenance() or not _installed() or not _boundary():
        return
    names = {doc.get("attached_to_name")} if doc.get("attached_to_doctype") == UNIT else set()
    previous = doc.get_doc_before_save() if hasattr(doc, "get_doc_before_save") else None
    if previous and previous.get("attached_to_doctype") == UNIT:
        names.add(previous.get("attached_to_name"))
    for name in filter(None, names):
        _invalidate({"unit": name})
        # File changes do not activate untouched historical inventory.
        _queue("process_unit", unit=name)


def _invalidate(filters):
    frappe.db.set_value(SUGGESTION, dict(filters, is_active=1), {"is_active": 0}, update_modified=False)


def _page(doctype, filters=None, cursor="", limit=BATCH_SIZE, fields=None):
    filters = dict(filters or {})
    if cursor:
        filters["name"] = [">", cursor]
    return frappe.get_all(doctype, filters=filters, fields=fields or ["name"],
                          order_by="name asc", limit_page_length=limit)


def _optional_doc(doctype, name):
    return frappe.get_doc(doctype, name) if name and frappe.db.exists(doctype, name) else None


def _request_is_open(requirement, lead):
    if not requirement or not lead or not is_buyer_role(lead.get("party_type")):
        return False
    if lead.get("interest_status") != "Interested":
        return False
    if requirement.get("workflow_status") != "Requested" or requirement.get("is_active") not in (1, "1", True):
        return False
    if requirement.get("unit") or requirement.get("replacement_interest") or requirement.get("deletion_request_status"):
        return False
    category = requirement.get("category")
    if category == "International":
        return (requirement.get("record_type") in ("International", "Request")
                and requirement.get("international_type") == "Real Estate"
                and requirement.get("request_status") in (None, "", "Open"))
    return (requirement.get("record_type") == "Request"
            and category in ("Resale", "Primary", "Brokerage Request")
            and requirement.get("request_status") == "Open")


def _inventory_currency():
    # Never copy the Buyer's currency onto inventory to manufacture affordability.
    from real_estate_crm_customs.api import _site_currency
    return _site_currency()


def _evaluate(requirement, unit):
    """Live gates + EXACT forward explainable policy; None means no suggestion."""
    from real_estate_crm_customs.inventory_readiness import unit_is_inventory_ready
    from real_estate_crm_customs.preference_policy import choices, evaluate_candidate, score_candidate
    from real_estate_crm_customs.requirement_policy import RequirementError, deal_type as normalize_deal

    lead = _optional_doc("CRM Lead", requirement.get("lead"))
    if not unit or not _request_is_open(requirement, lead):
        return None
    deal = requirement.get("deal_type") or "Buy"
    category = requirement.get("category")
    if deal not in ("Buy", "Rent"):
        return None
    if (unit.get("listing_purpose") or "For Sale") not in listing_purposes_for_deal(deal):
        return None
    try:
        normalize_deal(deal, category)
        if deal == "Rent":
            from real_estate_crm_customs.market_policy import market_rules
            if not market_rules().get("resale_rent", True):
                return None
        origins = ["International"] if category == "International" else inventory_categories(
            requirement.get("inventory_search_scope") or (category if category in ("Resale", "Primary") else "Both"), category, deal)
        if unit.get("inventory_type") not in origins or (deal == "Rent" and unit.get("inventory_type") != "Resale"):
            return None
        # Ambiguous legacy geography is not an unconstrained global request.
        places = choices(requirement, "place")
        if not places or any(not place.get("destination") for place in places):
            return None
        hard = evaluate_candidate(requirement, unit, strict=False)
    except (RequirementError, ValueError, TypeError):
        return None
    if not hard["eligible"] or not unit_is_inventory_ready(unit, deal_type=deal):
        return None
    linked = frappe.db.exists(INTEREST, {"lead": requirement.lead, "unit": unit.name,
        "record_type": "Inventory Unit", "deal_type": deal, "is_active": 1,
        "workflow_status": ["not in", ["Rejected", "Superseded", "Fulfilled", "Cancelled", "Closed Won"]]})
    if not linked and deal == "Buy":
        linked = frappe.db.exists(INTEREST, {"lead": requirement.lead, "unit": unit.name,
            "record_type": "Inventory Unit", "deal_type": ["in", ["", None]], "is_active": 1,
            "workflow_status": ["not in", ["Rejected", "Superseded", "Fulfilled", "Cancelled", "Closed Won"]]})
    if linked:
        return None
    # Monthly rent budgets cannot be compared with a daily rental figure.
    if deal == "Rent" and not _positive(unit.get("rental_monthly_rate")):
        return None
    candidate = frappe._dict(unit.as_dict() if callable(getattr(unit, "as_dict", None)) else unit)
    candidate.budget_currency = unit.get("budget_currency") or _inventory_currency()
    score, level, reasons, gaps = score_candidate(requirement, candidate)
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not math.isfinite(score) or score < MINIMUM_SCORE:
        return None
    # Structural fields such as origin/deal must not alone turn an unscored pair
    # into Good. Forward scoring supplies reasons only for actual scored facts.
    if not reasons or level == "Unscored":
        return None
    return {"score": score, "level": level, "reasons": list(reasons), "gaps": list(gaps), "deal_type": deal}


def _positive(value):
    try:
        return math.isfinite(float(value)) and float(value) > 0
    except (ValueError, TypeError, OverflowError):
        return False


def _observe_unit(unit, activate=False):
    name = _state_name(unit.name)
    state = _optional_doc(STATE, name)
    fingerprint = _fingerprint(unit)
    epoch = frappe.db.get_value(STATE, CONTROL, "baseline_epoch")
    if not state:
        boundary = _boundary()
        # A historical projection/view may bump modified without a meaningful
        # edit. Only creation or a real document event activates unseen Units.
        recent = bool(boundary and str(unit.get("creation") or "") > str(boundary))
        state = _insert_state({"name": name, "kind": "Unit", "unit": unit.name,
                               "fingerprint": fingerprint, "baseline_epoch": epoch,
                               "covered": int(activate or recent)})
    state = _lock_state(name)
    if not state.covered and not activate and state.get("baseline_epoch") != epoch:
        state.fingerprint = fingerprint
        state.baseline_epoch = epoch
        state.save(ignore_permissions=True)
        return state
    if activate or state.fingerprint != fingerprint:
        state.covered = 1
        state.fingerprint = fingerprint
        state.baseline_epoch = epoch
        state.request_cursor = ""
        state.suggestion_cursor = ""
        state.repair_phase = "Suggestions"
        state.save(ignore_permissions=True)
    return state


def _refresh_pair(requirement, unit):
    # Always called under the Unit lock. This follows the closing service's
    # Unit -> Interest lock order and serializes both workers' pair upserts.
    frappe.db.sql("SELECT name FROM `tabLead Interest` WHERE name=%s FOR UPDATE", (requirement.name,))
    requirement = _optional_doc(INTEREST, requirement.name)
    key = pair_key(requirement.name, unit.name) if requirement else None
    if not key:
        return
    verdict = _evaluate(requirement, unit)
    old = _optional_doc(SUGGESTION, key)
    if not verdict:
        if old and old.is_active:
            _invalidate({"name": key})
        return
    values = {"interest": requirement.name, "unit": unit.name, "lead": requirement.lead,
              "pair_key": key, "score": verdict["score"], "match_level": verdict["level"],
              "reasons": json.dumps(verdict["reasons"], ensure_ascii=False),
              "gaps": json.dumps(verdict["gaps"], ensure_ascii=False),
              "is_active": 1, "evaluated_at": now_datetime(), "deal_type": verdict["deal_type"]}
    with suggestion_write_context():
        if old:
            old.update(values)
            old.save(ignore_permissions=True)
        else:
            frappe.get_doc(dict(values, doctype=SUGGESTION, name=key)).insert(ignore_permissions=True)


def process_unit(unit, activate=False):
    """One bounded transactional page; persistent cursors survive worker failure.

    Each Unit job first checks existing rows (including closed/deleted requests),
    then visits open request names by primary-key cursor. Continuations enqueue
    only after commit. Periodic repair restarts completed covered Units.
    """
    if _maintenance() or not _installed() or not _boundary():
        return
    locked = frappe.db.sql("SELECT name FROM `tabReal Estate Unit` WHERE name=%s FOR UPDATE", (unit,))
    if not locked:
        _invalidate({"unit": unit})
        return
    doc = frappe.get_doc(UNIT, unit)
    state = _observe_unit(doc, activate=activate)
    if not state.covered:
        return
    phase = state.get("repair_phase") or "Suggestions"
    if phase == "Suggestions":
        rows = _page(SUGGESTION, {"unit": unit}, state.get("suggestion_cursor") or "")
        for row in rows:
            suggestion = frappe.get_doc(SUGGESTION, row.name)
            requirement = _optional_doc(INTEREST, suggestion.interest)
            if requirement:
                _refresh_pair(requirement, doc)
            else:
                _invalidate({"name": row.name})
        state.suggestion_cursor = rows[-1].name if rows else ""
        if len(rows) < BATCH_SIZE:
            state.repair_phase = "Requests"
            state.suggestion_cursor = ""
    else:
        rows = _page(INTEREST, {"workflow_status": "Requested", "is_active": 1}, state.get("request_cursor") or "")
        for row in rows:
            _refresh_pair(frappe.get_doc(INTEREST, row.name), doc)
        state.request_cursor = rows[-1].name if rows else ""
        if len(rows) < BATCH_SIZE:
            state.request_cursor = ""
            state.repair_phase = "Suggestions"
            state.last_completed_at = now_datetime()
            state.save(ignore_permissions=True)
            return
    state.save(ignore_permissions=True)
    _queue("process_unit", unit=unit)


def reconcile_request(interest, cursor=""):
    """Recheck one request against COVERED inventory, never historical backfill."""
    if _maintenance() or not _installed():
        return
    rows = _page(STATE, {"kind": "Unit", "covered": 1}, cursor, limit=REPAIR_BATCH_SIZE,
                 fields=["name", "unit"])
    for row in rows:
        if not interest:
            _queue("process_unit", unit=row.unit)
            continue
        _queue("reconcile_pair", interest=interest, unit=row.unit)
    if len(rows) == REPAIR_BATCH_SIZE:
        _queue("reconcile_request", interest=interest, cursor=rows[-1].name)


def reconcile_pair(interest, unit):
    """One Unit -> Interest lock chain per transaction, never cross-Unit locks."""
    if _maintenance() or not _installed():
        return
    locked = frappe.db.sql("SELECT name FROM `tabReal Estate Unit` WHERE name=%s FOR UPDATE", (unit,))
    requirement = _optional_doc(INTEREST, interest)
    if locked and requirement:
        _refresh_pair(requirement, frappe.get_doc(UNIT, unit))


def reconcile_lead(lead, cursor=""):
    # One traversal suffices for all requests of a changed Buyer. Owner changes
    # are also checked by readiness on the same covered-inventory traversal.
    reconcile_request(interest="", cursor=cursor)


def repair_suggestions():
    """Bounded scheduler repair, including SQL writes with update_modified=False.

    Scan all Unit identities round-robin; untouched history only gets a silent
    fingerprint baseline. Covered Units are always re-evaluated, so dates and
    File/workflow direct writes need not bump the Unit's modified timestamp.
    Failed pages do not advance the cursor; retries are idempotent.
    """
    if _maintenance() or not _installed():
        return
    control = _lock_state(CONTROL)
    if not control:
        initialize_matching()
        return
    rows = _page(UNIT, cursor=control.get("unit_cursor") or "", limit=REPAIR_BATCH_SIZE)
    for row in rows:
        # Each job locks exactly one Unit, following the closing service order.
        # If queue delivery fails the round-robin scan retries on a later sweep.
        _queue("process_unit", unit=row.name)
    control.unit_cursor = rows[-1].name if len(rows) == REPAIR_BATCH_SIZE else ""
    control.save(ignore_permissions=True)


def _can_read(doctype, name, user=None):
    doc = _optional_doc(doctype, name)
    return bool(doc and frappe.has_permission(doctype, ptype="read", doc=doc, user=user))


def _can_read_pair(suggestion, user=None):
    if not user:
        user = frappe.session.user
    if user == "Guest":
        return False
    if not all(_can_read(doctype, suggestion.get(field), user) for doctype, field in (
            ("CRM Lead", "lead"), (INTEREST, "interest"), (UNIT, "unit"))):
        return False
    owner = frappe.db.get_value(UNIT, suggestion.get("unit"), "owner_lead")
    return not owner or _can_read("CRM Lead", owner, user)


def has_suggestion_permission(doc, user=None, permission_type=None, ptype=None, **kwargs):
    if (permission_type or ptype or "read") not in ("read", "select", "report", "export"):
        return False
    return _can_read_pair(doc, user)


def suggestion_query_conditions(user=None, **kwargs):
    """Permission-safe generic get_list AND reportview count, without ID caps.

    Embed Frappe's own permission-aware SQL for both sides (roles, user perms,
    shares, owner constraints, custom permission-query hooks), not get_all IDs.
    """
    from frappe.model.db_query import DatabaseQuery
    user = user or frappe.session.user
    if user == "Guest":
        return "1=0"
    table = "`tabReal Estate Match Suggestion`"
    queries = {}
    try:
        for doctype in ("CRM Lead", INTEREST, UNIT):
            query = DatabaseQuery(doctype).execute(fields=["name"], user=user, run=False,
                order_by="", limit_page_length=0)
            queries[doctype] = str(query).rstrip().rstrip(";")
    except frappe.PermissionError:
        return "1=0"
    return " AND ".join([
        f"{table}.`lead` IN ({queries['CRM Lead']})",
        f"{table}.`interest` IN ({queries[INTEREST]})",
        f"{table}.`unit` IN ({queries[UNIT]})",
        f"EXISTS (SELECT 1 FROM `tabReal Estate Unit` rms_unit WHERE rms_unit.name={table}.unit "
        f"AND (COALESCE(rms_unit.owner_lead, '')='' OR rms_unit.owner_lead IN ({queries['CRM Lead']})))",
    ])


def _authorize_scope(lead=None, interest=None, unit=None):
    if frappe.session.user == "Guest":
        frappe.throw(_("Login is required."), frappe.PermissionError)
    if not lead and not unit:
        frappe.throw(_("A Buyer or Unit scope is required."), frappe.ValidationError)
    for doctype, name in (("CRM Lead", lead), (INTEREST, interest), (UNIT, unit)):
        if name and not _can_read(doctype, name):
            frappe.throw(_("You cannot read the requested suggestion scope."), frappe.PermissionError)
    if interest and frappe.db.get_value(INTEREST, interest, "lead") != lead:
        frappe.throw(_("The requirement does not belong to this Buyer."), frappe.PermissionError)
    return {key: value for key, value in (("lead", lead), ("interest", interest), ("unit", unit)) if value}


def _visible_suggestions(filters):
    cursor = ""
    while True:
        rows = _page(SUGGESTION, dict(filters, is_active=1, dismissed=0), cursor)
        for row in rows:
            suggestion = frappe.get_doc(SUGGESTION, row.name)
            if not _can_read_pair(suggestion):
                continue
            requirement = _optional_doc(INTEREST, suggestion.interest)
            unit = _optional_doc(UNIT, suggestion.unit)
            verdict = _evaluate(requirement, unit) if requirement and unit else None
            if verdict:
                yield suggestion, unit, verdict
        if len(rows) < BATCH_SIZE:
            return
        cursor = rows[-1].name


@frappe.whitelist()
def get_suggestions(lead, interest=None):
    """Live, authorized suggestions for an exact Buyer/request; no private files."""
    filters = _authorize_scope(lead=lead, interest=interest)
    result = []
    for suggestion, unit, verdict in _visible_suggestions(filters):
        result.append({"name": suggestion.name, "interest": suggestion.interest,
            "unit": unit.name, "unit_number": unit.get("unit_number"), "score": verdict["score"],
            "level": verdict["level"], "reasons": verdict["reasons"], "gaps": verdict["gaps"],
            "deal_type": verdict["deal_type"], "evaluated_at": suggestion.get("evaluated_at")})
    return sorted(result, key=lambda row: (-row["score"], row["interest"], row["unit"]))


@frappe.whitelist()
def count_suggestions(lead=None, interest=None, unit=None):
    """Same live visibility as the list; supports a permission-safe Unit badge."""
    filters = _authorize_scope(lead=lead, interest=interest, unit=unit)
    return sum(1 for _ in _visible_suggestions(filters))


@frappe.whitelist()
def dismiss_suggestion(suggestion):
    doc = frappe.get_doc(SUGGESTION, suggestion)
    if not _can_read_pair(doc):
        frappe.throw(_("You cannot read this suggestion."), frappe.PermissionError)
    frappe.db.sql("SELECT name FROM `tabReal Estate Unit` WHERE name=%s FOR UPDATE", (doc.unit,))
    doc.reload()
    with suggestion_write_context():
        doc.dismissed = 1
        doc.save(ignore_permissions=True)
    return {"name": doc.name, "dismissed": 1}
