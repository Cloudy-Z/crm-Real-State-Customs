"""Small versioned market policy shared by controllers and agent forms."""

import json

import frappe
from frappe import _


# First choice is the upgrade and fresh-site default. These are not authority
# to bypass signed contracts, occupancy, listing evidence or role checks.
OPTIONS = {
    "buy_scope": ("Both", "Primary", "Resale"),
    "resale_rent": (True, False),
    "independent_pricing": (True, False),
    "handover_mode": ("Confirmed", "Calendar"),
    "evidence_review": ("Agent", "Manager"),
}


def normalize_market(values):
    if isinstance(values, str):
        try:
            values = json.loads(values)
        except (ValueError, RecursionError):
            values = None
    if not isinstance(values, dict) or values.keys() - OPTIONS.keys():
        frappe.throw(_("Invalid market settings."), frappe.ValidationError)
    result = {}
    for key, choices in OPTIONS.items():
        value = values.get(key, choices[0])
        if type(value) is not type(choices[0]) or value not in choices:
            frappe.throw(_("Invalid market setting: {0}").format(key), frappe.ValidationError)
        result[key] = value
    return result


def market_rules(settings=None):
    if settings is None:
        settings = frappe.get_cached_doc("Real Estate CRM Settings")
    return normalize_market(getattr(settings, "market_rules", None) or {})


@frappe.whitelist()
def get_market_rules():
    if not frappe.session.user or frappe.session.user == "Guest" or not any(
        frappe.has_permission(dt, "read") for dt in ("CRM Lead", "Lead Interest", "Real Estate Unit")
    ):
        frappe.throw(_("Not permitted to read market settings."), frappe.PermissionError)
    return market_rules()
