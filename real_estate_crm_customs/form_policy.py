"""Published popup policy. No scripts, arbitrary DocFields or workflow write grants."""

import json
from collections import defaultdict
from contextvars import ContextVar
from decimal import Decimal, InvalidOperation
from importlib import import_module
from types import SimpleNamespace
from uuid import uuid4

import frappe
from frappe import _

from real_estate_crm_customs.market_policy import market_rules, normalize_market

SETTINGS = "Real Estate CRM Settings"
UNIT = "Real Estate Unit"
TYPE = "Real Estate Unit Type"
CATEGORY = "Real Estate Unit Category"
SOURCES = ("", "Primary", "Resale", "International")
CONTEXTS = ("Unit", "Owner", "Interest")
TYPE_FIELDS = [
    "name",
    "unit_category",
    "is_active",
    "is_land",
    "room_counts_applicable",
    "can_exist_outside_compound",
]
BASE_ATTRS = {"mode": "Default", "label": "", "position": 0, "column": 0}
PRESENTATION_ATTRS = {"widget": "", "grid_columns": 0, "badge": ""}
ATTRS = {**BASE_ATTRS, **PRESENTATION_ATTRS}
RULE_KEYS = {"scope", "target", "context", "inventory_type", "field_key", *ATTRS}
IDENTITY_FIELDS = {
    "unit_category",
    "inventory_type",
    "physical_unit_type",
    "destination",
}
PRESENTATION_FIELDS = IDENTITY_FIELDS | {
    "developer",
    "project",
    "finishing_type",
    "bedrooms",
    "bathrooms",
    "fast_selling",
    "has_nanny_room",
    "has_driver_room",
    "has_storage_room",
    "has_parking",
    "room_counts_confirmed",
    "is_empty_land",
    "over_type",
    "maintenance_included",
    "installments_status",
    "area_uom",
    "listing_purpose",
    "pricing_method",
}
BUYER_PRESENTATION_FIELDS = {
    "unit_category": ("Unit Category", 10),
    "inventory_type": ("Inventory source", 20),
    "unit_type": ("Unit Type", 30),
    "destination": ("Destination", 40),
    "deal_type": ("Buy or Rent", 5),
}
BUYER_FIELDS = {
    "developer": "Developer",
    "project": "Compound",
    "finishing_type": "Finishing Status",
    "delivery_date": "Delivery Month",
    "min_beds": "No. of Beds",
    "nanny": "Nanny",
}
GEOGRAPHY = {"project", "developer"}
ROOMS = {"bedrooms", "bathrooms"}
DIMENSIONS = {
    "bua",
    "land_area",
    "garden_area",
    "roof_area",
    "terrace_area",
    "number_of_floors",
}
NUMERIC = DIMENSIONS | ROOMS | {"floor"}
FLAGS = {
    "fast_selling",
    "has_driver_room",
    "has_storage_room",
    "has_nanny_room",
    "has_parking",
}
LAND_OMISSIONS = {
    "floor",
    "number_of_floors",
    "has_storage_room",
    "has_parking",
    "garden_area",
    "terrace_area",
    "roof_area",
}
_publishing = ContextVar("publishing_real_estate_forms", default=None)


def _invalid(message):
    frappe.throw(_(message), frappe.ValidationError)


def _manager():
    user = frappe.session.user
    if (
        not user
        or user == "Guest"
        or (
            user != "Administrator"
            and not {"Sales Manager", "System Manager"}.intersection(frappe.get_roles())
        )
    ):
        frappe.throw(_("Only a CRM manager can configure forms."), frappe.PermissionError)


def _catalog():
    # Use the installer's exact baseline ranks, without overwriting a site's layouts.
    from real_estate_crm_customs.install import (
        UNIT_CRITERIA_FIELDS,
        UNIT_DIMENSION_FIELDS,
        UNIT_EXTRA_FIELDS,
        UNIT_FINANCE_FIELDS,
        UNIT_SPEC_FIELDS,
    )

    meta = frappe.get_meta(UNIT)
    result = {context: [] for context in CONTEXTS}
    for context in ("Unit", "Owner"):
        for section, column, keys in (
            ("Property Details", 1, UNIT_CRITERIA_FIELDS),
            ("Property Details", 2, UNIT_DIMENSION_FIELDS),
            ("Property Details", 3, UNIT_SPEC_FIELDS),
            ("Additional Flags", 0, UNIT_EXTRA_FIELDS),
            ("Listing choices", 0, ["listing_purpose", "pricing_method"]),
            ("Financial Information", 0, UNIT_FINANCE_FIELDS),
        ):
            for rank, key in enumerate(keys, 1):
                if key == "status" or not meta.has_field(key):
                    continue
                modes = ["Default"]
                help_text = "Label and order only. Existing workflow requirements still apply."
                presentation_only = key in {"listing_purpose", "pricing_method"}
                if presentation_only:
                    help_text = "Presentation only. Identity, position and workflow locks remain unchanged."
                if key in GEOGRAPHY | NUMERIC | FLAGS:
                    modes += ["Optional", "Hidden", "Read Only"]
                    help_text = "Only applies when the Unit Type supports this field."
                    if key not in FLAGS:
                        modes.append("Required")
                    if key in GEOGRAPHY:
                        help_text = "Mode applies to standalone types only. Compound geography is derived."
                    elif key in DIMENSIONS:
                        help_text = "Required means a positive value, when applicable."
                    elif key in ROOMS:
                        help_text = "Zero is valid when room counts are confirmed."
                result[context].append(
                    {
                        "key": key,
                        "label": meta.get_label(key),
                        "column": column,
                        "position": rank * 10,
                        "modes": modes,
                        "section": section,
                        "help": help_text,
                        "presentation_only": presentation_only,
                        **_presentation_catalog(key, meta.get_field(key)),
                    }
                )
    for key, (label, position) in BUYER_PRESENTATION_FIELDS.items():
        result["Interest"].append(
            {
                "key": key,
                "label": label,
                "column": 0,
                "position": position,
                "modes": ["Default"],
                "section": "Buyer classification",
                "presentation_only": True,
                "help": "Presentation only. Classification, Destination and transaction identities stay locked.",
                **_presentation_catalog(key, interest=True),
            }
        )
    for rank, (key, label) in enumerate(BUYER_FIELDS.items(), 5):
        result["Interest"].append(
            {
                "key": key,
                "label": label,
                "column": 0,
                "position": rank * 10,
                "modes": ["Default", "Optional", "Required", "Hidden"],
                "section": "Buyer preferences",
                "help": "Required on final submission, never to run a Smart Match search.",
                **_presentation_catalog(key, interest=True),
            }
        )
    return result


def _presentation_catalog(key, field=None, *, interest=False):
    allowed = (
        (set(BUYER_PRESENTATION_FIELDS) | (set(BUYER_FIELDS) - {"delivery_date"}))
        if interest
        else PRESENTATION_FIELDS
    )
    if key not in allowed or (
        not interest
        and (not field or field.fieldtype not in {"Link", "Select", "Check", "Int"} or field.read_only)
    ):
        return {}
    # Search on Destination is a searchable card grid, never a different picker.
    widgets = (
        ["", "cards", "search"] if key == "destination" else ["", "cards", "pills", "segmented", "search"]
    )
    return {
        "widgets": widgets,
        "grid_columns": [0, 1, 2, 3, 4],
        "badges": ["", "show", "hide"],
    }


def _array(value, limit):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except (ValueError, RecursionError):
            _invalid("Invalid form configuration JSON.")
    if not isinstance(value, list) or len(value) > limit:
        _invalid("Expected a bounded list of form settings or selections.")
    return value


def _text(value, limit=140):
    if not isinstance(value, str) or len(value) > limit or not value.isprintable():
        _invalid("Invalid form configuration text.")
    return value.strip()


def _names(value):
    names = [_text(x) for x in _array([] if value is None else value, 500)]
    if "" in names:
        _invalid("Select a valid Unit Type or category.")
    return list(dict.fromkeys(names))


def _normalize(rules, catalog):
    available = {(ctx, row["key"]): row for ctx, rows in catalog.items() for row in rows}
    result, seen = [], set()
    for raw in _array(rules, 3000):
        if not isinstance(raw, dict) or set(raw) - RULE_KEYS:
            _invalid("Unknown configuration attribute.")
        row = {
            key: _text(raw.get(key, ATTRS.get(key, "")), 60 if key == "label" else 140)
            for key in (
                "scope",
                "target",
                "inventory_type",
                "context",
                "field_key",
                "mode",
                "label",
            )
        }
        scope, target, source, context, key = identity = tuple(
            row[k] for k in ("scope", "target", "inventory_type", "context", "field_key")
        )
        field = available.get((context, key))
        if scope not in ("Global", "Category", "Type") or bool(target) != (scope != "Global"):
            _invalid("Choose an appropriate form scope and target.")
        if source not in SOURCES or (context == "Owner" and source not in ("", "Resale")):
            _invalid("Invalid inventory source for this workflow.")
        if not field or row["mode"] not in field["modes"]:
            _invalid("Unsupported field or mode for this workflow.")
        if any(c in row["label"] for c in "<>{}"):
            _invalid("Field labels must be plain text without markup or templates.")
        for attr, maximum in (
            ("column", 3 if field["column"] else 0),
            ("position", 999),
        ):
            val = raw.get(attr, 0)
            if type(val) is not int or not 0 <= val <= maximum:
                _invalid("Invalid column or position for this field.")
            row[attr] = val
        if field.get("presentation_only") and any(
            row[attr] != default for attr, default in BASE_ATTRS.items()
        ):
            _invalid("This field supports presentation changes only; identity and order cannot be changed.")
        for attr, choices in (
            ("widget", field.get("widgets", [""])),
            ("badge", field.get("badges", [""])),
        ):
            value = raw.get(attr, "")
            if type(value) is not str or value not in choices:
                _invalid("Unsupported presentation setting for this field.")
            if value:
                row[attr] = value
        grid = raw.get("grid_columns", 0)
        if type(grid) is not int or grid not in field.get("grid_columns", [0]):
            _invalid("Grid columns must be an allowed whole number from 0 to 4.")
        if grid:
            row["grid_columns"] = grid
        if identity in seen:
            _invalid("Duplicate field override for this scope and workflow.")
        seen.add(identity)
        if any(row.get(attr, default) != default for attr, default in ATTRS.items()):
            result.append(row)
    for scope, dt in (("Type", TYPE), ("Category", CATEGORY)):
        names = {r["target"] for r in result if r["scope"] == scope}
        if names and names != set(
            frappe.get_list(
                dt,
                filters={"name": ["in", sorted(names)]},
                pluck="name",
                limit_page_length=0,
            )
        ):
            _invalid("A rule refers to a missing or inaccessible Unit Type or category.")
    return result


def _configuration(doc):
    result = {
        "revision": doc.revision or "0",
        "rules": json.loads(doc.form_rules or "[]"),
        "previous_available": bool(doc.previous_rules),
        "catalog": _catalog(),
        "market": market_rules(doc),
    }
    policy, invalid = _listing_state(doc)
    result["listing_policy"] = policy
    result["listing_policy_invalid"] = invalid
    return result


def _listing_api():
    return import_module("real_estate_crm_customs.listing_policy")


def _listing_policy(doc):
    return _listing_api().get_policy(doc)


def _listing_state(doc):
    api = _listing_api()
    try:
        return api.get_policy(doc, strict=True), False
    except api.ListingPolicyError:
        return api.get_policy(SimpleNamespace(listing_policy=None), strict=True), True


def _schedule_listing_recheck():
    from real_estate_crm_customs.website_listing import schedule_recheck

    # The website service owns enqueue_after_commit; never enqueue a job here.
    schedule_recheck()


@frappe.whitelist()
def get_configuration():
    _manager()
    return _configuration(frappe.get_cached_doc(SETTINGS))


def _locked_settings():
    # The metadata row exists even before the first Single value is written.
    frappe.db.get_value("DocType", SETTINGS, "name", for_update=True)
    return frappe.get_doc(SETTINGS, SETTINGS, for_update=True)


def _publish(rules, expected_revision, restore=False, market=None, listing_policy=None):
    _manager()
    doc = _locked_settings()
    if expected_revision != (doc.revision or "0"):
        _invalid("Another manager published changes. Reload the Control Panel before saving.")
    prior_market = market_rules(doc)
    prior_listing, prior_listing_invalid = _listing_state(doc)
    if restore:
        if not doc.previous_rules:
            _invalid("There is no previous configuration to restore.")
        rules = doc.previous_rules
        market = getattr(doc, "previous_market_rules", None) or {}
        listing_policy = getattr(doc, "previous_listing_policy", None) or _listing_policy(
            SimpleNamespace(listing_policy=None)
        )
    checked = _normalize(rules, _catalog())
    updated_market = prior_market if market is None else normalize_market(market)
    updated_listing = prior_listing
    if listing_policy is not None:
        updated_listing = _listing_api().normalize_policy(listing_policy)
    listing_changed = updated_listing != prior_listing or (
        prior_listing_invalid and listing_policy is not None
    )
    if (
        checked == json.loads(doc.form_rules or "[]")
        and updated_market == prior_market
        and not listing_changed
    ):
        return _configuration(doc)
    doc.previous_listing_policy = json.dumps(prior_listing, ensure_ascii=False)
    if listing_policy is not None:
        doc.listing_policy = json.dumps(updated_listing, ensure_ascii=False, separators=(",", ":"))
    doc.previous_market_rules = json.dumps(prior_market)
    doc.market_rules = json.dumps(updated_market)
    doc.previous_rules = doc.form_rules or "[]"
    doc.form_rules = json.dumps(checked, ensure_ascii=False, separators=(",", ":"))
    doc.revision = uuid4().hex
    token = _publishing.set(doc)
    try:
        doc.save(ignore_permissions=True)
    finally:
        _publishing.reset(token)
    frappe.clear_document_cache(SETTINGS, SETTINGS)
    if listing_changed or updated_market["handover_mode"] != prior_market["handover_mode"]:
        _schedule_listing_recheck()
    return _configuration(doc)


@frappe.whitelist(methods=["POST"])
def save_configuration(rules, expected_revision, market=None, listing_policy=None):
    return _publish(rules, expected_revision, market=market, listing_policy=listing_policy)


@frappe.whitelist(methods=["POST"])
def restore_configuration(expected_revision):
    return _publish(None, expected_revision, restore=True)


def guard_target(doc, method=None, *args, **kwargs):
    if frappe.flags.in_install or frappe.flags.in_migrate or frappe.flags.in_uninstall:
        return
    scope = "Type" if doc.doctype == TYPE else "Category"
    settings = _locked_settings()
    rules = json.loads(settings.form_rules or "[]")
    if any(row["scope"] == scope and row["target"] == doc.name for row in rules):
        _invalid("Remove the active Control Panel overrides before deleting or renaming this master.")
    policy = _listing_policy(settings) if doc.doctype == TYPE else None
    if policy and any(
        row["trigger"] != "never" and doc.name in row["exclude_types"] for row in policy["documents"]
    ):
        _invalid("Remove the active listing document exclusions before deleting or renaming this Unit Type.")


def _branch(index, context, source, category="", unit_type=""):
    result = {}
    for scope, target in [("Global", ""), ("Category", category), ("Type", unit_type)]:
        if scope != "Global" and not target:
            continue
        for inventory in ("", source) if source else ("",):
            for workflow in ("Unit", "Owner") if context == "Owner" else (context,):
                for row in index.get((scope, target, inventory, workflow), ()):
                    field = result.setdefault(row["field_key"], BASE_ATTRS.copy())
                    for key, default in ATTRS.items():
                        if row.get(key, default) != default:
                            field[key] = row[key]
    return result


def _merge(branches):
    if len(branches) == 1:
        return branches[0]
    result = {}
    for key in set().union(*branches):
        field = BASE_ATTRS.copy()
        for attr, default in ATTRS.items():
            values = {branch.get(key, {}).get(attr, default) for branch in branches}
            if len(values) == 1:
                value = values.pop()
                if attr in BASE_ATTRS or value != default:
                    field[attr] = value
            elif attr == "mode":
                field[attr] = "Optional"
        if field != BASE_ATTRS:
            result[key] = field
    return result


def _rows(doctype, names, fields, public):
    if not names:
        return []
    query = frappe.get_list if public else frappe.get_all
    rows = query(
        doctype,
        filters={"name": ["in", names], "is_active": 1},
        fields=fields,
        limit_page_length=0,
        order_by="name asc",
    )
    if public and len(rows) != len(names):
        frappe.throw(
            _("Select active, accessible Unit Types and categories."),
            frappe.PermissionError,
        )
    return rows


def resolve(
    context,
    unit_types=None,
    unit_categories=None,
    inventory_type="",
    *,
    public=False,
    preview_rules=None,
):
    """Trusted controllers resolve from actual links, not a browser-provided schema."""
    if context not in CONTEXTS:
        _invalid("Invalid form context.")
    if context == "Owner" or inventory_type == "Rent":
        inventory_type = "Resale"
    if inventory_type not in SOURCES:
        _invalid("Invalid inventory source.")
    types, categories = _names(unit_types), _names(unit_categories)
    if context != "Interest" and (len(types) > 1 or len(categories) > 1):
        _invalid("A Unit may have only one Unit Type and category.")
    settings = frappe.get_cached_doc(SETTINGS)
    rules = json.loads(settings.form_rules or "[]")
    if preview_rules is not None:
        _manager()
        rules = _normalize(preview_rules, _catalog())
    rows = _rows(TYPE, types, TYPE_FIELDS, public)
    if context != "Interest" and rows:
        if categories and rows[0].get("unit_category") != categories[0]:
            _invalid("The Unit Type does not belong to this category.")
        categories = []
    broad = _rows(CATEGORY, categories, ["name"], public)
    index = defaultdict(list)
    for row in rules:
        index[row["scope"], row["target"], row["inventory_type"], row["context"]].append(row)
    branches = [_branch(index, context, inventory_type, r.get("unit_category"), r["name"]) for r in rows]
    # A broad category includes its active, readable type exceptions. Do not
    # materialize child rows in the saved request or expose them in type_settings.
    children = defaultdict(list)
    if (
        broad
        and context == "Interest"
        and any(
            scope == "Type" and workflow == context and source in ("", inventory_type)
            for scope, _, source, workflow in index
        )
    ):
        for child in frappe.get_list(
            TYPE,
            filters={
                "unit_category": ["in", [r["name"] for r in broad]],
                "is_active": 1,
            },
            fields=["name", "unit_category"],
            limit_page_length=0,
        ):
            children[child["unit_category"]].append(child["name"])
    for category in broad:
        name = category["name"]
        for child in children.get(name) or [""]:
            branches.append(_branch(index, context, inventory_type, name, child))
    fields = _merge(branches or [_branch(index, context, inventory_type)])
    if context != "Interest" and (not rows or not rows[0].get("can_exist_outside_compound")):
        for key in GEOGRAPHY.intersection(fields):
            fields[key]["mode"] = "Default"
    return {
        "revision": settings.revision or "0",
        "fields": fields,
        "type_settings": rows,
        "market": market_rules(settings),
    }


@frappe.whitelist()
def get_form_schema(
    context,
    unit_types=None,
    unit_categories=None,
    inventory_type="",
    preview_rules=None,
):
    if context not in CONTEXTS:
        _invalid("Invalid form context.")
    dt = {"Interest": "Lead Interest", "Owner": "CRM Lead", "Unit": UNIT}[context]
    if not frappe.session.user or frappe.session.user == "Guest" or not frappe.has_permission(dt, "read"):
        frappe.throw(_("Not permitted to view this form."), frappe.PermissionError)
    return resolve(
        context,
        unit_types,
        unit_categories,
        inventory_type,
        public=True,
        preview_rules=preview_rules,
    )


def _applicable(doc, settings, key):
    land = settings.get("is_land")
    if key in ROOMS | {"has_driver_room", "has_nanny_room"} and (
        land or not settings.get("room_counts_applicable")
    ):
        return False
    if land and (key in LAND_OMISSIONS or (key == "bua" and doc.get("is_empty_land"))):
        return False
    # The Unit controller validates/derives this value from the Compound.
    return not (key == "developer" and doc.get("project"))


def _present(key, value, doc):
    if value is None or not str(value).strip():
        return False
    if key not in NUMERIC:
        return True
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        return False
    if not number.is_finite():
        return False
    if key == "floor":
        return number >= 0 and number == number.to_integral_value()
    if key in ROOMS:
        return number == number.to_integral_value() and (
            number > 0 or (number == 0 and doc.get("room_counts_confirmed") in (1, "1", True))
        )
    if key == "number_of_floors":
        return number > 0 and number == number.to_integral_value()
    return number > 0


def validate_unit_policy(doc):
    from real_estate_crm_customs.workflow_context import unit_mutation_mode

    operation = unit_mutation_mode()
    if frappe.flags.in_migrate or (operation and operation != "owner_intake"):
        return
    if not doc.get("physical_unit_type") or not frappe.get_cached_doc(SETTINGS).form_rules:
        return
    watched = (
        NUMERIC
        | GEOGRAPHY
        | FLAGS
        | {
            "physical_unit_type",
            "inventory_type",
            "room_counts_confirmed",
            "is_empty_land",
            "destination",
            "finishing_type",
            "delivery_date",
            "area_uom",
            "unit_number",
        }
    )
    if not doc.is_new() and not any(doc.has_value_changed(k) for k in watched):
        return  # historical counters, pricing and evidence updates don't reopen intake
    schema = resolve(
        "Owner" if operation == "owner_intake" else "Unit",
        [doc.physical_unit_type],
        inventory_type=doc.get("inventory_type") or "",
    )
    settings = next(iter(schema["type_settings"]), {})
    for key, rule in schema["fields"].items():
        mode, value = rule["mode"], doc.get(key)
        label = rule["label"] or doc.meta.get_label(key)
        if mode in ("Hidden", "Read Only"):
            if key == "developer" and (
                doc.get("project") or (not doc.is_new() and doc.has_value_changed("project") and not value)
            ):
                continue  # validated Compound projection, not an editable input
            changed = (
                value not in (None, "", False, 0, "0", "0.0") if doc.is_new() else doc.has_value_changed(key)
            )
            if changed:
                frappe.throw(
                    _("{0} cannot be changed for this Unit Type.").format(label),
                    frappe.PermissionError,
                )
        if mode == "Required" and _applicable(doc, settings, key) and not _present(key, value, doc):
            frappe.throw(
                _("Complete the required field: {0}.").format(label),
                frappe.ValidationError,
            )
