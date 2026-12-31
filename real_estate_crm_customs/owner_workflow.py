"""Owner Lead acquisition and Unit listing workflow.

This module deliberately does **not** reuse the Buyer action engine.  Buyer
commercial actions are authoritative per ``Lead Interest``; Owner actions are
about acquiring, pricing, documenting, listing and periodically verifying an
Owner's Unit.  Both use ``Lead Action Execution`` as the immutable activity
record, but Owner Unit actions use ``scope_type == 'Unit'`` and never receive
an Interest scope.
"""

from __future__ import annotations

import json
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.utils import add_to_date, get_datetime, getdate, now_datetime, nowdate

from real_estate_crm_customs.owner_evidence import owner_file_allowed, require_owner_file
from real_estate_crm_customs.party_roles import is_owner_role
from real_estate_crm_customs.workflow_context import unit_mutation_context


# Owner Lead statuses are intentionally small and roll up from the Owner's
# Units.  They are distinct from the Buyer Interest-derived statuses.
OWNER_LEAD_STATUS_PRICING = "Pricing"
OWNER_LEAD_STATUS_DOCUMENTS = "Documents Pending"
OWNER_LEAD_STATUS_LISTED = "Listed"
OWNER_LEAD_STATUSES = (
    OWNER_LEAD_STATUS_PRICING,
    OWNER_LEAD_STATUS_DOCUMENTS,
    OWNER_LEAD_STATUS_LISTED,
)

LISTING_PRICING_REQUESTED = "Pricing Requested"
LISTING_PRICE_PROPOSED = "Price Proposed"
LISTING_DOCUMENTS_PENDING = "Documents Pending"
LISTING_LISTED = "Listed"
LISTING_VERIFICATION_DUE = "Verification Due"
LISTING_OFF_MARKET = "Off Market"
LISTING_WITHDRAWN = "Withdrawn"
OWNER_LISTING_STATUSES = (
    LISTING_PRICING_REQUESTED,
    LISTING_PRICE_PROPOSED,
    LISTING_DOCUMENTS_PENDING,
    LISTING_LISTED,
    LISTING_VERIFICATION_DUE,
    LISTING_OFF_MARKET,
    LISTING_WITHDRAWN,
)

OWNER_ACTION_OPEN_STATUSES = ("Planned", "Due", "In Progress")
OWNER_ACTION_TERMINAL_STATUSES = ("Completed", "Cancelled", "Rescheduled", "Missed")
OWNER_CONTACT_RESULTS = ("Answered", "No Answer", "Wrong Number", "Invalid / Disconnected")
OWNER_QUALIFICATIONS = ("Interested", "Not Interested")
REQUIRED_OWNERSHIP_DOCUMENTS = {"Ownership Contract", "Title Deed / Registration"}
REQUIRED_OWNER_ID_DOCUMENT = "Owner National ID / Passport"
ACCEPTED_DOCUMENT_STATUSES = {"Verified"}
NEGOTIATING_INTEREST_STATUSES = {
    "Offer Accepted",
    "Negotiating",
    "Showing Scheduled",
    "Shown - Considering",
    "Shown - Interested",
}

# Never accept system projections, availability locks, commercial records or
# an arbitrary workflow state from the Add Property payload.
UNIT_CREATION_FORBIDDEN_FIELDS = {
    "name",
    "owner",
    "creation",
    "modified",
    "modified_by",
    "docstatus",
    "idx",
    "sku",
    "status",
    "closing_interest",
    "sold_interest",
    "master_compound",
    "total_at_contract",
    "total_selling_price",
    "over_gross",
    "total_maintenance",
    "unit_type",
    "created_by",
    "price",
    "over_net",
    "down_payment",
    "property_tax",
    "commission",
    "total_price_net",
    "total_gross",
    "reentry_hold",
    "sale_price_status",
    "rent_price_status",
    "evidence_verified_on",
    "evidence_verified_by",
    "listing_status",
    "listing_status_reason",
    "proposed_over_price",
    "proposed_monthly_rent",
    "proposed_daily_rent",
    "pricing_basis",
    "price_proposed_on",
    "listed_on",
    "last_verified_on",
    "next_verification_due",
    "verification_alert_sent_on",
    "owner_documents",
    "listing_agreement_type",
    "listing_agreement_reference",
    "listing_agreement_signed_on",
    "listing_agreement_expires_on",
    "listing_commission_percent",
    "listing_agreement_file",
    "active_buyer_interest_count",
    "total_buyer_interest_count",
    "scheduled_showings",
}


def _api():
    """Late import prevents circular imports while reusing audited Lead helpers."""
    from real_estate_crm_customs import api

    return api


def _parse_object(value, label="payload"):
    if value is None:
        return {}
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (TypeError, ValueError, json.JSONDecodeError):
            frappe.throw(_("{0} must be valid JSON.").format(label), frappe.ValidationError)
    if not isinstance(value, dict):
        frappe.throw(_("{0} must be an object.").format(label), frappe.ValidationError)
    return value


def _owner_lead(lead, write=True):
    api = _api()
    doc = api._get_lead_doc(lead)
    doc.check_permission("write" if write else "read")
    if not is_owner_role(doc.get("party_type")):
        frappe.throw(_("Only Owner leads can use the Owner listing workflow."), frappe.ValidationError)
    return doc


def _is_manager():
    return _api()._is_manager()


def _lock_lead(lead):
    frappe.db.sql("SELECT `name` FROM `tabCRM Lead` WHERE `name` = %s FOR UPDATE", (lead,))


def _lock_unit(unit):
    frappe.db.sql("SELECT `name` FROM `tabReal Estate Unit` WHERE `name` = %s FOR UPDATE", (unit,))


def _action_doc(action_name, lead=None):
    if not frappe.db.exists("Lead Action Execution", action_name):
        frappe.throw(_("Owner workflow action {0} was not found.").format(action_name), frappe.DoesNotExistError)
    action = frappe.get_doc("Lead Action Execution", action_name)
    if lead and action.get("lead") != lead:
        frappe.throw(_("This Owner workflow action belongs to another lead."), frappe.PermissionError)
    if action.get("scope_type") not in ("Lead", "Unit"):
        frappe.throw(_("This is not an Owner workflow action."), frappe.ValidationError)
    return action


def _owner_unit(unit_name, lead=None, write=True):
    if not frappe.db.exists("Real Estate Unit", unit_name):
        frappe.throw(_("Unit {0} was not found.").format(unit_name), frappe.DoesNotExistError)
    unit = frappe.get_doc("Real Estate Unit", unit_name)
    if lead and unit.get("owner_lead") != lead:
        frappe.throw(_("Unit {0} is not owned by this Owner lead.").format(unit_name), frappe.PermissionError)
    if unit.get("owner_lead"):
        party_type = frappe.db.get_value("CRM Lead", unit.owner_lead, "party_type")
        if not is_owner_role(party_type):
            frappe.throw(_("Unit {0} does not have a valid Owner lead.").format(unit_name), frappe.ValidationError)
    unit.check_permission("write" if write else "read")
    return unit


def _is_owner_action(action):
    return action.get("scope_type") in ("Lead", "Unit") and action.get("action_type") in {
        "Call", "Meeting", "Add Property", "Agent Pricing", "Price Decision", "Listing Documents"
    }


def _transition_due(action):
    if action.get("workflow_status") == "Planned" and get_datetime(action.scheduled_start) <= now_datetime():
        action.workflow_status = "Due"
        action.save(ignore_permissions=True)
    return action


def _serialize_action(action):
    if not action:
        return None
    result = action.as_dict()
    result["is_owner_action"] = 1
    return result


def _open_lead_action(lead):
    names = frappe.get_all(
        "Lead Action Execution",
        filters={
            "lead": lead,
            "scope_type": "Lead",
            "is_required": 1,
            "workflow_status": ["in", list(OWNER_ACTION_OPEN_STATUSES)],
        },
        pluck="name",
        order_by="scheduled_start asc, creation asc",
        limit_page_length=2,
    )
    if len(names) > 1:
        frappe.throw(_("Owner lead has multiple open lead-level actions. Resolve the duplicate actions."), frappe.ValidationError)
    return _action_doc(names[0], lead) if names else None


def _open_unit_action(unit):
    names = frappe.get_all(
        "Lead Action Execution",
        filters={
            "unit": unit,
            "scope_type": "Unit",
            "is_required": 1,
            "workflow_status": ["in", list(OWNER_ACTION_OPEN_STATUSES)],
        },
        pluck="name",
        order_by="scheduled_start asc, creation asc",
        limit_page_length=2,
    )
    if len(names) > 1:
        frappe.throw(_("Unit {0} has multiple open Owner workflow actions. Resolve the duplicate actions.").format(unit), frappe.ValidationError)
    return _action_doc(names[0]) if names else None


def _create_event(lead, action_type, purpose, scheduled_start, unit=None, notes=None):
    subject = _("Owner: {0}").format(action_type)
    if purpose:
        subject = _("{0} — {1}").format(subject, purpose)
    if unit:
        subject = _("{0} ({1})").format(subject, unit)
    starts = get_datetime(scheduled_start)
    event = frappe.get_doc(
        {
            "doctype": "Event",
            "subject": subject,
            "starts_on": starts,
            "ends_on": add_to_date(starts, hours=1),
            "event_type": "Private",
            "status": "Open",
            "description": notes or "",
        }
    )
    event.append("event_participants", {"reference_doctype": "CRM Lead", "reference_docname": lead})
    event.insert(ignore_permissions=True)
    return event.name


def _set_event_state(action, status):
    if not action.get("event") or not frappe.db.exists("Event", action.event):
        return
    event = frappe.get_doc("Event", action.event)
    event.status = status
    event.save(ignore_permissions=True)


def _assert_action_definition(action_type, purpose):
    definitions = {
        "Call": {"Initial Qualification", "General Follow-up", "Pricing Follow-up", "Availability Verification"},
        "Meeting": {"Explore Meeting"},
        "Add Property": {"Listing Intake"},
        "Agent Pricing": {"Price Proposal"},
        "Price Decision": {"Price Decision", "Collect Owner Price"},
        "Listing Documents": {"Documents Collection"},
    }
    if action_type not in definitions or purpose not in definitions[action_type]:
        frappe.throw(_("Invalid Owner workflow action: {0} — {1}.").format(action_type, purpose), frappe.ValidationError)


def _create_owner_action(
    lead_doc,
    action_type,
    purpose,
    scheduled_start=None,
    unit=None,
    notes=None,
    source_action=None,
    required=1,
    allow_existing=False,
):
    """Create an Owner action without invoking Buyer Interest action helpers."""
    _assert_action_definition(action_type, purpose)
    scheduled_start = get_datetime(scheduled_start or now_datetime())
    if unit:
        _lock_unit(unit)
        _owner_unit(unit, lead_doc.name)
        existing = _open_unit_action(unit)
        if existing and not allow_existing:
            frappe.throw(_("Unit {0} already has open Owner action {1}.").format(unit, existing.name), frappe.ValidationError)
        scope_type = "Unit"
    else:
        existing = _open_lead_action(lead_doc.name)
        if existing and not allow_existing:
            frappe.throw(_("Owner lead already has open action {0}.").format(existing.name), frappe.ValidationError)
        scope_type = "Lead"
    event = _create_event(lead_doc.name, action_type, purpose, scheduled_start, unit=unit, notes=notes)
    action = frappe.get_doc(
        {
            "doctype": "Lead Action Execution",
            "lead": lead_doc.name,
            "action_type": action_type,
            "purpose": purpose,
            "workflow_status": "Planned",
            "is_required": int(bool(required)),
            "scope_type": scope_type,
            "scheduled_start": scheduled_start,
            "pipeline_status_at_start": lead_doc.get("status"),
            "qualification_at_start": lead_doc.get("interest_status"),
            "event": event,
            "unit": unit,
            "seller_lead": lead_doc.name,
            "source_action": source_action,
        }
    )
    action.insert(ignore_permissions=True)
    _api()._add_lead_comment(lead_doc, _("Owner workflow action planned: {0} — {1}.").format(action_type, purpose))
    return action


def _set_listing_status(unit, status, reason=None):
    if status not in OWNER_LISTING_STATUSES:
        frappe.throw(_("Invalid Owner listing status."), frappe.ValidationError)
    unit.listing_status = status
    unit.listing_status_reason = reason or None


def _market_rules():
    from real_estate_crm_customs.market_policy import market_rules
    return market_rules()


def _positive_price(value):
    try:
        number = Decimal(str(value))
        return number.is_finite() and number > 0
    except (InvalidOperation, TypeError, ValueError):
        return False


def _listing_sides(unit):
    return {"For Sale": {"Buy"}, "For Rent": {"Rent"}, "For Sale or Rent": {"Buy", "Rent"}}.get(unit.get("listing_purpose") or "For Sale", set())


def _side_price_present(unit, side):
    if side == "Rent":
        return any(_positive_price(unit.get(key)) for key in ("rental_monthly_rate", "rental_daily_rate"))
    sale = unit.get("total_selling_price")
    if sale is None:
        sale = unit.get("total_gross") or unit.get("total_price_net") or unit.get("price")
    return _positive_price(sale)


def _listing_price_present(unit, deal_type=None):
    sides = _listing_sides(unit)
    if deal_type:
        return deal_type in sides and _side_price_present(unit, deal_type)
    ready = [_side_price_present(unit, side) for side in sides]
    return bool(ready) and (any(ready) if _market_rules().get("independent_pricing", True) else all(ready))


def _side_price_approved(unit, side):
    field = "sale_price_status" if side == "Buy" else "rent_price_status"
    # Preserve single-purpose legacy approvals, never infer both sides of a dual listing.
    status = unit.get(field)
    legacy = not status and len(_listing_sides(unit)) == 1 and unit.get("listing_status") in (LISTING_LISTED, LISTING_VERIFICATION_DUE)
    return side in _listing_sides(unit) and _side_price_present(unit, side) and (status == "Approved" or legacy)


def _shared_listing_gate_errors(unit):
    errors = []
    proof_urls = [row.get("file") for row in unit.get("owner_documents") or [] if row.get("file")]
    agreement = unit.get("listing_agreement_file")
    all_files = proof_urls + ([agreement] if agreement else [])
    if len(set(all_files)) != len(all_files):
        errors.append(_("Use a separate file for each Owner proof, ID and agreement."))
    if any(not owner_file_allowed(unit, url, "owner_documents") for url in proof_urls) or (
        agreement and not owner_file_allowed(unit, agreement, "listing_agreement_file")
    ):
        errors.append(_("Attach each private legal document to the correct Unit before approval."))
    acceptable = {row.get("document_type") for row in unit.get("owner_documents") or []
                  if row.get("document_status") == "Verified" and row.get("file") and row.get("received_on")
                  and getdate(row.get("received_on")) <= getdate(nowdate())}
    if not acceptable.intersection(REQUIRED_OWNERSHIP_DOCUMENTS):
        errors.append(_("Verify and privately upload an ownership contract or title deed / registration with its received date."))
    if REQUIRED_OWNER_ID_DOCUMENT not in acceptable:
        errors.append(_("Verify and privately upload the Owner National ID / Passport with its received date."))
    if not unit.get("listing_agreement_type"):
        errors.append(_("Select the listing agreement type."))
    signed = unit.get("listing_agreement_signed_on")
    expires = unit.get("listing_agreement_expires_on")
    if not signed:
        errors.append(_("Record the listing agreement signed date."))
    elif getdate(signed) > getdate(nowdate()):
        errors.append(_("The listing agreement signed date cannot be in the future."))
    if not agreement:
        errors.append(_("Privately upload the signed listing agreement."))
    if expires and (getdate(expires) < getdate(nowdate()) or (signed and getdate(expires) < getdate(signed))):
        errors.append(_("The listing agreement has expired or expires before signing."))
    if not unit.get("evidence_verified_by") or not unit.get("evidence_verified_on") or getdate(unit.get("evidence_verified_on")) > getdate(nowdate()):
        errors.append(_("Explicitly verify the shared Owner evidence and signed agreement."))
    return errors


def _listing_gate_errors(unit, deal_type=None):
    errors = _shared_listing_gate_errors(unit)
    sides = _listing_sides(unit)
    if deal_type and deal_type not in sides:
        errors.append(_("This transaction is not selected for this Unit."))
    required = {deal_type} if deal_type in sides else sides
    approved = [_side_price_approved(unit, side) for side in required]
    independent = _market_rules().get("independent_pricing", True)
    if not approved or not (any(approved) if independent and not deal_type else all(approved)):
        errors.append(_("Confirm and approve the applicable transaction price."))
    if not independent and not all(_side_price_approved(unit, side) for side in sides):
        errors.append(_("Site policy requires both selected transaction prices to be approved."))
    return errors


def _verify_evidence(unit):
    if _market_rules().get("evidence_review", "Agent") == "Manager" and not _is_manager():
        frappe.throw(_("Only a manager may verify Owner evidence under the current market policy."), frappe.PermissionError)
    unit.evidence_verified_by = frappe.session.user
    unit.evidence_verified_on = nowdate()


def _approve_price_sides(unit, sides):
    for side in sides:
        if side not in _listing_sides(unit) or not _side_price_present(unit, side):
            frappe.throw(_("Enter a valid price for each transaction being confirmed."), frappe.ValidationError)
        unit.set("sale_price_status" if side == "Buy" else "rent_price_status", "Approved")


def _price_payload_sides(unit, values):
    sale = {"paid", "remaining", "over_price"}
    rent = {"rental_monthly_rate", "rental_daily_rate"}
    present = {key for key, value in values.items() if value not in (None, "")}
    sides = ({"Buy"} if present & sale else set()) | ({"Rent"} if present & rent else set())
    if not sides or not sides <= _listing_sides(unit):
        frappe.throw(_("Enter prices only for the selected sale/rent transactions."), frappe.ValidationError)
    return sides


def _apply_unit_fields(unit, values, *, proposal=False):
    values = _parse_object(values, _("Unit values"))
    if any(value not in (None, "") for value in values.values()):
        _price_payload_sides(unit, values)
    for key in ("paid", "remaining", "over_price", "paid_maintenance", "remaining_maintenance", "rental_monthly_rate", "rental_daily_rate"):
        if values.get(key) not in (None, ""):
            try:
                number = Decimal(str(values[key]))
                if not number.is_finite() or number < 0:
                    raise ValueError
            except (InvalidOperation, TypeError, ValueError):
                frappe.throw(_("Prices must be finite nonnegative numbers."), frappe.ValidationError)
    if proposal:
        mapping = {
            "over_price": "proposed_over_price",
            "rental_monthly_rate": "proposed_monthly_rent",
            "rental_daily_rate": "proposed_daily_rent",
        }
    else:
        mapping = {
            "paid": "paid",
            "over_price": "over_price",
            "remaining": "remaining",
            "over_is_gross": "over_is_gross",
            "over_type": "over_type",
            "maintenance_included": "maintenance_included",
            "paid_maintenance": "paid_maintenance",
            "remaining_maintenance": "remaining_maintenance",
            "rental_monthly_rate": "rental_monthly_rate",
            "rental_daily_rate": "rental_daily_rate",
        }
    for source, target in mapping.items():
        if source in values and values[source] not in (None, ""):
            unit.set(target, values[source])


def _replace_owner_documents(unit, rows):
    if rows is None:
        return
    if not isinstance(rows, list):
        frappe.throw(_("Owner documents must be a list."), frappe.ValidationError)
    previous = [dict(row) for row in (unit.get("owner_documents") or [])]
    if rows != previous:
        unit.evidence_verified_on = None
        unit.evidence_verified_by = None
    unit.set("owner_documents", [])
    allowed = {"document_type", "document_status", "file", "received_on", "notes"}
    for row in rows:
        if not isinstance(row, dict):
            frappe.throw(_("Every Owner document must be an object."), frappe.ValidationError)
        clean = {key: value for key, value in row.items() if key in allowed}
        if not clean.get("document_type"):
            frappe.throw(_("Owner document type is mandatory."), frappe.ValidationError)
        if clean.get("document_status") not in ("Received", "Verified", "Rejected"):
            frappe.throw(_("Select Received, Verified or Rejected for each Owner document."), frappe.ValidationError)
        if clean.get("received_on") and getdate(clean["received_on"]) > getdate(nowdate()):
            frappe.throw(_("Owner evidence received date cannot be in the future."), frappe.ValidationError)
        if clean.get("document_status") == "Verified":
            if not clean.get("received_on"):
                frappe.throw(_("Verified evidence requires its actual received date."), frappe.ValidationError)
            if _market_rules().get("evidence_review", "Agent") == "Manager" and not _is_manager():
                old = next((row for row in previous if row.get("file") == clean.get("file") and row.get("document_type") == clean.get("document_type")), {})
                if any(old.get(key) != clean.get(key) for key in ("document_status", "received_on")):
                    frappe.throw(_("Only a manager may verify Owner evidence."), frappe.PermissionError)
        if clean.get("file"):
            require_owner_file(unit, clean["file"], "owner_documents")
        unit.append("owner_documents", clean)


def _apply_agreement_fields(unit, payload):
    agreement_fields = (
        "listing_agreement_type",
        "listing_agreement_reference",
        "listing_agreement_signed_on",
        "listing_agreement_expires_on",
        "listing_commission_percent",
        "listing_agreement_file",
    )
    for fieldname in agreement_fields:
        if fieldname in payload:
            if unit.get(fieldname) != payload[fieldname]:
                unit.evidence_verified_on = None
                unit.evidence_verified_by = None
            unit.set(fieldname, payload[fieldname])
    if unit.get("listing_agreement_signed_on") and getdate(unit.listing_agreement_signed_on) > getdate(nowdate()):
        frappe.throw(_("Agreement signed date cannot be in the future."), frappe.ValidationError)
    if unit.get("listing_agreement_file"):
        require_owner_file(unit, unit.listing_agreement_file, "listing_agreement_file")


def _save_owner_unit(unit):
    with unit_mutation_context("owner_workflow"):
        unit.save(ignore_permissions=True)
    # The enclosing action saves its locked Lead once after completing the Unit.
    refresh_unit_interest_counters(unit.name, rollup=False)
    return unit


def _initial_listing_status(unit):
    if unit.get("pricing_method") == "Agent Pricing" or not _listing_price_present(unit):
        return LISTING_PRICING_REQUESTED
    return LISTING_DOCUMENTS_PENDING


def _create_owner_unit(lead_doc, unit_data, pricing_method=None):
    data = dict(_parse_object(unit_data, _("Unit data")))
    for key, expected in (("owner_lead", lead_doc.name), ("inventory_type", "Resale"), ("status", "Available")):
        if key in data and data.pop(key) not in (None, "", expected):
            frappe.throw(_("{0} is set by the Owner intake workflow.").format(key), frappe.PermissionError)
    meta = frappe.get_meta("Real Estate Unit")
    allowed = {
        field.fieldname
        for field in meta.fields
        if field.fieldtype not in ("Section Break", "Column Break", "Table", "Table MultiSelect")
        and not field.read_only
        and field.fieldname not in UNIT_CREATION_FORBIDDEN_FIELDS
    }
    # Never widen the generic Table allowlist: legal proofs and approvals have
    # their own workflow. New marketing rows cannot carry a child name/parent.
    documents = data.pop("website_documents", [])
    if not isinstance(documents, list) or len(documents) > 100 or any(
        not isinstance(row, dict) or set(row) != {"document_key", "file"}
        or not all(isinstance(v, str) and v.strip() for v in row.values())
        for row in documents
    ):
        frappe.throw(_("Invalid additional listing document."), frappe.ValidationError)
    unknown = sorted(set(data) - allowed)
    if unknown:
        frappe.throw(_("Unit data includes unavailable or system-managed fields: {0}.").format(", ".join(unknown)), frappe.PermissionError)
    doc_data = {key: value for key, value in data.items() if key in allowed}
    if documents:
        doc_data["website_documents"] = documents
    doc_data.update({
        "doctype": "Real Estate Unit",
        "owner_lead": lead_doc.name,
        "inventory_type": "Resale",
        "pricing_method": pricing_method or data.get("pricing_method") or "Owner Price",
    })
    if doc_data["pricing_method"] not in ("Owner Price", "Agent Pricing"):
        frappe.throw(_("Pricing Method must be Owner Price or Agent Pricing."), frappe.ValidationError)
    with unit_mutation_context("owner_intake"):
        unit = frappe.get_doc(doc_data)
        unit.check_permission("create")
        # Compute the actual selling price before routing. The Unit controller
        # runs this same calculation on insert; never trust browser totals.
        from real_estate_crm_customs.real_estate_crm_customs.doctype.real_estate_unit.real_estate_unit import (
            default_listing_purpose, set_dynamic_defaults, set_financial_values,
        )
        unit.listing_purpose = data.get("listing_purpose") or default_listing_purpose(lead_doc.name)
        set_dynamic_defaults(unit)
        set_financial_values(unit)
        for side in _listing_sides(unit):
            unit.set("sale_price_status" if side == "Buy" else "rent_price_status",
                     "Approved" if unit.pricing_method == "Owner Price" and _side_price_present(unit, side) else "Pending")
        unit.listing_status = _initial_listing_status(unit)
        unit.insert()
    # The enclosing action saves its locked Lead once after completing the Unit.
    refresh_unit_interest_counters(unit.name, rollup=False)
    return unit


def initialize_imported_owner_unit(unit):
    """Give normal Desk/API/import inserts the same next step as guided intake."""
    if not unit.get("owner_lead") or not unit.get("listing_status") or getattr(frappe.flags, "in_migrate", False):
        return
    lead = _owner_lead(unit.owner_lead)
    _lock_lead(lead.name)
    if not _open_unit_action(unit.name):
        _create_successor(lead, _automatic_unit_successor(lead, unit))
    reconcile_owner_lead_rollup(lead.name, "Unit intake")


def _apply_call_result(lead_doc, action, payload):
    contact_result = payload.get("contact_result")
    if contact_result not in OWNER_CONTACT_RESULTS:
        frappe.throw(_("Select a valid call result."), frappe.ValidationError)
    if contact_result == "No Answer":
        lead_doc.no_answer_consecutive_count = _as_int(lead_doc.get("no_answer_consecutive_count")) + 1
        lead_doc.no_answer_total_count = _as_int(lead_doc.get("no_answer_total_count")) + 1
    elif contact_result == "Answered":
        lead_doc.no_answer_consecutive_count = 0
    lead_doc.last_call_outcome = contact_result
    lead_doc.last_call_at = now_datetime()
    if action.get("purpose") == "Initial Qualification" and contact_result == "Answered":
        qualification = payload.get("qualification")
        if qualification not in OWNER_QUALIFICATIONS:
            frappe.throw(_("An answered initial Owner call requires Interested or Not Interested."), frappe.ValidationError)
        lead_doc.interest_status = qualification
    elif payload.get("qualification"):
        frappe.throw(_("Owner qualification may only be set by the initial qualification call."), frappe.PermissionError)
    return contact_result


def _as_int(value):
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def _complete_owner_action(lead_doc, action, payload):
    """Apply one Owner action result and return its optional successor specification."""
    unit = _owner_unit(action.unit, lead_doc.name) if action.get("scope_type") == "Unit" else None
    outcome = payload.get("outcome")
    result_note = payload.get("result_note")
    next_action = None

    if action.action_type == "Call":
        outcome = _apply_call_result(lead_doc, action, payload)
        if action.purpose == "Initial Qualification" and outcome == "Answered" and lead_doc.get("interest_status") == "Interested":
            if payload.get("unit_data"):
                unit = _create_owner_unit(lead_doc, payload["unit_data"], payload.get("pricing_method"))
                action.unit = unit.name
                next_action = _automatic_unit_successor(lead_doc, unit, source_action=action.name)
            else:
                next_action = _next_action_payload(payload, fallback={"action_type": "Add Property", "purpose": "Listing Intake"}, required=True)
        elif lead_doc.get("interest_status") == "Not Interested":
            next_action = None
        else:
            next_action = _next_action_payload(payload)

    elif action.action_type == "Meeting":
        if outcome == "Rescheduled":
            frappe.throw(_("Use Reschedule Owner Action and select a future date and time."), frappe.ValidationError)
        if outcome not in {"Completed", "Cancelled"}:
            frappe.throw(_("Select Completed or Cancelled for the Owner meeting result."), frappe.ValidationError)
        if outcome == "Completed":
            next_action = _next_action_payload(payload)

    elif action.action_type == "Add Property":
        if not payload.get("unit_data"):
            frappe.throw(_("Add Property requires the complete Unit data."), frappe.ValidationError)
        unit = _create_owner_unit(lead_doc, payload["unit_data"], payload.get("pricing_method"))
        action.unit = unit.name
        outcome = "Unit Added"
        next_action = _automatic_unit_successor(lead_doc, unit, source_action=action.name)

    elif action.action_type == "Agent Pricing":
        if not unit:
            frappe.throw(_("Agent Pricing requires a Unit."), frappe.ValidationError)
        basis = str(payload.get("pricing_basis") or "").strip()
        if not basis:
            frappe.throw(_("Provide a pricing basis (comparables and recommendation)."), frappe.ValidationError)
        proposed = _parse_object(payload.get("proposed_prices") or {}, _("Proposed prices"))
        sides = _price_payload_sides(unit, proposed)
        for field in ("proposed_over_price", "proposed_monthly_rent", "proposed_daily_rent"):
            unit.set(field, None)
        for side in _listing_sides(unit):
            field = "sale_price_status" if side == "Buy" else "rent_price_status"
            if unit.get(field) == "Proposed":
                unit.set(field, "Pending")
        _apply_unit_fields(unit, proposed, proposal=True)
        for side in sides:
            if side == "Rent" and not any(_positive_price(proposed.get(key)) for key in ("rental_monthly_rate", "rental_daily_rate")):
                frappe.throw(_("Enter a positive proposed rent."), frappe.ValidationError)
            if side == "Buy":
                from real_estate_crm_customs.unit_financials import calculate_unit_financials, UnitFinancialError
                try:
                    quote = calculate_unit_financials(paid=unit.get("paid"), remaining=unit.get("remaining"), over_price=proposed.get("over_price"), over_type=unit.get("over_type"))
                except UnitFinancialError as exc:
                    frappe.throw(_(str(exc)), frappe.ValidationError)
                if not _positive_price(quote.get("total_selling_price")):
                    frappe.throw(_("A sale proposal requires a valid sale calculation."), frappe.ValidationError)
            unit.set("sale_price_status" if side == "Buy" else "rent_price_status", "Proposed")
        unit.pricing_basis = basis
        unit.price_proposed_on = nowdate()
        _set_listing_status(unit, LISTING_LISTED if _repricing_listing_status(unit) == LISTING_LISTED else LISTING_PRICE_PROPOSED, _("Agent price proposal recorded."))
        _save_owner_unit(unit)
        outcome = "Price Proposed"
        next_action = _next_action_payload(payload, fallback={"action_type": "Price Decision", "purpose": "Price Decision", "unit": unit.name}, required=True)

    elif action.action_type == "Price Decision":
        if not unit:
            frappe.throw(_("Price Decision requires a Unit."), frappe.ValidationError)
        collecting = action.purpose == "Collect Owner Price"
        if collecting and not any(not _side_price_approved(unit, side) for side in _listing_sides(unit)):
            frappe.throw(_("This Unit is no longer waiting for the Owner price."), frappe.ValidationError)
        allowed = {"Owner Set Price", "Re-price", "Declined"} if collecting else {"Accepted", "Owner Set Price", "Re-price", "Declined"}
        if outcome not in allowed:
            frappe.throw(_("Select Accepted, Owner Set Price, Re-price, or Declined."), frappe.ValidationError)
        if outcome in {"Accepted", "Owner Set Price"}:
            if outcome == "Accepted":
                proposed = {
                    "over_price": unit.get("proposed_over_price"),
                    "rental_monthly_rate": unit.get("proposed_monthly_rent"),
                    "rental_daily_rate": unit.get("proposed_daily_rent"),
                }
                sides = {side for side in _listing_sides(unit) if unit.get("sale_price_status" if side == "Buy" else "rent_price_status") == "Proposed"}
                if not sides:
                    frappe.throw(_("There is no current applicable price proposal to accept."), frappe.ValidationError)
                proposed = {key: value for key, value in proposed.items() if ("Buy" if key == "over_price" else "Rent") in sides}
                _apply_unit_fields(unit, proposed)
            else:
                owner_prices = _parse_object(payload.get("owner_prices") or {}, _("Owner prices"))
                sides = _price_payload_sides(unit, owner_prices)
                _apply_unit_fields(unit, owner_prices)
            unit.pricing_method = "Owner Price"
            _set_listing_status(unit, LISTING_DOCUMENTS_PENDING, _("Owner price confirmed."))
            from real_estate_crm_customs.real_estate_crm_customs.doctype.real_estate_unit.real_estate_unit import set_financial_values
            if "Buy" in sides:
                set_financial_values(unit)
            _approve_price_sides(unit, sides)
            _save_owner_unit(unit)
            if not _listing_price_present(unit):
                frappe.throw(_("Enter the applicable sale price and/or monthly or daily rent before continuing to documents."), frappe.ValidationError)
            if not _shared_listing_gate_errors(unit):
                _mark_listed(unit, _("Owner confirmed the applicable transaction price; shared proof retained."))
                _save_owner_unit(unit)
                next_action = _automatic_unit_successor(lead_doc, unit, source_action=action.name)
            else:
                next_action = _next_action_payload(payload, fallback={"action_type": "Listing Documents", "purpose": "Documents Collection", "unit": unit.name}, required=True)
        elif outcome == "Re-price":
            _reset_reprice_sides(unit, payload)
            unit.pricing_method = "Agent Pricing"
            _set_listing_status(unit, _repricing_listing_status(unit), _("Owner requested repricing."))
            _save_owner_unit(unit)
            next_action = _next_action_payload(payload, fallback={"action_type": "Agent Pricing", "purpose": "Price Proposal", "unit": unit.name}, required=True)
        else:
            _assert_not_reserved(unit, outcome)
            _set_listing_status(unit, LISTING_WITHDRAWN, _("Owner declined the proposed price."))
            _save_owner_unit(unit)
            next_action = None

    elif action.action_type == "Listing Documents":
        if not unit:
            frappe.throw(_("Listing Documents requires a Unit."), frappe.ValidationError)
        _replace_owner_documents(unit, payload.get("owner_documents"))
        _apply_agreement_fields(unit, payload)
        if payload.get("verify_evidence") in (True, 1, "1"):
            _verify_evidence(unit)
        mark_listed = payload.get("mark_listed") in (True, 1, "1")
        if mark_listed:
            errors = _listing_gate_errors(unit)
            if errors:
                frappe.throw(_("Cannot list this Unit yet: {0}").format("; ".join(str(error) for error in errors)), frappe.ValidationError)
            _mark_listed(unit, _("Owner documents and listing agreement verified."))
            _save_owner_unit(unit)
            next_action = _automatic_unit_successor(lead_doc, unit, source_action=action.name)
            outcome = "Listed"
        else:
            _set_listing_status(unit, LISTING_DOCUMENTS_PENDING, _("Documents updated; listing approval still pending."))
            _save_owner_unit(unit)
            outcome = outcome or "Documents Updated"
            next_action = _next_action_payload(payload)

    else:
        frappe.throw(_("Unsupported Owner workflow action."), frappe.ValidationError)

    return outcome or "Completed", result_note, next_action


def _assert_not_reserved(unit, outcome):
    if unit.get("status") != "Available" or unit.get("closing_interest") or unit.get("sold_interest"):
        frappe.throw(_("Cannot mark this Unit {0} while it is reserved by a buyer closing.").format(outcome), frappe.ValidationError)


def _mark_listed(unit, reason=None):
    _set_listing_status(unit, LISTING_LISTED, reason)
    unit.listed_on = unit.get("listed_on") or nowdate()
    unit.last_verified_on = nowdate()
    unit.next_verification_due = add_to_date(getdate(nowdate()), months=3)
    unit.verification_alert_sent_on = None


def _complete_availability_action(lead_doc, action, payload):
    unit = _owner_unit(action.unit, lead_doc.name)
    outcome = payload.get("outcome")
    note = payload.get("result_note")
    allowed = {"Still Available", "Temporarily Unavailable", "Re-price", "Review Documents", "Withdrawn", "Sold Elsewhere"}
    if outcome not in allowed:
        frappe.throw(_("Select an availability verification result."), frappe.ValidationError)
    _assert_not_reserved(unit, outcome)
    if outcome == "Review Documents":
        _assert_not_reserved(unit, outcome)
        _set_listing_status(unit, LISTING_DOCUMENTS_PENDING, _("Owner documents require review."))
        _save_owner_unit(unit)
        next_action = _automatic_unit_successor(lead_doc, unit, source_action=action.name)
    elif outcome == "Still Available":
        updates = _parse_object(payload.get("updated_prices") or {}, _("Updated prices"))
        _apply_unit_fields(unit, updates)
        if any(value not in (None, "") for value in updates.values()):
            sides = _price_payload_sides(unit, updates)
            if "Buy" in sides:
                from real_estate_crm_customs.real_estate_crm_customs.doctype.real_estate_unit.real_estate_unit import set_financial_values
                set_financial_values(unit)
            _approve_price_sides(unit, sides)
        errors = _listing_gate_errors(unit)
        if errors:
            frappe.throw(_("Choose Review Documents to renew this listing: {0}").format("; ".join(errors)), frappe.ValidationError)
        unit.reentry_hold = 0
        _mark_listed(unit, _("Availability confirmed by Owner."))
        _save_owner_unit(unit)
        next_action = _automatic_unit_successor(lead_doc, unit, source_action=action.name)
    elif outcome == "Temporarily Unavailable":
        next_due = payload.get("next_verification_due")
        if not next_due or getdate(next_due) <= getdate(nowdate()):
            frappe.throw(_("Temporarily Unavailable requires a future verification date."), frappe.ValidationError)
        _set_listing_status(unit, LISTING_OFF_MARKET, _("Temporarily unavailable. {0}").format(note or ""))
        unit.next_verification_due = getdate(next_due)
        unit.verification_alert_sent_on = None
        _save_owner_unit(unit)
        next_action = {"action_type": "Call", "purpose": "Availability Verification", "unit": unit.name, "scheduled_start": unit.next_verification_due}
    elif outcome == "Re-price":
        _reset_reprice_sides(unit, payload)
        unit.pricing_method = "Agent Pricing"
        _set_listing_status(unit, _repricing_listing_status(unit), _("Owner requested repricing during availability verification."))
        _save_owner_unit(unit)
        next_action = {"action_type": "Agent Pricing", "purpose": "Price Proposal", "unit": unit.name, "scheduled_start": now_datetime()}
    else:
        _assert_not_reserved(unit, outcome)
        _set_listing_status(unit, LISTING_WITHDRAWN, _("{0}. {1}").format(outcome, note or ""))
        _save_owner_unit(unit)
        next_action = None
    return outcome, note, next_action


def _automatic_unit_successor(lead_doc, unit, source_action=None):
    status = unit.get("listing_status")
    if unit.get("status") not in (None, "", "Available"):
        return None
    if _as_int(unit.get("reentry_hold")):
        return {"action_type": "Call", "purpose": "Availability Verification", "unit": unit.name, "scheduled_start": now_datetime()}
    if status == LISTING_LISTED:
        if any(unit.get("sale_price_status" if side == "Buy" else "rent_price_status") == "Proposed" for side in _listing_sides(unit)):
            return {"action_type": "Price Decision", "purpose": "Price Decision", "unit": unit.name, "scheduled_start": now_datetime()}
        if any(not _side_price_approved(unit, side) for side in _listing_sides(unit)):
            return {"action_type": "Price Decision", "purpose": "Collect Owner Price", "unit": unit.name, "scheduled_start": now_datetime()}
    mapping = {
        LISTING_PRICING_REQUESTED: (("Price Decision", "Collect Owner Price", now_datetime()) if unit.get("pricing_method") == "Owner Price" else ("Agent Pricing", "Price Proposal", now_datetime())),
        LISTING_PRICE_PROPOSED: ("Price Decision", "Price Decision", now_datetime()),
        LISTING_DOCUMENTS_PENDING: ("Listing Documents", "Documents Collection", now_datetime()),
        LISTING_LISTED: ("Call", "Availability Verification", unit.get("next_verification_due")),
        LISTING_VERIFICATION_DUE: ("Call", "Availability Verification", now_datetime()),
        LISTING_OFF_MARKET: ("Call", "Availability Verification", unit.get("next_verification_due")),
    }
    selected = mapping.get(status)
    if not selected:
        return None
    action_type, purpose, scheduled_start = selected
    return {"action_type": action_type, "purpose": purpose, "unit": unit.name, "scheduled_start": scheduled_start, "source_action": source_action}


def _next_action_payload(payload, fallback=None, required=False):
    data = payload.get("next_action")
    if data is None:
        data = fallback
    if not data:
        if required:
            frappe.throw(_("Select the next Owner workflow action before submitting."), frappe.ValidationError)
        return None
    data = _parse_object(data, _("Next action"))
    if not data.get("action_type") or not data.get("purpose"):
        frappe.throw(_("Next action type and purpose are mandatory."), frappe.ValidationError)
    _assert_action_definition(data["action_type"], data["purpose"])
    return data


def _create_successor(lead_doc, specification, source_action=None):
    if not specification:
        return None
    unit = specification.get("unit")
    starts = specification.get("scheduled_start") or now_datetime()
    return _create_owner_action(
        lead_doc,
        specification["action_type"],
        specification["purpose"],
        scheduled_start=starts,
        unit=unit,
        notes=specification.get("notes"),
        source_action=source_action or specification.get("source_action"),
        allow_existing=False,
    )


def _complete_action_record(action, outcome, result_note, payload, client_request_id=None):
    cancelled_meeting = action.action_type == "Meeting" and outcome == "Cancelled"
    action.workflow_status = "Cancelled" if cancelled_meeting else "Completed"
    action.started_at = action.get("started_at") or now_datetime()
    action.completed_at = now_datetime()
    action.completed_by = frappe.session.user
    action.outcome = outcome
    action.result_note = result_note
    action.result_data = json.dumps(payload)
    action.client_request_id = client_request_id
    action.save(ignore_permissions=True)
    _set_event_state(action, "Cancelled" if cancelled_meeting else "Closed")


def _owner_origin_status(lead_doc):
    for fieldname in ("workflow_origin_status", "previous_status"):
        value = lead_doc.get(fieldname)
        if value in ("New", "Fresh Lead"):
            return value
    return lead_doc.get("status") if lead_doc.get("status") in ("New", "Fresh Lead") else "New"


def reconcile_owner_lead_rollup(lead, action_label="Owner listing workflow rollup"):
    """Derive only an Owner Lead's status from its owned Units and buyer facts."""
    if not frappe.db.exists("CRM Lead", lead):
        return None
    lead_doc = frappe.get_doc("CRM Lead", lead)
    if not is_owner_role(lead_doc.get("party_type")):
        return lead_doc.get("status")
    units = frappe.get_all(
        "Real Estate Unit",
        filters={"owner_lead": lead},
        fields=["name", "status", "sold_interest", "listing_status"],
        limit_page_length=0,
    )
    target = None
    if any(unit.status == "Reserved" for unit in units):
        target = "Closing"
    else:
        names = [unit.name for unit in units if unit.status == "Available" and unit.listing_status not in (LISTING_OFF_MARKET, LISTING_WITHDRAWN)]
        negotiating = False
        if names and frappe.db.exists("DocType", "Lead Interest"):
            negotiating = bool(
                frappe.db.exists(
                    "Lead Interest",
                    {"unit": ["in", names], "is_active": 1, "workflow_status": ["in", list(NEGOTIATING_INTEREST_STATUSES)]},
                )
            )
        if negotiating:
            target = "Negotiating"
        elif any(unit.status == "Available" and unit.listing_status in (LISTING_LISTED, LISTING_VERIFICATION_DUE) for unit in units):
            target = OWNER_LEAD_STATUS_LISTED
        elif any(unit.status == "Available" and unit.listing_status == LISTING_DOCUMENTS_PENDING for unit in units):
            target = OWNER_LEAD_STATUS_DOCUMENTS
        elif any(unit.status == "Available" and unit.listing_status in (LISTING_PRICING_REQUESTED, LISTING_PRICE_PROPOSED) for unit in units):
            target = OWNER_LEAD_STATUS_PRICING
        elif any(unit.status in ("Sold", "Rented") and unit.sold_interest for unit in units):
            target = "Closed Won"
        else:
            target = _owner_origin_status(lead_doc)
    if lead_doc.get("status") != target:
        api = _api()
        api._set_lead_status(lead_doc, target, action_label)
        api._save_workflow_doc(lead_doc)
    return target


def refresh_unit_interest_counters(unit, *, rollup=True):
    """Refresh distinct Buyer-lead counts without making Buyer transitions fragile."""
    if not unit or not frappe.db.exists("DocType", "Lead Interest") or not frappe.db.exists("Real Estate Unit", unit):
        return {"active": 0, "total": 0}
    rows = frappe.db.sql(
        """
        SELECT
            COUNT(DISTINCT li.lead) AS total,
            COUNT(DISTINCT CASE WHEN li.is_active = 1 THEN li.lead END) AS active
        FROM `tabLead Interest` li
        INNER JOIN `tabCRM Lead` lead ON lead.name = li.lead
        WHERE li.unit = %s AND lead.party_type = 'Buyer'
        """,
        (unit,),
        as_dict=True,
    )
    row = rows[0] if rows else {}
    result = {"active": int(row.get("active") or 0), "total": int(row.get("total") or 0)}
    frappe.db.set_value(
        "Real Estate Unit",
        unit,
        {"active_buyer_interest_count": result["active"], "total_buyer_interest_count": result["total"]},
        update_modified=False,
    )
    if rollup:
        owner = frappe.db.get_value("Real Estate Unit", unit, "owner_lead")
        if owner:
            reconcile_owner_lead_rollup(owner, "Buyer interest change on owned Unit")
    return result


def safely_refresh_unit_interest_counters(unit):
    """Never roll back an authoritative Buyer lifecycle operation on an insight failure."""
    if not unit:
        return
    savepoint = "owner_counter_refresh"
    try:
        frappe.db.savepoint(savepoint)
        refresh_unit_interest_counters(unit)
        frappe.db.release_savepoint(savepoint)
    except Exception:
        try:
            frappe.db.rollback(save_point=savepoint)
        except Exception:
            pass
        frappe.log_error(frappe.get_traceback(), "Owner Unit buyer-interest counter refresh failed")


def _owner_action_definitions(lead_doc):
    if lead_doc.get("interest_status") == "Not Interested":
        return []
    if lead_doc.get("interest_status") != "Interested":
        return [{"action_type": "Call", "purpose": "Initial Qualification", "scope_type": "Lead"}]
    return [
        {"action_type": "Add Property", "purpose": "Listing Intake", "scope_type": "Lead"},
        {"action_type": "Call", "purpose": "General Follow-up", "scope_type": "Lead"},
        {"action_type": "Meeting", "purpose": "Explore Meeting", "scope_type": "Lead"},
    ]


def _unit_action_definitions(unit):
    if unit.get("status") != "Available" or unit.get("closing_interest") or unit.get("sold_interest"):
        return []
    listing_status = unit.get("listing_status")
    mapping = {
        LISTING_PRICING_REQUESTED: [
            {"action_type": "Agent Pricing", "purpose": "Price Proposal"},
            {"action_type": "Call", "purpose": "Pricing Follow-up"},
        ],
        LISTING_PRICE_PROPOSED: [
            {"action_type": "Price Decision", "purpose": "Price Decision"},
            {"action_type": "Call", "purpose": "Pricing Follow-up"},
        ],
        LISTING_DOCUMENTS_PENDING: [
            {"action_type": "Listing Documents", "purpose": "Documents Collection"},
            {"action_type": "Call", "purpose": "General Follow-up"},
        ],
        LISTING_LISTED: [{"action_type": "Call", "purpose": "Availability Verification"}],
        LISTING_VERIFICATION_DUE: [{"action_type": "Call", "purpose": "Availability Verification"}],
        LISTING_OFF_MARKET: [{"action_type": "Call", "purpose": "Availability Verification"}],
    }
    if listing_status == LISTING_PRICING_REQUESTED and unit.get("pricing_method") == "Owner Price":
        return [{"action_type": "Price Decision", "purpose": "Collect Owner Price", "scope_type": "Unit", "unit": unit.name}]
    values = mapping.get(listing_status, [])
    if listing_status in (LISTING_LISTED, LISTING_VERIFICATION_DUE):
        if any(not _side_price_approved(unit, side) for side in _listing_sides(unit)):
            values = values + [{"action_type": "Price Decision", "purpose": "Collect Owner Price"}, {"action_type": "Agent Pricing", "purpose": "Price Proposal"}]
        if any(unit.get("sale_price_status" if side == "Buy" else "rent_price_status") == "Proposed" for side in _listing_sides(unit)):
            values = values + [{"action_type": "Price Decision", "purpose": "Price Decision"}]
    return [{**value, "scope_type": "Unit", "unit": unit.name} for value in values]


def _unit_card(unit, lead):
    action = _open_unit_action(unit.name) if unit.get("status") == "Available" and not unit.get("closing_interest") and not unit.get("sold_interest") else None
    if action and not _action_current_for_unit(action, unit):
        action = None
    if action:
        action = _transition_due(action)
    from real_estate_crm_customs.inventory_readiness import inventory_readiness

    return {
        "name": unit.name,
        "fast_selling": unit.get("fast_selling"),
        "readiness": inventory_readiness(unit),
        "side_readiness": {side: inventory_readiness(unit, deal_type=side) for side in _listing_sides(unit)},
        "listing_purpose": unit.get("listing_purpose"),
        "sale_price_status": unit.get("sale_price_status") or "Pending",
        "rent_price_status": unit.get("rent_price_status") or "Pending",
        "reentry_hold": unit.get("reentry_hold"),
        "unit_number": unit.get("unit_number"),
        "delivery_date": unit.get("delivery_date"),
        "delivery_status": unit.get("delivery_status"),
        "delivery_timing_status": unit.get("delivery_timing_status"),
        "sku": unit.get("sku"),
        "project": unit.get("project"),
        "destination": unit.get("destination"),
        "availability_status": unit.get("status"),
        "listing_status": unit.get("listing_status"),
        "pricing_method": unit.get("pricing_method"),
        "total_gross": unit.get("total_gross"),
        "total_selling_price": unit.get("total_selling_price"),
        "rental_monthly_rate": unit.get("rental_monthly_rate"),
        "next_verification_due": unit.get("next_verification_due"),
        "active_buyer_interest_count": unit.get("active_buyer_interest_count") or 0,
        "total_buyer_interest_count": unit.get("total_buyer_interest_count") or 0,
        "current_action": _serialize_action(action),
        "allowed_actions": [] if action else _unit_action_definitions(unit),
        "listing_gate_errors": _listing_gate_errors(unit) if unit.get("listing_status") == LISTING_DOCUMENTS_PENDING else [],
    }


@frappe.whitelist()
def get_owner_workflow_context(lead):
    """Return the guided Owner Lead / owned Unit workflow context."""
    lead_doc = _owner_lead(lead, write=False)
    open_action = _open_lead_action(lead)
    if open_action:
        open_action = _transition_due(open_action)
    units = [
        _owner_unit(name, lead, write=False)
        for name in frappe.get_list("Real Estate Unit", filters={"owner_lead": lead}, pluck="name", order_by="modified desc", limit_page_length=0)
    ]
    return {
        "lead": lead,
        "lead_status": lead_doc.get("status"),
        "qualification": lead_doc.get("interest_status") or "Unknown",
        "current_action": _serialize_action(open_action),
        "allowed_actions": [] if open_action else _owner_action_definitions(lead_doc),
        "units": [_unit_card(unit, lead) for unit in units],
        "won_count": sum(bool(unit.get("sold_interest")) and unit.get("status") in ("Sold", "Rented") for unit in units),
        "market": _market_rules(),
        "call_facts": {
            "no_answer_consecutive_count": _as_int(lead_doc.get("no_answer_consecutive_count")),
            "no_answer_total_count": _as_int(lead_doc.get("no_answer_total_count")),
            "last_call_outcome": lead_doc.get("last_call_outcome"),
            "last_call_at": lead_doc.get("last_call_at"),
        },
    }


@frappe.whitelist()
def create_owner_unit(lead, unit_data, pricing_method=None, client_request_id=None):
    """Create a full Resale Unit for an Owner from the guided Add Property step."""
    lead_doc = _owner_lead(lead)
    _lock_lead(lead)
    if client_request_id:
        previous = frappe.db.get_value(
            "Lead Action Execution",
            {"lead": lead, "client_request_id": client_request_id, "action_type": "Add Property"},
            "unit",
        )
        if previous:
            return {"unit": previous, "context": get_owner_workflow_context(lead), "idempotent": True}
    current = _open_lead_action(lead)
    if current and current.action_type != "Add Property":
        frappe.throw(_("Finish the current Owner action before adding a property."), frappe.ValidationError)
    if lead_doc.get("interest_status") != "Interested":
        frappe.throw(_("Qualify the Owner as Interested before adding a property."), frappe.ValidationError)
    result = submit_owner_action(lead, {
        "action_name": current.name if current else None,
        "action_type": "Add Property", "purpose": "Listing Intake",
        "unit_data": unit_data, "pricing_method": pricing_method,
    }, client_request_id=client_request_id)
    result["unit"] = result["action"]["unit"]
    return result


@frappe.whitelist()
def submit_owner_action(lead, payload, client_request_id=None, expected_modified=None):
    """Atomically record an Owner action and its result, then plan one successor."""
    lead_doc = _owner_lead(lead)
    _lock_lead(lead)
    payload = _parse_object(payload, _("Owner action payload"))
    if client_request_id:
        previous = frappe.get_all(
            "Lead Action Execution",
            filters={"lead": lead, "client_request_id": client_request_id},
            fields=["name", "workflow_status"],
            limit_page_length=1,
        )
        if previous and previous[0].workflow_status in OWNER_ACTION_TERMINAL_STATUSES:
            return {"action": _serialize_action(_action_doc(previous[0].name, lead)), "context": get_owner_workflow_context(lead), "idempotent": True}
    action_name = payload.get("action_name")
    if action_name:
        action = _action_doc(action_name, lead)
        if not _is_owner_action(action):
            frappe.throw(_("This action cannot be completed as an Owner workflow action."), frappe.ValidationError)
        if expected_modified and str(action.modified) != str(expected_modified):
            frappe.throw(_("This action was changed by another user. Reload the Owner lead."), frappe.ValidationError)
        if action.workflow_status not in OWNER_ACTION_OPEN_STATUSES:
            frappe.throw(_("This Owner action cannot accept a result in its current state."), frappe.ValidationError)
    else:
        action_type = payload.get("action_type")
        purpose = payload.get("purpose")
        unit = payload.get("unit")
        if unit:
            _lock_unit(unit)
        _assert_action_definition(action_type, purpose)
        allowed = _unit_action_definitions(_owner_unit(unit, lead)) if unit else _owner_action_definitions(lead_doc)
        if not any(item["action_type"] == action_type and item["purpose"] == purpose for item in allowed):
            frappe.throw(_("This action is not allowed at the current Owner workflow stage."), frappe.PermissionError)
        action = _create_owner_action(lead_doc, action_type, purpose, now_datetime(), unit=unit, notes=payload.get("notes"))
    if action.get("scope_type") == "Unit":
        _lock_unit(action.unit)
        current_unit = _owner_unit(action.unit, lead)
        if not _action_current_for_unit(action, current_unit):
            frappe.throw(_("This Owner action is stale or the Unit is reserved, sold or rented. Reload before proceeding."), frappe.ValidationError)
    if action.get("scope_type") == "Lead" and getattr(_open_lead_action(lead), "name", None) != action.name:
        frappe.throw(_("This is not the current Owner lead action."), frappe.ValidationError)
    if action.get("scope_type") == "Unit" and getattr(_open_unit_action(action.unit), "name", None) != action.name:
        frappe.throw(_("This is not the current Owner Unit action."), frappe.ValidationError)
    action.workflow_status = "In Progress"
    action.started_at = action.get("started_at") or now_datetime()
    action.save(ignore_permissions=True)
    if action.action_type == "Call" and action.purpose == "Availability Verification":
        outcome, result_note, successor_spec = _complete_availability_action(lead_doc, action, payload)
    else:
        outcome, result_note, successor_spec = _complete_owner_action(lead_doc, action, payload)
    _complete_action_record(action, outcome, result_note, payload, client_request_id)
    successor = _create_successor(lead_doc, successor_spec, source_action=action.name)
    if successor:
        action.successor_action = successor.name
        action.save(ignore_permissions=True)
    _api()._add_lead_comment(lead_doc, _("Owner workflow action completed: {0} — {1}.").format(action.action_type, outcome))
    _api()._save_workflow_doc(lead_doc)
    reconcile_owner_lead_rollup(lead, _("Owner action: {0}").format(action.action_type))
    return {"action": _serialize_action(action), "successor_action": _serialize_action(successor), "context": get_owner_workflow_context(lead)}


@frappe.whitelist()
def reschedule_owner_action(lead, action_name, scheduled_start, reason=None, client_request_id=None, expected_modified=None):
    """Close an Owner action as rescheduled and create exactly one replacement."""
    lead_doc = _owner_lead(lead)
    _lock_lead(lead)
    action = _action_doc(action_name, lead)
    if (client_request_id and _is_owner_action(action) and action.workflow_status == "Rescheduled"
            and action.get("client_request_id") == client_request_id and action.get("successor_action")):
        successor = _action_doc(action.successor_action, lead)
        return {"action": _serialize_action(action), "successor_action": _serialize_action(successor), "context": get_owner_workflow_context(lead), "idempotent": True}
    if not _is_owner_action(action) or action.workflow_status not in OWNER_ACTION_OPEN_STATUSES:
        frappe.throw(_("Only an open Owner action can be rescheduled."), frappe.ValidationError)
    if expected_modified and str(action.modified) != str(expected_modified):
        frappe.throw(_("This action was changed by another user. Reload the Owner lead."), frappe.ValidationError)
    _assert_action_definition(action.action_type, action.purpose)
    if action.get("scope_type") == "Unit":
        _lock_unit(action.unit)
        if not _action_current_for_unit(action, _owner_unit(action.unit, lead)):
            frappe.throw(_("This Owner Unit action is no longer applicable."), frappe.ValidationError)
        current = _open_unit_action(action.unit)
    else:
        current = _open_lead_action(lead)
    if getattr(current, "name", None) != action.name:
        frappe.throw(_("This is not the current Owner action. Reload before rescheduling."), frappe.ValidationError)
    if not scheduled_start:
        frappe.throw(_("Select a future date and time to reschedule the Owner action."), frappe.ValidationError)
    try:
        starts = get_datetime(scheduled_start)
    except (TypeError, ValueError, OverflowError):
        frappe.throw(_("Select a valid future date and time to reschedule the Owner action."), frappe.ValidationError)
    if starts <= now_datetime():
        frappe.throw(_("The rescheduled time must be in the future."), frappe.ValidationError)
    action.workflow_status = "Rescheduled"
    action.completed_at = now_datetime()
    action.completed_by = frappe.session.user
    action.outcome = "Rescheduled"
    action.result_note = reason
    action.result_data = json.dumps({"scheduled_start": str(starts), "reason": reason})
    action.client_request_id = client_request_id
    action.save(ignore_permissions=True)
    _set_event_state(action, "Closed")
    successor = _create_owner_action(
        lead_doc,
        action.action_type,
        action.purpose,
        starts,
        unit=action.get("unit"),
        notes=reason,
        source_action=action.name,
        allow_existing=False,
    )
    action.successor_action = successor.name
    action.save(ignore_permissions=True)
    return {"action": _serialize_action(action), "successor_action": _serialize_action(successor), "context": get_owner_workflow_context(lead)}


@frappe.whitelist()
def reactivate_owner_unit(unit, reason):
    """Manager-only restart for a Withdrawn Owner Unit; never reopens a buyer closing."""
    if not _is_manager():
        frappe.throw(_("Only Sales Manager or System Manager can reactivate a withdrawn Owner Unit."), frappe.PermissionError)
    unit_doc = _owner_unit(unit)
    _lock_unit(unit)
    if unit_doc.get("status") in ("Reserved", "Sold", "Rented"):
        frappe.throw(_("A reserved, sold, or rented Unit cannot be reactivated as an Owner listing."), frappe.ValidationError)
    if unit_doc.get("listing_status") != LISTING_WITHDRAWN:
        frappe.throw(_("Only a Withdrawn Owner Unit can be reactivated."), frappe.ValidationError)
    if not str(reason or "").strip():
        frappe.throw(_("Record the reason for reactivating this Unit."), frappe.ValidationError)
    target = LISTING_DOCUMENTS_PENDING if _listing_price_present(unit_doc) else LISTING_PRICING_REQUESTED
    _set_listing_status(unit_doc, target, _("Reactivated by {0}: {1}").format(frappe.session.user, reason))
    _save_owner_unit(unit_doc)
    lead_doc = _owner_lead(unit_doc.owner_lead)
    successor = _create_successor(lead_doc, _automatic_unit_successor(lead_doc, unit_doc))
    reconcile_owner_lead_rollup(lead_doc.name, "Owner Unit reactivated")
    return {"unit": unit_doc.name, "successor_action": _serialize_action(successor), "context": get_owner_workflow_context(lead_doc.name)}


def unit_is_buyer_eligible(unit):
    """Live Owner availability gate; release holds never receive routine grace."""
    if isinstance(unit, str):
        unit = frappe.db.get_value("Real Estate Unit", unit,
            ["owner_lead", "listing_status", "next_verification_due", "status", "closing_interest", "sold_interest", "reentry_hold"], as_dict=True)
    if not unit:
        return False
    if unit.get("status") != "Available" or unit.get("closing_interest") or unit.get("sold_interest") or _as_int(unit.get("reentry_hold")):
        return False
    if not unit.get("owner_lead"):
        return True
    if unit.get("listing_status") not in (LISTING_LISTED, LISTING_VERIFICATION_DUE):
        return False
    due = unit.get("next_verification_due")
    return bool(due and getdate(due) >= add_to_date(getdate(nowdate()), days=-14))


def _repricing_listing_status(unit):
    if _market_rules().get("independent_pricing", True) and not _shared_listing_gate_errors(unit) and any(_side_price_approved(unit, side) for side in _listing_sides(unit)):
        return LISTING_LISTED
    return LISTING_PRICING_REQUESTED


def _reset_reprice_sides(unit, payload):
    sides = set(payload.get("reprice_sides") or _listing_sides(unit))
    if not sides or not sides <= _listing_sides(unit):
        frappe.throw(_("Select applicable transactions to reprice."), frappe.ValidationError)
    for side in sides:
        unit.set("sale_price_status" if side == "Buy" else "rent_price_status", "Pending")
    # Shared verified proof and the other side's approval survive repricing.


def _action_current_for_unit(action, unit):
    return any(item["action_type"] == action.get("action_type") and item["purpose"] == action.get("purpose")
               for item in _unit_action_definitions(unit))


def suspend_owner_actions(unit):
    """Internal reservation hook. Accept the already locked Unit document."""
    if not unit.get("owner_lead"):
        return []
    names = frappe.get_all("Lead Action Execution", filters={"unit": unit.name, "scope_type": "Unit", "workflow_status": ["in", list(OWNER_ACTION_OPEN_STATUSES)]}, pluck="name", limit_page_length=0)
    suspended = []
    for name in names:
        action = _action_doc(name, unit.owner_lead)
        if not _is_owner_action(action):
            continue
        action.workflow_status = "Cancelled"
        action.completed_at = now_datetime()
        action.completed_by = frappe.session.user
        action.outcome = "Cancelled"
        action.result_note = _("Owner action suspended by the exclusive Unit reservation; reconcile on release.")
        action.save(ignore_permissions=True)
        _set_event_state(action, "Closed")
        suspended.append(name)
    return suspended


def resume_owner_actions(unit):
    """Internal cancellation/lease-release hook; never clears a re-entry hold."""
    if not unit.get("owner_lead") or unit.get("status") != "Available":
        return None
    existing = _open_unit_action(unit.name)
    if existing and _action_current_for_unit(existing, unit):
        return existing
    if existing:
        suspend_owner_actions(unit)
    lead = _owner_lead(unit.owner_lead, write=False)
    if _as_int(unit.get("reentry_hold")):
        spec = {"action_type": "Call", "purpose": "Availability Verification", "unit": unit.name, "scheduled_start": now_datetime()}
    else:
        spec = _automatic_unit_successor(lead, unit)
    return _create_successor(lead, spec)


def reconcile_owner_terms_actions(unit):
    """Normal Unit edits invalidate only changed price sides, then reconcile work."""
    if not unit.get("owner_lead") or unit.get("status") != "Available":
        return
    existing = _open_unit_action(unit.name)
    pending_price = any(not _side_price_approved(unit, side) for side in _listing_sides(unit))
    routine_verification = existing and existing.get("action_type") == "Call" and existing.get("purpose") == "Availability Verification"
    if existing and (not _action_current_for_unit(existing, unit) or (routine_verification and pending_price and not _as_int(unit.get("reentry_hold")))):
        suspend_owner_actions(unit)
        existing = None
    if not existing:
        resume_owner_actions(unit)
    reconcile_owner_lead_rollup(unit.owner_lead, "Owner Unit terms changed")


@frappe.whitelist()
def get_unit_insights(unit):
    """Return view and Buyer-interest metrics for the Unit form."""
    from real_estate_crm_customs.inventory_readiness import inventory_readiness
    unit_doc = _owner_unit(unit, write=False)
    refresh_unit_interest_counters(unit_doc.name)
    views = 0
    if frappe.db.exists("DocType", "View Log"):
        views = frappe.db.count("View Log", {"reference_doctype": "Real Estate Unit", "reference_name": unit_doc.name})
    return {
        "unit": unit_doc.name,
        "readiness": inventory_readiness(unit_doc),
        "view_count": views,
        "active_buyer_interest_count": frappe.db.get_value("Real Estate Unit", unit_doc.name, "active_buyer_interest_count") or 0,
        "total_buyer_interest_count": frappe.db.get_value("Real Estate Unit", unit_doc.name, "total_buyer_interest_count") or 0,
        "listing_status": unit_doc.get("listing_status"),
        "next_verification_due": unit_doc.get("next_verification_due"),
    }


@frappe.whitelist()
def log_unit_view(unit):
    """Persist a unique current-user Unit view for CRM portal reads."""
    if not frappe.db.exists("Real Estate Unit", unit):
        frappe.throw(_("Unit {0} was not found.").format(unit), frappe.DoesNotExistError)
    doc = frappe.get_doc("Real Estate Unit", unit)
    if frappe.session.user != "Administrator" and not frappe.has_permission("Real Estate Unit", ptype="read", doc=doc):
        frappe.throw(_("You do not have permission to view this Unit."), frappe.PermissionError)
    doc.add_viewed(unique_views=True)
    return get_unit_insights(unit)


def _ensure_verification_action(unit):
    if unit.get("status") != "Available" or unit.get("listing_status") not in (LISTING_LISTED, LISTING_VERIFICATION_DUE, LISTING_OFF_MARKET):
        return None
    if not unit.get("next_verification_due"):
        return None
    lead_doc = _owner_lead(unit.owner_lead, write=False)
    existing = _open_unit_action(unit.name)
    if existing:
        return existing
    return _create_owner_action(
        lead_doc,
        "Call",
        "Availability Verification",
        scheduled_start=unit.next_verification_due,
        unit=unit.name,
        notes=_("Three-month Owner availability and Unit details validation."),
    )


def run_daily_listing_verification():
    """Move due listings to Verification Due and create one idempotent calendar action."""
    if not frappe.db.exists("DocType", "Real Estate Unit") or not frappe.db.exists("DocType", "Lead Action Execution"):
        return {"due": 0, "actions": 0, "errors": 0}
    due = actions = errors = 0
    units = frappe.get_all(
        "Real Estate Unit",
        filters={"owner_lead": ["is", "set"], "status": "Available", "listing_status": ["in", [LISTING_LISTED, LISTING_VERIFICATION_DUE, LISTING_OFF_MARKET]]},
        pluck="name",
        limit_page_length=0,
    )
    for index, name in enumerate(units):
        savepoint = "owner_verify_{0}".format(index)
        try:
            frappe.db.savepoint(savepoint)
            _lock_unit(name)
            unit = _owner_unit(name, write=False)
            next_due = unit.get("next_verification_due")
            if not next_due:
                frappe.db.release_savepoint(savepoint)
                continue
            if getdate(next_due) <= getdate(nowdate()) and unit.get("listing_status") == LISTING_LISTED:
                with unit_mutation_context("daily_verification"):
                    unit.listing_status = LISTING_VERIFICATION_DUE
                    unit.listing_status_reason = _("Availability verification is due.")
                    unit.save(ignore_permissions=True)
                due += 1
                _api()._add_lead_comment(
                    _owner_lead(unit.owner_lead, write=False),
                    _("Availability verification is due for Unit {0}.").format(unit.name),
                )
            action = _ensure_verification_action(unit)
            if action:
                actions += 1
            if unit.get("listing_status") == LISTING_VERIFICATION_DUE and getdate(next_due) < add_to_date(getdate(nowdate()), days=-7) and not unit.get("verification_alert_sent_on"):
                # A persistent in-document marker makes the escalation idempotent;
                # the comment is visible to managers without silently changing availability.
                with unit_mutation_context("daily_verification"):
                    unit.verification_alert_sent_on = nowdate()
                    unit.save(ignore_permissions=True)
                _api()._add_lead_comment(
                    _owner_lead(unit.owner_lead, write=False),
                    _("Manager attention: Unit {0} availability verification is overdue by more than seven days.").format(unit.name),
                )
            frappe.db.release_savepoint(savepoint)
        except Exception:
            errors += 1
            try:
                frappe.db.rollback(save_point=savepoint)
            except Exception:
                pass
            frappe.log_error(frappe.get_traceback(), "Daily Owner listing verification failed")
    return {"due": due, "actions": actions, "errors": errors}


def reconcile_owner_workflow():
    """Idempotent after-migrate reconciliation: counters, Owner statuses, and due actions."""
    if not frappe.db.exists("DocType", "Real Estate Unit"):
        return {"units": 0, "owners": 0}
    units = frappe.get_all("Real Estate Unit", filters={"owner_lead": ["is", "set"]}, pluck="name", limit_page_length=0)
    owners = set()
    for index, unit in enumerate(units):
        savepoint = "owner_reconcile_{0}".format(index)
        try:
            frappe.db.savepoint(savepoint)
            refresh_unit_interest_counters(unit)
            owner = frappe.db.get_value("Real Estate Unit", unit, "owner_lead")
            if owner:
                owners.add(owner)
            frappe.db.release_savepoint(savepoint)
        except Exception:
            try:
                frappe.db.rollback(save_point=savepoint)
            except Exception:
                pass
            frappe.log_error(frappe.get_traceback(), "Owner workflow reconciliation failed")
    for owner in owners:
        try:
            reconcile_owner_lead_rollup(owner, "Owner workflow reconciliation")
        except Exception:
            frappe.log_error(frappe.get_traceback(), "Owner lead rollup reconciliation failed")
    return {"units": len(units), "owners": len(owners)}
