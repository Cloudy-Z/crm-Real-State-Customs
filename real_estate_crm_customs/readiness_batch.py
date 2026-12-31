"""Read-only prefetch for a page of Units, never shared between users or writes."""

from collections import defaultdict
from contextlib import contextmanager
from contextvars import ContextVar
from types import SimpleNamespace


_active = ContextVar("real_estate_readiness_batch", default=None)


def active_batch():
    return _active.get()


def _rows(doctype, field, values, fields, **extra):
    import frappe

    if not values:
        return []
    return frappe.get_all(doctype, filters={field: ["in", sorted(values)], **extra},
                          fields=fields, order_by="", limit_page_length=0)


@contextmanager
def prefetch(units):
    """Caller supplies already authorized Unit rows. Never return raw rows to a client.

    The context includes the private *metadata* needed to check ownership and
    uniqueness. Validating the bytes still uses the provider's File.get_content.
    """
    from real_estate_crm_customs.inventory_readiness import UNIT, EVIDENCE_FIELDS

    by_name = {row["name"]: row for row in units}

    def indexed(doctype, field, columns):
        keys = {row[field] for row in units if row.get(field)}
        return {r["name"]: r for r in _rows(doctype, "name", keys, ["name", *columns])}

    batch = SimpleNamespace(
        types=indexed("Real Estate Unit Type", "physical_unit_type", [
            "unit_category", "is_active", "can_exist_outside_compound", "room_counts_applicable", "is_land",
        ]),
        projects=indexed("Real Estate Project", "project", ["destination", "developer"]),
        destinations=indexed("Real Estate Destination", "destination", ["country", "is_active"]),
        files=defaultdict(list),
    )
    urls = {row[key] for row in units for key in (*EVIDENCE_FIELDS, "listing_agreement_file") if row.get(key)}
    for field, child, columns in (
        ("owner_documents", "Real Estate Unit Document", ["document_type", "document_status", "received_on"]),
        ("website_documents", "Real Estate Website Document", ["document_key"]),
    ):
        for row in units:
            row[field] = []
        for child_row in _rows(child, "parent", by_name, ["parent", "file", *columns],
                               parenttype=UNIT, parentfield=field):
            by_name[child_row["parent"]][field].append(child_row)
            if child_row.get("file"):
                urls.add(child_row["file"])
    for row in _rows("File", "file_url", urls, ["*"]):
        batch.files[row["file_url"]].append(row)
    token = _active.set(batch)
    try:
        yield batch
    finally:
        _active.reset(token)
