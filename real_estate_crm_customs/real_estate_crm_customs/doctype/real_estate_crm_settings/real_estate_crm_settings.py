import frappe
from frappe import _
from frappe.model.document import Document

from real_estate_crm_customs.form_policy import _publishing


class RealEstateCRMSettings(Document):
    def validate(self):
        if _publishing.get() is not self:
            frappe.throw(_("Publish changes through the Real Estate Control Panel."), frappe.PermissionError)
