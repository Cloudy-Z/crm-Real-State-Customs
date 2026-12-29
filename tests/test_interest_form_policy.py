"""Interest policy save integrations without a Bench or a permission bypass."""
import ast
import copy
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import Mock, patch

from real_estate_crm_customs import interest_form_policy as policy
from real_estate_crm_customs.requirement_policy import RequirementError

ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype/lead_interest/lead_interest.py"


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class InterestFormPolicyTests(unittest.TestCase):
    def setUp(self):
        self.resolve = Mock(return_value={"revision": "r", "fields": {}, "type_settings": []})
        self.module = types.ModuleType("real_estate_crm_customs.form_policy")
        self.module.resolve = self.resolve
        context = patch.dict(sys.modules, {"real_estate_crm_customs.form_policy": self.module})
        context.start()
        self.addCleanup(context.stop)

    def source(self, **extra):
        return Row({"lead": "L", "category": "Resale", "record_type": "Request", "deal_type": "Buy",
            "inventory_search_scope": "Resale", "preference_choices_version": 1,
            "type_choices": [{"unit_category": "CAT", "unit_type": "TYPE"}],
            "place_choices": [{"destination": "D"}], "requested_min_beds_set": 0,
            "requested_nanny": "Any", **extra})

    def rule(self, key, mode, label=""):
        self.resolve.return_value["fields"] = {key: {"mode": mode, "label": label}}

    def test_scope_uses_explicit_types_and_only_uncovered_or_kept_broad_categories(self):
        source = self.source()
        source["type_choices"] += [{"unit_category": "CAT"}, {"unit_category": "OPEN"}]
        self.assertEqual(policy.schema_arguments(source), {"context": "Interest", "unit_types": ["TYPE"],
            "unit_categories": ["OPEN"], "inventory_type": "Resale"})
        source["type_choices"][1]["keep_broad"] = 1
        self.assertEqual(policy.schema_arguments(source)["unit_categories"], ["CAT", "OPEN"])
        source["inventory_search_scope"] = "Both"
        self.assertEqual(policy.schema_arguments(source)["inventory_type"], "")
        source["deal_type"] = "Rent"
        self.assertEqual(policy.schema_arguments(source)["inventory_type"], "Resale")
        source.update(category="International", deal_type="Buy")
        self.assertEqual(policy.schema_arguments(source)["inventory_type"], "International")
        source["type_choices"] = []
        self.assertEqual(policy.schema_arguments(source)["unit_types"], [])
        self.assertEqual(policy.schema_arguments(source)["unit_categories"], [])

    def test_each_of_six_required_fields_and_custom_label(self):
        values = {"developer": ("place_choices", [{"destination": "D", "developer": "DEV"}]),
            "project": ("place_choices", [{"destination": "D", "developer": "DEV", "project": "P"}]),
            "finishing_type": ("requested_finishing_type", "Fully Finished"),
            "delivery_date": ("requested_delivery_date", "2030-01-01"),
            "min_beds": ("requested_min_beds", 0), "nanny": ("requested_nanny", "Required")}
        for key, (field, value) in values.items():
            with self.subTest(key=key):
                self.rule(key, "Required", "Manager Label")
                source = self.source()
                with self.assertRaisesRegex(RequirementError, "Manager Label.*required"):
                    policy.validate_interest_form_policy(source)
                source[field] = value
                if key == "min_beds":
                    source["requested_min_beds_set"] = 1
                policy.validate_interest_form_policy(source)

    def test_required_developer_project_apply_to_every_shared_place_branch(self):
        for key in ("developer", "project"):
            self.rule(key, "Required")
            source = self.source()
            source["place_choices"] = [{"destination": "D", "developer": "DEV", "project": "P"}, {"destination": "OTHER"}]
            with self.assertRaisesRegex(RequirementError, "every shared location"):
                policy.validate_interest_form_policy(source)

    def test_hidden_preferences_never_erase_history_and_require_explicit_classification_clear(self):
        self.rule("min_beds", "Hidden")
        old = self.source(requested_min_beds=2)
        old["requested_min_beds_set"] = 1
        current = copy.deepcopy(old)
        before = copy.deepcopy(current)
        policy.validate_interest_form_policy(current, old)
        self.assertEqual(current, before)
        current["requested_min_beds"] = 3
        with self.assertRaisesRegex(RequirementError, "hidden"):
            policy.validate_interest_form_policy(current, old)
        current["requested_min_beds_set"] = 0
        with self.assertRaisesRegex(RequirementError, "hidden"):
            policy.validate_interest_form_policy(current, old)
        current["type_choices"] = []
        policy.validate_interest_form_policy(current, old)

    def test_hidden_new_drafts_rejected_but_trusted_same_lead_source_can_be_copied(self):
        self.rule("finishing_type", "Hidden")
        source = self.source(requested_finishing_type="Fully Finished")
        for record_type in ("Request", "Inventory Unit"):
            source["record_type"] = record_type
            with self.assertRaisesRegex(RequirementError, "hidden"):
                policy.validate_interest_form_policy(source)
        old = copy.deepcopy(source)
        with policy.interest_policy_source(old):
            policy.validate_interest_form_policy(source)
            source["requested_finishing_type"] = "Core & Shell"
            with self.assertRaisesRegex(RequirementError, "hidden"):
                policy.validate_interest_form_policy(source)
        with self.assertRaisesRegex(RequirementError, "hidden"):
            policy.validate_interest_form_policy(old)
        with policy.interest_policy_source({**old, "lead": "OTHER"}):
            with self.assertRaisesRegex(RequirementError, "hidden"):
                policy.validate_interest_form_policy(old)

    def test_hidden_derived_developer_does_not_break_compound_parent(self):
        self.rule("developer", "Hidden")
        source = self.source()
        source["place_choices"] = [{"destination": "D", "developer": "DEV", "project": "P"}]
        policy.validate_interest_form_policy(source)
        source["place_choices"][0].pop("project")
        with self.assertRaisesRegex(RequirementError, "hidden"):
            policy.validate_interest_form_policy(source)

    def test_optional_default_and_nonproperty_leave_existing_semantics_untouched(self):
        self.rule("nanny", "Optional")
        policy.validate_interest_form_policy(self.source())
        policy.validate_interest_form_policy(self.source(category="Outsource"))
        policy.validate_interest_form_policy(self.source(category="International", international_type="Stocks"))
        self.assertEqual(self.resolve.call_count, 1)

    def test_atomic_api_promotion_uses_server_request_source_and_resets_context(self):
        from contextlib import nullcontext
        tree = ast.parse((ROOT / "real_estate_crm_customs/api.py").read_text())
        action = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "submit_lead_action_bundle")
        wrapper = next(node for node in ast.walk(action) if isinstance(node, ast.With)
            and any("interest_policy_source" in ast.unparse(item.context_expr) for item in node.items))
        self.rule("finishing_type", "Hidden")
        original = self.source(requested_finishing_type="Fully Finished")
        replacement = copy.deepcopy(original)
        replacement["record_type"] = "Inventory Unit"
        seen = []
        def promote(lead, applied):
            policy.validate_interest_form_policy(replacement)
            seen.append((lead, applied))
            return ["REPLACEMENT"]
        namespace = {"interest_policy_source": policy.interest_policy_source,
            "interest_creation_context": lambda mode: nullcontext(), "matching_request": original,
            "_promote_applied_interest_rows": promote, "lead_doc": "L", "applied_interest": {"draft": 1}}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])), "atomic_promotion", "exec"), namespace)
        self.assertEqual(namespace["promoted_interest_names"], ["REPLACEMENT"])
        self.assertEqual(len(seen), 1)
        with self.assertRaisesRegex(RequirementError, "hidden"):
            policy.validate_interest_form_policy(replacement)
        namespace["matching_request"] = None
        with self.assertRaisesRegex(RequirementError, "hidden"):
            exec(compile(ast.fix_missing_locations(ast.Module(body=[wrapper], type_ignores=[])), "atomic_promotion", "exec"), namespace)

    def test_actual_snapshot_validator_runs_policy_after_canonical_validation(self):
        from test_buyer_preference_choices import FakeFrappe
        from real_estate_crm_customs.requirement_policy import deal_type, delivery_date, money, requirement_amount, is_property_requirement
        fake = FakeFrappe()
        tree = ast.parse(CONTROLLER.read_text())
        controller = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LeadInterest")
        method = next(node for node in controller.body if isinstance(node, ast.FunctionDef) and node.name == "_validate_requirement_snapshot")
        namespace = {"frappe": fake, "_": str, "creation_context_mode": lambda: "workflow", "DEAL_RENT": "Rent",
            "deal_type": deal_type, "delivery_date": delivery_date, "money": money,
            "requirement_amount": requirement_amount, "RequirementError": RequirementError,
            "is_property_requirement": is_property_requirement, "_site_currency": lambda: "EGP"}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[])), str(CONTROLLER), "exec"), namespace)
        source = self.source()
        source.update(type_choices=[{"unit_category": "Residential", "unit_type": "Apartment"}],
            place_choices=[{"destination": "Cairo"}], requested_budget=100, requested_budget_set=1,
            is_new=lambda: True, has_value_changed=lambda _key: True, set=lambda key, value: source.__setitem__(key, value),
            as_dict=lambda: dict(source))
        self.rule("min_beds", "Required", "Bedrooms needed")
        with patch.dict(sys.modules, {"frappe": fake}):
            with self.assertRaisesRegex(ValueError, "Bedrooms needed.*required"):
                namespace["_validate_requirement_snapshot"](source)
            source.update(requested_min_beds=0, requested_min_beds_set=1)
            namespace["_validate_requirement_snapshot"](source)
            self.assertEqual(source["requested_min_beds"], 0)
            self.assertEqual(source["requested_destination"], "Cairo")
        self.assertEqual(self.resolve.call_count, 2)

    def test_real_controller_skips_policy_for_unrelated_workflow_only_saves(self):
        tree = ast.parse(CONTROLLER.read_text())
        controller = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LeadInterest")
        validate = next(node for node in controller.body if isinstance(node, ast.FunctionDef) and node.name == "validate")
        namespace = {}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[validate], type_ignores=[])), str(CONTROLLER), "exec"), namespace)
        doc = self.source()
        doc.update(workflow_status="Requested", _validate_server_managed_mutations=Mock(),
            is_new=lambda: False, has_value_changed=lambda _key: False,
            _validate_requirement_snapshot=Mock(), _validate_binding=Mock(), _validate_closed_won_evidence=Mock())
        namespace["TERMINAL_STATUSES"] = {"Cancelled"}
        namespace["INVENTORY_STATUSES"] = set()
        namespace["validate"](doc)
        doc._validate_requirement_snapshot.assert_not_called()
        self.resolve.assert_not_called()
        doc.has_value_changed = lambda key: key == "requested_finishing_type"
        namespace["validate"](doc)
        doc._validate_requirement_snapshot.assert_called_once()
        # Actual snapshot method calls policy only outside migration.
        snapshot = next(node for node in controller.body if isinstance(node, ast.FunctionDef) and node.name == "_validate_requirement_snapshot")
        policy_if = next(node for node in snapshot.body if isinstance(node, ast.If)
            and any(isinstance(child, ast.ImportFrom) and child.module == "real_estate_crm_customs.interest_form_policy" for child in node.body))
        self.assertEqual(ast.unparse(policy_if.test), "not migration")


if __name__ == "__main__":
    unittest.main()
