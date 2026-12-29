"""Idempotent master-data setup used by installation and upgrade migrations."""

import frappe


DEFAULT_UNIT_TYPES = {
    "Villa": "VIL",
    "Chalet": "CHL",
    "Apartment": "APT",
    "Duplex": "DUP",
    "Penthouse": "PEN",
    "Studio": "STD",
    "Townhouse": "TWN",
}
UNIT_TYPE_ALIASES = {"Standalone Villa": "Villa"}

# Exact master identities, never substring guesses on user-created type names.
LAND_UNIT_TYPES = frozenset({
    "Land",  # Supported legacy master; existing linked Units remain unchanged.
    "Residential Land", "Commercial Land", "Administrative Land", "Industrial Land",
    "Agricultural Land", "Tourism Land", "Mixed-Use Land", "Coastal Land",
    "Hotel Development Land", "Educational Land", "Medical Land", "Logistics Land",
    "Investment Land", "Recreational Land", "Infrastructure Land", "Desert Land",
    "Farm Land", "Development Plot", "Subdivided Plot", "Large Development Parcel",
    "Tourism Development Land",
})
STANDALONE_UNIT_TYPES = LAND_UNIT_TYPES | frozenset({
    "Gas Station", "Petrol Station", "Private School",
    "International School", "Language School", "Public School", "Vocational School",
    "School Building", "Religious School",
})


def unit_type_intake_defaults(type_name, category=None):
    """Defaults for new masters; managers can later change every policy flag."""
    return {
        "is_land": int(type_name in LAND_UNIT_TYPES),
        "can_exist_outside_compound": int(type_name in STANDALONE_UNIT_TYPES),
        "room_counts_applicable": int(category == "Residential" or type_name in DEFAULT_UNIT_TYPES),
    }


def ensure_unit_intake_type_defaults():
    """Run once at install/upgrade, not on every migrate (preserve configuration)."""
    if not frappe.db.exists("DocType", "Real Estate Unit Type"):
        return 0
    meta = frappe.get_meta("Real Estate Unit Type")
    if not all(meta.has_field(field) for field in ("can_exist_outside_compound", "room_counts_applicable")):
        return 0
    changed = 0
    from real_estate_crm_customs.unit_taxonomy import DEFAULT_UNIT_CATEGORIES
    categories = {name: category for category, _code, types in DEFAULT_UNIT_CATEGORIES for name, _abbr in types}
    for row in frappe.get_all("Real Estate Unit Type", fields=["name", "unit_category", "can_exist_outside_compound", "room_counts_applicable"]):
        if row.name not in categories and row.name not in DEFAULT_UNIT_TYPES:
            continue
        defaults = unit_type_intake_defaults(row.name, categories.get(row.name))
        if not meta.has_field("is_land"):
            defaults.pop("is_land")
        updates = {key: value for key, value in defaults.items() if row.get(key) != value}
        if updates:
            frappe.db.set_value("Real Estate Unit Type", row.name, updates, update_modified=False)
            changed += 1
    return changed


def ensure_land_type_defaults():
    """One-time additive upgrade; never change individual Units or other flags."""
    if not frappe.db.exists("DocType", "Real Estate Unit Type"):
        return 0
    if not frappe.get_meta("Real Estate Unit Type").has_field("is_land"):
        return 0
    changed = 0
    rows = frappe.get_all("Real Estate Unit Type", filters={"name": ["in", sorted(LAND_UNIT_TYPES)]},
                          fields=["name", "is_land"], limit_page_length=0)
    for row in rows:
        if row.name not in LAND_UNIT_TYPES or row.get("is_land") in (1, "1", True):
            continue
        frappe.db.savepoint("land_type_defaults")
        try:
            frappe.db.set_value("Real Estate Unit Type", row.name, "is_land", 1, update_modified=False)
            changed += 1
        except Exception:
            frappe.db.rollback(save_point="land_type_defaults")
            frappe.log_error(title="Land Unit Type needs review",
                             message="Land applicability was not initialized for " + row.name)
    return changed


def ensure_default_unit_types():
    if not frappe.db.exists("DocType", "Real Estate Unit Type"):
        return
    for name, abbreviation in DEFAULT_UNIT_TYPES.items():
        if frappe.db.exists("Real Estate Unit Type", name):
            continue
        frappe.get_doc(
            {
                "doctype": "Real Estate Unit Type",
                "unit_type_name": name,
                "abbreviation": abbreviation,
                "is_active": 1,
                **unit_type_intake_defaults(name, "Residential"),
            }
        ).insert(ignore_permissions=True)


def ensure_legacy_unit_type(value):
    legacy_type = " ".join(str(value or "").strip().split())
    if not legacy_type:
        return None
    canonical_type = UNIT_TYPE_ALIASES.get(legacy_type, legacy_type)
    if frappe.db.exists("Real Estate Unit Type", canonical_type):
        return canonical_type
    abbreviation = "".join(
        character for character in canonical_type if character.isalnum()
    )[:4].upper() or "UNIT"
    frappe.get_doc(
        {
            "doctype": "Real Estate Unit Type",
            "unit_type_name": canonical_type,
            "abbreviation": abbreviation,
            "is_active": 1,
            **unit_type_intake_defaults(canonical_type),
        }
    ).insert(ignore_permissions=True)
    return canonical_type


def ensure_default_unit_categories():
    """Create the default Unit Category / Unit Type taxonomy.

    This is called once per site (install, or the upgrade patch), not on every
    migrate, so categories or types a user later deletes are not re-created.
    Existing records are never renamed or overwritten; an existing Unit Type
    only gets a category when it has none.
    """
    result = {"categories": 0, "unit_types": 0, "assigned": 0}
    if not frappe.db.exists("DocType", "Real Estate Unit Category"):
        return result
    from real_estate_crm_customs.unit_taxonomy import DEFAULT_UNIT_CATEGORIES

    has_category_field = frappe.get_meta("Real Estate Unit Type").has_field("unit_category")
    for category_name, category_abbreviation, unit_types in DEFAULT_UNIT_CATEGORIES:
        if not frappe.db.exists("Real Estate Unit Category", category_name):
            frappe.get_doc(
                {
                    "doctype": "Real Estate Unit Category",
                    "category_name": category_name,
                    "abbreviation": category_abbreviation,
                    "is_active": 1,
                }
            ).insert(ignore_permissions=True)
            result["categories"] += 1
        if not has_category_field:
            continue
        for type_name, abbreviation in unit_types:
            existing = frappe.db.get_value(
                "Real Estate Unit Type", type_name, ["name", "unit_category"], as_dict=True
            )
            if existing:
                if not existing.unit_category:
                    frappe.db.set_value(
                        "Real Estate Unit Type",
                        existing.name,
                        "unit_category",
                        category_name,
                        update_modified=False,
                    )
                    result["assigned"] += 1
                continue
            frappe.get_doc(
                {
                    "doctype": "Real Estate Unit Type",
                    "unit_type_name": type_name,
                    "unit_category": category_name,
                    "abbreviation": abbreviation,
                    "is_active": 1,
                    **unit_type_intake_defaults(type_name, category_name),
                }
            ).insert(ignore_permissions=True)
            result["unit_types"] += 1
    return result
