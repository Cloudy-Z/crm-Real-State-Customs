import re
import hashlib
from decimal import Decimal, InvalidOperation

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import getdate, nowdate

from real_estate_crm_customs.market_policy import market_rules
from real_estate_crm_customs.party_roles import OWNER_ROLE, is_owner_role
from real_estate_crm_customs.requirement_policy import listing_purposes_for_deal  # noqa: F401 (re-export)
from real_estate_crm_customs.unit_financials import UnitFinancialError, calculate_unit_financials
from real_estate_crm_customs.workflow_context import unit_mutation_active


LEGACY_UNIT_TYPE_ABBREVIATIONS = {
    "Villa": "VIL",
    "Chalet": "CHL",
    "Apartment": "APT",
    "Duplex": "DUP",
    "Penthouse": "PEN",
    "Studio": "STD",
    "Townhouse": "TWN",
}
INVENTORY_TYPES = {"Resale", "Primary", "International"}
LISTING_FOR_SALE = "For Sale"
LISTING_FOR_RENT = "For Rent"
LISTING_FOR_SALE_OR_RENT = "For Sale or Rent"
LISTING_PURPOSES = (LISTING_FOR_SALE, LISTING_FOR_RENT, LISTING_FOR_SALE_OR_RENT)
# Owner Intent on the Owner lead -> default Listing Purpose of that Owner's new Units.
OWNER_INTENT_LISTING_PURPOSE = {
    "Sell": LISTING_FOR_SALE,
    "Rent": LISTING_FOR_RENT,
    "Sell or Rent": LISTING_FOR_SALE_OR_RENT,
}


def is_listed_for_sale(listing_purpose):
    return (listing_purpose or LISTING_FOR_SALE) in (LISTING_FOR_SALE, LISTING_FOR_SALE_OR_RENT)


def is_listed_for_rent(listing_purpose):
    return listing_purpose in (LISTING_FOR_RENT, LISTING_FOR_SALE_OR_RENT)


AREA_FIELDS = ("bua", "land_area", "garden_area", "roof_area", "terrace_area")
COUNT_FIELDS = ("bedrooms", "bathrooms", "number_of_floors")
FINANCIAL_INPUT_FIELDS = (
    "paid", "over_price", "remaining", "over_is_gross", "over_type",
    "maintenance_included", "paid_maintenance", "remaining_maintenance",
)
FINANCIAL_OUTPUT_FIELDS = (
    "over_net", "over_gross", "down_payment", "property_tax", "commission",
    "total_price_net", "total_at_contract", "total_selling_price", "total_gross", "total_maintenance",
)
OWNER_PRE_PRICE_LISTING_STATUSES = {"Pricing Requested", "Price Proposed"}
OWNER_WORKFLOW_CONTROLLED_FIELDS = {
    "reentry_hold",
    "sale_price_status",
    "rent_price_status",
    "evidence_verified_on",
    "evidence_verified_by",
    "pricing_method",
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
}


class RealEstateUnit(Document):
    def before_validate(self):
        set_dynamic_defaults(self)
        if self.is_new() or self.has_value_changed("project"):
            set_parent_projections(self)
        if self.is_new() or self.has_value_changed("physical_unit_type"):
            mirror_legacy_unit_type(self)
        sync_unit_category(self)
        set_delivery_status(self)
        validate_financial_mutation(self)
        if self.is_new() or any(self.has_value_changed(fieldname) for fieldname in FINANCIAL_INPUT_FIELDS):
            set_financial_values(self)
        initialize_owner_intake(self)

    def before_insert(self):
        set_dynamic_defaults(self)
        set_parent_projections(self)
        mirror_legacy_unit_type(self)
        set_delivery_status(self)
        set_financial_values(self)
        if not self.sku:
            self.sku = generate_unit_sku(self)

    def after_insert(self):
        from real_estate_crm_customs.inventory_readiness import attach_inventory_evidence
        attach_inventory_evidence(self)
        if self.get("owner_lead") and not unit_mutation_active() and not getattr(frappe.flags, "in_migrate", False):
            from real_estate_crm_customs.owner_workflow import initialize_imported_owner_unit
            initialize_imported_owner_unit(self)

    def on_update(self):
        from real_estate_crm_customs.inventory_readiness import attach_inventory_evidence
        attach_inventory_evidence(self)
        if self.get("website_documents"):
            from real_estate_crm_customs.listing_evidence import attach_extra_evidence
            attach_extra_evidence(self)
        if not unit_mutation_active() and self.get("owner_lead") and _changed(self, "listing_purpose", *(FINANCIAL_INPUT_FIELDS + ("rental_monthly_rate", "rental_daily_rate"))):
            from real_estate_crm_customs.owner_workflow import reconcile_owner_terms_actions
            reconcile_owner_terms_actions(self)

    def validate(self):
        validate_closing_state_mutation(self)
        validate_owner_listing_mutation(self)
        validate_unit(self)
        from real_estate_crm_customs.form_policy import validate_unit_policy
        from real_estate_crm_customs.inventory_readiness import validate_inventory_evidence
        validate_unit_policy(self)
        validate_inventory_evidence(self)
        invalidate_owner_price_approvals(self)
        from real_estate_crm_customs.website_listing import validate_website_listing
        validate_website_listing(self)


def initialize_owner_intake(doc):
    """Ordinary inserts cannot claim listing approval or workflow availability."""
    if not doc.is_new():
        return
    if doc.get("status") not in (None, "", "Available"):
        frappe.throw(_("New Units must start Available; closing is managed by the workflow."), frappe.PermissionError)
    if not doc.get("owner_lead") or unit_mutation_active():
        return
    if getattr(doc, "_owner_intake_initialized", False):
        return
    doc.pricing_method = doc.get("pricing_method") or "Owner Price"
    validate_rental_rates(doc)
    sale_ok = not is_listed_for_sale(doc.get("listing_purpose")) or float(doc.get("total_selling_price") or 0) > 0
    rent_ok = not is_listed_for_rent(doc.get("listing_purpose")) or float(doc.get("rental_monthly_rate") or doc.get("rental_daily_rate") or 0) > 0
    independent = market_rules().get("independent_pricing", True)
    present = (is_listed_for_sale(doc.get("listing_purpose")) and sale_ok) or (is_listed_for_rent(doc.get("listing_purpose")) and rent_ok)
    doc.listing_status = "Documents Pending" if doc.pricing_method == "Owner Price" and (present if independent else sale_ok and rent_ok) else "Pricing Requested"
    # No caller-provided verification or approval evidence on an ordinary insert.
    for fieldname in OWNER_WORKFLOW_CONTROLLED_FIELDS - {"pricing_method", "listing_status"}:
        if doc.get(fieldname):
            frappe.throw(_("Use the guided Owner workflow to set listing approvals or legal evidence."), frappe.PermissionError)
    if is_listed_for_sale(doc.get("listing_purpose")):
        doc.sale_price_status = "Approved" if doc.pricing_method == "Owner Price" and sale_ok else "Pending"
    if is_listed_for_rent(doc.get("listing_purpose")):
        doc.rent_price_status = "Approved" if doc.pricing_method == "Owner Price" and rent_ok else "Pending"
    doc._owner_intake_initialized = True


def set_dynamic_defaults(doc):
    if not doc.status:
        doc.status = "Available"
    if doc.meta.has_field("listing_purpose") and not doc.get("listing_purpose"):
        doc.listing_purpose = default_listing_purpose(doc.get("owner_lead"))
    if not doc.area_uom:
        doc.area_uom = "Sq M"
    # Preserve the legacy audit field without treating it as authoritative.
    if doc.meta.has_field("created_by") and not doc.created_by:
        doc.created_by = frappe.session.user


def default_listing_purpose(owner_lead=None):
    if owner_lead:
        intent = frappe.db.get_value("CRM Lead", owner_lead, "owner_intent") if _lead_has_owner_intent() else None
        return OWNER_INTENT_LISTING_PURPOSE.get(intent, LISTING_FOR_SALE)
    return LISTING_FOR_SALE


def _lead_has_owner_intent():
    try:
        return bool(frappe.get_meta("CRM Lead").has_field("owner_intent"))
    except Exception:
        return False


def set_parent_projections(doc):
    if not doc.project:
        doc.master_compound = None
        previous = doc.get_doc_before_save() if not doc.is_new() else None
        if previous and previous.get("project"):
            doc.developer = None
            if doc.get("destination") == previous.get("destination"):
                doc.destination = None
        return
    compound = frappe.db.get_value(
        "Real Estate Project",
        doc.project,
        ["name", "developer", "destination", "record_type", "parent_compound"],
        as_dict=True,
    )
    if not compound:
        frappe.throw(_("Compound {0} was not found.").format(doc.project), frappe.DoesNotExistError)
    for field in ("developer", "destination"):
        if (doc.get(field) and doc.get(field) != compound.get(field)
                and (doc.is_new() or doc.has_value_changed(field))):
            frappe.throw(_("Unit {0} conflicts with the selected Compound.").format(field), frappe.ValidationError)
    doc.developer = compound.get("developer")
    doc.destination = compound.get("destination")
    if doc.meta.has_field("master_compound"):
        is_phase = compound.get("record_type") == "Phase" and compound.get("parent_compound")
        doc.master_compound = compound.get("parent_compound") if is_phase else compound.get("name")


def sync_unit_category(doc):
    """Unit Category only narrows the Unit Type choice; the saved value follows the Unit Type."""
    if not doc.meta.has_field("unit_category") or not doc.get("physical_unit_type"):
        return
    category = frappe.db.get_value("Real Estate Unit Type", doc.physical_unit_type, "unit_category")
    if category:
        doc.unit_category = category


def mirror_legacy_unit_type(doc):
    if doc.get("physical_unit_type"):
        doc.unit_type = doc.physical_unit_type
    elif doc.get("unit_type") and frappe.db.exists("Real Estate Unit Type", doc.unit_type):
        doc.physical_unit_type = doc.unit_type


def set_delivery_status(doc):
    from real_estate_crm_customs.delivery_policy import (
        DeliveryError, normalize_document_delivery, delivery_state, handover_mode, exact_date,
    )
    try:
        normalize_document_delivery(doc)
        confirmed = doc.get("handover_confirmed") in (1, True, "1")
        previous = doc.get_doc_before_save() if not doc.is_new() else None
        changed = confirmed if not previous else any(
            str(doc.get(field) or "") != str(previous.get(field) or "")
            for field in ("handover_confirmed", "handover_confirmed_on")
        )
        if changed and not getattr(frappe.flags, "in_migrate", False):
            if not set(frappe.get_roles()).intersection({"System Manager", "Sales Manager"}):
                frappe.throw(_("Only a manager may confirm actual handover."), frappe.PermissionError)
            if confirmed:
                signed = exact_date(doc.get("handover_confirmed_on") or nowdate(), "Handover confirmation date")
                if not signed or signed > nowdate():
                    frappe.throw(_("Actual handover requires a valid non-future full date."), frappe.ValidationError)
                doc.handover_confirmed_on = signed
                doc.handover_confirmed_by = frappe.session.user
            else:
                doc.handover_confirmed_on = None
                doc.handover_confirmed_by = None
        elif previous:
            doc.handover_confirmed_by = previous.get("handover_confirmed_by")
            if not confirmed:
                doc.handover_confirmed_on = None
        if not previous and not confirmed:
            doc.handover_confirmed_by = None
            if doc.get("handover_confirmed_on"):
                frappe.throw(_("Confirm actual handover before recording its date."), frappe.ValidationError)
        if previous:
            doc.delivery_legacy_ready = previous.get("delivery_legacy_ready")
        elif not getattr(frappe.flags, "in_migrate", False):
            doc.delivery_legacy_ready = 0
        state = delivery_state(doc.get("delivery_date"), nowdate(), confirmed,
                               handover_mode(), doc.get("delivery_legacy_ready") in (1, True, "1"))
        for field, value in state.items():
            setattr(doc, field, value)
    except DeliveryError as exc:
        frappe.throw(str(exc), frappe.ValidationError)


def set_financial_values(doc):
    # Frappe Currency columns can materialize an absent amount as zero. Presence
    # must be explicit; neither those zeros nor a legacy price establish a quote.
    sale_inputs = {field: doc.get(field) for field in ("paid", "over_price", "remaining")}
    supplied = any(value not in (None, "", 0, "0", "0.0", "0.00") for value in sale_inputs.values())
    if not supplied:
        sale_inputs = dict.fromkeys(sale_inputs)
    over_type = doc.get("over_type")
    # Historical clients still submit the Check; an explicit change must work
    # even when a previous save has populated the newer Select.
    if not doc.is_new() and doc.has_value_changed("over_is_gross") and not doc.has_value_changed("over_type"):
        over_type = "Gross" if doc.get("over_is_gross") in (1, "1", True) else "Net"
    try:
        values = calculate_unit_financials(
            **sale_inputs,
            over_is_gross=doc.get("over_is_gross"),
            over_type=over_type,
            maintenance_included=doc.get("maintenance_included"),
            paid_maintenance=doc.get("paid_maintenance"),
            remaining_maintenance=doc.get("remaining_maintenance"),
            precision=2,
        )
    except UnitFinancialError as exc:
        frappe.throw(_(str(exc)), frappe.ValidationError)
    if not any((values.get(field) or 0) > 0 for field in ("paid", "over_price", "remaining")):
        for field in FINANCIAL_OUTPUT_FIELDS:
            if field != "total_maintenance":
                values[field] = None
    doc.over_type = over_type or ("Gross" if doc.get("over_is_gross") in (1, "1", True) else "Net")
    doc.over_is_gross = int(doc.over_type == "Gross")
    doc.sale_price_set = int(values["total_selling_price"] is not None)
    for fieldname, value in values.items():
        doc.set(fieldname, float(value) if value is not None else None)


def validate_financial_mutation(doc):
    if doc.is_new():
        return
    previous = doc.get_doc_before_save()
    financial_changed = _changed(doc, *(FINANCIAL_INPUT_FIELDS + FINANCIAL_OUTPUT_FIELDS + ("sale_price_set",)))
    if previous and (previous.get("status") in ("Sold", "Rented") or previous.get("sold_interest")) and financial_changed:
        frappe.throw(_("Historical closed Unit financials cannot be rewritten."), frappe.PermissionError)
    if previous and (previous.get("status") == "Reserved" or previous.get("closing_interest")) and financial_changed:
        frappe.throw(_("Reserved Unit sale terms cannot be rewritten."), frappe.PermissionError)
    if not _changed(doc, *FINANCIAL_INPUT_FIELDS) and _changed(doc, *(FINANCIAL_OUTPUT_FIELDS + ("sale_price_set",))):
        frappe.throw(_("Financial totals are calculated from the financial inputs."), frappe.PermissionError)


def validate_unit(doc):
    validate_empty_land(doc)
    validate_new_unit_completeness(doc)
    validate_owner_immutability(doc)
    if not doc.is_new() and doc.has_value_changed("sku"):
        frappe.throw(_("Issued Unit SKUs cannot be changed."), frappe.PermissionError)
    if doc.is_new() or _changed(doc, "project", "destination", "developer", "physical_unit_type"):
        validate_unit_location(doc)
    if doc.is_new() or _changed(doc, "inventory_type", "paid"):
        validate_inventory_type(doc)
    if doc.is_new() or _changed(doc, "inventory_type", "owner_lead"):
        validate_owner_lead(doc)
    if doc.is_new() or _changed(
        doc,
        "inventory_type",
        "listing_purpose",
        "paid",
        "over_price",
        "remaining",
        "rental_monthly_rate",
        "rental_daily_rate",
    ):
        validate_listing_purpose(doc)
    if doc.is_new() or _changed(doc, "project", "destination", "unit_number", "unit_identity_key"):
        validate_unit_number(doc)
    if doc.is_new() or _changed(doc, "project", "physical_unit_type"):
        validate_physical_unit_type(doc)
    if doc.is_new() or _changed(doc, *(AREA_FIELDS + COUNT_FIELDS + ("maintenance",))):
        validate_non_negative_details(doc)
    if doc.is_new() or _changed(
        doc,
        "inventory_type",
        "listing_purpose",
        "rental_monthly_rate",
        "rental_daily_rate",
    ):
        validate_rental_rates(doc)


def validate_owner_immutability(doc):
    if doc.is_new() or not doc.has_value_changed("owner_lead"):
        return
    previous = doc.get_doc_before_save()
    if previous and previous.get("owner_lead"):
        frappe.throw(_("An assigned Unit Owner cannot be changed or cleared."), frappe.PermissionError)


def validate_unit_location(doc):
    if not doc.get("project"):
        allowed = frappe.db.get_value("Real Estate Unit Type", doc.get("physical_unit_type"), "can_exist_outside_compound")
        if allowed not in (1, "1", True):
            frappe.throw(_("This Unit Type requires a Compound."), frappe.ValidationError)
        if not doc.get("destination"):
            frappe.throw(_("Standalone Units require an explicit Destination."), frappe.ValidationError)
    elif not doc.get("destination") or not doc.get("developer"):
        frappe.throw(_("The selected Compound must have a Destination and Developer."), frappe.ValidationError)
    else:
        project = frappe.db.get_value("Real Estate Project", doc.project, ["developer", "destination"], as_dict=True)
        if not project or any(project.get(key) != doc.get(key) for key in ("developer", "destination")):
            frappe.throw(_("Unit Developer and Destination must match the selected Compound."), frappe.ValidationError)
    if doc.get("destination") and not frappe.db.exists("Real Estate Destination", doc.destination):
        frappe.throw(_("Destination was not found."), frappe.DoesNotExistError)


def validate_closing_state_mutation(doc):
    """Closing reservation and sale links are controlled by the workflow service.

    Unit creation remains unaffected. Existing ordinary edits cannot turn a
    Unit Reserved/Sold or rewrite the Interest which owns that reservation.
    """
    if doc.is_new() or unit_mutation_active():
        return
    changed = _changed(doc, "status", "closing_interest", "sold_interest")
    if changed:
        frappe.throw(
            _("Unit availability and closing links are managed only by the contract-closing workflow."),
            frappe.PermissionError,
        )


def _owner_evidence_snapshot(doc):
    """Compare persisted child values, not Python object identities (v16).

    Frappe stamps modified/modified_by on every save, even for untouched
    children. Keep row names/order, parent, all proof fields and custom columns.
    """
    result = []
    for row in doc.get("owner_documents") or []:
        values = row.get_valid_dict(convert_dates_to_str=True, ignore_virtual=True)
        result.append({key: value for key, value in values.items() if key not in ("modified", "modified_by")})
    return result


def validate_owner_listing_mutation(doc):
    """Owner listing state is changed only by the Owner workflow service.

    DocType read-only properties protect the portal, but Data Import and direct
    API saves are server requests.  This guard keeps those paths from marking
    an incomplete Unit as Listed or overwriting evidence/audit projections.
    """
    if doc.is_new() or unit_mutation_active():
        return
    changed = {fieldname for fieldname in OWNER_WORKFLOW_CONTROLLED_FIELDS if doc.has_value_changed(fieldname)}
    previous = doc.get_doc_before_save()
    if previous and "owner_documents" in changed and _owner_evidence_snapshot(previous) == _owner_evidence_snapshot(doc):
        changed.remove("owner_documents")
    # An immediate save on the same ORM instance after insert still has None
    # for blank numeric projections that v16 persisted as zero. Keep that zero;
    # never accept changes to a nonzero commission or proposal.
    for key in ("listing_commission_percent", "proposed_over_price", "proposed_daily_rent", "proposed_monthly_rent"):
        if previous and key in changed and previous.get(key) == 0 and doc.get(key) is None:
            doc.set(key, previous.get(key))
            changed.remove(key)
    if changed:
        labels = ", ".join(doc.meta.get_label(fieldname) for fieldname in sorted(changed))
        frappe.throw(
            _("Owner listing workflow fields can only be changed through the guided Owner workflow: {0}.").format(labels),
            frappe.PermissionError,
        )


def _changed(doc, *fieldnames):
    return any(doc.has_value_changed(fieldname) for fieldname in fieldnames)


def is_confirmed_empty_land(doc):
    """A Unit declaration and its live type applicability are both necessary."""
    if doc.get("is_empty_land") not in (1, "1", True) or not doc.get("physical_unit_type"):
        return False
    return frappe.db.get_value(
        "Real Estate Unit Type", doc.get("physical_unit_type"), "is_land"
    ) in (1, "1", True)


def validate_empty_land(doc):
    """Validate explicit confirmation on insert/update; never infer or erase facts."""
    if doc.get("is_empty_land") not in (None, "", 0, "0", False, 1, "1", True):
        frappe.throw(_("Confirmed Empty Land must be a checkbox value."), frappe.ValidationError)
    if doc.get("is_empty_land") not in (1, "1", True):
        return
    if not is_confirmed_empty_land(doc):
        frappe.throw(_("Confirmed Empty Land is allowed only for a land Unit Type."), frappe.ValidationError)
    for fieldname in ("bua", "bedrooms", "bathrooms", "floor", "number_of_floors",
                      "has_nanny_room", "has_driver_room", "has_storage_room"):
        value = doc.get(fieldname)
        if value in (None, ""):
            continue
        try:
            number = Decimal(int(value)) if isinstance(value, bool) else Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            frappe.throw(_("{0} must be a valid number.").format(doc.meta.get_label(fieldname)), frappe.ValidationError)
        if not number.is_finite():
            frappe.throw(_("{0} must be finite.").format(doc.meta.get_label(fieldname)), frappe.ValidationError)
        if number > 0:
            frappe.throw(_("Confirmed empty land cannot have a positive {0}.").format(doc.meta.get_label(fieldname)), frappe.ValidationError)


def validate_new_unit_completeness(doc):
    if not doc.is_new():
        return
    missing = [
        label
        for fieldname, label in (
            ("physical_unit_type", _("Unit Type")),
            ("finishing_type", _("Finishing Type")),
            ("delivery_date", _("Delivery Date")),
        )
        if not doc.get(fieldname) and not (fieldname == "finishing_type" and is_confirmed_empty_land(doc))
    ]
    if missing:
        frappe.throw(_("Complete the mandatory Unit fields: {0}.").format(", ".join(missing)))


def validate_inventory_type(doc):
    if doc.inventory_type not in INVENTORY_TYPES:
        frappe.throw(_("Inventory Type must be Resale, Primary, or International. For rentals, use Resale with Listing Purpose For Rent."))


def validate_owner_lead(doc):
    if doc.inventory_type == "Resale" and not doc.owner_lead:
        frappe.throw(_("A Resale unit requires an Owner Lead."), frappe.ValidationError)
    if doc.inventory_type == "Primary" and doc.owner_lead:
        frappe.throw(_("A Primary unit cannot have an Owner Lead."), frappe.ValidationError)
    if not doc.owner_lead:
        return
    party_type = frappe.db.get_value("CRM Lead", doc.owner_lead, "party_type")
    if not party_type:
        frappe.throw(_("Owner Lead {0} was not found.").format(doc.owner_lead), frappe.DoesNotExistError)
    if not is_owner_role(party_type):
        frappe.throw(
            _("Unit owners must be Owner leads. {0} is marked as {1}.").format(
                doc.owner_lead,
                party_type,
            ),
            frappe.ValidationError,
        )


def validate_unit_number(doc):
    if not str(doc.get("unit_number") or "").strip():
        frappe.throw(_("Unit Number is mandatory."), frappe.ValidationError)
    doc.unit_number = str(doc.unit_number).strip()
    scope_type = "Real Estate Project" if doc.get("project") else "Real Estate Destination"
    scope = doc.get("project") or doc.get("destination")
    if not scope:
        frappe.throw(_("Select a Compound or a standalone Destination before assigning a Unit Number."))
    # Serialize the legacy duplicate lookup too, until every historical identity
    # has been reviewed/backfilled. The unique hash also protects new writes.
    table = "tabReal Estate Project" if doc.get("project") else "tabReal Estate Destination"
    frappe.db.sql(f"select name from `{table}` where name = %s for update", (scope,))
    filters = {"project": doc.project, "unit_number": doc.unit_number} if doc.get("project") else {
        "project": ["is", "not set"], "destination": doc.destination, "unit_number": doc.unit_number,
    }
    duplicate = frappe.db.get_value("Real Estate Unit", filters, "name")
    if duplicate and duplicate != doc.name:
        frappe.throw(
            _("Unit Number {0} already exists in {1} {2}.").format(doc.unit_number, scope_type, scope),
            frappe.ValidationError,
        )
    identity = "\x1f".join((scope_type, scope, doc.unit_number.casefold()))
    doc.unit_identity_key = hashlib.sha256(identity.encode("utf-8")).hexdigest()


def validate_physical_unit_type(doc):
    if not doc.physical_unit_type:
        if doc.is_new():
            frappe.throw(_("Unit Type is mandatory."), frappe.ValidationError)
        return
    if not frappe.db.exists("Real Estate Unit Type", doc.physical_unit_type):
        frappe.throw(_("Unit Type {0} was not found.").format(doc.physical_unit_type), frappe.DoesNotExistError)
    is_active = frappe.db.get_value("Real Estate Unit Type", doc.physical_unit_type, "is_active")
    if not is_active and (doc.is_new() or doc.has_value_changed("physical_unit_type")):
        frappe.throw(_("Select an active Unit Type."), frappe.ValidationError)
    allowed = _allowed_unit_types(doc.project) if doc.get("project") else []
    master = doc.get("master_compound")
    if not allowed and master and master != doc.project:
        # A Phase without its own list follows its Parent Compound's Unit Types.
        allowed = _allowed_unit_types(master)
    if allowed and doc.physical_unit_type not in allowed:
        frappe.throw(
            _("Unit Type {0} is not enabled for Compound {1}.").format(
                doc.physical_unit_type,
                doc.project,
            ),
            frappe.ValidationError,
        )


def _allowed_unit_types(project):
    return frappe.get_all(
        "Real Estate Compound Unit Type",
        filters={"parent": project, "parenttype": "Real Estate Project", "is_available": 1},
        pluck="unit_type",
    )


def validate_non_negative_details(doc):
    from decimal import Decimal, InvalidOperation

    for fieldname in AREA_FIELDS + COUNT_FIELDS + ("maintenance",):
        value = doc.get(fieldname)
        if value in (None, ""):
            continue
        try:
            number = Decimal(str(value))
        except (InvalidOperation, TypeError, ValueError):
            frappe.throw(_("{0} must be a valid number.").format(doc.meta.get_label(fieldname)))
        if not number.is_finite():
            frappe.throw(_("{0} must be finite.").format(doc.meta.get_label(fieldname)))
        if number < 0:
            frappe.throw(_("{0} cannot be negative.").format(doc.meta.get_label(fieldname)))
        if fieldname in COUNT_FIELDS and number != number.to_integral_value():
            frappe.throw(_("{0} must be a whole number.").format(doc.meta.get_label(fieldname)))


def validate_listing_purpose(doc):
    purpose = doc.get("listing_purpose") or LISTING_FOR_SALE
    if purpose not in LISTING_PURPOSES:
        frappe.throw(
            _("Listing Purpose must be For Sale, For Rent, or For Sale or Rent."),
            frappe.ValidationError,
        )
    previous = doc.get_doc_before_save() if not doc.is_new() else None
    if is_listed_for_rent(purpose) and not market_rules().get("resale_rent", True) and (not previous or not is_listed_for_rent(previous.get("listing_purpose"))):
        frappe.throw(_("Market policy does not permit newly adding rent to this Unit."), frappe.ValidationError)
    if previous and (previous.get("status") != "Available" or previous.get("sold_interest") or previous.get("closing_interest")) and doc.has_value_changed("listing_purpose"):
        frappe.throw(_("Purpose cannot change on reserved, sold or occupied Units."), frappe.PermissionError)
    if is_listed_for_rent(purpose) and (doc.inventory_type != "Resale" or not doc.get("owner_lead")):
        frappe.throw(
            _("Only Resale units owned by an Owner lead can be listed for rent."),
            frappe.ValidationError,
        )
    # Saving is deliberately independent of asking-price/readiness approval.


def validate_rental_rates(doc):
    from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

    rates = []
    for fieldname in ("rental_monthly_rate", "rental_daily_rate"):
        value = doc.get(fieldname)
        try:
            number = Decimal(str(value)) if value not in (None, "") else Decimal(0)
        except (InvalidOperation, ValueError, TypeError):
            frappe.throw(_("Rent amounts must be valid numbers."), frappe.ValidationError)
        if not number.is_finite() or number < 0:
            frappe.throw(_("Rent amounts must be finite and cannot be negative."), frappe.ValidationError)
        try:
            number = number.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        except InvalidOperation:
            frappe.throw(_("Rent amounts are out of range."), frappe.ValidationError)
        if value not in (None, ""):
            doc.set(fieldname, float(number))
        rates.append(number)
    monthly, daily = rates
    # Historical rental figures survive purpose changes; they grant no eligibility.
    previous = doc.get_doc_before_save() if not doc.is_new() else None
    if previous and (previous.get("status") in ("Sold", "Rented") or previous.get("sold_interest")) and _changed(doc, "rental_monthly_rate", "rental_daily_rate"):
        frappe.throw(_("Historical closed Unit rent cannot be rewritten."), frappe.PermissionError)
    if previous and (previous.get("status") == "Reserved" or previous.get("closing_interest")) and _changed(doc, "rental_monthly_rate", "rental_daily_rate"):
        frappe.throw(_("Reserved Unit rent cannot be rewritten."), frappe.PermissionError)


def invalidate_owner_price_approvals(doc):
    if doc.is_new() or unit_mutation_active() or not doc.get("owner_lead"):
        return
    previous = doc.get_doc_before_save()
    if not previous:
        return
    if _changed(doc, *FINANCIAL_INPUT_FIELDS) or (doc.has_value_changed("listing_purpose") and is_listed_for_sale(doc.get("listing_purpose")) != is_listed_for_sale(previous.get("listing_purpose"))):
        doc.sale_price_status = "Pending"
    if _changed(doc, "rental_monthly_rate", "rental_daily_rate") or (doc.has_value_changed("listing_purpose") and is_listed_for_rent(doc.get("listing_purpose")) != is_listed_for_rent(previous.get("listing_purpose"))):
        doc.rent_price_status = "Pending"
    if not any((is_listed_for_sale(doc.get("listing_purpose")) and doc.get("sale_price_status") == "Approved", is_listed_for_rent(doc.get("listing_purpose")) and doc.get("rent_price_status") == "Approved")) and _changed(doc, "listing_purpose", *(FINANCIAL_INPUT_FIELDS + ("rental_monthly_rate", "rental_daily_rate"))):
        doc.listing_status = "Pricing Requested"
        doc.pricing_method = "Owner Price"


def generate_unit_sku(doc):
    if not doc.project:
        # Reserved immutable standalone namespace; no mutable place/type name.
        return f"STND-{get_next_sku_serial('STND'):08d}"
    if not doc.physical_unit_type:
        frappe.throw(_("Unit Type is required before generating the unit SKU."))

    project_name = frappe.db.get_value("Real Estate Project", doc.project, "project_name") or doc.project
    project_code = abbreviate_project_name(project_name)
    abbreviation = frappe.db.get_value("Real Estate Unit Type", doc.physical_unit_type, "abbreviation")
    unit_code = (abbreviation or LEGACY_UNIT_TYPE_ABBREVIATIONS.get(doc.physical_unit_type) or abbreviate_project_name(doc.physical_unit_type, max_length=3)).upper()[:3]
    floor_code = format_floor(doc.floor)
    prefix = f"{project_code}-{unit_code}-{floor_code}"
    serial = get_next_sku_serial(prefix)
    return f"{prefix}-{serial:04d}"


def abbreviate_project_name(value, max_length=4):
    cleaned_words = re.findall(r"[A-Za-z0-9]+", value or "")
    if not cleaned_words:
        return "UNIT"[:max_length]
    if len(cleaned_words) == 1:
        return cleaned_words[0][:max_length].upper().ljust(min(max_length, 4), "X")[:max_length]
    return "".join(word[0] for word in cleaned_words)[:max_length].upper()


def format_floor(floor):
    if floor is None or floor == "":
        return "FL00"
    try:
        return f"FL{int(floor):02d}"
    except (TypeError, ValueError):
        return "FL00"


def get_next_sku_serial(prefix):
    from frappe.model.naming import getseries

    # Frappe's Series row is locked for the transaction, unlike a MAX+1 query.
    # Seed above issued legacy SKUs while holding that same row lock. A bounded
    # collision check handles previously issued/manual identifiers safely.
    key = prefix + "-"
    serial = int(getseries(key, 8 if prefix == "STND" else 4))
    existing = frappe.db.sql(
        """
        select sku
        from `tabReal Estate Unit`
        where sku like %s
        order by sku desc
        limit 1
        """,
        (f"{prefix}-%",),
    )
    match = re.search(r"-(\d+)$", existing[0][0] or "") if existing else None
    if match and int(match.group(1)) >= serial:
        serial = int(match.group(1)) + 1
        frappe.db.sql("update `tabSeries` set current = %s where name = %s", (serial, key))
    width = 8 if prefix == "STND" else 4
    for _attempt in range(5):
        if not frappe.db.exists("Real Estate Unit", {"sku": f"{prefix}-{serial:0{width}d}"}):
            return serial
        serial = int(getseries(key, width))
    frappe.throw(_("Unable to reserve a unique Unit SKU. Please retry."), frappe.ValidationError)


def refresh_delivery_statuses():
    """Use site date and current policy; never infer actual confirmation."""
    from real_estate_crm_customs.delivery_policy import delivery_state, handover_mode, DeliveryError
    if not frappe.db.exists("DocType", "Real Estate Unit"):
        return
    mode, cursor = handover_mode(), ""
    while True:
        rows = frappe.get_all("Real Estate Unit", filters={"name": [">", cursor]},
            fields=["name", "delivery_date", "handover_confirmed", "delivery_legacy_ready"],
            order_by="name asc", limit_page_length=500)
        if not rows:
            break
        for row in rows:
            try:
                values = delivery_state(row.get("delivery_date"), nowdate(),
                    row.get("handover_confirmed") in (1, True, "1"), mode,
                    row.get("delivery_legacy_ready") in (1, True, "1"))
                frappe.db.set_value("Real Estate Unit", row.name, values, update_modified=False)
            except DeliveryError:
                frappe.log_error(title="Delivery month review", message=f"Invalid delivery on Unit {row.name}")
        cursor = rows[-1].name


def before_insert_generate_sku(doc, method=None):
    """Compatibility doc-event wrapper; controller validation remains authoritative."""
    set_dynamic_defaults(doc)
    set_parent_projections(doc)
    mirror_legacy_unit_type(doc)
    set_delivery_status(doc)
    set_financial_values(doc)
    if not doc.sku:
        doc.sku = generate_unit_sku(doc)


def validate_resale_owner(doc, method=None):
    """Compatibility doc-event wrapper for sites that still have hooks metadata cached."""
    validate_unit(doc)
