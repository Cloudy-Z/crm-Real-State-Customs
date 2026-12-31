"""Executable December Buyer preference contracts, without a Bench."""
import ast
import copy
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from real_estate_crm_customs import preference_policy as policy
from real_estate_crm_customs.requirement_policy import requirement_snapshot, RequirementError, inventory_categories

ROOT = Path(__file__).resolve().parents[1]
API = ROOT / "real_estate_crm_customs/api.py"


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class FakeFrappe(types.SimpleNamespace):
    ValidationError = ValueError
    PermissionError = PermissionError
    DoesNotExistError = ValueError

    def __init__(self):
        super().__init__()
        self.projects = {
            "A": Row(name="A", destination="Cairo", developer="DevA", record_type="Compound", parent_compound=None),
            "AP": Row(name="AP", destination="Cairo", developer="DevA", record_type="Phase", parent_compound="A"),
            "AP2": Row(name="AP2", destination="Cairo", developer="DevA", record_type="Phase", parent_compound="A"),
            "B": Row(name="B", destination="Coast", developer="DevB", record_type="Compound", parent_compound=None),
        }
        self.units = {}
        self.denied = set()
        self.calls = []
        self.db = types.SimpleNamespace(exists=lambda *_: True, get_value=self.get_value,
            sql=lambda *args: self.calls.append(("lock", args)))
        self._dict = Row

    def get_value(self, doctype, name, fields=None, as_dict=False):
        if doctype == "Real Estate Unit Type":
            return {"Apartment": "Residential", "Villa": "Residential", "Shop": "Commercial"}.get(name)
        if doctype == "Real Estate Destination":
            return {"Dubai": "AE", "Cairo": "EG", "Coast": "EG"}.get(name) if fields == "country" else 1
        if doctype == "Real Estate Project":
            project = self.projects.get(name)
            return project.get(fields) if project and isinstance(fields, str) else project
        if doctype == "Real Estate Unit":
            return self.units.get(name)
        return None

    def get_list(self, doctype, filters=None, fields=None, pluck=None, **kwargs):
        if doctype == "Real Estate Unit":
            return list(self.units.values())
        if doctype == "Real Estate Destination":
            return [Row(name=name, country="Egypt", destination_code=name[:3])
                    for name in ("Cairo", "Coast") if (doctype, name) not in self.denied]
        if doctype == "Real Estate Unit Category":
            return [Row(name="Residential")]
        if doctype == "Real Estate Project":
            return [row for row in self.projects.values() if all(
                row.get(k) in v[1] if isinstance(v, list) and v[0] == "in" else row.get(k) == v
                for k, v in (filters or {}).items())]
        if doctype == "Property Developer":
            return ["DevA", "DevB"]
        return []

    get_all = get_list

    def get_doc(self, doctype, name):
        return self.units[name]

    def has_permission(self, doctype, ptype="read", doc=None):
        return (doctype, doc.get("name") if hasattr(doc, "get") else doc) not in self.denied

    def throw(self, message, exc=ValueError):
        raise exc(message)


def extract_api(names, namespace):
    namespace.setdefault("_default_buy_scope", lambda: "Both")
    nodes = []
    for node in ast.parse(API.read_text()).body:
        if isinstance(node, ast.FunctionDef) and node.name in names:
            node = copy.deepcopy(node)
            node.decorator_list = []
            nodes.append(node)
    exec(compile(ast.fix_missing_locations(ast.Module(body=nodes, type_ignores=[])), str(API), "exec"), namespace)
    return namespace


class PreferencePolicyTests(unittest.TestCase):
    def setUp(self):
        self.frappe = FakeFrappe()
        self.context = patch.dict(sys.modules, {"frappe": self.frappe})
        self.context.start()
        self.addCleanup(self.context.stop)

    def snapshot(self, **extra):
        return requirement_snapshot({"interest_category": "Resale", "buyer_budget": 100,
            "type_choices": [{"unit_category": "Residential", "unit_type": "Apartment"},
                             {"unit_category": "Commercial", "unit_type": "Shop"}],
            "place_choices": [{"project": "A"}, {"project": "B"}], **extra}, "EGP")

    def unit(self, **extra):
        return Row(name="U", inventory_type="Resale", unit_category="Residential", physical_unit_type="Apartment",
            destination="Cairo", developer="DevA", project="AP", master_compound="A", bedrooms=0, has_nanny_room=0, **extra)

    def test_parent_fill_is_branch_local_and_no_false_cross_product(self):
        snapshot = policy.validate_preferences(self.snapshot())
        self.assertEqual(snapshot["place_choices"], [
            {"destination": "Cairo", "developer": "DevA", "project": "A"},
            {"destination": "Coast", "developer": "DevB", "project": "B"}])
        self.assertIsNone(snapshot["requested_destination"])
        self.assertTrue(policy.evaluate_candidate(snapshot, self.unit())["eligible"])
        bad = self.unit(); bad.update(destination="Cairo", developer="DevB", project="B", master_compound="B")
        self.assertFalse(policy.evaluate_candidate(snapshot, bad)["eligible"])
        bad = self.unit(); bad.update(unit_category="Commercial", physical_unit_type="Apartment")
        self.assertFalse(policy.evaluate_candidate(snapshot, bad)["eligible"])

    def test_phase_includes_only_itself_compound_includes_all_its_phases(self):
        requirement = policy.validate_preferences(self.snapshot(place_choices=[{"project": "A"}]))
        self.assertTrue(policy.evaluate_candidate(requirement, self.unit())["eligible"])
        requirement = policy.validate_preferences(self.snapshot(place_choices=[{"project": "AP2"}]))
        self.assertFalse(policy.evaluate_candidate(requirement, self.unit())["eligible"])
        unit = self.unit(); unit.update(project="AP2")
        self.assertTrue(policy.evaluate_candidate(requirement, unit)["eligible"])

    def test_crafted_parent_mismatch_and_unresolved_country_rejected(self):
        for choices in ([{"project": "A", "destination": "Coast"}], [{"developer": "DevB", "destination": "Cairo"}]):
            with self.assertRaises(RequirementError):
                policy.validate_preferences(self.snapshot(place_choices=choices))
        with self.assertRaises(RequirementError):
            policy.validate_preferences(self.snapshot(type_choices=[{"unit_category": "Commercial", "unit_type": "Apartment"}]))
        for destination in ("Cairo", "Unknown"):
            with self.assertRaises(RequirementError):
                policy.validate_preferences({"category": "International", "international_type": "Real Estate",
                    "international_country": "AE", "place_choices": [{"destination": destination}]})

    def test_empty_choices_clear_scalar_missing_choices_inherit(self):
        scalar = {"preferred_destination": "Cairo", "preferred_unit_type": "Apartment"}
        self.assertEqual(policy.choices(self.snapshot(**scalar, place_choices=[]), "place"), [])
        legacy = requirement_snapshot({"interest_category": "Resale", **scalar})
        self.assertEqual(policy.choices(legacy, "place"), [{"destination": "Cairo", "developer": None, "project": None}])
        self.assertEqual(legacy["requested_unit_type"], "Apartment")
        self.assertEqual(policy.choices({"requested_destination": "Cairo"}, "place"), legacy["place_choices"])
        self.assertEqual(policy.choices({"requested_destination": "Cairo", "preference_choices_version": 1}, "place"), [])

    def test_pruning_keeps_only_local_children_or_explicit_broad_parent(self):
        rows = [{"destination": "Cairo"}, {"project": "A"}, {"destination": "Coast"}]
        snapshot = policy.validate_preferences(self.snapshot(place_choices=rows))
        self.assertEqual(len(snapshot["place_choices"]), 2)
        self.assertIn({"destination": "Coast", "developer": None, "project": None}, snapshot["place_choices"])
        snapshot = policy.validate_preferences(self.snapshot(place_choices=[{**rows[0], "keep_broad": 1}, rows[1]]))
        self.assertEqual(len(snapshot["place_choices"]), 2)

    def test_minimum_zero_is_distinct_from_missing_unknown_and_nanny_any(self):
        snapshot = self.snapshot(min_beds=0)
        self.assertEqual(snapshot["requested_min_beds_set"], 1)
        self.assertEqual(policy.requested_min_beds(snapshot), 0)
        self.assertTrue(policy.evaluate_candidate(snapshot, self.unit())["eligible"])
        unit = self.unit(); unit["bedrooms"] = None
        self.assertFalse(policy.evaluate_candidate(snapshot, unit)["eligible"])
        self.assertIsNone(policy.requested_min_beds(self.snapshot()))
        for invalid in (-1, 1.5, True, "NaN", "Infinity", "abc"):
            with self.assertRaises(RequirementError):
                self.snapshot(min_beds=invalid)
        self.assertTrue(policy.evaluate_candidate(self.snapshot(nanny="Any"), self.unit())["eligible"])
        self.assertFalse(policy.evaluate_candidate(self.snapshot(nanny="Required"), self.unit())["eligible"])
        with self.assertRaises(RequirementError):
            self.snapshot(nanny="Forbidden")

    def test_alternatives_and_beds_are_hard_even_manual_mode(self):
        snapshot = policy.validate_preferences(self.snapshot(min_beds=2, nanny="Required"))
        unit = self.unit(); unit.update(bedrooms=3, has_nanny_room=1, finishing_type="Shell")
        self.assertTrue(policy.evaluate_candidate(snapshot, unit)["eligible"])
        snapshot["requested_finishing_type"] = "Finished"
        self.assertTrue(policy.evaluate_candidate(snapshot, unit)["eligible"])
        self.assertFalse(policy.evaluate_candidate(snapshot, unit, strict=True)["eligible"])

    def test_non_property_never_candidates_and_international_exact_country(self):
        for subtype in ("Stocks", "Charity Work", "Other", None):
            self.assertFalse(policy.evaluate_candidate({"category": "International", "international_type": subtype}, self.unit())["eligible"])
        unit = self.unit(); unit.update(inventory_type="International", destination="Dubai")
        requirement = {"category": "International", "international_type": "Real Estate", "international_country": "AE"}
        self.assertTrue(policy.evaluate_candidate(requirement, unit)["eligible"])
        for destination in ("Cairo", "Unknown"):
            unit["destination"] = destination
            self.assertFalse(policy.evaluate_candidate(requirement, unit)["eligible"])
        self.assertNotIn("International", inventory_categories("Both", "Resale", "Buy"))
        self.assertEqual(inventory_categories(None, "International", "Buy"), ["International"])

    def test_rent_label_maps_to_resale_origin_and_monthly_budget(self):
        snapshot = requirement_snapshot({"interest_category": "Rent", "rent_budget": 0, "buyer_budget": 1000}, "EGP", True)
        self.assertEqual(snapshot["deal_type"], "Rent")
        self.assertEqual(snapshot["inventory_search_scope"], "Resale")
        self.assertEqual(snapshot["requested_rent_budget_set"], 1)
        self.assertEqual(snapshot["requested_rent_budget"], 0)
        self.assertIsNone(snapshot["requested_budget"])

    def test_score_profile_uses_matching_branch_not_an_arbitrary_sibling(self):
        snapshot = policy.validate_preferences(self.snapshot())
        profile = policy.match_profile(snapshot, self.unit())
        self.assertEqual(profile["project"], "A")
        self.assertEqual(profile["developer"], "DevA")
        self.assertEqual(profile["destination"], "Cairo")
        self.assertEqual(profile["unit_type"], "Apartment")
        self.assertEqual(profile["budget"], 100)

    def test_choice_options_derived_from_accessible_projects(self):
        namespace = extract_api({"get_requirement_choice_options"}, {"frappe": self.frappe, "_": str,
            "_parse_json_list": lambda value: value or [], "_validate_active_destination": lambda _: None})
        result = namespace["get_requirement_choice_options"](["Cairo", "Coast"], ["DevA"], [])
        self.assertEqual({row["name"] for row in result["developers"]}, {"DevA", "DevB"})
        self.assertEqual({row["name"] for row in result["projects"]}, {"A", "AP", "AP2"})
        self.assertEqual([row["name"] for row in result["destinations"]], ["Cairo", "Coast"])
        self.assertEqual(result["categories"], [{"name": "Residential"}])
        self.frappe.denied.add(("Real Estate Destination", "Cairo"))
        with self.assertRaises(PermissionError):
            namespace["get_requirement_choice_options"](["Cairo"])
        self.assertEqual([row["name"] for row in namespace["get_requirement_choice_options"]()["destinations"]], ["Coast"])

    def test_effective_price_prefers_new_total_then_legacy_mirror(self):
        function = extract_api({"_effective_unit_price"}, {})["_effective_unit_price"]
        self.assertEqual(function({"total_selling_price": 200, "total_gross": 100})[0], 200)
        self.assertEqual(function({"total_gross": 100})[0], 100)
        self.assertEqual(function({"rental_monthly_rate": 5, "total_selling_price": 200}, "Rent")[0], 5)

    def test_picker_and_pinned_units_need_both_unit_owner_permission_and_readiness(self):
        full = self.unit(); full.update(project=None, owner_lead="Owner", unit_number="1", sku="U", unit_type="Apartment",
            status="Available", listing_purpose="For Sale", finishing_type=None, delivery_date=None, total_selling_price=100,
            total_gross=100, rental_monthly_rate=None, rental_daily_rate=None)
        self.frappe.units["U"] = full
        readiness = types.SimpleNamespace(unit_is_inventory_ready=lambda unit, deal_type=None: unit.get("ready", True))
        ns = {"frappe": self.frappe, "_": str, "is_property_requirement": lambda *_: True,
            "_get_lead_doc": lambda _: Row(name="L"), "_validate_buyer_lead": lambda _: None,
            "_resolve_destination_alias": lambda destination, location: destination,
            "_inventory_categories": inventory_categories, "listing_purposes_for_deal": lambda _: ["For Sale"],
            "RequirementError": RequirementError, "_standalone_interests_available": lambda: False,
            "_site_currency": lambda: "EGP", "_to_int": lambda value: int(value or 0)}
        extract_api({"get_available_units_for_selection", "_effective_unit_price"}, ns)
        with patch.dict(sys.modules, {"real_estate_crm_customs.inventory_readiness": readiness}):
            function = ns["get_available_units_for_selection"]
            self.assertEqual(len(function(include_unit="U")), 1)
            for denied in (("Real Estate Unit", "U"), ("CRM Lead", "Owner")):
                self.frappe.denied = {denied}
                self.assertEqual(function(include_unit="U"), [])
            self.frappe.denied.clear(); full["ready"] = False
            self.assertEqual(function(include_unit="U"), [])

    def test_edit_missing_choices_keeps_alternatives_and_empty_array_clears(self):
        class Interest(Row):
            def set(self, key, value):
                self[key] = value
            def save(self, **kwargs):
                return self
            def as_dict(self):
                return dict(self)
        original = policy.validate_preferences(self.snapshot())
        row = Interest(**original, name="I", category="Resale", workflow_status="Requested")
        ns = {"frappe": self.frappe, "_": str, "_get_lead_doc": lambda _: Row(name="L"),
            "_validate_buyer_lead": lambda _: None, "_lock_lead_workflow": lambda _: None,
            "_get_standalone_interest": lambda *_: row, "_open_standalone_action_for_interest": lambda _: False,
            "_parse_json_object": lambda value, _: value, "_site_currency": lambda: "EGP",
            "requirement_snapshot": requirement_snapshot, "RequirementError": RequirementError,
            "requirement_amount": lambda source, field: source.get(field), "is_property_requirement": lambda *_: True,
            "_validate_requirement_relations": policy.validate_preferences,
            "_mirror_standalone_interest": lambda _: None, "_reconcile_standalone_rollup": lambda *_: None,
            "_add_lead_comment": lambda *_: None}
        function = extract_api({"update_interest_record"}, ns)["update_interest_record"]
        before = copy.deepcopy(row["type_choices"])
        function("L", "I", {"request_notes": "Only a note"})
        self.assertEqual(row["type_choices"], before)
        with self.assertRaisesRegex(ValueError, "multiple choices"):
            function("L", "I", {"preferred_unit_type": "Villa"})
        function("L", "I", {"type_choices": [], "min_beds": 0, "nanny": "Required"})
        self.assertEqual(row["type_choices"], [])
        self.assertIsNone(row["requested_unit_type"])
        self.assertEqual(row["requested_min_beds"], 0)
        self.assertEqual(row["requested_min_beds_set"], 1)
        self.assertEqual(row["requested_nanny"], "Required")
        with self.assertRaisesRegex(ValueError, "Destination"):
            function("L", "I", {"place_choices": []})

    def test_final_inventory_binding_locks_and_rechecks_readiness_and_access(self):
        unit = self.unit(); unit.update(status="Available", owner_lead="Owner")
        self.frappe.units["U"] = unit
        ns = {"frappe": self.frappe, "_": str, "_is_owner_role": lambda _: True}
        extract_api({"_validate_inventory_interest", "_assert_inventory_read_permission"}, ns)
        self.frappe.db.get_value = lambda doctype, name, field=None, **kwargs: "Owner" if doctype == "CRM Lead" else None
        readiness = types.SimpleNamespace(unit_is_inventory_ready=lambda unit, deal_type=None: unit.get("ready", True))
        with patch.dict(sys.modules, {"real_estate_crm_customs.inventory_readiness": readiness}):
            validate = ns["_validate_inventory_interest"]
            validate("Resale", ["U"], deal_type="Buy")
            self.assertEqual(self.frappe.calls[0][0], "lock")
            unit["ready"] = False
            with self.assertRaisesRegex(ValueError, "priced"):
                validate("Resale", ["U"], deal_type="Buy")
            unit["ready"] = True
            self.frappe.denied.add(("CRM Lead", "Owner"))
            with self.assertRaises(PermissionError):
                validate("Resale", ["U"], deal_type="Buy")

    def test_smart_preview_keeps_legacy_other_dimension_when_one_array_overrides(self):
        profile = Row(destination="Cairo", unit_type="Apartment", project=None, developer=None,
            budget=None, budget_min=None, budget_currency="EGP", finishing_type=None, inventory_search_scope="Both")
        def validate(snapshot):
            return policy.validate_preferences(snapshot)
        seen = []
        ns = {"frappe": self.frappe, "_": str, "_get_lead_doc": lambda _: Row(name="L"),
            "_validate_buyer_lead": lambda _: None, "_to_int": lambda value: int(value or 0),
            "_lead_property_match_profile": lambda *_: profile, "_apply_match_profile_overrides": lambda p, **kwargs: p,
            "is_property_requirement": lambda *_: True, "_requirement_money": lambda value, label: value,
            "_requirement_date": lambda value: value, "_inventory_categories": inventory_categories,
            "RequirementError": RequirementError, "_site_currency": lambda: "EGP",
            "_validate_requirement_relations": validate,
            "get_available_units_for_selection": lambda **kwargs: seen.append(kwargs) or []}
        function = extract_api({"get_smart_matched_units"}, ns)["get_smart_matched_units"]
        result = function("L", type_choices=[])
        self.assertEqual(result["profile"]["type_choices"], [])
        self.assertEqual(result["profile"]["place_choices"], [{"destination": "Cairo", "developer": None, "project": None}])
        self.assertEqual(seen[0]["place_choices"], result["profile"]["place_choices"])

    def test_schema_children_and_presence_fields(self):
        base = ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype"
        schema = json.loads((base / "lead_interest/lead_interest.json").read_text())
        fields = {field["fieldname"]: field for field in schema["fields"]}
        self.assertEqual(fields["type_choices"]["options"], "Lead Interest Type Choice")
        self.assertEqual(fields["place_choices"]["options"], "Lead Interest Place Choice")
        self.assertEqual(fields["requested_min_beds_set"]["fieldtype"], "Check")
        for slug in ("lead_interest_type_choice", "lead_interest_place_choice"):
            self.assertTrue((base / slug / (slug + ".py")).exists())
            self.assertEqual(json.loads((base / slug / (slug + ".json")).read_text())["allow_import"], 0)
        destination = json.loads((base / "real_estate_destination/real_estate_destination.json").read_text())
        self.assertIn({"fieldname": "country", "fieldtype": "Link", "label": "Country", "options": "Country",
            "in_standard_filter": 1, "description": "Required for matching International real-estate inventory; never inferred from its name."}, destination["fields"])


if __name__ == "__main__":
    unittest.main()
