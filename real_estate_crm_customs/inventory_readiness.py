"""Internal inventory readiness; never a publication/feed or save approval.

Checks are deliberately live (site date, current File rows and Owner workflow).
Legacy blank Owner lifecycle and unconfirmed room counts fail commercial checks.
Unknown installments and missing media affect only private packet completeness.
The read API returns reasons only; it never serializes private evidence URLs.
Evidence uses private /private/files identifiers and File.get_content, including
providers that preserve that API. Other remote/public URLs are not accepted.
"""

from decimal import Decimal, InvalidOperation
from datetime import timedelta
from pathlib import PurePosixPath
from io import BytesIO
import zipfile

import frappe
from frappe import _
from frappe.utils import getdate, nowdate
from real_estate_crm_customs.delivery_policy import delivery_month, handover_mode, DeliveryError
from real_estate_crm_customs.listing_policy import applicable_documents, get_policy
from real_estate_crm_customs.readiness_batch import active_batch

UNIT = "Real Estate Unit"
EVIDENCE_FIELDS = ("unit_layout", "payment_sheet", "unit_photo", "building_design")
FILE_FIELDS = ["name", "file_url", "is_private", "owner", "attached_to_doctype", "attached_to_name", "attached_to_field"]
LAYOUT_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
PHOTO_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp"}
SHEET_EXTENSIONS = LAYOUT_EXTENSIONS | {".xlsx", ".xls", ".csv"}


def _positive(value):
    try:
        number = Decimal(str(value))
        return number.is_finite() and number > 0
    except (InvalidOperation, TypeError, ValueError):
        return False


def _checked(value):
    return value in (1, "1", True)


def _valid_file_content(content, suffix):
    """Reject mislabeled legal/text files and broken marketing uploads."""
    try:
        if isinstance(content, str):
            content = content.encode("utf-8")
        if not isinstance(content, bytes) or not content or len(content) > 25 * 1024 * 1024:
            return False
        if suffix in PHOTO_EXTENSIONS:
            from PIL import Image
            with Image.open(BytesIO(content)) as image:
                if image.format not in {"JPEG", "PNG", "WEBP"}:
                    return False
                image.verify()
            return True
        header = content[:4096]
        if suffix == ".pdf":
            return header.startswith(b"%PDF-")
        if suffix == ".xlsx":
            with zipfile.ZipFile(BytesIO(content)) as workbook:
                return "xl/workbook.xml" in workbook.namelist()
        if suffix == ".xls":
            return header.startswith(bytes.fromhex("D0CF11E0A1B11AE1"))
        if suffix == ".csv":
            text = header.decode("utf-8-sig")
            return bool(text.strip()) and "\x00" not in text and not text.lstrip().startswith(("<", "%PDF-"))
    except (OSError, ValueError, SyntaxError, UnicodeError, zipfile.BadZipFile, ImportError):
        return False
    return False


def _file_row(unit, fieldname, allow_staged=False):
    """Return only a real, private File associated with this exact evidence field.

    On save only, an unbound private upload owned by the current user can be
    staged. It is claimed transactionally after insert/update. Reads never use
    this exception and files bound to another Unit/field are never reassigned.
    """
    url = unit.get(fieldname)
    if not isinstance(url, str) or not url.startswith("/private/files/"):
        return None
    if any(row.get("file") == url for row in (unit.get("owner_documents") or [])) or unit.get("listing_agreement_file") == url:
        return None
    if any(row.get("file") == url for row in (unit.get("website_documents") or [])):
        return None
    if any(unit.get(other) == url for other in EVIDENCE_FIELDS if other != fieldname):
        return None
    suffix = PurePosixPath(url).suffix.lower()
    allowed = PHOTO_EXTENSIONS if fieldname == "unit_photo" else SHEET_EXTENSIONS if fieldname == "payment_sheet" else LAYOUT_EXTENSIONS
    if suffix not in allowed:
        return None
    # URL duplication (including legal evidence aliases) must fail closed.
    batch = None if allow_staged else active_batch()
    rows = (batch.files.get(url, ()) if batch is not None else
            frappe.get_all("File", filters={"file_url": url}, fields=FILE_FIELDS, limit_page_length=2))
    if len(rows) != 1:
        return None
    row = rows[0]
    if row.get("file_url") != url or not _checked(row.get("is_private")):
        return None
    bound = (unit.get("name") and row.get("attached_to_doctype") == UNIT
             and row.get("attached_to_name") == unit.get("name") and row.get("attached_to_field") == fieldname)
    unbound = not any(row.get(key) for key in ("attached_to_doctype", "attached_to_name", "attached_to_field"))
    draft_bound = (row.get("attached_to_doctype") == UNIT and not row.get("attached_to_name")
                   and row.get("attached_to_field") in (None, "", fieldname))
    user = getattr(frappe.session, "user", "Guest")
    if not bound and not (allow_staged and (unbound or draft_bound) and user and user != "Guest" and row.get("owner") == user):
        return None
    try:
        file_doc = frappe.get_doc(dict(row, doctype="File")) if batch is not None else frappe.get_doc("File", row["name"])
        if _valid_file_content(file_doc.get_content(), suffix):
            return row
    except Exception:
        # Provider outage, deletion or corrupt media never proves readiness.
        return None
    return None


def _unchanged_attachment(unit, field):
    previous = unit.get_doc_before_save() if callable(getattr(unit, "get_doc_before_save", None)) else None
    return bool(previous and previous.get("name") == unit.get("name") and previous.get(field) == unit.get(field))


def validate_inventory_evidence(unit):
    """Optional evidence may be absent on save, but supplied evidence must be safe."""
    urls = [unit.get(field) for field in EVIDENCE_FIELDS if unit.get(field)]
    if len(urls) != len(set(urls)):
        frappe.throw(_("Use a separate Unit-specific File for each inventory evidence type."), frappe.ValidationError)
    legal_urls = {row.get("file") for row in (unit.get("owner_documents") or [])}
    legal_urls.add(unit.get("listing_agreement_file"))
    for field in EVIDENCE_FIELDS:
        if unit.get(field) and (unit.get(field) in legal_urls or (
            not _unchanged_attachment(unit, field) and not _file_row(unit, field, allow_staged=True)
        )):
            frappe.throw(_("{0} must be a private, Unit-specific authorized File of the correct type. Upload an unbound file as the current user or attach it to this Unit field.").format(field), frappe.ValidationError)


def attach_inventory_evidence(unit):
    """Claim upload-before-insert files without allowing races or cross-Unit theft."""
    for field in EVIDENCE_FIELDS:
        if not unit.get(field) or _unchanged_attachment(unit, field):
            continue
        row = _file_row(unit, field, allow_staged=True)
        if not row:
            frappe.throw(_("Inventory evidence changed while saving. Upload it again."), frappe.ValidationError)
        if row.get("attached_to_name"):
            continue
        # Recheck under lock so two requests cannot claim the same staged file.
        frappe.db.sql("select name from `tabFile` where name = %s for update", (row["name"],))
        row = _file_row(unit, field, allow_staged=True)
        if not row or row.get("attached_to_name"):
            frappe.throw(_("Inventory evidence has already been attached elsewhere."), frappe.ValidationError)
        frappe.db.set_value("File", row["name"], {
            "attached_to_doctype": UNIT, "attached_to_name": unit.name, "attached_to_field": field,
        }, update_modified=False)


def _structural_missing(unit):
    missing = []
    for field in ("unit_number", "sku", "physical_unit_type", "unit_category", "destination", "inventory_type", "delivery_date"):
        if not unit.get(field):
            missing.append(field)
    if unit.get("inventory_type") not in ("Resale", "Primary", "International"):
        missing.append("inventory_type_valid")
    batch = active_batch()
    unit_type = batch.types.get(unit.get("physical_unit_type")) if batch else None
    if not batch and unit.get("physical_unit_type"):
        unit_type = frappe.db.get_value("Real Estate Unit Type", unit.get("physical_unit_type"),
            ["name", "unit_category", "is_active", "can_exist_outside_compound", "room_counts_applicable", "is_land"], as_dict=True)
    if not unit_type or not _checked(unit_type.get("is_active")):
        missing.append("active_unit_type")
    elif unit_type.get("unit_category") != unit.get("unit_category"):
        missing.append("unit_category_consistency")
    # Standalone eligibility alone never proves that a parcel is empty.
    declared_empty = _checked(unit.get("is_empty_land"))
    empty_land = bool(
        declared_empty and unit_type and _checked(unit_type.get("is_active"))
        and unit_type.get("unit_category") == unit.get("unit_category")
        and _checked(unit_type.get("is_land"))
        and not any(_positive(unit.get(key)) for key in (
            "bua", "bedrooms", "bathrooms", "floor", "number_of_floors",
            "has_nanny_room", "has_driver_room", "has_storage_room",
        ))
    )
    if declared_empty and not empty_land:
        missing.append("empty_land_consistency")
    if not empty_land and not unit.get("finishing_type"):
        missing.append("finishing_type")
    if unit_type and not empty_land and _checked(unit_type.get("room_counts_applicable")):
        if not _checked(unit.get("room_counts_confirmed")):
            missing.append("room_counts_confirmed")
        for field in ("bedrooms", "bathrooms"):
            try:
                number = Decimal(str(unit.get(field)))
                if not number.is_finite() or number < 0 or number != number.to_integral_value():
                    raise ValueError
            except (InvalidOperation, ValueError, TypeError):
                missing.append(field)
    if unit.get("project"):
        project = batch.projects.get(unit.get("project")) if batch else frappe.db.get_value("Real Estate Project", unit.get("project"), ["name", "destination", "developer"], as_dict=True)
        if not project or not project.get("developer") or not project.get("destination"):
            missing.append("valid_project")
        elif any(project.get(field) != unit.get(field) for field in ("destination", "developer")):
            missing.append("project_geography_consistency")
    elif not unit_type or not _checked(unit_type.get("can_exist_outside_compound")):
        missing.append("project")
    destination = unit.get("destination")
    if destination and not (destination in batch.destinations if batch else frappe.db.exists("Real Estate Destination", destination)):
        missing.append("valid_destination")
    if unit.get("inventory_type") == "International":
        country = (batch.destinations.get(destination, {}).get("country") if batch else
                   frappe.db.has_column("Real Estate Destination", "country") and
                   frappe.db.get_value("Real Estate Destination", destination, "country"))
        if not country:
            missing.append("destination_country")
    if unit.get("area_uom") not in ("Sq M", "Sq Ft"):
        missing.append("area_uom")
    if not _positive(unit.get("land_area")) and (declared_empty or not _positive(unit.get("bua"))):
        missing.append("positive_area")
    if unit.get("delivery_date"):
        try:
            if not delivery_month(unit.get("delivery_date")):
                missing.append("valid_delivery_date")
        except (TypeError, ValueError, OverflowError, frappe.ValidationError, DeliveryError):
            missing.append("valid_delivery_date")
    for field in ("paid", "over_price", "remaining", "paid_maintenance", "remaining_maintenance"):
        value = unit.get(field)
        if value in (None, ""):
            continue
        try:
            number = Decimal(str(value))
            if not number.is_finite() or number < 0:
                raise ValueError
        except (InvalidOperation, TypeError, ValueError):
            missing.append("valid_" + field)
    return missing


def _commercial_missing(unit, deal_type=None):
    """Commercial checks only; no marketing-File reads in matching batches."""
    if isinstance(unit, str):
        unit = frappe.get_doc(UNIT, unit)
    missing = _structural_missing(unit)

    if not unit.get("name") or (callable(getattr(unit, "is_new", None)) and unit.is_new()):
        missing.append("saved_unit")
    if unit.get("status") != "Available" or unit.get("closing_interest") or unit.get("sold_interest"):
        missing.append("available")
    if _checked(unit.get("reentry_hold")):
        missing.append("owner_reentry_confirmation")
    purpose = unit.get("listing_purpose")
    purposes = {"For Sale": {"Buy"}, "For Rent": {"Rent"}, "For Sale or Rent": {"Buy", "Rent"}}
    transactions = purposes.get(purpose, set())
    if not transactions:
        missing.append("listing_purpose")
    if deal_type not in (None, "Buy", "Rent"):
        missing.append("deal_type")
    elif deal_type and deal_type not in transactions:
        missing.append("listing_purpose_for_deal")
    required = {deal_type} if deal_type in ("Buy", "Rent") else transactions
    if "Buy" in required and (not _checked(unit.get("sale_price_set")) or not _positive(unit.get("total_selling_price"))):
        missing.append("positive_sale_price")
    if "Rent" in required:
        if unit.get("inventory_type") != "Resale":
            missing.append("rent_resale_only")
        if not any(_positive(unit.get(field)) for field in ("rental_monthly_rate", "rental_daily_rate")):
            missing.append("positive_rent")
    if unit.get("owner_lead"):
        if unit.get("inventory_type") == "Primary":
            missing.append("primary_without_owner")
        # Do not inherit the Owner workflow's legacy blank-state exception.
        if unit.get("listing_status") not in ("Listed", "Verification Due"):
            missing.append("owner_listing_status")
        else:
            from real_estate_crm_customs.owner_workflow import unit_is_buyer_eligible, _listing_gate_errors
            try:
                owner_ready = unit_is_buyer_eligible(unit) and not _listing_gate_errors(unit, deal_type=deal_type)
            except frappe.ValidationError:
                owner_ready = False
            if not owner_ready:
                missing.append("owner_listing_eligibility")
            due = unit.get("next_verification_due")
            try:
                if not due or getdate(due) < getdate(nowdate()) - timedelta(days=14):
                    missing.append("owner_verification_current")
            except (ValueError, TypeError):
                missing.append("owner_verification_current")
    elif unit.get("inventory_type") == "Resale":
        missing.append("owner_lead")
    return list(dict.fromkeys(missing))


def document_checklist(unit, commercial_gaps, *, policy=None, mode=None, allow_staged=False):
    """Same document decisions for preview, packet, validation, website checks and the list."""
    confirmed_empty = _checked(unit.get("is_empty_land")) and "empty_land_consistency" not in commercial_gaps
    rules = applicable_documents(unit, policy if policy is not None else get_policy(), today=nowdate(),
                                 handover_mode=mode or handover_mode(), confirmed_empty=confirmed_empty)
    additional = set()
    if unit.get("website_documents") and any(rule["custom"] for rule in rules):
        from real_estate_crm_customs.listing_evidence import valid_extra_keys
        additional = valid_extra_keys(unit, allow_staged=allow_staged)
    documents = []
    for rule in rules:
        key = rule["key"]
        attached = key in additional if rule["custom"] else bool(_file_row(unit, key, allow_staged=allow_staged))
        documents.append({"key": key, "label": rule["label"], "severity": rule["severity"],
                          "custom": rule["custom"], "attached": attached})
    return documents


def inventory_readiness(unit, deal_type=None):
    """Return commercial readiness and independent private-packet completeness.

    None checks both stored transaction sides; Buy/Rent checks only that side.
    Marketing evidence/installments never block internal matching. packet_ready
    requires that dossier too; it grants no website/publication approval.
    """
    if isinstance(unit, str):
        unit = frappe.get_doc(UNIT, unit)
    missing = _commercial_missing(unit, deal_type=deal_type)
    packet_missing = list(missing)
    packet_missing.extend(row["key"] for row in document_checklist(unit, missing)
                          if not row["attached"] and row["severity"] == "required")
    # Declaration quality remains a separate, private dossier signal. Never
    # translate an unknown price or an unknown status into a required sheet.
    state = unit.get("installments_status")
    if state not in ("None", "Outstanding"):
        packet_missing.append("installments_status")
    if _positive(unit.get("remaining")) and state != "Outstanding":
        packet_missing.append("installments_status_consistency")
    packet_missing = list(dict.fromkeys(packet_missing))
    sides = {"For Sale": {"Buy"}, "For Rent": {"Rent"}, "For Sale or Rent": {"Buy", "Rent"}}.get(unit.get("listing_purpose"), set())
    side_readiness = {side: {"missing": _commercial_missing(unit, deal_type=side)} for side in sides} if deal_type is None else {}
    for result in side_readiness.values():
        result["ready"] = not result["missing"]
    return {"ready": not missing, "missing": missing, "side_readiness": side_readiness,
            "packet_ready": not packet_missing, "packet_missing": packet_missing}


def unit_is_inventory_ready(unit, deal_type=None):
    return not _commercial_missing(unit, deal_type=deal_type)


@frappe.whitelist()
def get_inventory_readiness(unit, deal_type=None):
    """Permission-checked live display API. No File URL or Owner data is returned."""
    if getattr(frappe.session, "user", "Guest") == "Guest":
        frappe.throw(_("Login is required."), frappe.PermissionError)
    doc = frappe.get_doc(UNIT, unit)
    doc.check_permission("read")
    return inventory_readiness(doc, deal_type=deal_type)
