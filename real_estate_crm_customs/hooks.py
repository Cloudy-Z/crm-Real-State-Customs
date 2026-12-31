app_name = "real_estate_crm_customs"
app_title = "CRM Real Estate Customs"
app_publisher = "Cloudy-Z"
app_description = "Real estate business workflow customizations for Frappe CRM"
app_email = "admin@example.com"
app_license = "mit"

required_apps = ["crm"]

after_install = [
    "real_estate_crm_customs.install.after_install",
    "real_estate_crm_customs.reverse_matching.initialize_matching",
]
after_migrate = [
    "real_estate_crm_customs.install.after_migrate",
    "real_estate_crm_customs.reverse_matching.initialize_matching",
]

scheduler_events = {
    "cron": {
        "*/5 * * * *": [
            "real_estate_crm_customs.reverse_matching.repair_suggestions",
        ],
        "0 * * * *": [
            "real_estate_crm_customs.api.update_all_lead_ages",
        ]
    },
    "daily": [
        "real_estate_crm_customs.real_estate_crm_customs.doctype.real_estate_unit.real_estate_unit.refresh_delivery_statuses",
        "real_estate_crm_customs.owner_workflow.run_daily_listing_verification",
        "real_estate_crm_customs.website_listing.recheck_listed",
    ],
}

doc_events = {
    "Real Estate Unit Type": {
        "on_trash": "real_estate_crm_customs.form_policy.guard_target",
        "before_rename": "real_estate_crm_customs.form_policy.guard_target",
    },
    "Real Estate Unit Category": {
        "on_trash": "real_estate_crm_customs.form_policy.guard_target",
        "before_rename": "real_estate_crm_customs.form_policy.guard_target",
    },
    "CRM Lead": {
        "before_validate": "real_estate_crm_customs.patches.v16_0.delivery_months_and_handover.normalize_lead_delivery",
        "validate": "real_estate_crm_customs.api.guard_crm_lead_workflow",
        "on_update": "real_estate_crm_customs.reverse_matching.on_lead_change",
        "on_change": "real_estate_crm_customs.reverse_matching.on_lead_change",
    },
    "Real Estate Unit": {
        "after_insert": "real_estate_crm_customs.reverse_matching.on_unit_change",
        "on_update": "real_estate_crm_customs.reverse_matching.on_unit_change",
        "on_change": "real_estate_crm_customs.reverse_matching.on_unit_change",
        "after_delete": "real_estate_crm_customs.reverse_matching.on_unit_delete",
    },
    "Lead Interest": {
        "after_insert": "real_estate_crm_customs.reverse_matching.on_interest_change",
        "on_update": "real_estate_crm_customs.reverse_matching.on_interest_change",
        "on_change": "real_estate_crm_customs.reverse_matching.on_interest_change",
        "after_delete": "real_estate_crm_customs.reverse_matching.on_interest_change",
    },
    "File": {
        "on_update": "real_estate_crm_customs.reverse_matching.on_file_change",
        "on_change": ["real_estate_crm_customs.reverse_matching.on_file_change",
                      "real_estate_crm_customs.website_listing.on_file_change"],
        "after_delete": ["real_estate_crm_customs.reverse_matching.on_file_change",
                         "real_estate_crm_customs.website_listing.on_file_change"],
    },
}

permission_query_conditions = {
    "Real Estate Match Suggestion": "real_estate_crm_customs.reverse_matching.suggestion_query_conditions",
}
has_permission = {
    "Real Estate Match Suggestion": "real_estate_crm_customs.reverse_matching.has_suggestion_permission",
}

fixtures = [
    {
        "dt": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "CRM Lead-real_estate_section",
                    "CRM Lead-party_type",
                    "CRM Lead-owner_intent",
                    "CRM Lead-investor",
                    "CRM Lead-whatsapp_number",
                    "CRM Lead-selection_tier",
                    "CRM Lead-buyer_requirements_section",
                    "CRM Lead-buyer_budget",
                    "CRM Lead-preferred_unit_type",
                    "CRM Lead-preferred_destination",
                    "CRM Lead-preferred_developer",
                    "CRM Lead-preferred_compound",
                    "CRM Lead-preferred_finishing_type",
                    "CRM Lead-preferred_delivery_time",
                    "CRM Lead-preferred_delivery_date",
                    "CRM Lead-preferred_delivery_month",
                    "CRM Lead-inventory_search_scope",
                    "CRM Lead-budget_currency",
                    "CRM Lead-interest_status",
                    "CRM Lead-previous_status",
                    "CRM Lead-workflow_origin_status",
                    "CRM Lead-no_answer_consecutive_count",
                    "CRM Lead-no_answer_total_count",
                    "CRM Lead-last_call_outcome",
                    "CRM Lead-last_call_at",
                    "CRM Lead-lead_age",
                    "CRM Lead-is_primary_buyer",

                    "CRM Lead-interested_in_units",
                ],
            ]
        ],
    },
    {
        "dt": "Custom Field",
        "filters": [
            [
                "name",
                "in",
                [
                    "User-real_estate_agent_outreach_section",
                    "User-real_estate_agent_whatsapp_number",
                    "User-real_estate_agent_outreach_email",
                ],
            ]
        ],
    },
]
