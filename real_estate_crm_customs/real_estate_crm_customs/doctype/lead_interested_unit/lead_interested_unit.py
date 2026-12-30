from frappe.model.document import Document


class LeadInterestedUnit(Document):
    def before_validate(self):
        from real_estate_crm_customs.delivery_policy import normalize_document_delivery, DeliveryError
        import frappe
        try:
            normalize_document_delivery(self, "requested_delivery_date")
        except DeliveryError as exc:
            frappe.throw(str(exc), frappe.ValidationError)
