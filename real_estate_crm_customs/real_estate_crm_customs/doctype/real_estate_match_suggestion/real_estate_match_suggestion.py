"""Service-owned internal suggestions; never a Buyer workflow record."""
import frappe
from frappe import _
from frappe.model.document import Document


class RealEstateMatchSuggestion(Document):
    def validate(self):
        from real_estate_crm_customs.reverse_matching import pair_key, suggestion_write_allowed
        if not suggestion_write_allowed():
            frappe.throw(_("Suggestions can only be changed through the matching service."), frappe.PermissionError)
        expected = pair_key(self.interest, self.unit)
        if self.pair_key != expected or (self.name and self.name != expected):
            frappe.throw(_("A suggestion must use its immutable request/Unit pair key."), frappe.ValidationError)
        if frappe.db.get_value("Lead Interest", self.interest, "lead") != self.lead:
            frappe.throw(_("The suggestion request does not belong to this Buyer."), frappe.ValidationError)

    def on_trash(self):
        from real_estate_crm_customs.reverse_matching import suggestion_write_allowed
        if not suggestion_write_allowed():
            frappe.throw(_("Suggestions can only be changed through the matching service."), frappe.PermissionError)
