"""Private extra website evidence; built-in and legal evidence stay unchanged.

Files bind to the parent Real Estate Unit, never to a child row. Their exact
attached_to_field is ``website_documents.<document_key>``. Uploads may be fully
unbound or staged for that exact field on an unnamed Unit, owned by the acting
user. Saved Files never change Unit or key. No URLs are returned by read helpers.
"""

from collections import Counter
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

import frappe
from frappe import _

from real_estate_crm_customs.inventory_readiness import (
    EVIDENCE_FIELDS, FILE_FIELDS, SHEET_EXTENSIONS, UNIT, _checked, _valid_file_content,
)
from real_estate_crm_customs.listing_policy import MAX_DOCUMENTS, get_policy, is_custom_key

TABLE_FIELD = "website_documents"


def extra_evidence_field(document_key):
    """Stable File identity independent of child-row name/order or display label."""
    if not is_custom_key(document_key):
        raise ValueError("A website document needs a safe, non-reserved custom key.")
    return f"{TABLE_FIELD}.{document_key}"


def _private_url(url):
    if not isinstance(url, str) or len(url) > 2048 or not url.startswith("/private/files/"):
        return False
    try:
        parts = urlsplit(url)
    except ValueError:
        return False
    decoded = unquote(url)
    return bool(not parts.scheme and not parts.netloc and not parts.query and not parts.fragment
                and url.startswith("/private/files/") and decoded == url
                and "/" not in url[len("/private/files/"):]
                and "\\" not in url and not any(ord(char) < 32 or ord(char) == 127 for char in url)
                and PurePosixPath(url).suffix.lower() in SHEET_EXTENSIONS)


def _rows(unit):
    rows = unit.get(TABLE_FIELD) or []
    return rows if isinstance(rows, (list, tuple)) else []


def _aliases(unit):
    urls = {unit.get(field) for field in EVIDENCE_FIELDS if isinstance(unit.get(field), str)}
    urls.update(row.get("file") for row in (unit.get("owner_documents") or [])
                if callable(getattr(row, "get", None)) and isinstance(row.get("file"), str))
    for field in ("listing_agreement_file", "ownership_document_file", "owner_id_document_file", "contract_file"):
        if isinstance(unit.get(field), str):
            urls.add(unit.get(field))
    return urls


def _file_rows(url, allow_staged, use_batch=True):
    """Reads share a request-local batch; save validation always reads live rows."""
    if use_batch and not allow_staged:
        try:
            from real_estate_crm_customs.readiness_batch import active_batch
        except ImportError:
            batch = None
        else:
            batch = active_batch()
        if batch is not None:
            return batch.files.get(url, []), True
    return frappe.get_all("File", filters={"file_url": url}, fields=FILE_FIELDS, limit_page_length=2), False


def _file_row(unit, evidence, allow_staged=False, *, use_batch=True):
    key, url = evidence.get("document_key"), evidence.get("file")
    if not is_custom_key(key) or not _private_url(url) or url in _aliases(unit):
        return None
    field = extra_evidence_field(key)
    try:
        rows, batched = _file_rows(url, allow_staged, use_batch=use_batch)
        # Duplicate physical URLs (even different privacy flags) fail closed.
        if len(rows) != 1:
            return None
        row = rows[0]
        if row.get("file_url") != url or not row.get("name") or not _checked(row.get("is_private")):
            return None
    except Exception:
        # A deleted File is missing evidence, not a read error.
        return None
    bound = (unit.get("name") and row.get("attached_to_doctype") == UNIT
             and row.get("attached_to_name") == unit.get("name") and row.get("attached_to_field") == field)
    unbound = not any(row.get(attr) for attr in ("attached_to_doctype", "attached_to_name", "attached_to_field"))
    draft_bound = (row.get("attached_to_doctype") == UNIT and not row.get("attached_to_name")
                   and row.get("attached_to_field") == field)
    actor = getattr(getattr(frappe, "session", None), "user", None)
    staged = allow_staged and actor and actor != "Guest" and row.get("owner") == actor and (unbound or draft_bound)
    if not bound and not staged:
        return None
    # User-supplied preview/save URLs must not read another actor's File bytes.
    try:
        file_doc = frappe.get_doc(dict(row, doctype="File")) if batched else frappe.get_doc("File", row["name"])
        if not _valid_file_content(file_doc.get_content(), PurePosixPath(url).suffix.lower()):
            return None
        return row
    except Exception:
        # Missing/offloaded/corrupt objects fail evidence reads closed.
        return None


def valid_extra_keys(unit, allow_staged=False) -> set[str]:
    """Safe evidence keys only; default reads count exact saved bindings, not drafts.

    Policy applicability belongs to listing_policy, not this evidence reader.
    Removed custom rules can retain safe saved evidence, but do not count as new
    policy requirements. With allow_staged=True this bypasses read-only batches.
    """
    rows = _rows(unit)
    if len(rows) > MAX_DOCUMENTS or any(not callable(getattr(row, "get", None)) for row in rows):
        return set()
    keys = Counter(row.get("document_key") for row in rows if isinstance(row.get("document_key"), str))
    urls = Counter(row.get("file") for row in rows if isinstance(row.get("file"), str))
    candidates = []
    for row in rows:
        key, url = row.get("document_key"), row.get("file")
        if not isinstance(key, str) or not isinstance(url, str) or keys[key] != 1 or urls[url] != 1:
            continue
        file = _file_row(unit, row, allow_staged=allow_staged)
        if file:
            candidates.append((key, file["name"]))
    names = Counter(name for _key, name in candidates)
    return {key for key, name in candidates if names[name] == 1}


def _previous_files(unit):
    getter = getattr(unit, "get_doc_before_save", None)
    previous = getter() if callable(getter) else None
    if not previous or not unit.get("name") or previous.get("name") != unit.get("name"):
        return set()
    rows = _rows(previous)
    return {(row.get("document_key"), row.get("file")) for row in rows
            if callable(getattr(row, "get", None)) and is_custom_key(row.get("document_key"))
            and isinstance(row.get("file"), str)}


def _unavailable_saved_file(unit, evidence, *, expected_name=None):
    """Unchanged saved references survive unavailable/corrupt content, not theft.

    Only use after proving the key/URL was in the framework's prior saved Unit.
    A surviving File must still be private and bound to this exact Unit and key.
    This exception permits a workflow save, never evidence/readiness approval.
    """
    key, url = evidence.get("document_key"), evidence.get("file")
    try:
        rows, _batched = _file_rows(url, allow_staged=False, use_batch=False)
        if not rows:
            return True
        if len(rows) != 1:
            return False
        row = rows[0]
        if ((expected_name is not None and row.get("name") != expected_name)
                or not _checked(row.get("is_private")) or not row.get("name") or row.get("file_url") != url
                or row.get("attached_to_doctype") != UNIT or row.get("attached_to_name") != unit.get("name")
                or row.get("attached_to_field") != extra_evidence_field(key)):
            return False
    except Exception:
        return False
    try:
        content = frappe.get_doc("File", row["name"]).get_content()
        return not _valid_file_content(content, PurePosixPath(url).suffix.lower())
    except Exception:
        return True


def _validate_child_identity(unit, row):
    for field, expected in (("parent", unit.get("name")), ("parenttype", UNIT), ("parentfield", TABLE_FIELD)):
        if row.get(field) and row.get(field) != expected:
            _invalid("Website document rows cannot be moved from another parent or child table.")
    if row.get("name"):
        if not isinstance(row.get("name"), str):
            _invalid("A website document row needs a valid child-row identifier.")
        saved = frappe.db.get_value("Real Estate Website Document", row.get("name"),
                                    ["parent", "parenttype", "parentfield"], as_dict=True)
        if saved and (saved.get("parent") != unit.get("name") or saved.get("parenttype") != UNIT
                      or saved.get("parentfield") != TABLE_FIELD):
            _invalid("Website document row identifiers belong to another parent; add a new row instead.")


def _invalid(message):
    frappe.throw(_(message), frappe.ValidationError)


def validate_extra_evidence(unit, policy):
    """Allow missing extras in drafts; every supplied row must be safe/configured.

    A removed rule may keep only its unchanged, already Unit/key-bound File from
    the framework's prior saved document. No new/changed unconfigured key or
    staged replacement is permitted. This does not validate built-in attachments.
    """
    rows = unit.get(TABLE_FIELD) or []
    if not isinstance(rows, (list, tuple)) or len(rows) > MAX_DOCUMENTS:
        _invalid(f"Website documents must be a table of at most {MAX_DOCUMENTS} rows.")
    configured = {rule["key"] for rule in policy["documents"] if is_custom_key(rule["key"])}
    prior = _previous_files(unit)
    seen_keys, seen_urls, seen_files = set(), set(), set()
    for row in rows:
        if not callable(getattr(row, "get", None)):
            _invalid("Each website document must have a document key and File.")
        _validate_child_identity(unit, row)
        key, url = row.get("document_key"), row.get("file")
        if not is_custom_key(key):
            _invalid("Website documents require safe custom keys; built-in and legal evidence must use their existing fields.")
        if key in seen_keys:
            _invalid("Use a unique document key for each website document.")
        seen_keys.add(key)
        if not _private_url(url):
            _invalid(f"{key} must be a private File with a supported image, PDF or payment-sheet content type.")
        if url in seen_urls or url in _aliases(unit):
            _invalid("Use a separate private File for each website, inventory and legal evidence type.")
        seen_urls.add(url)
        unchanged = (key, url) in prior
        if key not in configured:
            file = _file_row(unit, row, use_batch=False)
            if unchanged and not file and _unavailable_saved_file(unit, row):
                continue
            if not unchanged or not file:
                _invalid(f"Website document {key} is not configured. Keep only its unchanged saved File, remove the row, or ask a manager to configure it.")
        else:
            file = _file_row(unit, row, allow_staged=True)
            if not file:
                if unchanged and _unavailable_saved_file(unit, row):
                    continue
                _invalid(f"{key} must be a private, Unit/key-specific File with valid content. Upload it as the current user; another Unit or evidence key cannot be rebound.")
        if file["name"] in seen_files:
            _invalid("Use a separate File identity for each website document key.")
        seen_files.add(file["name"])


def attach_extra_evidence(unit):
    """Claim current-user uploads under File locks after an authorized Unit save.

    Never commit here. Locks, File associations and the Unit write share the
    caller's transaction. Rechecking current policy also denies arbitrary calls
    that attempt to introduce an unconfigured custom key.
    """
    rows = _rows(unit)
    if not rows:
        return
    if not unit.get("name"):
        _invalid("Save the Unit before claiming website documents.")
    validate_extra_evidence(unit, get_policy())
    prior = _previous_files(unit)
    # Stable lock order for several simultaneous evidence claims.
    for evidence in sorted(rows, key=lambda row: row.get("document_key")):
        row = _file_row(unit, evidence, allow_staged=True)
        if not row:
            if (evidence.get("document_key"), evidence.get("file")) in prior and _unavailable_saved_file(unit, evidence):
                continue
            _invalid("Website evidence changed while saving. Upload it again.")
        frappe.db.sql("select name from `tabFile` where name = %s for update", (row["name"],))
        locked = _file_row(unit, evidence, allow_staged=True)
        if not locked or locked.get("name") != row.get("name"):
            if (not locked and (evidence.get("document_key"), evidence.get("file")) in prior
                    and _unavailable_saved_file(unit, evidence, expected_name=row["name"])):
                continue
            _invalid("Website evidence has already been attached elsewhere or changed while saving.")
        if locked.get("attached_to_name"):
            # _file_row already proves this exact Unit/key binding; no rebinding.
            continue
        frappe.db.set_value("File", locked["name"], {
            "attached_to_doctype": UNIT, "attached_to_name": unit.get("name"),
            "attached_to_field": extra_evidence_field(evidence.get("document_key")),
        }, update_modified=False)
