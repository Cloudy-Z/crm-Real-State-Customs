"""Backfill only verified scalar alternatives; never broaden ambiguous history.

Register post_model_sync. Child rows are written directly without save hooks,
rollups, queues or messages, preserving contracts and modification timestamps.
A rerun retries unresolved records and leaves migrated rows untouched.
"""
import frappe

from real_estate_crm_customs.preference_policy import validate_preferences
from real_estate_crm_customs.requirement_policy import is_property_requirement


def execute():
    if not frappe.db.exists("DocType", "Lead Interest") or not frappe.db.has_column("Lead Interest", "preference_choices_version"):
        return
    cursor = ""
    while True:
        rows = frappe.get_all("Lead Interest", filters={"name": [">", cursor], "preference_choices_version": 0},
            fields=["name"], order_by="name asc", limit_page_length=200)
        if not rows:
            break
        for row in rows:
            cursor = row.name
            savepoint = "buyer_choice_backfill"
            frappe.db.savepoint(savepoint)
            try:
                doc = frappe.get_doc("Lead Interest", row.name)
                snapshot = doc.as_dict()
                validate_preferences(snapshot, require_destination=is_property_requirement(
                    doc.get("category"), doc.get("international_type")), check_permissions=False)
                # Empty unresolved scalar metadata is not interpreted as a broad
                # alternative; every populated location must validate in full.
                for field, child_type in (("type_choices", "Lead Interest Type Choice"),
                                          ("place_choices", "Lead Interest Place Choice")):
                    if doc.get(field):
                        continue
                    for index, choice in enumerate(snapshot.get(field) or [], start=1):
                        frappe.get_doc({"doctype": child_type, "parent": doc.name, "parenttype": "Lead Interest",
                            "parentfield": field, "idx": index, **choice}).db_insert()
                frappe.db.set_value("Lead Interest", doc.name, {"preference_choices_version": 1,
                    "requested_min_beds_set": 0, "requested_nanny": doc.get("requested_nanny") or "Any"}, update_modified=False)
            except Exception as exc:
                frappe.db.rollback(save_point=savepoint)
                frappe.log_error(title="Buyer preference migration: unresolved historical requirement",
                    message=f"Lead Interest {row.name}: {exc}. Original scalar preferences retained; manual review required.")
