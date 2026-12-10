"""Durable internal cursors; no user-facing permissions or workflow effects."""
from frappe.model.document import Document


class RealEstateMatchingState(Document):
    pass
