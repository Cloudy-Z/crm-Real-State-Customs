"""Add intake policies/identities without repricing or approving historical Units.

Register post-model-sync. Fresh installs call ensure_unit_intake_type_defaults
once after seeding categories/types. Existing Unit totals, SKU, blank financial
facts, ownership, listing history, room confirmation, installment status and
private evidence are deliberately not manufactured by this patch.
"""

import hashlib

import frappe

from real_estate_crm_customs.master_data import ensure_unit_intake_type_defaults


def execute():
    ensure_unit_intake_type_defaults()
    if not frappe.db.exists("DocType", "Real Estate Unit") or not frappe.db.has_column("Real Estate Unit", "unit_identity_key"):
        return
    seen = {}
    unresolved = []
    cursor = ""
    while True:
        rows = frappe.get_all("Real Estate Unit", filters={"name": [">", cursor]},
            fields=["name", "project", "destination", "unit_number", "unit_identity_key"],
            order_by="name asc", limit_page_length=500)
        if not rows:
            break
        for row in rows:
            cursor = row.name
            number = str(row.get("unit_number") or "").strip()
            scope = row.get("project") or row.get("destination")
            if not number or not scope:
                unresolved.append(row.name)
                continue
            scope_type = "Real Estate Project" if row.get("project") else "Real Estate Destination"
            key = hashlib.sha256("\x1f".join((scope_type, scope, number.casefold())).encode("utf-8")).hexdigest()
            if key in seen:
                unresolved.append(row.name + " (duplicate of " + seen[key] + ")")
                continue
            seen[key] = row.name
            if row.get("unit_identity_key"):
                continue
            frappe.db.savepoint("unit_intake_identity")
            try:
                frappe.db.set_value("Real Estate Unit", row.name, "unit_identity_key", key, update_modified=False)
            except Exception:
                frappe.db.rollback(save_point="unit_intake_identity")
                unresolved.append(row.name)
    if unresolved:
        frappe.log_error(title="Unit intake identities need review", message="Historical records retained unchanged:\n" + "\n".join(unresolved))
