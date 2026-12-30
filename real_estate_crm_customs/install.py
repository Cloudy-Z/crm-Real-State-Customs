import json

import frappe
from frappe.custom.doctype.custom_field.custom_field import create_custom_fields

from real_estate_crm_customs.lead_role_migration import (
    enforce_canonical_party_role_schema,
)
from real_estate_crm_customs.master_data import ensure_default_unit_categories, ensure_default_unit_types


def _fixture_custom_field_definitions(*doctypes):
    """Load stable Custom Field metadata from the exported fixture source of truth."""
    fixture_path = frappe.get_app_path("real_estate_crm_customs", "fixtures", "custom_field.json")
    with open(fixture_path, encoding="utf-8") as fixture_file:
        records = json.load(fixture_file)
    requested = set(doctypes)
    grouped = {}
    for record in records:
        doctype = record.get("dt")
        if doctype not in requested:
            continue
        field = {
            key: value
            for key, value in record.items()
            if key not in {"doctype", "dt", "name", "owner", "creation", "modified", "modified_by"}
        }
        grouped.setdefault(doctype, []).append(field)
    return grouped


# The December 29 physical-property block is shared by all intake surfaces.
UNIT_CRITERIA_FIELDS = ['unit_category', 'inventory_type', 'physical_unit_type', 'destination', 'developer', 'project', 'finishing_type', 'delivery_date', 'unit_number']

UNIT_DIMENSION_FIELDS = ['floor', 'number_of_floors', 'bua', 'area_uom', 'land_area', 'garden_area', 'roof_area', 'terrace_area']

UNIT_SPEC_FIELDS = ['bedrooms', 'bathrooms', 'has_nanny_room', 'has_driver_room', 'has_storage_room', 'has_parking', 'status']

UNIT_EXTRA_FIELDS = ['fast_selling', 'room_counts_confirmed', 'installments_status', 'is_empty_land']


def unit_property_layout_section(name, owner_intake=False):
    """Keep core/location, dimensions and specs in exactly three columns."""
    return {
        'label': 'Property Details', 'name': name, 'opened': True,
        'columns': [
            {'name': f'{name}_core', 'fields': list(UNIT_CRITERIA_FIELDS)},
            {'name': f'{name}_dimensions', 'fields': list(UNIT_DIMENSION_FIELDS)},
            {'name': f'{name}_specs', 'fields': [field for field in UNIT_SPEC_FIELDS if not (owner_intake and field == 'status')]},
        ],
    }


UNIT_FINANCE_FIELDS = ['over_type', 'over_price', 'paid', 'remaining', 'total_at_contract', 'down_payment', 'total_selling_price', 'maintenance_included', 'paid_maintenance', 'remaining_maintenance', 'total_maintenance', 'rental_monthly_rate', 'rental_daily_rate']

LEGACY_LEAD_PREFERENCE_FIELDS = ['buyer_requirements_section', 'buyer_budget', 'budget_currency', 'inventory_search_scope', 'preferred_unit_type', 'preferred_destination', 'preferred_developer', 'preferred_compound', 'preferred_finishing_type', 'preferred_delivery_time', 'preferred_delivery_date', 'interested_in_units']


LEAD_CONTACT_LAYOUT_FIELDS = [
    "lead_name",
    "mobile_no",
    "whatsapp_number",
    "job_title",
    "selection_tier",
]

LEAD_EVENT_LAYOUT_FIELDS = []  # Deprecated: event tracking now uses native Events

LEAD_REAL_ESTATE_LAYOUT_FIELDS = [
    'party_type',
    'owner_intent',
    'investor',
]


LEAD_CALL_FLAGS_LAYOUT_FIELDS = [
    "no_answer_consecutive_count",
    "no_answer_total_count",
    "last_call_outcome",
    "last_call_at",
]

DEFAULT_CRM_LEAD_SIDE_PANEL_LAYOUT = [
    {
        "label": "Contact & Details",
        "name": "contact_details_section",
        "opened": True,
        "columns": [
            {
                "name": "column_contact_details",
                "fields": [
                    "first_name",
                    "last_name",
                    "email",
                    "mobile_no",
                    "whatsapp_number",
                    "lead_owner",
                    "source",
                    "job_title",
                    "party_type",
                    "owner_intent",
                    "investor",
                    "selection_tier",
                ],
            }
        ],
    },
]

# Owner intake is a distinct transform, not a new upstream CRM Fields Layout.type.
OWNER_UNIT_INTAKE_LAYOUT = [
    {'label': 'Owner', 'name': 'owner_unit_identity_section', 'opened': True,
     'columns': [{'name': 'column_owner_unit_identity_section', 'fields': ['owner_lead', 'listing_purpose']}]},
    unit_property_layout_section('owner_unit_property_section', owner_intake=True),
    {'label': 'Additional Flags', 'name': 'owner_unit_flags_section', 'opened': True,
     'columns': [{'name': 'column_owner_unit_flags_section', 'fields': list(UNIT_EXTRA_FIELDS)}]},
    {'label': 'Owner Pricing', 'name': 'owner_unit_pricing_section', 'opened': True,
     'columns': [{'name': 'column_owner_unit_pricing_section', 'fields': ['pricing_method']}]},
    {'label': 'Financial Information', 'name': 'owner_unit_financial_section', 'opened': True,
     'columns': [{'name': 'column_owner_unit_financial_section', 'fields': list(UNIT_FINANCE_FIELDS)}]},
]


# Keep installed portal defaults literal-compatible for schema auditing. Tests
# check their three property columns against the shared Owner intake contract.
REAL_ESTATE_FIELD_LAYOUTS = {
    "Property Developer-Quick Entry": {
        "doctype": "Property Developer",
        "type": "Quick Entry",
        "layout": [
            {
                "label": "Developer Information",
                "name": "developer_section",
                "columns": [
                    {"name": "column_developer_a", "fields": ["developer_name", "founded_year"]},
                    {"name": "column_developer_b", "fields": ["company_registration", "founders"]},
                ],
            }
        ],
    },
    "Property Developer-Data Fields": {
        "doctype": "Property Developer",
        "type": "Data Fields",
        "layout": [
            {
                "label": "Developer Information",
                "name": "developer_data_section",
                "opened": True,
                "columns": [
                    {
                        "name": "column_developer_data_a",
                        "fields": ["developer_name", "founded_year", "company_registration"],
                    },
                    {
                        "name": "column_developer_data_b",
                        "fields": ["description"],
                    },
                ],
            },
            {
                "label": "Founders",
                "name": "developer_founders_data_section",
                "opened": True,
                "columns": [
                    {
                        "name": "column_developer_founders_data",
                        "fields": ["founders"],
                    }
                ],
            },
        ],
    },
    "Real Estate Destination-Quick Entry": {
        "doctype": "Real Estate Destination",
        "type": "Quick Entry",
        "layout": [
            {
                "label": "Destination Information",
                "name": "destination_section",
                "columns": [
                    {"name": "column_destination_a", "fields": ["destination_name", "destination_code", "country"]},
                    {"name": "column_destination_b", "fields": ["is_active", "description"]},
                ],
            }
        ],
    },
    "Real Estate Destination-Data Fields": {
        "doctype": "Real Estate Destination",
        "type": "Data Fields",
        "layout": [
            {
                "label": "Destination Information",
                "name": "destination_data_section",
                "opened": True,
                "columns": [
                    {
                        "name": "column_destination_data_a",
                        "fields": ["destination_name", "destination_code", "country", "is_active"],
                    },
                    {
                        "name": "column_destination_data_b",
                        "fields": ["description"],
                    },
                ],
            }
        ],
    },
    "Real Estate Project-Quick Entry": {
        "doctype": "Real Estate Project",
        "type": "Quick Entry",
        "layout": [
            {
                "label": "Compound Information",
                "name": "compound_section",
                "columns": [
                    {"name": "column_compound_a", "fields": ["project_name", "record_type", "parent_compound", "developer", "destination"]},
                    {"name": "column_compound_b", "fields": ["status", "compound_area", "compound_area_unit", "source_url"]},
                    {"name": "column_compound_c", "fields": ["available_unit_types", "amenities", "master_plan", "description"]},
                ],
            }
        ],
    },
    "Real Estate Unit-Quick Entry": {'doctype': 'Real Estate Unit',
     'type': 'Quick Entry',
     'layout': [{'label': 'Unit Identity',
                 'name': 'unit_identity_section', 'opened': True,
                 'columns': [{'name': 'column_unit_identity_section', 'fields': ['owner_lead', 'listing_purpose']}]},
                {'label': 'Property Details',
                 'name': 'unit_property_section',
                 'opened': True,
                 'columns': [{'name': 'unit_property_section_core',
                              'fields': ['unit_category',
                                         'inventory_type',
                                         'physical_unit_type',
                                         'destination',
                                         'developer',
                                         'project',
                                         'finishing_type',
                                         'delivery_date',
                                         'unit_number']},
                             {'name': 'unit_property_section_dimensions',
                              'fields': ['floor',
                                         'number_of_floors',
                                         'bua',
                                         'area_uom',
                                         'land_area',
                                         'garden_area',
                                         'roof_area',
                                         'terrace_area']},
                             {'name': 'unit_property_section_specs',
                              'fields': ['bedrooms',
                                         'bathrooms',
                                         'has_nanny_room',
                                         'has_driver_room',
                                         'has_storage_room',
                                         'has_parking',
                                         'status']}]},
                {'label': 'Additional Flags', 'name': 'unit_flags_section', 'opened': True,
                 'columns': [{'name': 'column_unit_flags_section', 'fields': ['fast_selling', 'room_counts_confirmed', 'installments_status', 'is_empty_land']}]},
                {'label': 'Financial Information',
                 'name': 'unit_financial_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_financial_section',
                              'fields': ['over_type',
                                         'over_price',
                                         'paid',
                                         'remaining',
                                         'total_at_contract',
                                         'down_payment',
                                         'total_selling_price',
                                         'maintenance_included',
                                         'paid_maintenance',
                                         'remaining_maintenance',
                                         'total_maintenance',
                                         'rental_monthly_rate',
                                         'rental_daily_rate']}]},
                {'label': 'Owner Pricing',
                 'name': 'unit_owner_intake_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_owner_intake_section', 'fields': ['pricing_method']}]}]},
    "Real Estate Unit-Side Panel": {'doctype': 'Real Estate Unit',
     'type': 'Side Panel',
     'layout': [{'label': 'Unit Summary',
                 'name': 'unit_summary_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_summary_section',
                              'fields': ['unit_number',
                                         'sku',
                                         'unit_category',
                                         'inventory_type',
                                         'physical_unit_type',
                                         'destination',
                                         'developer',
                                         'project',
                                         'finishing_type',
                                         'delivery_date',
                                         'bedrooms',
                                         'has_nanny_room',
                                         'status',
                                         'fast_selling',
                                         'total_selling_price',
                                         'rental_monthly_rate',
                                         'owner_lead']}]}]},
    "Real Estate Unit-Data Fields": {'doctype': 'Real Estate Unit',
     'type': 'Data Fields',
     'layout': [{'label': 'Unit Identity',
                 'name': 'unit_identity_data_section', 'opened': True,
                 'columns': [{'name': 'column_unit_identity_data_section', 'fields': ['sku', 'owner_lead', 'listing_purpose']}]},
                {'label': 'Property Details',
                 'name': 'unit_property_data_section',
                 'opened': True,
                 'columns': [{'name': 'unit_property_data_section_core',
                              'fields': ['unit_category',
                                         'inventory_type',
                                         'physical_unit_type',
                                         'destination',
                                         'developer',
                                         'project',
                                         'finishing_type',
                                         'delivery_date',
                                         'unit_number']},
                             {'name': 'unit_property_data_section_dimensions',
                              'fields': ['floor',
                                         'number_of_floors',
                                         'bua',
                                         'area_uom',
                                         'land_area',
                                         'garden_area',
                                         'roof_area',
                                         'terrace_area']},
                             {'name': 'unit_property_data_section_specs',
                              'fields': ['bedrooms',
                                         'bathrooms',
                                         'has_nanny_room',
                                         'has_driver_room',
                                         'has_storage_room',
                                         'has_parking',
                                         'status']}]},
                {'label': 'Additional Flags', 'name': 'unit_flags_data_section', 'opened': True,
                 'columns': [{'name': 'column_unit_flags_data_section', 'fields': ['fast_selling', 'room_counts_confirmed', 'installments_status', 'is_empty_land']}]},
                {'label': 'Location and Delivery Summary', 'name': 'unit_summary_data_section', 'opened': True,
                 'columns': [{'name': 'column_unit_summary_data_section', 'fields': ['delivery_status', 'delivery_timing_status', 'handover_confirmed', 'handover_confirmed_on', 'handover_confirmed_by', 'master_compound']}]},
                {'label': 'Financial Information',
                 'name': 'unit_financial_data_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_financial_data_section',
                              'fields': ['over_type',
                                         'over_price',
                                         'paid',
                                         'remaining',
                                         'total_at_contract',
                                         'down_payment',
                                         'total_selling_price',
                                         'maintenance_included',
                                         'paid_maintenance',
                                         'remaining_maintenance',
                                         'total_maintenance',
                                         'rental_monthly_rate',
                                         'rental_daily_rate']}]},
                {'label': 'Unit Evidence',
                 'name': 'unit_evidence_data_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_evidence_data_section',
                              'fields': ['unit_layout', 'payment_sheet', 'unit_photo', 'building_design']}]},
                {'label': 'Owner Listing Workflow',
                 'name': 'unit_owner_listing_data_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_owner_listing_data_section',
                              'fields': ['pricing_method',
                                         'listing_status',
                                         'listing_status_reason',
                                         'proposed_over_price',
                                         'proposed_monthly_rent',
                                         'proposed_daily_rent',
                                         'pricing_basis',
                                         'price_proposed_on',
                                         'listed_on',
                                         'last_verified_on',
                                         'next_verification_due']}]},
                {'label': 'Owner Documents and Listing Agreement',
                 'name': 'unit_owner_documents_data_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_owner_documents_data_section',
                              'fields': ['owner_documents',
                                         'listing_agreement_type',
                                         'listing_agreement_reference',
                                         'listing_agreement_signed_on',
                                         'listing_agreement_expires_on',
                                         'listing_commission_percent',
                                         'listing_agreement_file']}]},
                {'label': 'Buyer Interest Insights',
                 'name': 'unit_buyer_interest_data_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_buyer_interest_data_section',
                              'fields': ['active_buyer_interest_count', 'total_buyer_interest_count']}]},
                {'label': 'Scheduled Showings',
                 'name': 'unit_showings_data_section',
                 'opened': True,
                 'columns': [{'name': 'column_unit_showings_data_section',
                              'fields': ['scheduled_showings']}]}]},
    "Real Estate Project-Side Panel": {
        "doctype": "Real Estate Project",
        "type": "Side Panel",
        "layout": [
            {
                "label": "Compound Summary",
                "name": "compound_summary_section",
                "opened": True,
                "columns": [
                    {"name": "column_compound_summary", "fields": ["project_name", "record_type", "parent_compound", "developer", "destination", "status", "compound_area", "compound_area_unit"]}
                ],
            }
        ],
    },
    "Real Estate Project-Data Fields": {
        "doctype": "Real Estate Project",
        "type": "Data Fields",
        "layout": [
            {
                "label": "Compound Information",
                "name": "compound_data_section",
                "opened": True,
                "columns": [
                    {"name": "column_compound_data_a", "fields": ["project_name", "record_type", "parent_compound", "developer", "destination", "status"]},
                    {"name": "column_compound_data_b", "fields": ["compound_area", "compound_area_unit", "master_plan", "source_url", "description"]},
                    {"name": "column_compound_data_c", "fields": ["available_unit_types", "amenities", "phases"]},
                ],
            }
        ],
    },
    "Real Estate Unit Type-Quick Entry": {
        "doctype": "Real Estate Unit Type",
        "type": "Quick Entry",
        "layout": [
            {
                "label": "Unit Type Information",
                "name": "unit_type_section",
                "columns": [
                    {
                        "name": "column_unit_type_a",
                        "fields": ["unit_type_name", "unit_category", "abbreviation", "is_active", "can_exist_outside_compound", "room_counts_applicable", "is_land"],
                    }
                ],
            }
        ],
    },
    "Real Estate Unit Type-Data Fields": {
        "doctype": "Real Estate Unit Type",
        "type": "Data Fields",
        "layout": [
            {
                "label": "Unit Type Information",
                "name": "unit_type_data_section",
                "opened": True,
                "columns": [
                    {
                        "name": "column_unit_type_data",
                        "fields": ["unit_type_name", "unit_category", "abbreviation", "is_active", "can_exist_outside_compound", "room_counts_applicable", "is_land"],
                    }
                ],
            }
        ],
    },
    "Real Estate Unit Category-Quick Entry": {
        "doctype": "Real Estate Unit Category",
        "type": "Quick Entry",
        "layout": [
            {
                "label": "Unit Category Information",
                "name": "unit_category_section",
                "columns": [
                    {
                        "name": "column_unit_category_a",
                        "fields": ["category_name", "abbreviation", "is_active", "description"],
                    }
                ],
            }
        ],
    },
    "Real Estate Unit Category-Data Fields": {
        "doctype": "Real Estate Unit Category",
        "type": "Data Fields",
        "layout": [
            {
                "label": "Unit Category Information",
                "name": "unit_category_data_section",
                "opened": True,
                "columns": [
                    {
                        "name": "column_unit_category_data_a",
                        "fields": ["category_name", "abbreviation", "is_active"],
                    },
                    {
                        "name": "column_unit_category_data_b",
                        "fields": ["description"],
                    },
                ],
            }
        ],
    },
    "Real Estate Amenity-Quick Entry": {
        "doctype": "Real Estate Amenity",
        "type": "Quick Entry",
        "layout": [
            {
                "label": "Amenity Information",
                "name": "amenity_section",
                "columns": [
                    {
                        "name": "column_amenity_a",
                        "fields": ["amenity_name", "description"],
                    }
                ],
            }
        ],
    },
    "Real Estate Amenity-Data Fields": {
        "doctype": "Real Estate Amenity",
        "type": "Data Fields",
        "layout": [
            {
                "label": "Amenity Information",
                "name": "amenity_data_section",
                "opened": True,
                "columns": [
                    {
                        "name": "column_amenity_data",
                        "fields": ["amenity_name", "description"],
                    }
                ],
            }
        ],
    },
}

REAL_ESTATE_STANDARD_VIEWS = [
    {
        "label": "Property Developers",
        "dt": "Property Developer",
        "route_name": "Property Developers",
        "icon": "building",
        "columns": [
            {"label": "Developer Name", "type": "Data", "key": "developer_name", "width": "16rem"},
            {"label": "Founded In", "type": "Date", "key": "founded_year", "width": "10rem"},
            {"label": "Company Registration", "type": "Data", "key": "company_registration", "width": "16rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "developer_name", "founded_year", "company_registration", "modified"],
    },
    {
        "label": "Destinations",
        "dt": "Real Estate Destination",
        "route_name": "Real Estate Destinations",
        "icon": "map-pin",
        "columns": [
            {"label": "Destination", "type": "Data", "key": "destination_name", "width": "16rem"},
            {"label": "Code", "type": "Data", "key": "destination_code", "width": "10rem"},
            {"label": "Active", "type": "Check", "key": "is_active", "width": "8rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "destination_name", "destination_code", "is_active", "modified"],
    },
    {
        "label": "Compounds",
        "dt": "Real Estate Project",
        "route_name": "Real Estate Projects",
        "icon": "building-2",
        "columns": [
            {"label": "Compound Name", "type": "Data", "key": "project_name", "width": "14rem"},
            {"label": "Record Type", "type": "Select", "key": "record_type", "width": "8rem"},
            {"label": "Parent Compound", "type": "Link", "key": "parent_compound", "width": "14rem"},
            {"label": "Destination", "type": "Link", "key": "destination", "width": "14rem"},
            {"label": "Developer", "type": "Link", "key": "developer", "width": "14rem"},
            {"label": "Status", "type": "Select", "key": "status", "width": "10rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "project_name", "record_type", "parent_compound", "destination", "developer", "status", "modified"],
    },
    {
        "label": "Real Estate Units",
        "dt": "Real Estate Unit",
        "route_name": "Real Estate Units",
        "icon": "home",
        "columns": [
            {"label": "Unit Number", "type": "Data", "key": "unit_number", "width": "10rem"},
            {"label": "Compound", "type": "Link", "key": "project", "width": "14rem"},
            {"label": "Destination", "type": "Link", "key": "destination", "width": "14rem"},
            {"label": "Inventory Type", "type": "Select", "key": "inventory_type", "width": "10rem"},
            {"label": "Unit Type", "type": "Link", "key": "physical_unit_type", "width": "10rem"},
            {"label": "Availability", "type": "Select", "key": "status", "width": "10rem"},
            {"label": "Total Selling Price", "type": "Currency", "key": "total_selling_price", "width": "10rem"},
            {"label": "Monthly Rent", "type": "Currency", "key": "rental_monthly_rate", "width": "10rem"},
            {"label": "Fast Selling", "type": "Check", "key": "fast_selling", "width": "8rem"},
            {"label": "Owner Lead", "type": "Link", "key": "owner_lead", "width": "14rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "unit_number", "sku", "project", "master_compound", "destination", "developer", "inventory_type", "unit_category", "physical_unit_type", "status", "fast_selling", "total_selling_price", "rental_monthly_rate", "owner_lead", "delivery_date", "delivery_month", "delivery_status", "delivery_timing_status", "modified"],
    },
    {
        "label": "Unit Types",
        "dt": "Real Estate Unit Type",
        "route_name": "Real Estate Unit Types",
        "icon": "shapes",
        "columns": [
            {"label": "Unit Type", "type": "Data", "key": "unit_type_name", "width": "16rem"},
            {"label": "Unit Category", "type": "Link", "key": "unit_category", "width": "16rem"},
            {"label": "Abbreviation", "type": "Data", "key": "abbreviation", "width": "10rem"},
            {"label": "Active", "type": "Check", "key": "is_active", "width": "8rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "unit_type_name", "unit_category", "abbreviation", "is_active", "modified"],
    },
    {
        "label": "Unit Categories",
        "dt": "Real Estate Unit Category",
        "route_name": "Real Estate Unit Categories",
        "icon": "layers",
        "columns": [
            {"label": "Unit Category", "type": "Data", "key": "category_name", "width": "18rem"},
            {"label": "Abbreviation", "type": "Data", "key": "abbreviation", "width": "10rem"},
            {"label": "Active", "type": "Check", "key": "is_active", "width": "8rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "category_name", "abbreviation", "is_active", "modified"],
    },
    {
        "label": "Amenities",
        "dt": "Real Estate Amenity",
        "route_name": "Real Estate Amenities",
        "icon": "sparkles",
        "columns": [
            {"label": "Amenity", "type": "Data", "key": "amenity_name", "width": "16rem"},
            {"label": "Description", "type": "Small Text", "key": "description", "width": "24rem"},
            {"label": "Last Modified", "type": "Datetime", "key": "modified", "width": "8rem"},
        ],
        "rows": ["name", "amenity_name", "description", "modified"],
    },
]

REAL_ESTATE_QUICK_FILTERS = {
    "CRM Lead": ['lead_name', 'email', 'status', 'source', 'party_type', 'owner_intent', 'investor', 'lead_owner', 'selection_tier'],
    "Real Estate Unit": ['unit_number', 'sku', 'project', 'master_compound', 'destination', 'developer', 'inventory_type', 'unit_category', 'physical_unit_type', 'floor', 'finishing_type', 'status', 'delivery_status', 'delivery_month', 'delivery_timing_status', 'owner_lead', 'fast_selling'],
    "Property Developer": ["developer_name", "founded_year", "company_registration"],
    "Real Estate Project": ["project_name", "record_type", "parent_compound", "destination", "developer", "status"],
    "Real Estate Destination": ["destination_name", "destination_code", "country", "is_active"],
    "Real Estate Unit Type": ["unit_type_name", "unit_category", "abbreviation", "is_active", "can_exist_outside_compound", "room_counts_applicable", "is_land"],
    "Real Estate Unit Category": ["category_name", "is_active"],
    "Real Estate Amenity": ["amenity_name"],
}


def after_install():
    sync_real_estate_crm_defaults()
    # The default taxonomy is seeded once; later migrations never re-create
    # categories or types a user has deleted.
    ensure_default_unit_categories()


def after_migrate():
    sync_real_estate_crm_defaults()


def sync_real_estate_crm_defaults():
    ensure_module_def()
    ensure_default_unit_types()
    setup_crm_lead_custom_fields()
    setup_user_agent_custom_fields()
    ensure_real_estate_lead_statuses()
    enforce_crm_lead_phone_mandatory()
    enforce_crm_lead_status_read_only()
    apply_december_layout_contract()
    setup_real_estate_client_scripts()
    setup_crm_portal_defaults()
    migrate_standalone_lead_interests()
    # Post-model patches precede fixture Custom Field columns. Re-run the
    # idempotent data patch after fields and standalone promotion are available.
    from real_estate_crm_customs.patches.v16_0.closing_requirements_and_meetings import execute

    execute()
    # Owner listing lifecycle is a separate authority from Buyer Interests.
    # Its reconciliation is idempotent and never creates evidence facts.
    from real_estate_crm_customs.owner_workflow import reconcile_owner_workflow

    reconcile_owner_workflow()


def migrate_standalone_lead_interests():
    """Idempotently promote legacy child rows and action JSON scopes after schema sync."""
    if not frappe.db.exists("DocType", "Lead Interest"):
        return
    from real_estate_crm_customs.interest_workflow import run_full_migration

    run_full_migration()


def ensure_module_def():
    if not frappe.db.exists("Module Def", "Real Estate CRM Customs"):
        doc = frappe.get_doc(
            {
                "doctype": "Module Def",
                "module_name": "Real Estate CRM Customs",
                "app_name": "real_estate_crm_customs",
                "custom": 0,
            }
        )
        doc.insert(ignore_permissions=True)


def setup_crm_lead_custom_fields():
    if not frappe.db.exists("DocType", "CRM Lead"):
        frappe.throw("CRM Lead DocType was not found. Install Frappe CRM before installing this custom app.")

    custom_fields = _fixture_custom_field_definitions("CRM Lead")
    _promote_varchar_custom_field_to_link(
        "CRM Lead",
        "preferred_unit_type",
        "Real Estate Unit Type",
    )
    create_custom_fields(custom_fields, update=True)
    enforce_canonical_party_role_schema()
    _deprecate_custom_field_metadata(
        "CRM Lead",
        (
            "mobile_country_code",
            "whatsapp_country_code",
            "no_answer_first_call",
            "no_answer_second_call",
            "is_interested",
            "is_not_interested",
            "area_unit",
            "preferred_area",
            "seller_property_section",
            "property_title",
            "target_asking_price",
            "property_code",
            "location_reference",
            "seller_compound",
            "seller_developer",
            "seller_unit_type",
            "unit_area",
            "seller_finishing_type",
            "property_documents",
            *LEGACY_LEAD_PREFERENCE_FIELDS,
        ),
    )
    frappe.clear_cache(doctype="CRM Lead")


def _promote_varchar_custom_field_to_link(doctype, fieldname, options):
    """Change metadata only for a varchar-backed Data/Select/Link field; preserve every value."""
    custom_field_name = f"{doctype}-{fieldname}"
    if not frappe.db.exists("Custom Field", custom_field_name):
        return
    fieldtype = frappe.db.get_value("Custom Field", custom_field_name, "fieldtype")
    if fieldtype not in {"Data", "Select", "Link"}:
        frappe.throw(
            f"Cannot safely migrate {custom_field_name} from {fieldtype} to Link without an explicit data migration."
        )
    frappe.db.set_value(
        "Custom Field",
        custom_field_name,
        {"fieldtype": "Link", "options": options},
        update_modified=False,
    )


def _deprecate_custom_field_metadata(doctype, fieldnames):
    """Hide legacy metadata without deleting its column or historical values."""
    for fieldname in fieldnames:
        cf_name = f"{doctype}-{fieldname}"
        if not frappe.db.exists("Custom Field", cf_name):
            if frappe.get_meta(doctype).has_field(fieldname):
                make_property_setter(doctype, fieldname, "hidden", "1", "Check")
                make_property_setter(doctype, fieldname, "read_only", "1", "Check")
            continue
        custom_field = frappe.get_doc("Custom Field", cf_name)
        custom_field.hidden = 1
        custom_field.read_only = 1
        custom_field.in_list_view = 0
        custom_field.in_standard_filter = 0
        custom_field.description = "Deprecated compatibility field; canonical data has been migrated where safe."
        custom_field.save(ignore_permissions=True)


def setup_user_agent_custom_fields():
    if not frappe.db.exists("DocType", "User"):
        return

    create_custom_fields(_fixture_custom_field_definitions("User"), update=True)
    frappe.clear_cache(doctype="User")


def ensure_real_estate_lead_statuses():
    if not frappe.db.exists("DocType", "CRM Lead Status"):
        return

    statuses = [
        {"lead_status": "New", "type": "Open", "color": "gray", "position": 5},
        {"lead_status": "Fresh Lead", "type": "Open", "color": "blue", "position": 10},
        {"lead_status": "Requested", "type": "Ongoing", "color": "orange", "position": 20},
        {"lead_status": "Matched", "type": "Ongoing", "color": "blue", "position": 28},
        # Owner-only rollups from owned Units. Buyer statuses remain derived
        # exclusively from standalone Lead Interest lifecycle records.
        {"lead_status": "Pricing", "type": "Ongoing", "color": "orange", "position": 22},
        {"lead_status": "Documents Pending", "type": "Ongoing", "color": "yellow", "position": 24},
        {"lead_status": "Listed", "type": "Ongoing", "color": "blue", "position": 26},
        {"lead_status": "Offer Sent", "type": "Ongoing", "color": "blue", "position": 30},
        {"lead_status": "Negotiating", "type": "Ongoing", "color": "yellow", "position": 40},
        # Offer Selected is retained if historic CRM metadata uses it, but is
        # never created as a current rollup target.
        {"lead_status": "Closing", "type": "Ongoing", "color": "orange", "position": 50},
        {"lead_status": "Closed Won", "type": "Won", "color": "green", "position": 60},
    ]
    for status in statuses:
        if frappe.db.exists("CRM Lead Status", status["lead_status"]):
            doc = frappe.get_doc("CRM Lead Status", status["lead_status"])
            changed = False
            for fieldname in ("type", "color", "position"):
                if doc.get(fieldname) != status[fieldname]:
                    doc.set(fieldname, status[fieldname])
                    changed = True
            if changed:
                doc.save(ignore_permissions=True)
            continue
        frappe.get_doc({"doctype": "CRM Lead Status", **status}).insert(ignore_permissions=True)


def enforce_crm_lead_phone_mandatory():
    """Ensure phone fields are correctly configured.

    This function is safe for both fresh installs and existing site upgrades:
    - Fresh install: only sets reqd=0 Property Setter (cleanup steps are no-ops)
    - Existing site: cleans up legacy Property Setters, indexes, and columns
    """

    # --- Legacy cleanup (no-ops on fresh install) ---
    # Remove any Property Setters that conflict with Phone fieldtype defaults
    legacy_ps_count = frappe.db.sql("""
        SELECT COUNT(*) FROM `tabProperty Setter`
        WHERE doc_type = 'CRM Lead'
        AND field_name IN ('phone', 'mobile_no')
        AND property IN ('reqd', 'hidden', 'unique', 'length')
    """)[0][0]
    if legacy_ps_count:
        frappe.db.sql("""
            DELETE FROM `tabProperty Setter`
            WHERE doc_type = 'CRM Lead'
            AND field_name IN ('phone', 'mobile_no')
            AND property IN ('reqd', 'hidden', 'unique', 'length')
        """)

    # Drop unique index if it exists (Phone fieldtype cannot be unique)
    try:
        indexes = frappe.db.sql("""
            SELECT INDEX_NAME FROM information_schema.STATISTICS
            WHERE TABLE_SCHEMA = DATABASE()
            AND TABLE_NAME = 'tabCRM Lead'
            AND COLUMN_NAME = 'mobile_no'
            AND NON_UNIQUE = 0
        """, as_dict=True)
        for idx in indexes:
            frappe.db.sql_ddl(f"ALTER TABLE `tabCRM Lead` DROP INDEX `{idx['INDEX_NAME']}`")
    except Exception:
        pass

    # Ensure column is varchar(140) — Phone fieldtype default
    # On fresh install, Frappe creates it correctly; on upgrade, it may be varchar(11)
    try:
        col_info = frappe.db.sql("""
            SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS
            WHERE TABLE_SCHEMA = DATABASE()
            AND TABLE_NAME = 'tabCRM Lead'
            AND COLUMN_NAME = 'mobile_no'
        """, as_dict=True)
        if col_info and col_info[0].get('CHARACTER_MAXIMUM_LENGTH', 140) < 140:
            frappe.db.sql_ddl("ALTER TABLE `tabCRM Lead` MODIFY `mobile_no` varchar(140) DEFAULT NULL")
    except Exception:
        pass

    # Same for whatsapp_number
    try:
        if frappe.db.has_column("CRM Lead", "whatsapp_number"):
            col_info = frappe.db.sql("""
                SELECT CHARACTER_MAXIMUM_LENGTH FROM information_schema.COLUMNS
                WHERE TABLE_SCHEMA = DATABASE()
                AND TABLE_NAME = 'tabCRM Lead'
                AND COLUMN_NAME = 'whatsapp_number'
            """, as_dict=True)
            if col_info and col_info[0].get('CHARACTER_MAXIMUM_LENGTH', 140) < 140:
                frappe.db.sql_ddl("ALTER TABLE `tabCRM Lead` MODIFY `whatsapp_number` varchar(140) DEFAULT NULL")
    except Exception:
        pass

    # --- Standard setup (runs on both fresh and upgrade) ---
    # Ensure mobile_no is explicitly not mandatory (client script handles validation)
    make_property_setter("CRM Lead", "mobile_no", "reqd", "0", "Check")
    if frappe.get_meta("CRM Lead").has_field("phone"):
        make_property_setter("CRM Lead", "phone", "hidden", "1", "Check")
        make_property_setter("CRM Lead", "phone", "reqd", "0", "Check")

    # Clear DocType cache so the schema changes take effect immediately
    frappe.clear_cache(doctype="CRM Lead")


def enforce_crm_lead_status_read_only():
    """Lead status is changed only by workflow APIs, never by direct form edits."""
    make_property_setter("CRM Lead", "status", "read_only", "1", "Check")
    frappe.clear_cache(doctype="CRM Lead")


def make_property_setter(doc_type, field_name, property_name, value, property_type):
    filters = {
        "doc_type": doc_type,
        "field_name": field_name,
        "property": property_name,
    }
    existing_name = frappe.db.get_value("Property Setter", filters, "name")
    if existing_name:
        doc = frappe.get_doc("Property Setter", existing_name)
    else:
        doc = frappe.new_doc("Property Setter")
        doc.doc_type = doc_type
        doc.field_name = field_name
        doc.doctype_or_field = "DocField"
        doc.property = property_name
    doc.value = value
    doc.property_type = property_type
    doc.save(ignore_permissions=True)


def setup_real_estate_client_scripts():
    if not frappe.db.exists("DocType", "Client Script"):
        return
    ensure_client_script("Real Estate Unit Defaults", "Real Estate Unit", REAL_ESTATE_UNIT_DEFAULTS_SCRIPT)
    for doctype in ("Real Estate Project", "Lead Interest"):
        ensure_client_script(doctype + " Delivery Month", doctype, UNIT_DEPENDENT_SELECTORS_SCRIPT +
            "frappe.ui.form.on(" + json.dumps(doctype) + ", {refresh(frm) {bindDeliveryMonthControls(frm);}});")
    ensure_client_script("CRM Lead Real Estate Validation and Unit Assignment", "CRM Lead", CRM_LEAD_PHONE_AND_ASSIGN_SCRIPT)


def ensure_client_script(script_name, dt, script):
    if frappe.db.exists("Client Script", script_name):
        doc = frappe.get_doc("Client Script", script_name)
    else:
        doc = frappe.new_doc("Client Script")
        doc.name = script_name
        doc.dt = dt
    doc.enabled = 1
    doc.script = script
    doc.save(ignore_permissions=True)


UNIT_DEPENDENT_SELECTORS_SCRIPT = r"""
// Month-only delivery control. Exact contract/agreement/appointment dates are untouched.
function bindDeliveryMonthControls(form) {
    const names = ['delivery_date', 'requested_delivery_date', 'preferred_delivery_date'];
    names.forEach((name) => {
        const field = (form.fields_dict || {})[name];
        if (!field || !field.$input?.attr) return;
        const raw = (form.doc || form.get_values?.(true) || {})[name] || '';
        field.$input.attr({type: 'month', min: '0001-01', max: '9999-12'});
        field.$input.val(String(raw).slice(0, 7));
        // Do not write a default day back merely because an old row was opened.
        field.$input.off('change.deliveryMonth').on('change.deliveryMonth', () => {
            const value = field.$input.val() || null;
            if (form.set_value) form.set_value(name, value);
            else field.set_value(value);
        });
    });
}

// One physical type and location per Unit. The same dependency rules apply to
// Desk Unit and guided Owner intake; the server remains the final authority.
function bindUnitSelectors(form, ownerIntake = false) {
    bindDeliveryMonthControls(form);
    const token = Symbol();
    const boundDoc = form.doc;
    form._unitSelectorsToken = token;
    const isCurrent = () => form._unitSelectorsToken === token && (!boundDoc || form.doc === boundDoc);
    const values = () => form.doc || form.get_values(true) || {};
    const control = (field) => (form.fields_dict || {})[field];
    const property = (field, key, value) => { if (control(field)) form.set_df_property(field, key, value); };
    const originalRequired = Object.fromEntries(['bua', 'finishing_type'].map((field) => [field, !!(form._unitPolicyBase?.[field]?.reqd ?? control(field)?.df.reqd)]));
    const roomFields = ['bedrooms', 'bathrooms', 'has_nanny_room', 'has_driver_room', 'room_counts_confirmed'];
    const landFields = ['floor', 'number_of_floors', 'has_storage_room', 'has_parking', 'garden_area', 'terrace_area', 'roof_area'];
    let placesVersion = 0;
    let destinationVersion = 0;
    let projectVersion = 0;
    let categoryVersion = 0;
    let typeVersion = 0;
    let changingProject = false;
    let syncingCategory = false;
    let previousProject = values().project;
    let previousType = values().physical_unit_type;
    let developers = [];
    let policy = null;
    // Capture unmodified control defaults once, never the previous type's overrides.
    const base = form._unitPolicyBase || Object.fromEntries(Object.entries(form.fields_dict || {})
        .filter(([, field]) => field.df && !['Section Break', 'Column Break', 'Tab Break'].includes(field.df.fieldtype))
        .map(([key, field]) => [key, {hidden: !!field.df.hidden, reqd: !!field.df.reqd,
            read_only: !!field.df.read_only, label: field.df.label}]));
    form._unitPolicyBase = base;
    let schema = null;
    let schemaError = false;
    const initialValues = {...values()};
    const schemaKey = () => JSON.stringify([values().physical_unit_type || '', values().unit_category || '', ownerIntake ? 'Resale' : values().inventory_type || '']);
    let loadedKey = null;
    const positions = form._unitPolicyPositions || new Map();
    form._unitPolicyPositions = positions;
    const layout = form.layout || form;
    const coreColumns = __UNIT_PROPERTY_COLUMNS__;
    const capturePositions = () => {
        positions.forEach(({field}, key) => { if (control(key) !== field) positions.delete(key); });
        Object.entries(form.fields_dict || {}).forEach(([key, field]) => {
            if (positions.get(key)?.field !== field) positions.delete(key);
            if (positions.has(key) || !field.section || !field.$wrapper?.length) return;
            const columns = field.section.columns || [];
            const column = columns.findIndex((item) => item.form?.get(0) === field.$wrapper.parent().get(0));
            if (column < 0) return;
            const peers = field.section.fields_list || [];
            const sameColumn = peers.filter((item) => item.$wrapper?.parent().get(0) === columns[column].form.get(0));
            const coreColumn = coreColumns.findIndex((fields) => fields.includes(key));
            // Native Desk retains its existing sections. Only the physical block
            // already sharing three columns gets the December default ordering.
            const physical = coreColumn >= 0 && columns.length === 3 &&
                coreColumns.flat().filter((name) => control(name)?.section === field.section).length > 10;
            positions.set(key, {field, section: field.section, column: physical ? coreColumn : column,
                rank: physical ? (coreColumns[coreColumn].indexOf(key) + 1) * 10 : (sameColumn.indexOf(field) + 1) * 10,
                index: peers.indexOf(field)});
        });
    };
    function displayPolicy() {
        capturePositions();
        const rules = schema?.fields || {};
        const groups = new Map();
        positions.forEach((original, key) => {
            const rule = rules[key] || {};
            const columns = original.section.columns;
            const requested = Number(rule.column) || original.column + 1;
            // Never create columns or cross a Section/Tab boundary. A custom
            // one-column section cannot honour a request for physical column 3.
            const column = requested >= 1 && requested <= columns.length ? requested - 1 : original.column;
            const rank = Number(rule.position) > 0 ? Number(rule.position) : original.rank;
            const group = groups.get(original.section) || [];
            group.push({...original, key, column, rank});
            groups.set(original.section, group);
        });
        groups.forEach((group, section) => {
            group.sort((a, b) => a.column - b.column || a.rank - b.rank || a.index - b.index);
            group.forEach(({field, key, column}) => {
                if (field.df.hidden) field.$wrapper.detach();
                else {
                    const parent = section.columns[column].form;
                    field.$wrapper.appendTo(parent);
                    field.parent = parent.get(0);
                }
            });
            // Keep keyboard navigation in the same order as the DOM. Controls,
            // inputs, values, tables and their listeners are never rebuilt.
            const ordered = group.map(({field}) => field);
            const reorder = (list) => {
                if (!list) return;
                let index = 0;
                for (let i = 0; i < list.length; i++) if (ordered.includes(list[i])) list[i] = ordered[index++];
            };
            reorder(section.fields_list);
            reorder(layout.fields_list);
        });
        if (layout.refresh_sections) layout.refresh_sections();
    }
    const failureMessage = __('Could not load property field settings. Retry field settings or submit again.');
    function notifySchemaFailure() {
        if (!isCurrent()) return;
        schemaError = true;
        if (form.set_intro) form.set_intro(failureMessage, 'orange');
        else if (frappe.show_alert) frappe.show_alert({message: failureMessage, indicator: 'orange'});
    }
    async function fetchSchema() {
        const doc = values();
        return frappe.call({
            method: 'real_estate_crm_customs.form_policy.get_form_schema',
            args: {context: ownerIntake ? 'Owner' : 'Unit',
                unit_types: doc.physical_unit_type ? [doc.physical_unit_type] : [],
                unit_categories: !doc.physical_unit_type && doc.unit_category ? [doc.unit_category] : [],
                inventory_type: ownerIntake ? 'Resale' : doc.inventory_type || ''},
        });
    }
    const pending = new Set();
    function tracked(handler) {
        return (...args) => {
            const promise = Promise.resolve().then(() => isCurrent() && handler(...args));
            pending.add(promise);
            promise.then(() => pending.delete(promise), () => pending.delete(promise));
            return promise;
        };
    }
    function hiddenFields(doc = values()) {
        const hidden = new Set();
        Object.entries(schema?.fields || {}).forEach(([field, rule]) => {
            if (rule.mode === 'Hidden' && control(field) && !base[field]?.read_only && !['unit_category', 'inventory_type', 'physical_unit_type', 'destination', 'unit_number', 'owner_lead'].includes(field)) hidden.add(field);
        });
        if (!policy || policy.name !== doc.physical_unit_type) return hidden;
        if (!policy.rooms || policy.land) roomFields.forEach((field) => hidden.add(field));
        if (policy.land) landFields.forEach((field) => hidden.add(field));
        if (!policy.land) hidden.add('is_empty_land');
        if (policy.land && policy.standalone && !doc.project) {
            ['project', 'developer'].forEach((field) => {
                if (!['Required', 'Optional', 'Read Only'].includes(schema?.fields?.[field]?.mode)) hidden.add(field);
            });
        }
        if (policy.land && Number(doc.is_empty_land) === 1) {
            hidden.add('bua'); hidden.add('finishing_type');
        }
        return hidden;
    }
    function applyPolicy() {
        if (!isCurrent()) return;
        const doc = values();
        Object.entries(base).forEach(([field, defaults]) => {
            ['hidden', 'reqd', 'label'].forEach((key) => property(field, key, defaults[key]));
            property(field, 'read_only', defaults.read_only || (['destination', 'developer'].includes(field) && !!doc.project) || (field === 'owner_lead' && !ownerIntake && form.is_new && !form.is_new() && !!doc.owner_lead));
        });
        const known = policy && policy.name === doc.physical_unit_type;
        const hidden = hiddenFields(doc);
        [...roomFields, ...landFields, 'is_empty_land', 'project', 'developer', 'bua', 'finishing_type'].forEach((field) => {
            property(field, 'hidden', field === 'is_empty_land' ? !known || !policy.land : hidden.has(field));
        });
        property('project', 'reqd', !!doc.physical_unit_type && (!known || !policy.standalone));
        property('developer', 'reqd', false);
        property('destination', 'reqd', true);
        // Counts are optional on save. Explicit empty land is the only finishing
        // exemption; never infer it from a type name, area or absent evidence.
        roomFields.forEach((field) => property(field, 'reqd', false));
        property('bua', 'reqd', !hidden.has('bua') && originalRequired.bua);
        const newDraft = ownerIntake || (form.is_new && form.is_new());
        property('finishing_type', 'reqd', !hidden.has('finishing_type') && (newDraft || originalRequired.finishing_type));
        property('delivery_date', 'reqd', true);
        Object.entries(schema?.fields || {}).forEach(([field, rule]) => {
            const df = control(field)?.df;
            if (!df || !base[field]) return;
            // The safe catalog is server-owned; additionally preserve native
            // metadata locks and structural applicability in every context.
            if (rule.label) property(field, 'label', rule.label);
            if (!base[field].read_only) {
                if (rule.mode === 'Hidden' && hidden.has(field)) property(field, 'hidden', true);
                if (rule.mode === 'Read Only') property(field, 'read_only', true);
                if (rule.mode === 'Required' && !hidden.has(field)) property(field, 'reqd', true);
                if (rule.mode === 'Optional' && !['unit_category', 'inventory_type', 'physical_unit_type', 'destination', 'unit_number', 'area_uom', 'delivery_date', 'owner_lead'].includes(field)) property(field, 'reqd', false);
            }
            if (df.hidden) property(field, 'reqd', false);
        });
        hidden.forEach((field) => property(field, 'reqd', false));
        property('listing_purpose', 'hidden', false);
        property('listing_purpose', 'reqd', true);
        property('listing_purpose', 'read_only', !newDraft && doc.status !== 'Available');
        const purpose = doc.listing_purpose || '';
        const sale = ['For Sale', 'For Sale or Rent'].includes(purpose);
        const rent = ['For Rent', 'For Sale or Rent'].includes(purpose);
        ['paid', 'remaining', 'over_price', 'over_type', 'maintenance_included', 'paid_maintenance', 'remaining_maintenance', 'total_selling_price'].forEach((key) => property(key, 'hidden', !sale));
        ['rental_monthly_rate', 'rental_daily_rate'].forEach((key) => property(key, 'hidden', !rent));
        const purposeControl = control('listing_purpose');
        if (purposeControl?.$wrapper && typeof purposeControl.$wrapper.find === 'function' && typeof $ === 'function') {
            let choices = purposeControl.$wrapper.find('.owner-purpose-choices');
            if (!choices.length) {
                choices = $('<div class="owner-purpose-choices" style="display:flex;gap:16px;margin-top:8px"></div>');
                ['Sale', 'Rent'].forEach((label) => {
                    const input = $('<input type="checkbox">').attr('data-side', label);
                    $('<label></label>').append(input).append(document.createTextNode(' ' + __(label))).appendTo(choices);
                    input.on('change', () => {
                        const current = values().listing_purpose;
                        let saleSelected = ['For Sale', 'For Sale or Rent'].includes(current);
                        let rentSelected = ['For Rent', 'For Sale or Rent'].includes(current);
                        if (label === 'Sale') saleSelected = input.prop('checked');
                        else rentSelected = input.prop('checked');
                        form.set_value('listing_purpose', saleSelected && rentSelected ? 'For Sale or Rent' : saleSelected ? 'For Sale' : rentSelected ? 'For Rent' : '');
                        applyPolicy();
                    });
                });
                choices.appendTo(purposeControl.$wrapper);
            }
            choices.find('[data-side="Sale"]').prop('checked', sale).prop('disabled', !newDraft && doc.status !== 'Available');
            choices.find('[data-side="Rent"]').prop('checked', rent).prop('disabled', (!newDraft && doc.status !== 'Available') || (!rent && (doc.inventory_type !== 'Resale' || !doc.owner_lead || schema?.market?.resale_rent === false)));
        }
        property('status', 'read_only', true);
        displayPolicy();
        // Hiding never clears saved values, including historical Land links.
    }
    function query(field, callback) {
        if (!control(field)) return;
        if (form.set_query) form.set_query(field, callback);
        else control(field).get_query = callback;
    }
    query('unit_category', () => ({ filters: { is_active: 1 } }));
    query('physical_unit_type', () => ({ filters: Object.assign(
        { is_active: 1 }, values().unit_category ? { unit_category: values().unit_category } : {}
    ) }));
    query('destination', () => ({ filters: { is_active: 1 } }));
    query('project', () => {
        const doc = values();
        return { filters: Object.assign({}, doc.destination ? { destination: doc.destination } : {}, doc.developer ? { developer: doc.developer } : {}) };
    });
    query('developer', () => ({ filters: values().destination ? { name: ['in', developers.length ? developers : ['']] } : {} }));
    if (!ownerIntake) query('owner_lead', () => ({ filters: { party_type: 'Owner' } }));
    async function placesChanged() {
        const version = ++placesVersion;
        const destination = values().destination;
        developers = [];
        if (!destination) return false;
        const rows = await frappe.db.get_list('Real Estate Project', {
            filters: { destination }, fields: ['name', 'developer'], limit: 0,
        });
        if (!isCurrent() || version !== placesVersion || values().destination !== destination) return false;
        developers = [...new Set(rows.map((row) => row.developer).filter(Boolean))];
        return true;
    }
    async function typeChanged() {
        const version = ++typeVersion;
        const name = values().physical_unit_type;
        const categoryAtStart = categoryVersion;
        const switched = previousType !== name;
        previousType = name;
        policy = null;
        schema = null;
        loadedKey = null;
        if (switched && Number(values().is_empty_land) === 1) {
            // A declaration concerns one type, never the next selection. Keep
            // original linked geography and building data, not a hidden waiver.
            await form.set_value('is_empty_land', 0);
            if (!isCurrent() || version !== typeVersion || values().physical_unit_type !== name) return;
        }
        applyPolicy();
        const key = schemaKey();
        let result;
        try { result = await fetchSchema(); }
        catch (error) {
            if (!isCurrent() || version !== typeVersion || schemaKey() !== key) return;
            notifySchemaFailure();
            throw new Error(failureMessage);
        }
        if (!isCurrent() || version !== typeVersion || schemaKey() !== key) return;
        const incoming = result.message;
        if (!incoming || typeof incoming.revision !== 'string' || !incoming.fields || !Array.isArray(incoming.type_settings)) {
            notifySchemaFailure();
            throw new Error(failureMessage);
        }
        const type = incoming.type_settings.find((item) => item.name === name);
        if (name && categoryAtStart !== categoryVersion && values().unit_category !== type?.unit_category) return;
        if (name && (!type || Number(type.is_active) !== 1)) {
            notifySchemaFailure();
            throw new Error(__('Choose an active Unit Type.'));
        }
        schema = incoming;
        loadedKey = key;
        schemaError = false;
        if (form.set_intro) form.set_intro('');
        if (!name) { applyPolicy(); return; }
        policy = {name, land: Number(type.is_land) === 1,
            standalone: Number(type.can_exist_outside_compound) === 1,
            rooms: Number(type.room_counts_applicable) === 1};
        if (type.unit_category && values().unit_category !== type.unit_category) {
            syncingCategory = true;
            try { await form.set_value('unit_category', type.unit_category); }
            finally { syncingCategory = false; }
        }
        if (!isCurrent() || version !== typeVersion || values().physical_unit_type !== name) return;
        loadedKey = schemaKey();
        applyPolicy();
    }
    async function categoryChanged() {
        if (syncingCategory) return;
        const version = ++categoryVersion;
        const category = values().unit_category;
        const name = values().physical_unit_type;
        if (!name || !category) { await handlers.physical_unit_type(); return; }
        const response = await fetchSchema();
        if (!isCurrent() || version !== categoryVersion || values().unit_category !== category || values().physical_unit_type !== name) return;
        const type = response.message?.type_settings?.find((item) => item.name === name);
        if (!type) { notifySchemaFailure(); throw new Error(failureMessage); }
        if (type.unit_category !== category) await form.set_value('physical_unit_type', null);
        else await handlers.physical_unit_type();
    }
    async function projectChanged() {
        // Only parent-field callbacks are suppressed during projections. A new
        // project selection must supersede an older response, even mid-write.
        const version = ++projectVersion;
        const project = values().project;
        applyPolicy();
        if (!project) {
            if (previousProject) {
                previousProject = null;
                changingProject = true;
                try {
                    await form.set_value('developer', null);
                    if (!isCurrent() || version !== projectVersion || values().project) return;
                    await form.set_value('destination', null);
                } finally { changingProject = false; }
            }
            if (!isCurrent() || version !== projectVersion || values().project) return;
            property('destination', 'read_only', false);
            property('developer', 'read_only', false);
            await placesChanged();
            applyPolicy();
            return;
        }
        previousProject = project;
        const destination = values().destination;
        const developer = values().developer;
        const response = await frappe.db.get_value('Real Estate Project', project, ['destination', 'developer']);
        const current = () => isCurrent() && version === projectVersion && values().project === project;
        if (!current() || values().destination !== destination || values().developer !== developer) return;
        const parents = response.message || {};
        changingProject = true;
        try {
            await form.set_value('destination', parents.destination || null);
            if (!current() || values().destination !== (parents.destination || null) || values().developer !== developer) return;
            await form.set_value('developer', parents.developer || null);
        } finally { changingProject = false; }
        if (!current()) return;
        property('destination', 'read_only', true);
        property('developer', 'read_only', true);
        applyPolicy();
        await placesChanged();
    }
    async function destinationChanged() {
        if (changingProject) return;
        const version = ++destinationVersion;
        const destination = values().destination;
        const project = values().project;
        const current = () => isCurrent() && version === destinationVersion && values().destination === destination;
        if (project) {
            const result = await frappe.db.get_value('Real Estate Project', project, 'destination');
            if (!current() || values().project !== project) return;
            if ((result.message || {}).destination !== destination) {
                // Keep explicit new geography while removing incompatible parents.
                previousProject = null;
                await form.set_value('project', null);
                if (!current() || values().project) return;
                await form.set_value('developer', null);
            }
        }
        const loaded = await placesChanged();
        if (!current() || (!loaded && destination)) return;
        const developer = values().developer;
        if (developer && !developers.includes(developer)) await form.set_value('developer', null);
        applyPolicy();
    }
    async function developerChanged() {
        if (changingProject || !values().project) return;
        const project = values().project;
        const developer = values().developer;
        const result = await frappe.db.get_value('Real Estate Project', project, 'developer');
        if (!isCurrent() || values().project !== project || values().developer !== developer) return;
        if ((result.message || {}).developer !== developer) {
            previousProject = null;
            await form.set_value('project', null);
        }
        applyPolicy();
    }
    const handlers = Object.fromEntries(Object.entries({unit_category: categoryChanged, physical_unit_type: typeChanged,
        destination: destinationChanged, developer: developerChanged, project: projectChanged, is_empty_land: applyPolicy, inventory_type: typeChanged})
        .map(([field, handler]) => [field, tracked(handler)]));
    handlers.prepareSubmit = async () => {
        // Wait for dependency edits, then recheck the latest master, not the
        // stale values argument captured by Dialog before async lookups finish.
        while (pending.size) await Promise.all([...pending]);
        await handlers.physical_unit_type();
        while (pending.size) await Promise.all([...pending]);
        if (!isCurrent() || schemaError || loadedKey !== schemaKey() || (values().physical_unit_type && (!policy || policy.name !== values().physical_unit_type))) {
            throw new Error(__('Property changed while loading. Review and submit again.'));
        }
        applyPolicy();
        const draft = {...values()};
        hiddenFields(draft).forEach((field) => delete draft[field]);
        Object.entries(schema.fields).forEach(([field, rule]) => {
            if (rule.mode !== 'Read Only' || !control(field) || base[field]?.read_only) return;
            if (ownerIntake || (form.is_new && form.is_new())) delete draft[field];
            else if (field in initialValues) {
                draft[field] = initialValues[field];
                form.doc[field] = initialValues[field];
                if (form.refresh_field) form.refresh_field(field);
            } else {
                delete draft[field];
                delete form.doc[field];
            }
        });
        return draft;
    };
    if (ownerIntake) {
        Object.entries(handlers).forEach(([field, handler]) => { if (control(field)) control(field).df.onchange = handler; });
    }
    handlers.listing_purpose = tracked(async () => applyPolicy());
    handlers.isCurrent = isCurrent;
    handlers.applyPolicy = applyPolicy;
    handlers.retry = handlers.physical_unit_type;
    form._unitSelectors = handlers;
    void handlers.physical_unit_type().catch(() => {});
    void tracked(placesChanged)().catch(() => {});
    if (values().project) {
        property('destination', 'read_only', true);
        property('developer', 'read_only', true);
    }
    return handlers;
}

""".replace("__UNIT_PROPERTY_COLUMNS__", json.dumps([UNIT_CRITERIA_FIELDS, UNIT_DIMENSION_FIELDS, UNIT_SPEC_FIELDS]))


REAL_ESTATE_UNIT_DEFAULTS_SCRIPT = UNIT_DEPENDENT_SELECTORS_SCRIPT + r"""
frappe.ui.form.on('Real Estate Unit', {
    onload(frm) { bindUnitSelectors(frm); },
    listing_purpose(frm) { frm._unitSelectors?.applyPolicy(); },
    refresh(frm) {
        if (!frm._unitSelectors?.isCurrent()) bindUnitSelectors(frm);
        frm._unitSelectors?.applyPolicy();
        bindDeliveryMonthControls(frm);
        if (frm.add_custom_button) frm.add_custom_button(__('Retry Field Settings'), () => frm._unitSelectors.retry());
        frm.set_df_property('status', 'read_only', 1);
        // Existing ownership is immutable; a first assignment remains possible.
        frm.set_df_property('owner_lead', 'read_only', !!(!frm.is_new() && frm.doc.owner_lead));
        const version = (frm._inventoryReadinessVersion || 0) + 1;
        frm._inventoryReadinessVersion = version;
        if (frm._inventoryReadinessIndicator) frm._inventoryReadinessIndicator.remove();
        if (frm._inventoryPacketIndicator) frm._inventoryPacketIndicator.remove();
        if (frm.is_new()) return;
        const name = frm.doc.name;
        const modified = frm.doc.modified;
        frappe.call({
            method: 'real_estate_crm_customs.inventory_readiness.get_inventory_readiness',
            args: { unit: name },
        }).then((response) => {
            if (frm._inventoryReadinessVersion !== version || frm.doc.name !== name || frm.doc.modified !== modified || frm.is_dirty()) return;
            const result = response.message || {};
            const label = result.ready ? __('Inventory Ready') : __('Inventory Incomplete');
            const indicator = frm.dashboard.add_indicator(label, result.ready ? 'green' : 'orange');
            // Stable reason codes are internal only. No evidence URLs, listing
            // purpose control or publication claim is returned by this API.
            indicator.attr('title', (result.missing || []).map((reason) => reason.startsWith('listing_purpose') ? __('Transaction configuration') : __(reason.replace(/_/g, ' '))).join(', '));
            frm._inventoryReadinessIndicator = indicator;
            if (typeof result.packet_ready === 'boolean') {
                const packet = frm.dashboard.add_indicator(result.packet_ready ? __('Private Packet Complete') : __('Private Packet Incomplete'), result.packet_ready ? 'green' : 'orange');
                packet.attr('title', (result.packet_missing || []).map((reason) => reason.startsWith('listing_purpose') ? __('Transaction configuration') : __(reason.replace(/_/g, ' '))).join(', '));
                frm._inventoryPacketIndicator = packet;
            }
        }).catch(() => { /* Readiness display must not block editing or saving. */ });
    },
    onload_post_render(frm) { frm._unitSelectors?.applyPolicy(); },
    inventory_type(frm) { return frm._unitSelectors.inventory_type(); },
    unit_category(frm) { return frm._unitSelectors.unit_category(); },
    physical_unit_type(frm) { return frm._unitSelectors.physical_unit_type(); },
    destination(frm) { return frm._unitSelectors.destination(); },
    developer(frm) { return frm._unitSelectors.developer(); },
    project(frm) { return frm._unitSelectors.project(); },
    is_empty_land(frm) { return frm._unitSelectors.is_empty_land(); },
    async validate(frm) {
        const draft = await frm._unitSelectors.prepareSubmit();
        // Only new drafts are sanitized. Saved hidden historical values survive
        // type changes and normal saves rather than being silently erased.
        if (frm.is_new()) {
            Object.keys(frm.doc).forEach((field) => {
                if (frm.fields_dict[field] && !(field in draft)) delete frm.doc[field];
            });
        }
    },
});
"""


CRM_LEAD_PHONE_AND_ASSIGN_SCRIPT = UNIT_DEPENDENT_SELECTORS_SCRIPT + r"""
frappe.ui.form.on('CRM Lead', {
    refresh(frm) {
        if (frm.is_new() || frm.doc.party_type !== 'Owner') return;
        frm.add_custom_button(__('Add Property'), async () => {
            const lead = frm.doc.name;
            const version = (frm._ownerIntakeVersion || 0) + 1;
            frm._ownerIntakeVersion = version;
            const currentLead = () => frm._ownerIntakeVersion === version && frm.doc.name === lead && frm.doc.party_type === 'Owner';
            const response = await frappe.call({
                method: 'real_estate_crm_customs.owner_workflow.get_owner_workflow_context', args: { lead },
            });
            if (!currentLead()) return;
            const context = response.message || {};
            const current = context.current_action;
            const action = current && current.action_type === 'Add Property' ? current :
                (context.allowed_actions || []).find((item) => item.action_type === 'Add Property');
            if (!action) {
                frappe.msgprint(__('Complete the current guided Owner action before adding a property.'));
                return;
            }
            frappe.model.with_doctype('Real Estate Unit', () => {
                if (!currentLead()) return;
                const sections = __OWNER_UNIT_INTAKE_LAYOUT__;
                const fields = [];
                const forbidden = new Set(['owner_lead', 'inventory_type']);
                sections.forEach((section) => {
                    fields.push({ fieldtype: 'Section Break', fieldname: section.name, label: __(section.label) });
                    section.columns.forEach((column, index) => {
                        if (index) fields.push({ fieldtype: 'Column Break', fieldname: column.name });
                        column.fields.forEach((fieldname) => {
                            const source = frappe.meta.get_docfield('Real Estate Unit', fieldname);
                            if (!source) return;
                            const field = Object.assign({}, source);
                            // Intake is deliberately different from general quick
                            // entry: no availability, lifecycle or pre-save upload.
                            delete field.fetch_from;
                            delete field.mandatory_depends_on;
                            delete field.read_only_depends_on;
                            delete field.depends_on;
                            field.reqd = ['unit_number', 'physical_unit_type', 'destination', 'finishing_type', 'delivery_date', 'area_uom', 'pricing_method'].includes(fieldname);
                            field.label = __(fieldname === 'unit_number' ? 'Unit Number' : field.label);
                            if (fieldname === 'owner_lead') Object.assign(field, { default: lead, read_only: 1 });
                            if (fieldname === 'inventory_type') Object.assign(field, { default: 'Resale', read_only: 1 });
                            if (fieldname === 'pricing_method') field.default = 'Owner Price';
                            if (fieldname === 'listing_purpose') Object.assign(field, {default: ({Rent: 'For Rent', 'Sell or Rent': 'For Sale or Rent'})[frm.doc.owner_intent] || 'For Sale', reqd: 1, hidden: 0, read_only: 0});
                            if (['bedrooms', 'bathrooms'].includes(fieldname)) delete field.default;
                            fields.push(field);
                        });
                    });
                });
                // Keep one request key for retries, including a lost response.
                const requestId = frappe.utils.get_random(32);
                let submitting = false;
                const dialog = new frappe.ui.Dialog({
                    title: __('Add Owner Property'), size: 'extra-large', fields,
                    secondary_action_label: __('Retry Field Settings'),
                    secondary_action: () => dialog._unitSelectors.retry(),
                    primary_action_label: __('Create Property'),
                    async primary_action(values) {
                        if (submitting) return;
                        submitting = true;
                        dialog.get_primary_btn().prop('disabled', true);
                        try {
                            if (!currentLead()) throw new Error(__('Owner changed. Reopen Add Property.'));
                            values = await dialog._unitSelectors.prepareSubmit();
                            if (!currentLead()) throw new Error(__('Owner changed. Reopen Add Property.'));
                            const unitData = {};
                            fields.forEach((field) => {
                                const key = field.fieldname;
                                const df = dialog.fields_dict[key] && dialog.fields_dict[key].df;
                                if (!key || !df || ['Section Break', 'Column Break'].includes(df.fieldtype) || df.hidden || df.read_only || forbidden.has(key)) return;
                                const value = values[key];
                                if (value !== undefined && value !== null && value !== '') unitData[key] = value;
                            });
                            await frappe.call({
                                method: 'real_estate_crm_customs.owner_workflow.submit_owner_action',
                                args: {
                                    lead, client_request_id: requestId, expected_modified: current && current.modified,
                                    payload: {
                                        action_name: current && current.name,
                                        action_type: 'Add Property', purpose: 'Listing Intake',
                                        unit_data: unitData, pricing_method: values.pricing_method,
                                    },
                                },
                            });
                            dialog.hide();
                            await frm.reload_doc();
                            frappe.msgprint(__('Owner property created through the guided workflow.'));
                        } finally {
                            submitting = false;
                            dialog.get_primary_btn().prop('disabled', false);
                        }
                    },
                });
                dialog.show();
                bindUnitSelectors(dialog, true);
                // Frappe Dialog checks get_values() before primary_action. Rewire
                // this one button so policy re-fetch happens before validation.
                // The server is still the final authority for required fields.
                const primary = dialog.get_primary_btn();
                if (primary.off && primary.on) primary.off('click').on('click', () => dialog.primary_action(dialog.get_values(true)));

            });
        }, __('Actions'));
    },
    validate(frm) {
        const mobile = (frm.doc.mobile_no || '').trim();
        const whatsapp = (frm.doc.whatsapp_number || '').trim();
        if (!mobile && !whatsapp) {
            frappe.msgprint(__('At least one contact number is required: Mobile No or WhatsApp Number.'));
            frappe.validated = false;
        }
    },
});
""".replace("__OWNER_UNIT_INTAKE_LAYOUT__", json.dumps(OWNER_UNIT_INTAKE_LAYOUT))


def retired_layout_fields(doctype):
    if doctype == "Real Estate Unit":
        return set()
    if doctype == "CRM Lead":
        return set(LEGACY_LEAD_PREFERENCE_FIELDS)
    return set()


def remove_retired_fields(value, retired):
    """Remove exact metadata references, never substrings or filter operand values.

    Handles Frappe's 3/4-part filter rows, nested and/or filters, field-name
    arrays and CRM column descriptors. Unknown structures remain unchanged.
    """
    removed = object()
    operators = {"=", "!=", ">", "<", ">=", "<=", "like", "not like", "in", "not in", "is", "between", "timespan", "descendants of", "ancestors of"}

    def clean(node):
        if isinstance(node, list):
            # A filter operand can itself contain the word listing_purpose.
            # Inspect the field position and leave all operands alone.
            field_index = None
            if len(node) == 3 and isinstance(node[1], str) and node[1].lower() in operators:
                field_index = 0
            elif len(node) in (4, 5) and isinstance(node[2], str) and node[2].lower() in operators:
                field_index = 1
            if field_index is not None:
                return removed if isinstance(node[field_index], str) and node[field_index] in retired else node
            if len(node) == 2 and isinstance(node[0], str) and node[0] in retired and node[1] in ("Real Estate Unit", "CRM Lead"):
                return removed
            result = []
            for item in node:
                if isinstance(item, str) and item in retired:
                    continue
                updated = clean(item)
                if updated is not removed:
                    result.append(updated)
            return result
        if isinstance(node, dict):
            if any(isinstance(node.get(key), str) and node[key] in retired for key in ("fieldname", "field", "key")):
                return removed
            if any(key in node for key in ("field", "fieldname")) and any(key in node for key in ("operator", "op", "condition")):
                return node
            result = {}
            for key, item in node.items():
                if key in ("sort_by", "group_by", "group_by_field", "column_field", "title_field") and isinstance(item, str) and item in retired:
                    continue
                if key == "order_by":
                    order_by = _repair_order_by(item, retired)
                    if order_by is not None:
                        result[key] = order_by
                        continue
                if key in retired:
                    continue
                updated = clean(item)
                if updated is not removed:
                    result[key] = updated
            return result
        return node

    updated = clean(value)
    if updated is removed:
        updated = [] if isinstance(value, list) else {}
    return updated, updated != value


def _repair_json_setting(raw, retired):
    """Return only changed JSON; preserve invalid/unknown settings verbatim."""
    if not raw:
        return None
    try:
        parsed = json.loads(raw) if isinstance(raw, str) else raw
    except (TypeError, ValueError):
        return None
    if not isinstance(parsed, (dict, list)):
        return None
    updated, changed = remove_retired_fields(parsed, retired)
    return json.dumps(updated, ensure_ascii=False) if changed else None


def _repair_order_by(raw, retired):
    if not isinstance(raw, str) or not raw:
        return None
    # CRM normally stores raw SQL-like field ordering, not arbitrary SQL. Do
    # not reinterpret expressions, malformed clauses or unrelated ordering.
    import re

    clauses = raw.split(",")
    keep = []
    changed = False
    for clause in clauses:
        match = re.fullmatch(r"\s*`?([a-zA-Z_][a-zA-Z_0-9]*)`?(?:\s+(asc|desc))?\s*", clause, re.I)
        if not match:
            return None
        if match.group(1) in retired:
            changed = True
        else:
            keep.append(clause.strip())
    return ", ".join(keep) if changed else None


def repair_december_saved_views():
    """Selectively repair shared/personal settings without resetting preferences.

    No Unit, Lead, Interest, Version or action/history records are modified.
    Invalid JSON and failed individual records are reported and left intact.
    """
    count = 0
    specifications = (
        ("CRM Fields Layout", ("layout",)),
        ("CRM View Settings", ("filters", "columns", "rows", "kanban_fields", "kanban_columns", "order_by", "group_by_field", "column_field", "title_field")),
        ("CRM Global Settings", ("json",)),
    )
    for doctype, candidate_fields in specifications:
        if not frappe.db.exists("DocType", doctype):
            continue
        meta = frappe.get_meta(doctype)
        fields = [field for field in candidate_fields if meta.has_field(field)]
        for dt in ("Real Estate Unit", "CRM Lead"):
            retired = retired_layout_fields(dt)
            for row in frappe.get_all(doctype, filters={"dt": dt}, fields=["name", *fields], limit_page_length=0):
                values = {}
                for field in fields:
                    raw = row.get(field)
                    if field in ("group_by_field", "column_field", "title_field"):
                        updated = "" if raw in retired else None
                    elif field == "order_by":
                        updated = _repair_order_by(raw, retired)
                    else:
                        updated = _repair_json_setting(raw, retired)
                        if raw and updated is None:
                            try:
                                json.loads(raw) if isinstance(raw, str) else raw
                            except (TypeError, ValueError):
                                frappe.log_error(title="December layout repair skipped invalid setting", message=f"{doctype} {row.name}: {field}")
                    if updated is not None:
                        values[field] = updated
                if not values:
                    continue
                savepoint = "december_layout_repair"
                try:
                    frappe.db.savepoint(savepoint)
                    frappe.db.set_value(doctype, row.name, values, update_modified=False)
                    frappe.db.release_savepoint(savepoint)
                    count += 1
                except Exception:
                    frappe.db.rollback(save_point=savepoint)
                    frappe.log_error(title="December layout repair skipped record", message=f"{doctype} {row.name}\n{frappe.get_traceback()}")
    _repair_desk_personal_settings()
    return count


def _repair_desk_personal_settings():
    """Repair v16's __UserSettings and matching cache entries, including offline users."""
    if "__UserSettings" not in frappe.db.get_tables():
        return
    settings_table = frappe.qb.Table("__UserSettings")
    for doctype in ("Real Estate Unit", "CRM Lead"):
        rows = (
            frappe.qb.from_(settings_table)
            .select(settings_table.user, settings_table.data)
            .where(settings_table.doctype == doctype)
        ).run(as_dict=True)
        stored_settings = {row.user: row.data for row in rows}
        settings = stored_settings.copy()
        # Unsynced cache values are the newest preference version. Do not run
        # sync_user_settings here: that would write unrelated users/settings.
        prefix = f"{doctype}::"
        for key, data in frappe.cache.hgetall("_user_settings").items():
            key = key.decode() if isinstance(key, bytes) else key
            if key.startswith(prefix) and data is not None:
                settings[key[len(prefix):]] = data.decode() if isinstance(data, bytes) else data
        for user, raw in settings.items():
            try:
                parsed = json.loads(raw) if isinstance(raw, str) else raw
                if not isinstance(parsed, (dict, list)):
                    continue
            except (TypeError, ValueError):
                frappe.log_error(title="December Desk settings repair skipped invalid setting", message=f"{user}: {doctype}")
                continue
            retired = retired_layout_fields(doctype)
            updated = _repair_json_setting(parsed, retired)
            stored_changed = _repair_json_setting(stored_settings.get(user), retired)
            if updated is None and stored_changed is not None:
                # The newest cache may already be clean while the DB is stale.
                updated = json.dumps(parsed, ensure_ascii=False)
            if updated is None:
                continue
            savepoint = "december_desk_settings"
            try:
                frappe.db.savepoint(savepoint)
                (
                    frappe.qb.update(settings_table)
                    .set(settings_table.data, updated)
                    .where((settings_table.doctype == doctype) & (settings_table.user == user))
                ).run()
                frappe.cache.hset("_user_settings", f"{doctype}::{user}", updated)
                frappe.db.release_savepoint(savepoint)
            except Exception:
                frappe.db.rollback(save_point=savepoint)
                frappe.log_error(title="December Desk settings repair skipped user", message=f"{user}: {doctype}\n{frappe.get_traceback()}")


def apply_december_layout_contract():
    """Idempotent metadata-only migration; safe before fixtures on a new site."""
    if frappe.db.exists("DocType", "Real Estate Unit"):
        meta = frappe.get_meta("Real Estate Unit")
        if meta.has_field("listing_purpose"):
            for property_name in ("hidden", "read_only", "in_list_view", "in_standard_filter", "in_filter", "in_global_search"):
                make_property_setter("Real Estate Unit", "listing_purpose", property_name, "0" if property_name in ("hidden", "read_only") else "1", "Check")
        if meta.has_field("status"):
            make_property_setter("Real Estate Unit", "status", "read_only", "1", "Check")
        if meta.has_field("unit_number"):
            make_property_setter("Real Estate Unit", "unit_number", "label", "Unit Number", "Data")
        for fieldname in ("unit_layout", "payment_sheet", "unit_photo", "building_design"):
            if meta.has_field(fieldname):
                make_property_setter("Real Estate Unit", fieldname, "depends_on", "eval:!doc.__islocal", "Data")
        frappe.clear_cache(doctype="Real Estate Unit")
    if frappe.db.exists("DocType", "CRM Lead"):
        _deprecate_custom_field_metadata("CRM Lead", LEGACY_LEAD_PREFERENCE_FIELDS)
        frappe.clear_cache(doctype="CRM Lead")
    return repair_december_saved_views()


def setup_crm_portal_defaults():
    if not frappe.db.exists("DocType", "CRM Fields Layout"):
        return

    ensure_lead_layouts_include_real_estate_fields()
    ensure_real_estate_layouts()
    ensure_real_estate_standard_views()
    ensure_real_estate_quick_filters()


# Minimal Quick Entry layout for real estate lead creation
LEAD_QUICK_ENTRY_LAYOUT = json.dumps([
    {
        "name": "basic_info_section",
        "columns": [
            {"name": "col_name", "fields": ["first_name", "last_name"]},
            {"name": "col_type", "fields": ["party_type", "owner_intent", "investor", "status"]},
        ],
    },
    {
        "name": "contact_section",
        "columns": [
            {"name": "col_phone", "fields": ["mobile_no", "whatsapp_number"]},
            {"name": "col_email", "fields": ["email"]},
        ],
    },
    {
        "name": "lead_details_section",
        "columns": [
            {"name": "col_source", "fields": ["source", "lead_owner"]},
            {"name": "col_tier", "fields": ["selection_tier"]},
        ],
    },
])


def ensure_lead_layouts_include_real_estate_fields():
    # Overwrite Quick Entry with clean real estate layout
    overwrite_quick_entry_layout()
    ensure_crm_lead_main_form_sections()
    reset_crm_lead_side_panel_to_default()
    hide_irrelevant_upstream_fields()


def overwrite_quick_entry_layout():
    """Replace the default B2B Quick Entry layout with a minimal real estate version."""
    layout_name = "CRM Lead-Quick Entry"
    if frappe.db.exists("CRM Fields Layout", layout_name):
        doc = frappe.get_doc("CRM Fields Layout", layout_name)
        doc.layout = LEAD_QUICK_ENTRY_LAYOUT
        doc.save(ignore_permissions=True)
    else:
        doc = frappe.new_doc("CRM Fields Layout")
        doc.type = "Quick Entry"
        doc.dt = "CRM Lead"
        doc.layout = LEAD_QUICK_ENTRY_LAYOUT
        doc.insert(ignore_permissions=True)


def hide_irrelevant_upstream_fields():
    """Hide B2B fields that are irrelevant to real estate workflow."""
    fields_to_hide = [
        "organization", "no_of_employees", "annual_revenue",
        "industry", "website", "territory", "middle_name",
        "gender", "salutation",
        "facebook_lead_id", "facebook_form_id",
    ]
    for fieldname in fields_to_hide:
        if not frappe.db.exists("DocField", {"parent": "CRM Lead", "fieldname": fieldname}):
            continue
        filters = {
            "doc_type": "CRM Lead",
            "field_name": fieldname,
            "property": "hidden",
        }
        if frappe.db.exists("Property Setter", filters):
            doc = frappe.get_doc("Property Setter", filters)
        else:
            doc = frappe.new_doc("Property Setter")
            doc.doc_type = "CRM Lead"
            doc.field_name = fieldname
            doc.doctype_or_field = "DocField"
            doc.property = "hidden"
        doc.value = "1"
        doc.property_type = "Check"
        doc.save(ignore_permissions=True)


def ensure_crm_lead_main_form_sections():
    """Keep the document sections in the main Lead form, not in the right sidebar."""

    # Section 1: Contact & Person merged with Lead Owner, Source, Job Title
    append_fields_to_layout(
        doctype="CRM Lead",
        layout_type="Data Fields",
        section_name="contact_identity_data_fields_section",
        section_label="Contact & Details",
        column_name="column_contact_identity_data_fields",
        fields=LEAD_CONTACT_LAYOUT_FIELDS,
        section_opened=True,
        section_collapsible=True,
    )
    # Section 2: Interest preferences (buyer/owner details without flags)
    append_fields_to_layout(
        doctype="CRM Lead",
        layout_type="Data Fields",
        section_name="real_estate_data_fields_section",
        section_label="Role & Tags",
        column_name="column_real_estate_data_fields",
        fields=LEAD_REAL_ESTATE_LAYOUT_FIELDS,
        section_opened=False,
        section_collapsible=True,
    )
    # Section 3: Call flags and action outcomes
    append_fields_to_layout(
        doctype="CRM Lead",
        layout_type="Data Fields",
        section_name="call_flags_data_fields_section",
        section_label="Call Flags & Action Status",
        column_name="column_call_flags_data_fields",
        fields=LEAD_CALL_FLAGS_LAYOUT_FIELDS,
        section_opened=False,
        section_collapsible=True,
    )
    # Section 4: Task execution and milestone deadlines
    append_fields_to_layout(
        doctype="CRM Lead",
        layout_type="Data Fields",
        section_name="task_execution_data_fields_section",
        section_label="Task Execution & Milestone Deadlines",
        column_name="column_task_execution_data_fields",
        fields=LEAD_EVENT_LAYOUT_FIELDS,
        section_opened=False,
        section_collapsible=True,
    )


def reset_crm_lead_side_panel_to_default():
    """Restore the Lead right sidebar to the upstream CRM default layout."""

    layout_doc = get_or_create_fields_layout("CRM Lead", "Side Panel")
    default_layout = json.dumps(DEFAULT_CRM_LEAD_SIDE_PANEL_LAYOUT)
    if layout_doc.layout != default_layout:
        layout_doc.layout = default_layout
        layout_doc.save(ignore_permissions=True)


def append_fields_to_layout(
    doctype,
    layout_type,
    section_name,
    column_name,
    fields,
    section_label=None,
    section_opened=True,
    section_collapsible=None,
):
    layout_doc = get_or_create_fields_layout(doctype, layout_type)
    layout = parse_layout(layout_doc.layout)

    section = find_layout_section(layout, section_name)
    if not section:
        section = {"name": section_name, "opened": section_opened, "columns": []}
        layout.append(section)

    if section_label:
        section["label"] = section_label
    section["opened"] = section_opened
    if section_collapsible is not None:
        section["collapsible"] = section_collapsible

    columns = section.setdefault("columns", [])
    column = None
    for existing_column in columns:
        if existing_column.get("name") == column_name:
            column = existing_column
            break

    if not column:
        column = {"name": column_name, "fields": []}
        columns.append(column)

    existing_fields = set()
    for existing_section in layout:
        for existing_column in existing_section.get("columns", []):
            existing_fields.update(existing_column.get("fields", []))

    original_layout = parse_layout(layout_doc.layout)
    changed = original_layout != layout
    for field in fields:
        if field not in existing_fields:
            column.setdefault("fields", []).append(field)
            existing_fields.add(field)
            changed = True

    if changed:
        layout_doc.layout = json.dumps(layout)
        layout_doc.save(ignore_permissions=True)


def get_or_create_fields_layout(doctype, layout_type):
    name = f"{doctype}-{layout_type}"
    if frappe.db.exists("CRM Fields Layout", name):
        return frappe.get_doc("CRM Fields Layout", name)

    doc = frappe.new_doc("CRM Fields Layout")
    doc.name = name
    doc.dt = doctype
    doc.type = layout_type
    doc.layout = "[]"
    doc.insert(ignore_permissions=True)
    doc._real_estate_layout_seed = True
    return doc


def parse_layout(value):
    if not value:
        return []
    parsed = frappe.parse_json(value)
    return parsed if isinstance(parsed, list) else []


def find_layout_section(layout, section_name):
    for section in layout:
        if section.get("name") == section_name:
            return section
    return None


# Canonical fingerprints of exact app-owned defaults from the October, early
# December and December 29 releases, including retired-field-only repairs.
# Unknown or manager-edited layouts are not inferred from field sets/names.
KNOWN_REAL_ESTATE_LAYOUT_DEFAULTS = {'Property Developer-Quick Entry': ['1988aa661149ce948d885caba6737fee695bb14cbd0b8aefbbd16dab6f81a69a'],
 'Property Developer-Data Fields': ['1a5caf1a4fde89365b6589d64824484bc90d609c158fcae3007267f5081603aa'],
 'Real Estate Destination-Quick Entry': ['2f139caa27803cd563e886cf3b1dd67da297ee8dd89fdd6aed2f6db6ff23b9ed',
                                         'f1b2aec1485100ac653f8e1490132adba7a1f7f49e62784b7f77857d7205df54'],
 'Real Estate Destination-Data Fields': ['4658b2a77a67dfcc86a5a396c5e6fd2ab2f54b734134df71fbe5ace8661ae755',
                                         'c84583a86209b90591505e53ff783ff1545e1ff7d911e845506e174ab0ad1f74'],
 'Real Estate Project-Quick Entry': ['4fe1cb0c79a50a6578765add7cc0de29f65afd29fffa139a889047b97ce0773f'],
 'Real Estate Unit-Quick Entry': ['165c795fa3381cdeaea1ee7b995d1b8a37e463b72fcfc322ce34e43dedc9b6a6',
                                  '7262019165f1483c942741003276608697d5a59f960019f5017d79f9aae48929',
                                  'dcf044063d84591eb86ecad4e7a41cccae513be821b2911b7017bda0b5f6907f',
                                  'e9d9b5d6a27e75bd8481e1b5d4f792028c1a1b09dd7710a6f7ae8d3a2929ff1a'],
 'Real Estate Unit-Side Panel': ['3f1191c5f5e2f3da5bedc975d411cfd760e5719da7a17925ae3826ea3846bd4f',
                                 'b01a175e11e627dd639c1e833885b5b28f7fdd40432269b59783492158710de1',
                                 'fcb0b3106f1b34fb0d86b7655b3a9200891234ee9c4c76f08faaac80c92d5d34'],
 'Real Estate Unit-Data Fields': ['0601d666357fc8e9f21b3c78b471705c54d6413b42ba6deca8a524070307d2a3',
                                  '4361c4d25ba21f3d733c3f1527caff712586e2cfddc1c5d262546cd10e0fa338',
                                  '9858875432559348c717c837632e23c4ecfc6ba9b3c1a68061ff6cdcebfa9844',
                                  'f3502a2304a0bade14679ff54b171941f719173e31680b43220d8cffad8891c2'],
 'Real Estate Project-Side Panel': ['93c7d2648cf137aa6e0e91701217051aa4e7bb5579d6f0c2197f0769f4435554'],
 'Real Estate Project-Data Fields': ['75ee04a578eba5de7a83ada856e4c5e597c6c618c1620a7c8d1872041e595449'],
 'Real Estate Unit Type-Quick Entry': ['15dcd864e65ac072f8977f4a32af7a6e71ad8cc0e9170c242e22899b341a980b',
                                       '31074686d4dd9487821075031282ca61aa600111f82327735d83d02af1c30218',
                                       'eb1e857ab54ba714a6da7f6a497ce8731f3acbfaec51e394265a0bfde97e8d13'],
 'Real Estate Unit Type-Data Fields': ['0bb61a40df08197915d2daecb14d5dea1039f8f2782970e14ec1480632999f53',
                                       '4ee62ca1ae792d8e14a2be1a70551940478f97dc71fba6fd7321484117fe3070',
                                       '6b21be6a57163dca54b51c3331bf2ddee1efb37a0959a117600f215309c642ea'],
 'Real Estate Unit Category-Quick Entry': ['90f4b2876741be0dc660e2f28da98177fa09c8f7f29c21c76074dafc58d38f0c'],
 'Real Estate Unit Category-Data Fields': ['1002ae6c4d5d1321f45adb7078612b992d8b92fa68293ef993acb43d1b111d1e'],
 'Real Estate Amenity-Quick Entry': ['024dad8e26e88f64be9ab893f38f98cd8ca09972446bdf3345a1d79887b43184'],
 'Real Estate Amenity-Data Fields': ['997d8ea8e462a7001485d1bda4e38d7149b443854aca0405e22b4d48add4ed79']}

KNOWN_REAL_ESTATE_VIEW_DEFAULTS = {'Property Developer': {'columns': ['86f3edbdadabf0aebcf3021ce674d968102f6cf97a4d1fcb0a632442cd300905'],
                        'rows': ['6e85c02d96a79dd99015f877f94992ad69c60e1675617992bfc53635b09386e9']},
 'Real Estate Destination': {'columns': ['76a5584df9bda957f30ff4c33154b70e9525f795fc829b1a02d0639c83bc6071'],
                             'rows': ['7439b24012d1b18ef326935f9fcdf99dbb0f2f9188ba7c7c82869f0c35576dc5']},
 'Real Estate Project': {'columns': ['8d80c842e312117730c43cd2d00e6c02b66769f0066542944846f2e2c0c5ed90'],
                         'rows': ['c4e23acf456898d391ad3332b152dcd0d57418c2db2697e7655b26c59b4a484e']},
 'Real Estate Unit': {'columns': ['3a1348135b4d727df0b041454b61e9586ab80fbcb2205aca3508e2b5d2e4a99f',
                                  '448c2a15de8bce01b4f67d08501fe57811be1f3eac8e1fa67fb8ed6a42630ca4',
                                  'c793e28f81e17e3a595338644be9770281cea6cdf3433210079bd93933d14cc0'],
                      'rows': ['ac20a2f8b8027e723d499b7763e58b1b0cf2d7a28caa2304090d7c729cd88f05',
                               'c432fa5b031b70d8653d1334bf65161cf445fc606adeeb2da69c0eae35b35dc0',
                               'fdb8d697e514a24816cb0b00dd6f69ed2e7da0ebba82f85e1fc66dab2db47dc0']},
 'Real Estate Unit Type': {'columns': ['6c9cc6b14a6dd0db2f6ee57618269d883cfccd3fc5b741a34f6a1f548ee305e2'],
                           'rows': ['959eebefbf98e3a656e0741a64fb0a4a00186a3dbd2d4a2d7d222ce5e4a803d7']},
 'Real Estate Unit Category': {'columns': ['816310cd72fba31428898841efc4d9ee932e1d47202c9556ee3448ef059b6b66'],
                               'rows': ['f4766346c46692f5b5d18e546067932a3b90776688c32864935533b2e42731da']},
 'Real Estate Amenity': {'columns': ['3a401e4501ff1750d7ec188f5619fca903e3ce7e233607fc47854b9187603763'],
                         'rows': ['96317f1e1ce1ee7f466d8549e5b08b89a0c5df6b89386933424b7ed287cf1d24']}}


def _default_fingerprint(value):
    import hashlib
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=True).encode()).hexdigest()


def _unmodified_json_default(value, known):
    try:
        parsed = json.loads(value) if isinstance(value, str) else value
    except (TypeError, ValueError):
        return False
    return _default_fingerprint(parsed) in known


def ensure_real_estate_layouts():
    for layout_name, settings in REAL_ESTATE_FIELD_LAYOUTS.items():
        doc = get_or_create_fields_layout(settings["doctype"], settings["type"])
        try:
            existing = json.loads(doc.layout or "[]")
        except (TypeError, ValueError):
            frappe.log_error(title="Real estate layout needs review", message=f"{layout_name}: invalid saved JSON retained unchanged")
            continue
        if not isinstance(existing, list):
            frappe.log_error(title="Real estate layout needs review", message=f"{layout_name}: unknown saved format retained unchanged")
            continue
        if existing == settings["layout"]:
            continue
        if not getattr(doc, "_real_estate_layout_seed", False) and _default_fingerprint(existing) not in KNOWN_REAL_ESTATE_LAYOUT_DEFAULTS.get(layout_name, ()):
            # Preserve changed labels, widths, order, collapsed sections, custom
            # fields and deliberate empty layouts. Never treat names as ownership.
            continue
        doc.layout = json.dumps(settings["layout"])
        doc.save(ignore_permissions=True)


def ensure_real_estate_standard_views():
    if not frappe.db.exists("DocType", "CRM View Settings"):
        return

    for settings in REAL_ESTATE_STANDARD_VIEWS:
        filters = {"dt": settings["dt"], "type": "list", "is_standard": 1, "user": ""}
        is_new = not frappe.db.exists("CRM View Settings", filters)
        if not is_new:
            doc = frappe.get_doc("CRM View Settings", filters)
        else:
            doc = frappe.new_doc("CRM View Settings")
            doc.dt, doc.type, doc.is_standard, doc.user = settings["dt"], "list", 1, ""

        changed = False
        # Update only individual attributes still equal to an exact shipped
        # default. Do not reset manager filters, visibility, pinning or sorting.
        scalars = {"label": settings["label"], "route_name": settings["route_name"],
                   "icon": settings["icon"], "public": 1, "pinned": 1,
                   "order_by": "modified desc", "is_default": 0}
        for field, default in scalars.items():
            if is_new:
                setattr(doc, field, default)
                changed = True
        known = KNOWN_REAL_ESTATE_VIEW_DEFAULTS.get(settings["dt"], {})
        for field in ("columns", "rows"):
            value = getattr(doc, field, None)
            desired = settings[field]
            if is_new or _unmodified_json_default(value, known.get(field, ())):
                encoded = json.dumps(desired)
                if not _unmodified_json_default(value, (_default_fingerprint(desired),)):
                    setattr(doc, field, encoded)
                    changed = True
        if is_new:
            doc.insert(ignore_permissions=True)
        elif changed:
            doc.save(ignore_permissions=True)


def ensure_real_estate_quick_filters():
    if not frappe.db.exists("DocType", "CRM Global Settings"):
        return

    for doctype, fields in REAL_ESTATE_QUICK_FILTERS.items():
        if not frappe.db.exists("DocType", doctype):
            continue

        filters = {"dt": doctype, "type": "Quick Filters"}
        if frappe.db.exists("CRM Global Settings", filters):
            doc = frappe.get_doc("CRM Global Settings", filters)
            try:
                existing_fields = frappe.parse_json(doc.json) if doc.json else []
            except (TypeError, ValueError):
                frappe.log_error(title="Quick filters need review", message=f"{doctype}: invalid saved JSON retained unchanged")
                continue
            if not isinstance(existing_fields, list) or not all(isinstance(field, str) for field in existing_fields):
                frappe.log_error(title="Quick filters need review", message=f"{doctype}: unknown saved format retained unchanged")
                continue
            retired = retired_layout_fields(doctype)
            existing_fields, _ = remove_retired_fields(existing_fields or [], retired)
            merged_fields = list(dict.fromkeys(existing_fields + fields))
            doc.json = json.dumps(merged_fields)
            doc.save(ignore_permissions=True)
        else:
            doc = frappe.new_doc("CRM Global Settings")
            doc.dt = doctype
            doc.type = "Quick Filters"
            doc.json = json.dumps(fields)
            doc.insert(ignore_permissions=True)
