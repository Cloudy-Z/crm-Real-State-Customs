"""Add month projections without rewriting historical dates or claiming handover."""
import frappe
from real_estate_crm_customs.delivery_policy import delivery_month, DeliveryError


TARGETS = (
    ("Real Estate Unit", "delivery_date"),
    ("Lead Interest", "requested_delivery_date"),
    ("Lead Interested Unit", "requested_delivery_date"),
    ("CRM Lead", "preferred_delivery_date"),
    ("Real Estate Project", "delivery_date"),
    ("Real Estate Compound Phase", "delivery_date"),
)


def execute():
    from frappe.custom.doctype.custom_field.custom_field import create_custom_fields
    create_custom_fields({"CRM Lead": [{"fieldname": "preferred_delivery_month", "fieldtype": "Data",
        "label": "Latest Acceptable Delivery Month Index", "insert_after": "preferred_delivery_date",
        "read_only": 1, "hidden": 1, "search_index": 1}]}, update=True)
    for doctype, field in TARGETS:
        month_field = field.replace("date", "month")
        if not frappe.db.exists("DocType", doctype) or not all(
            frappe.db.has_column(doctype, key) for key in (field, month_field)
        ):
            continue
        frappe.db.add_index(doctype, [month_field], index_name=month_field + "_delivery_idx")
        cursor = ""
        while True:
            fields = ["name", field, month_field]
            if doctype == "Real Estate Unit":
                fields += ["delivery_status", "delivery_legacy_ready", "handover_confirmed"]
            rows = frappe.get_all(doctype, filters={"name": [">", cursor]}, fields=fields,
                                  order_by="name asc", limit_page_length=500)
            if not rows:
                break
            for index, row in enumerate(rows):
                savepoint = "delivery_month_" + str(index)
                frappe.db.savepoint(savepoint)
                try:
                    values = {month_field: delivery_month(row.get(field))}
                    if doctype == "Real Estate Unit" and row.get("delivery_status") == "Ready to Move" and not row.get("handover_confirmed"):
                        values["delivery_legacy_ready"] = 1
                    frappe.db.set_value(doctype, row.name, values, update_modified=False)
                except (DeliveryError, ValueError, TypeError):
                    frappe.db.rollback(save_point=savepoint)
                    frappe.log_error(title="Delivery month review", message=f"{doctype} {row.name}: ambiguous delivery retained unchanged")
                finally:
                    try:
                        frappe.db.release_savepoint(savepoint)
                    except Exception:
                        pass
            cursor = rows[-1].name
    from real_estate_crm_customs.real_estate_crm_customs.doctype.real_estate_unit.real_estate_unit import refresh_delivery_statuses
    refresh_delivery_statuses()


def normalize_lead_delivery(doc, method=None):
    from real_estate_crm_customs.delivery_policy import normalize_document_delivery
    try:
        normalize_document_delivery(doc, "preferred_delivery_date")
    except DeliveryError as exc:
        frappe.throw(str(exc), frappe.ValidationError)
