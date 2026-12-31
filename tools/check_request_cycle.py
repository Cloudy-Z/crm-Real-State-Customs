"""Run with the bench interpreter from sites/, on disposable *.localhost only.

Example: ../env/bin/python ../apps/real_estate_crm_customs/tools/check_request_cycle.py qa.localhost
Requires the shipped defaults, Egypt, EGP and empty test data. Only fixture rows
are written; no commits, SMTP, real accounts, production sites or external APIs.
"""

import json
from pathlib import Path
import sys
from uuid import uuid4

import frappe
from frappe.handler import execute_cmd
from frappe.utils import add_days, nowdate
from werkzeug.wrappers import Request


def post(method, **params):
    frappe.local.request = Request.from_values(method="POST")
    frappe.local.form_dict = frappe._dict(params)
    return execute_cmd("real_estate_crm_customs.api." + method)


def exercise(user, qualification, kind, later, places):
    frappe.set_user("Administrator")
    buyer = frappe.get_doc({
        "doctype": "CRM Lead", "first_name": uuid4().hex[:12], "mobile_no": "+201099998877",
        "party_type": "Buyer", "status": "New", "interest_status": None if qualification else "Interested",
    }).insert()
    frappe.db.set_value("CRM Lead", buyer.name, {"lead_owner": user, "owner": user})
    frappe.clear_cache(user=user)
    frappe.set_user(user)
    options = post("get_requirement_choice_options", destinations=json.dumps(places),
                   unit_categories=json.dumps(["Residential"]))
    assert set(places) <= {row["name"] for row in options["destinations"]}
    assert "Residential" in {row["name"] for row in options["categories"]}
    request_id = str(uuid4())
    action = {
        "action_type": "Call" if qualification else "Add Interest", "execute_now": 1,
        "purpose": "Initial Qualification" if qualification else "Requirements Discovery", "interest_rows": [],
    }
    followup = {
        "action_type": "Call", "purpose": "General Follow-up", "execute_now": int(not later),
        "scheduled_start": f"{add_days(nowdate(), 2)} 13:00:00" if later else None, "interest_rows": [],
    }
    result = {"next_action": followup, "interest_rows": []}
    if qualification:
        result.update(contact_result="Answered", qualification="Interested")
    interest = {
        "interest_category": "Resale", "deal_type": "Buy", "units": [], "requested_unit": 1,
        "request_notes": "Another option", "fulfill_request": 0, "inventory_search_scope": "Both",
        "type_choices": [{"unit_category": "Residential", "unit_type": "Apartment"}],
        "place_choices": [{"destination": places[0]}], "min_beds": 2, "nanny": "Any",
        "buyer_budget": 2000000, "preferred_delivery_date": "2028-07", "budget_currency": "EGP",
    }
    if kind == "multi":
        interest["place_choices"].append({"destination": places[1]})
        interest["type_choices"].append({"unit_category": "Residential", "unit_type": "Villa"})
    elif kind == "rent":
        interest.update(deal_type="Rent", inventory_search_scope="Resale", rent_budget=8000, buyer_budget=None)
    elif kind == "international":
        interest.update(interest_category="International", inventory_search_scope="International",
                        international_type="Stocks", international_country="Egypt", place_choices=[],
                        type_choices=[], preferred_delivery_date=None, min_beds=None)
    elif kind == "international_property":
        interest.update(interest_category="International", inventory_search_scope="International",
                        international_type="Real Estate", international_country="Egypt")
        conflicting = dict(interest, international_country="Jordan")
        invalid = json.dumps(dict(action=action, interest=conflicting, result=result, client_request_id=request_id))
        # execute_cmd is only the dispatcher. Reproduce frappe.app's rollback
        # at the HTTP boundary before retrying with corrected input.
        frappe.db.savepoint("invalid_country")
        try:
            post("submit_lead_action_bundle", lead=buyer.name, bundle=invalid, client_request_id=request_id)
        except frappe.ValidationError as error:
            assert "Country" in str(error), str(error)
            frappe.db.rollback(save_point="invalid_country")
        else:
            raise AssertionError("Wrong-country Destination was accepted")
        assert not frappe.db.count("Lead Interest", {"lead": buyer.name})
    payload = json.dumps(dict(action=action, interest=interest, result=result, client_request_id=request_id))
    params = dict(lead=buyer.name, bundle=payload, client_request_id=request_id)
    first = post("submit_lead_action_bundle", **params)
    assert len(first["interest"]["rows"]) == 1
    request = frappe.get_doc("Lead Interest", first["interest"]["rows"][0])
    buyer.reload()
    assert buyer.status == request.workflow_status == "Requested"
    assert len(buyer.interested_in_units) == 1
    assert len(request.type_choices) == len(interest["type_choices"])
    assert len(request.place_choices) == len(interest["place_choices"])
    next_action = first["successor_action"]
    assert next_action and bool(next_action.get("event")) == later
    if later:
        assert frappe.db.exists("Event", next_action["event"])
    retry = post("submit_lead_action_bundle", **params)
    assert retry.get("idempotent") and retry["successor_action"]["name"] == next_action["name"]
    assert retry["successor_action"].get("event") == next_action.get("event")
    assert frappe.db.count("Lead Interest", {"lead": buyer.name}) == 1
    assert frappe.db.count("Lead Action Execution", {"source_action": first["action"]["name"]}) == 1
    if kind != "international":
        post("update_interest_record", lead=buyer.name, row_name=request.name,
             interest_data=json.dumps(dict(interest, min_beds=3)))
        request.reload()
        assert request.requested_min_beds == 3
    role = "Administrator" if user == "Administrator" else "Sales User"
    print("PASS", role, "qualify" if qualification else "add", kind, "scheduled" if later else "now", flush=True)


def run():
    site = sys.argv[1]
    if not __debug__ or Path(site).name != site or not site.endswith(".localhost"):
        raise RuntimeError("Use a disposable local bench with assertions enabled.")
    frappe.init(site=site, sites_path=str(Path.cwd()))
    frappe.connect()
    try:
        frappe.set_user("Administrator")
        tag = uuid4().hex[:7]
        frappe.db.set_single_value("FCRM Settings", "currency", "EGP")
        destinations = [frappe.get_doc({
            "doctype": "Real Estate Destination", "destination_name": prefix + tag,
            "destination_code": prefix + tag.upper(), "country": "Egypt",
        }).insert().name for prefix in ("A", "B")]
        agent = frappe.get_doc({
            "doctype": "User", "email": f"{tag}-popup@example.test", "first_name": tag, "enabled": 1,
            "send_welcome_email": 0, "user_type": "System User",
        }).insert()
        agent.add_roles("Sales User")
        for user in (agent.name, "Administrator"):
            for case in ((False, "single", True), (True, "single", True), (False, "multi", False),
                         (True, "rent", False), (False, "international", True), (False, "international_property", False)):
                frappe.db.savepoint("popup")
                try:
                    exercise(user, *case, destinations)
                finally:
                    frappe.db.rollback(save_point="popup")
    finally:
        frappe.db.rollback()
        frappe.destroy()


if __name__ == "__main__":
    run()
