"""Bind a staged private Owner evidence upload without exposing its URL.

Use this only inside authorized Owner actions. A marketing attachment cannot
be reused as ID or title; a duplicate physical URL is not proof of ownership.
"""
import frappe
from frappe import _


STAGING_FIELDS = {
    'owner_documents': {'ownership_document_file', 'owner_id_document_file', 'owner_documents'},
    'listing_agreement_file': {'listing_agreement_file'},
}

def owner_file_allowed(unit, url, field, *, claim=False):
    if field not in STAGING_FIELDS or not isinstance(url, str) or not url.startswith('/private/files/') or not unit.get('name'):
        return False
    matches = frappe.get_all('File', filters={'file_url': url, 'is_private': 1}, pluck='name', limit_page_length=2)
    if len(matches) != 1:
        return False
    if claim:
        frappe.db.sql('select name from `tabFile` where name = %s for update', (matches[0],))
    f = frappe.db.get_value('File', matches[0], ['owner','attached_to_doctype','attached_to_name','attached_to_field','is_private','file_url'], as_dict=True)
    if not f or not f.is_private or f.file_url != url:
        return False
    if f.attached_to_doctype == 'Real Estate Unit' and f.attached_to_name == unit.name and f.attached_to_field == field:
        return True
    if not claim or f.owner != frappe.session.user or f.attached_to_name:
        return False
    if f.attached_to_doctype not in (None, '', 'Real Estate Unit') or (f.attached_to_field and f.attached_to_field not in STAGING_FIELDS[field]):
        return False
    # No existing record lost its attachment; claim only the acting user's staging upload.
    frappe.db.set_value('File', matches[0], {'attached_to_doctype':'Real Estate Unit','attached_to_name':unit.name,'attached_to_field':field}, update_modified=False)
    return True


def require_owner_file(unit, url, field):
    if url and not owner_file_allowed(unit, url, field, claim=True):
        frappe.throw(_('Upload a private file for this Unit and evidence type; another record’s attachment cannot be reused.'), frappe.ValidationError)
