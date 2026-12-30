"""Focused Buyer market/matching regressions; no Bench or historical rewrites."""
import ast
import sys
import unittest
from unittest.mock import patch

from test_approved_api_behavior import API, AttrDict, FakeDB, FrappeError, api_namespace, extract_functions
from test_reverse_matching import Harness
from real_estate_crm_customs.requirement_policy import inventory_categories, requirement_snapshot


class BuyerMarketMatchingTests(unittest.TestCase):
    def namespace(self, db=None):
        ns = api_namespace(db)
        context = patch.dict(sys.modules, {"frappe": ns["frappe"]})
        context.start()
        self.addCleanup(context.stop)
        return ns

    def test_new_domestic_snapshots_default_both_without_source_question(self):
        for category in (None, "Resale", "Primary", "Brokerage Request"):
            snapshot = requirement_snapshot({"interest_category": category, "buyer_budget": 100}, "EGP")
            self.assertEqual(snapshot["inventory_search_scope"], "Both")
        self.assertEqual(inventory_categories(None, "Primary", "Buy"), ["Primary"])
        self.assertEqual(requirement_snapshot({"interest_category": "Primary", "inventory_search_scope": "Primary"})["inventory_search_scope"], "Primary")
        self.assertEqual(requirement_snapshot({"interest_category": "Resale", "deal_type": "Rent"})["inventory_search_scope"], "Resale")

    def test_market_default_uses_manager_setting_and_preserves_explicit_scope(self):
        from types import SimpleNamespace
        ns = self.namespace(FakeDB())
        extract_functions(API, {"_default_buy_scope", "_apply_interest_payload"}, ns)
        with patch.dict(sys.modules, {"real_estate_crm_customs.market_policy": SimpleNamespace(market_rules=lambda: {"buy_scope": "Primary", "resale_rent": True})}):
            result = ns["_apply_interest_payload"](AttrDict(name="BUYER"), {"requested_unit": 1, "preferred_destination": "D", "buyer_budget": 100})
            self.assertEqual(result["interest_values"][0]["inventory_search_scope"], "Primary")
            result = ns["_apply_interest_payload"](AttrDict(name="BUYER"), {"requested_unit": 1, "preferred_destination": "D", "buyer_budget": 100, "inventory_search_scope": "Both"})
            self.assertEqual(result["interest_values"][0]["inventory_search_scope"], "Both")

    def test_pending_action_scope_uses_exact_transaction_or_rejects_ambiguity(self):
        rows = [AttrDict(name="BUY", unit="U", deal_type="Buy"), AttrDict(name="RENT", unit="U", deal_type="Rent")]
        ns = self.namespace()
        ns.update(_standalone_interests_available=lambda: True,
            _get_standalone_interests=lambda *args, **kwargs: rows,
            _get_standalone_interest=lambda lead, name: next(row for row in rows if row.name == name),
            _resolve_standalone_interest_names=lambda lead, names: names)
        hydrate = extract_functions(API, {"_hydrate_bundle_action_scope"}, ns)["_hydrate_bundle_action_scope"]
        result = hydrate(AttrDict(name="BUYER"), {"action_type": "Send Offer", "units": ["U"], "deal_type": "Rent"})
        self.assertEqual(result["interest_rows"], ["RENT"])
        with self.assertRaisesRegex(FrappeError, "exact Buy or Rent"):
            hydrate(AttrDict(name="BUYER"), {"action_type": "Send Offer", "units": ["U"]})

    def test_actual_candidate_sources_and_dedup_are_transaction_aware(self):
        db = FakeDB(units={"U": {"inventory_type": "Resale", "destination": "D"},
                           "P": {"inventory_type": "Primary", "destination": "D"}},
                    existing=[{"name": "RENT-ROW", "unit": "U", "deal_type": "Rent"}])
        ns = self.namespace(db)
        apply = extract_functions(API, {"_apply_interest_payload"}, ns)["_apply_interest_payload"]
        result = apply(AttrDict(name="BUYER"), {"units": ["U", "U", "P"], "preferred_destination": "D", "buyer_budget": 100})
        self.assertEqual(result["existing_interest_names"], [])
        self.assertEqual([(row["unit"], row["category"]) for row in result["interest_values"]], [("P", "Primary"), ("U", "Resale")])
        self.assertTrue(all(row["inventory_search_scope"] == "Both" for row in result["interest_values"]))
        self.assertEqual(db.last_interest_filters["is_active"], 1)
        self.assertIn("Closed Won", db.last_interest_filters["workflow_status"][1])
        db.existing = [{"name": "BUY-ROW", "unit": "U", "deal_type": ""}]
        result = apply(AttrDict(name="BUYER"), {"units": ["U"], "preferred_destination": "D", "buyer_budget": 100})
        self.assertEqual(result["existing_interest_names"], ["BUY-ROW"])

    def test_saved_request_matching_rejects_draft_amendment_and_preserves_legacy_scope(self):
        ns = self.namespace()
        extract_functions(API, {"_saved_request_matching_payload", "_lock_saved_request_matching_payload"}, ns)
        request = AttrDict(name="REQUEST", lead="BUYER", category="Primary", deal_type="Buy", requested_destination="D", requested_budget=100)
        lock = ns["_lock_saved_request_matching_payload"]
        result = lock(request, {"units": ["U"]})
        self.assertEqual(result["inventory_search_scope"], "Primary")
        self.assertEqual(result["preferred_destination"], "D")
        for change in ({"preferred_destination": "OTHER"}, {"inventory_search_scope": "Both"}, {"deal_type": "Rent"}, {"buyer_budget": 200}, {"place_choices": []}):
            with self.subTest(change=change), self.assertRaises(FrappeError):
                lock(request, {"units": ["U"], **change})
        request.inventory_search_scope = "Both"
        self.assertEqual(lock(request, {"inventory_search_scope": "Both"})["inventory_search_scope"], "Both")

    def test_daily_rate_is_not_a_confirmed_monthly_quote(self):
        ns = self.namespace()
        price = extract_functions(API, {"_effective_unit_price"}, ns)["_effective_unit_price"]
        self.assertEqual(price({"rental_daily_rate": 1000}, "Rent"), (None, None))
        self.assertEqual(price({"rental_monthly_rate": 25000, "rental_daily_rate": 1000}, "Rent"), (25000.0, "Monthly Rent"))

    def test_forward_selection_excludes_only_active_same_transaction(self):
        from test_buyer_preference_choices import FakeFrappe, Row, extract_api
        from types import SimpleNamespace
        fake = FakeFrappe()
        unit = Row(name="U", inventory_type="Resale", destination="Cairo", physical_unit_type="Apartment",
            unit_type="Apartment", unit_number="1", sku="U", project=None, developer=None, owner_lead=None,
            status="Available", listing_purpose="For Sale", total_selling_price=100,
            total_gross=100, price=None, rental_monthly_rate=None, rental_daily_rate=None)
        fake.units["U"] = unit
        binding = Row(unit="U", deal_type="Rent", workflow_status="Matched")
        ns = {"frappe": fake, "_": str, "is_property_requirement": lambda *_: True,
            "_get_lead_doc": lambda _: Row(name="BUYER"), "_validate_buyer_lead": lambda _: None,
            "_resolve_destination_alias": lambda destination, location: destination,
            "_inventory_categories": inventory_categories, "listing_purposes_for_deal": lambda _: ["For Sale"],
            "RequirementError": ValueError, "_standalone_interests_available": lambda: True,
            "_get_standalone_interests": lambda *args, **kwargs: [binding],
            "_site_currency": lambda: "EGP", "_to_int": lambda value: int(value or 0)}
        readiness = SimpleNamespace(unit_is_inventory_ready=lambda unit, deal_type=None: True)
        with patch.dict(sys.modules, {"frappe": fake, "real_estate_crm_customs.inventory_readiness": readiness}):
            extract_api({"get_available_units_for_selection", "_effective_unit_price"}, ns)
            select = ns["get_available_units_for_selection"]
            self.assertEqual(len(select(lead="BUYER", inventory_search_scope="Both", deal_type="Buy")), 1)
            binding.deal_type = "Buy"
            self.assertEqual(select(lead="BUYER", inventory_search_scope="Both", deal_type="Buy"), [])
            binding.workflow_status = "Rejected"
            self.assertEqual(len(select(lead="BUYER", inventory_search_scope="Both", deal_type="Buy")), 1)

    def test_both_uses_general_form_policy_not_candidate_source(self):
        from real_estate_crm_customs.interest_form_policy import schema_arguments
        self.assertEqual(schema_arguments({"category": "Primary", "inventory_search_scope": "Both"})["inventory_type"], "")
        self.assertEqual(schema_arguments({"category": "Resale"})["inventory_type"], "")
        self.assertEqual(schema_arguments({"name": "OLD", "category": "Resale"})["inventory_type"], "Resale")

    def test_fulfillment_is_explicit_and_defaults_to_continuing_search(self):
        tree = ast.parse(API.read_text())
        submit = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "submit_lead_action_bundle")
        guard = next(node for node in ast.walk(submit) if isinstance(node, ast.If) and "fulfill_request" in ast.unparse(node.test))
        self.assertFalse(eval(compile(ast.Expression(guard.test), "fulfillment", "eval"), {"matching_request": True, "interest_data": {}, "_to_int": lambda value: int(value or 0)}))
        self.assertTrue(eval(compile(ast.Expression(guard.test), "fulfillment", "eval"), {"matching_request": True, "interest_data": {"fulfill_request": 1}, "_to_int": lambda value: int(value or 0)}))


class ReverseActiveIdentityTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.addCleanup(self.h.close)
        self.h.buyer()

    def test_history_and_other_transaction_do_not_suppress_new_candidate(self):
        unit, request = self.h.unit(), self.h.request(inventory_search_scope="Both")
        binding = self.h.add("Lead Interest", "OLD", lead="BUYER", unit=unit.name, record_type="Inventory Unit", deal_type="Buy", is_active=0, workflow_status="Rejected")
        self.assertIsNotNone(self.h.module._evaluate(request, unit))
        binding.update(is_active=1, workflow_status="Matched", deal_type="Rent")
        self.assertIsNotNone(self.h.module._evaluate(request, unit))
        binding.deal_type = "Buy"
        self.assertIsNone(self.h.module._evaluate(request, unit))
        binding.update(is_active=0, workflow_status="Closed Won")
        self.assertIsNotNone(self.h.module._evaluate(request, unit))

    def test_both_accepts_resale_but_legacy_primary_remains_restricted(self):
        unit = self.h.unit(inventory_type="Resale")
        request = self.h.request(inventory_search_scope="Both")
        self.assertIsNotNone(self.h.module._evaluate(request, unit))
        request.inventory_search_scope = None
        self.assertIsNone(self.h.module._evaluate(request, unit))


if __name__ == "__main__":
    unittest.main()
