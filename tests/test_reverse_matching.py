"""Reverse suggestion tests with a transaction/permission-aware Frappe double."""
import ast
import copy
import datetime as dt
from difflib import SequenceMatcher
import importlib.util
import json
from pathlib import Path
import re
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "real_estate_crm_customs"
MODULE = APP / "reverse_matching.py"


class Row(dict):
    def __getattr__(self, name):
        return self.get(name)

    def __setattr__(self, name, value):
        self[name] = value


class FakeDoc(Row):
    def as_dict(self):
        return dict(self)

    def insert(self, **kwargs):
        name = self.get("name") or self.get("pair_key")
        self.name = name
        table = self._frappe.tables.setdefault(self.doctype, {})
        if name in table:
            raise self._frappe.DuplicateEntryError(name)
        self.setdefault("dismissed", 0)
        table[name] = self
        return self

    def save(self, **kwargs):
        self._frappe.writes.append((self.doctype, self.name))
        self._frappe.tables[self.doctype][self.name] = self
        return self

    def reload(self):
        return self

    def get_doc_before_save(self):
        return self.get("_previous")


class FakeDB:
    def __init__(self, frappe):
        self.f = frappe
        self.locks = []

    @staticmethod
    def matches(doc, filters):
        for key, expected in filters.items():
            actual = doc.get(key)
            if isinstance(expected, (list, tuple)):
                op, value = expected
                if op == ">" and not (actual is not None and actual > value):
                    return False
                if op == "in" and actual not in value:
                    return False
                if op == "not in" and actual in value:
                    return False
            elif actual != expected:
                return False
        return True

    def exists(self, doctype, filters):
        if doctype == "DocType":
            return filters in self.f.tables
        table = self.f.tables.get(doctype, {})
        if isinstance(filters, str):
            return filters if filters in table else None
        return next((name for name, doc in table.items() if self.matches(doc, filters)), None)

    def get_value(self, doctype, filters, fields=None, as_dict=False):
        name = self.exists(doctype, filters)
        if not name:
            return None
        row = self.f.tables[doctype][name]
        if isinstance(fields, (list, tuple)):
            return Row({key: row.get(key) for key in fields}) if as_dict else tuple(row.get(key) for key in fields)
        return row.get(fields)

    def set_value(self, doctype, filters, values, update_modified=False):
        if isinstance(filters, str):
            filters = {"name": filters}
        for doc in self.f.tables.get(doctype, {}).values():
            if self.matches(doc, filters):
                doc.update(values)
                self.f.writes.append((doctype, doc.name))

    def sql(self, sql, values=None, **kwargs):
        match = re.search(r"FROM `tab([^`]+)`", sql, re.I)
        if match:
            self.locks.append((match[1], values[0]))
            return [(values[0],)] if self.exists(match[1], values[0]) else []
        return []

    def savepoint(self, name):
        pass

    def add_index(self, doctype, fields, index_name=None):
        pass

    def rollback(self, **kwargs):
        pass


class Harness:
    def __init__(self):
        self.f = types.ModuleType("frappe")
        f = self.f
        f.tables = {name: {} for name in ("Real Estate Unit", "Lead Interest", "CRM Lead", "Real Estate Match Suggestion", "Real Estate Matching State", "File", "Real Estate Destination", "Real Estate Project")}
        f.writes, f.queued, f.pages = [], [], []
        f.flags = Row()
        f.session = Row(user="agent@example.test")
        f._dict = Row
        f.DuplicateEntryError = type("DuplicateEntryError", (Exception,), {})
        f.PermissionError = type("PermissionError", (Exception,), {})
        f.ValidationError = type("ValidationError", (Exception,), {})
        f._ = lambda text: text
        f.whitelist = lambda: lambda fn: fn
        f.db = FakeDB(f)
        f.get_doc = self.get_doc
        f.get_all = self.get_all
        f.enqueue = lambda method, **kw: f.queued.append((method, kw))
        f.denied = set()
        f.has_permission = lambda doctype, ptype=None, doc=None, user=None: (doctype, doc.name if hasattr(doc, "name") else doc) not in f.denied
        f.throw = lambda text, exc=Exception: self.throw(text, exc)
        utilities = types.ModuleType("frappe.utils")
        utilities.now_datetime = lambda: dt.datetime(2026, 12, 10, 16, 0)
        api = types.ModuleType("real_estate_crm_customs.api")
        api._site_currency = lambda: "EGP"
        readiness = types.ModuleType("real_estate_crm_customs.inventory_readiness")
        readiness.unit_is_inventory_ready = lambda unit, deal_type=None: bool(unit.get("ready", True) and unit.get("status") == "Available")
        self.policy = types.ModuleType("real_estate_crm_customs.preference_policy")
        self.policy.choices = lambda requirement, dim: requirement.get(dim + "_choices") or ([{"destination": requirement.get("requested_destination")}] if dim == "place" and requirement.get("requested_destination") else [])
        self.policy.evaluate_candidate = lambda req, unit, strict=False: {"eligible": req.get("requested_destination") == unit.get("destination"), "reasons": [], "gaps": [], "hard_gaps": []}
        self.policy.score_candidate = lambda req, unit: (unit.get("test_score", 90), "Excellent", ["Destination matches"], [])
        dbquery = types.ModuleType("frappe.model.db_query")
        class DatabaseQuery:
            def __init__(self, doctype):
                self.doctype = doctype
            def execute(self, **kwargs):
                return f"SELECT name FROM `tab{self.doctype}` WHERE owner='authorized'"
        dbquery.DatabaseQuery = DatabaseQuery
        market = types.ModuleType("real_estate_crm_customs.market_policy")
        market.market_rules = lambda: {"buy_scope": "Both", "resale_rent": True}
        self.modules = {"frappe": f, "frappe.utils": utilities, "frappe.model.db_query": dbquery,
                        "real_estate_crm_customs.market_policy": market,
                        "real_estate_crm_customs.api": api,
                        "real_estate_crm_customs.inventory_readiness": readiness,
                        "real_estate_crm_customs.preference_policy": self.policy}
        self.patcher = patch.dict(sys.modules, self.modules)
        self.patcher.start()
        spec = importlib.util.spec_from_file_location("reverse_matching_under_test", MODULE)
        self.module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.module)
        self.module.initialize_matching()

    @staticmethod
    def throw(text, exc):
        raise exc(text)

    def close(self):
        self.patcher.stop()

    def get_doc(self, doctype, name=None):
        if isinstance(doctype, dict):
            doc = FakeDoc(doctype)
            object.__setattr__(doc, "_frappe", self.f)
            return doc
        return self.f.tables[doctype][name]

    def add(self, doctype, name, **values):
        return self.get_doc(dict(values, doctype=doctype, name=name)).insert()

    def get_all(self, doctype, filters=None, fields=None, order_by=None, limit_page_length=100):
        self.f.pages.append((doctype, copy.deepcopy(filters), limit_page_length))
        docs = sorted(self.f.tables.get(doctype, {}).values(), key=lambda row: row.name)
        return [Row({field: doc.get(field) for field in fields}) for doc in docs
                if self.f.db.matches(doc, filters or {})][:limit_page_length]

    def buyer(self, name="BUYER"):
        return self.add("CRM Lead", name, party_type="Buyer", interest_status="Interested")

    def unit(self, name="UNIT", **values):
        return self.add("Real Estate Unit", name, **dict({"unit_number": name, "status": "Available", "ready": True,
            "destination": "Cairo", "inventory_type": "Primary", "listing_purpose": "For Sale",
            "creation": "2026-12-10 16:01:00", "modified": "2026-12-10 16:01:00"}, **values))

    def request(self, name="REQUEST", lead="BUYER", **values):
        return self.add("Lead Interest", name, **dict({"lead": lead, "record_type": "Request", "category": "Primary",
            "deal_type": "Buy", "request_status": "Open", "workflow_status": "Requested", "is_active": 1,
            "requested_destination": "Cairo"}, **values))

    def drain(self, limit=100):
        for _ in range(limit):
            if not self.f.queued:
                return
            name, kwargs = self.f.queued.pop(0)
            kwargs.pop("queue", None)
            self.assert_after_commit(kwargs.pop("enqueue_after_commit"))
            getattr(self.module, name.rsplit(".", 1)[-1])(**kwargs)
        raise AssertionError("unbounded queue loop")

    @staticmethod
    def assert_after_commit(value):
        assert value is True


class ReverseMatchingBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.m, self.f = self.h.module, self.h.f
        self.h.buyer()

    def tearDown(self):
        self.h.close()

    def test_install_and_migrate_only_create_boundary_and_are_idempotent(self):
        self.h.unit(creation="2026-01-01", modified="2026-01-01")
        self.h.request()
        self.m.initialize_matching()
        self.assertFalse(self.f.queued)
        self.m.repair_suggestions()
        self.h.drain()
        self.assertFalse(self.f.tables[self.m.SUGGESTION])
        self.assertEqual(len(self.f.tables[self.m.STATE]), 2)

    def test_after_commit_events_are_rollback_safe_and_deduplicated(self):
        unit = self.h.unit()
        self.h.request()
        self.m.on_unit_change(unit, "after_insert")
        self.m.on_unit_change(unit, "on_update")
        self.assertEqual(len(self.f.queued), 1)
        self.assertTrue(self.f.queued[0][1]["enqueue_after_commit"])
        self.assertFalse(self.f.tables[self.m.SUGGESTION])
        self.h.drain()
        self.assertEqual(len(self.f.tables[self.m.SUGGESTION]), 1)

    def test_only_explicit_empty_land_changes_the_existing_signature(self):
        unit = self.h.unit()
        legacy = self.m._fingerprint(unit)
        unit.is_empty_land = "0"
        unit.building_design = "/private/files/design.pdf"
        self.assertEqual(self.m._fingerprint(unit), legacy)
        unit.is_empty_land = 1
        self.assertNotEqual(self.m._fingerprint(unit), legacy)
        unit.is_empty_land = 0
        self.assertEqual(self.m._fingerprint(unit), legacy)

    def test_later_migration_does_not_activate_historical_fingerprint_changes(self):
        unit = self.h.unit(creation="2026-01-01", modified="2026-01-01")
        self.h.request()
        self.m.repair_suggestions()
        self.h.drain()
        unit.total_selling_price = 100  # additive migration/financial repair
        with patch.object(self.m, "now_datetime", return_value=dt.datetime(2026, 12, 11)):
            self.m.initialize_matching()
        self.m.repair_suggestions()
        self.h.drain()
        self.assertFalse(self.f.tables[self.m.SUGGESTION])
        unit.total_selling_price = 200  # later deliberate/direct matching edit
        self.m.repair_suggestions()
        self.h.drain()
        self.assertEqual(len(self.m.get_suggestions("BUYER")), 1)

    def test_repeated_workers_use_same_pair_without_interest_or_lead_writes(self):
        unit, request = self.h.unit(), self.h.request()
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        self.assertEqual(list(self.f.tables[self.m.SUGGESTION]), [self.m.pair_key(request.name, unit.name)])
        self.assertTrue(all(dt not in ("Lead Interest", "CRM Lead", "Real Estate Unit") for dt, _ in self.f.writes))
        self.assertEqual(self.f.db.locks[0], (self.m.UNIT, unit.name))

    def test_cursor_considers_more_than_500_requests(self):
        self.h.unit()
        for index in range(607):
            self.h.request(f"REQUEST-{index:04}")
        self.m.process_unit("UNIT", activate=True)
        self.h.drain()
        self.assertEqual(len(self.f.tables[self.m.SUGGESTION]), 607)
        pages = [filters for dt, filters, _ in self.f.pages if dt == self.m.INTEREST]
        self.assertTrue(any(filters.get("name") == [">", "REQUEST-0499"] for filters in pages))

    def test_unpriced_new_unit_is_covered_then_direct_database_ready_is_repaired(self):
        unit = self.h.unit(ready=False)
        self.h.request()
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        self.assertFalse(self.f.tables[self.m.SUGGESTION])
        unit.ready = True  # no save / no modified bump / no document hook
        self.m.repair_suggestions()
        self.h.drain()
        self.assertEqual(len(self.m.get_suggestions("BUYER")), 1)

    def test_direct_closed_request_and_time_file_expiry_hidden_on_read_then_repaired(self):
        unit, request = self.h.unit(), self.h.request()
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        unit.ready = False  # expired grace / missing File with no Unit mutation
        self.assertEqual(self.m.get_suggestions("BUYER"), [])
        self.assertEqual(self.m.count_suggestions(lead="BUYER"), 0)
        self.m.repair_suggestions()
        self.h.drain()
        suggestion = next(iter(self.f.tables[self.m.SUGGESTION].values()))
        self.assertEqual(suggestion.is_active, 0)
        unit.ready = True
        self.m.repair_suggestions()
        self.h.drain()
        self.assertEqual(len(self.m.get_suggestions("BUYER")), 1)
        request.workflow_status = "Fulfilled"
        self.assertEqual(self.m.get_suggestions("BUYER"), [])
        self.m.repair_suggestions()
        self.h.drain()
        self.assertEqual(suggestion.is_active, 0)

    def test_all_lifecycle_and_transaction_hard_gates(self):
        unit, request = self.h.unit(), self.h.request()
        cases = [(request, "is_active", 0), (request, "workflow_status", "Matched"),
            (request, "request_status", "Cancelled"), (request, "replacement_interest", "OTHER"),
            (request, "category", "Outsource"), (request, "deal_type", "Rent"),
            (request, "requested_destination", None), (unit, "inventory_type", "International"),
            (unit, "listing_purpose", "For Rent"), (unit, "status", "Reserved"),
            (self.f.tables["CRM Lead"]["BUYER"], "interest_status", "Not Interested")]
        for doc, key, value in cases:
            with self.subTest(key=key, value=value):
                before = doc.get(key)
                doc[key] = value
                self.assertIsNone(self.m._evaluate(request, unit))
                doc[key] = before

    def test_good_is_65_not_unscored_and_policy_is_the_only_score(self):
        unit, request = self.h.unit(), self.h.request()
        for score in (None, 0, 64, float("nan")):
            unit.test_score = score
            self.assertIsNone(self.m._evaluate(request, unit))
        unit.test_score = 65
        self.assertEqual(self.m._evaluate(request, unit)["score"], 65)
        self.h.policy.score_candidate = lambda req, unit: (None, "Unscored", [], [])
        self.assertIsNone(self.m._evaluate(request, unit))

    def test_rent_uses_resale_monthly_amount_and_exact_purpose(self):
        unit = self.h.unit(inventory_type="Resale", listing_purpose="For Rent", rental_daily_rate=1000)
        request = self.h.request(category="Resale", deal_type="Rent")
        self.assertIsNone(self.m._evaluate(request, unit))
        unit.rental_monthly_rate = 20000
        self.assertEqual(self.m._evaluate(request, unit)["deal_type"], "Rent")
        unit.inventory_type = "Primary"
        self.assertIsNone(self.m._evaluate(request, unit))

    def test_already_linked_same_buyer_and_deal_is_excluded(self):
        unit, request = self.h.unit(), self.h.request()
        self.h.add("Lead Interest", "LINKED", lead="BUYER", record_type="Inventory Unit", unit=unit.name, deal_type="Buy", is_active=1, workflow_status="Matched")
        self.assertIsNone(self.m._evaluate(request, unit))

    def test_permissions_filter_list_count_and_generic_document_access_on_all_sides(self):
        unit = self.h.unit(owner_lead="OWNER")
        self.h.add("CRM Lead", "OWNER", party_type="Owner")
        self.h.request()
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        suggestion = next(iter(self.f.tables[self.m.SUGGESTION].values()))
        for doctype, name in (("CRM Lead", "OWNER"), ("Lead Interest", "REQUEST"), ("Real Estate Unit", "UNIT")):
            with self.subTest(doctype=doctype):
                self.f.denied.add((doctype, name))
                self.assertEqual(self.m.get_suggestions("BUYER"), [])
                self.assertEqual(self.m.count_suggestions(lead="BUYER"), 0)
                self.assertFalse(self.m.has_suggestion_permission(suggestion))
                self.f.denied.clear()
        self.assertEqual(len(self.m.get_suggestions("BUYER")), 1)
        query = self.m.suggestion_query_conditions()
        for doctype in ("CRM Lead", "Lead Interest", "Real Estate Unit"):
            self.assertIn(f"FROM `tab{doctype}` WHERE owner='authorized'", query)
        self.assertNotIn("LIMIT", query)
        self.assertIn("owner_lead IN", query)
        self.assertFalse(self.m.has_suggestion_permission(suggestion, permission_type="write"))

    def test_request_scope_cannot_cross_buyers_or_guest_and_dismissal_is_pair_only(self):
        unit = self.h.unit()
        self.h.request()
        self.h.buyer("OTHER")
        self.h.request("OTHER-REQUEST", lead="OTHER")
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        with self.assertRaises(self.f.PermissionError):
            self.m.get_suggestions("BUYER", "OTHER-REQUEST")
        suggestion = self.m.get_suggestions("BUYER")[0]
        self.m.dismiss_suggestion(suggestion["name"])
        self.assertEqual(self.m.get_suggestions("BUYER"), [])
        self.assertEqual(len(self.m.get_suggestions("OTHER")), 1)
        self.m.process_unit(unit.name, activate=True)
        self.h.drain()
        self.assertEqual(self.m.get_suggestions("BUYER"), [])
        self.f.session.user = "Guest"
        with self.assertRaises(self.f.PermissionError):
            self.m.get_suggestions("BUYER")
        self.assertEqual(self.m.suggestion_query_conditions(), "1=0")

    def test_maintenance_skips_events_and_scheduler(self):
        unit = self.h.unit()
        self.h.request()
        self.f.flags.in_migrate = True
        self.m.on_unit_change(unit, "after_insert")
        self.m.repair_suggestions()
        self.assertFalse(self.f.queued)
        self.assertFalse(self.f.tables[self.m.SUGGESTION])

    def test_unchanged_projection_does_not_activate_history(self):
        unit = self.h.unit(creation="2026-01-01")
        unit._previous = Row(unit)
        unit.modified = "2026-12-10 16:05:00"
        unit.active_buyer_interest_count = 40
        self.m.on_unit_change(unit, "on_update")
        self.assertFalse(self.f.queued)

    def test_failed_page_can_retry_without_duplicate_and_durable_cursor_not_advanced(self):
        unit = self.h.unit()
        self.h.request()
        self.m.process_unit(unit.name, activate=True)  # suggestion cleanup checkpoint
        original = self.m._refresh_pair
        with patch.object(self.m, "_refresh_pair", side_effect=RuntimeError("temporary worker failure")):
            with self.assertRaises(RuntimeError):
                self.m.process_unit(unit.name)
        state = self.f.tables[self.m.STATE][self.m._state_name(unit.name)]
        self.assertFalse(state.request_cursor)
        self.m._refresh_pair = original
        self.m.process_unit(unit.name)
        self.h.drain()
        self.assertEqual(len(self.f.tables[self.m.SUGGESTION]), 1)


class SharedPolicyIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.h = Harness()
        self.m, self.f = self.h.module, self.h.f
        self.h.buyer()
        # Load the real linked-choice policy and forward scorer, not a parallel
        # scoring formula. AST extraction only avoids Frappe's import surface.
        spec = importlib.util.spec_from_file_location("actual_preference_policy", APP / "preference_policy.py")
        self.policy = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.policy)
        sys.modules["real_estate_crm_customs.preference_policy"] = self.policy
        api = sys.modules["real_estate_crm_customs.api"]
        names = {"_normalize_match_text", "_text_match_ratio", "_score_property_match",
                 "_unit_compound_for_profile", "_effective_unit_price"}
        tree = ast.parse((APP / "api.py").read_text())
        nodes = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
        namespace = {"frappe": self.f, "_": lambda text: text, "SequenceMatcher": SequenceMatcher}
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(APP / "api.py"), "exec"), namespace)
        for name in names:
            setattr(api, name, namespace[name])

    def tearDown(self):
        self.h.close()

    def test_foreign_currency_and_unknown_finance_never_earn_affordability_points(self):
        unit = self.h.unit(total_selling_price=100, physical_unit_type="Apartment", unit_category="Residential")
        request = self.h.request(requested_budget=200, requested_budget_set=1, budget_currency="USD")
        self.assertIsNone(self.m._evaluate(request, unit))  # location 30 / total 60 = 50
        request.requested_unit_type = "Apartment"
        verdict = self.m._evaluate(request, unit)  # 52/82 = 63: still below Good
        self.assertIsNone(verdict)
        request.budget_currency = "EGP"
        request.requested_down_payment_budget = 20
        request.requested_down_payment_budget_set = 1
        request.requested_monthly_installment_budget = 10
        request.requested_monthly_installment_budget_set = 1
        verdict = self.m._evaluate(request, unit)
        self.assertIsNotNone(verdict)
        self.assertTrue(any("financing unknown" in gap for gap in verdict["gaps"]))
        self.assertFalse(any("Down payment" in reason or "Monthly installment" in reason for reason in verdict["reasons"]))

    def test_linked_alternatives_phase_scope_beds_and_nanny_are_real_hard_gates(self):
        self.h.add("Real Estate Project", "Phase A", parent_compound="Compound A")
        unit = self.h.unit(project="Phase A", master_compound="Compound A", developer="Dev A",
                           physical_unit_type="Apartment", unit_category="Residential", bedrooms=3,
                           room_counts_confirmed=1, has_nanny_room=1)
        request = self.h.request(requested_destination=None, preference_choices_version=1,
            type_choices=[{"unit_category": "Residential", "unit_type": "Apartment"}],
            place_choices=[{"destination": "Cairo", "developer": "Dev A", "project": "Compound A"},
                           {"destination": "Coast", "developer": "Dev B", "project": "Compound B"}],
            requested_min_beds=3, requested_min_beds_set=1, requested_nanny="Required")
        self.assertIsNotNone(self.m._evaluate(request, unit))
        request.place_choices[0]["project"] = "Sibling Phase"
        self.assertIsNone(self.m._evaluate(request, unit))
        request.place_choices[0]["project"] = "Compound A"
        unit.bedrooms = None
        self.assertIsNone(self.m._evaluate(request, unit))
        unit.bedrooms = 3
        unit.has_nanny_room = None
        self.assertIsNone(self.m._evaluate(request, unit))
        unit.has_nanny_room = 1
        unit.destination = "Coast"  # Dev A cannot leak into Dev B's branch
        self.assertIsNone(self.m._evaluate(request, unit))

    def test_international_country_requires_exact_verified_destination_country(self):
        destination = self.h.add("Real Estate Destination", "Cairo", country="AE")
        unit = self.h.unit(inventory_type="International")
        request = self.h.request(category="International", record_type="International",
                                 international_type="Real Estate", international_country="AE")
        self.assertIsNotNone(self.m._evaluate(request, unit))
        for country in (None, "EG"):
            destination.country = country
            self.assertIsNone(self.m._evaluate(request, unit))
        destination.country = "AE"
        request.international_type = "Stocks"
        self.assertIsNone(self.m._evaluate(request, unit))


class ReverseMatchingSchemaTests(unittest.TestCase):
    def test_unique_deterministic_pair_and_service_owned_schema(self):
        path = APP / "real_estate_crm_customs/doctype/real_estate_match_suggestion"
        schema = json.loads((path / "real_estate_match_suggestion.json").read_text())
        fields = {row["fieldname"]: row for row in schema["fields"]}
        self.assertTrue(fields["pair_key"]["unique"])
        self.assertEqual(schema["autoname"], "field:pair_key")
        self.assertEqual(schema["allow_import"], 0)
        self.assertTrue(all(not row.get("write") and not row.get("create") for row in schema["permissions"]))
        source = (path / "real_estate_match_suggestion.py").read_text()
        self.assertIn("suggestion_write_allowed()", source)
        self.assertNotIn("self.flags", source)

    def test_all_events_and_bounded_scheduler_are_registered(self):
        hooks = (APP / "hooks.py").read_text()
        for text in ("reverse_matching.on_unit_change", "reverse_matching.on_interest_change", "reverse_matching.on_lead_change", "reverse_matching.on_file_change", "reverse_matching.repair_suggestions", "reverse_matching.suggestion_query_conditions", "reverse_matching.has_suggestion_permission", "CRM Lead-investor"):
            self.assertIn(text, hooks)
        self.assertIn('"on_change"', hooks)
        self.assertIn('"*/5 * * * *"', hooks)
        source = MODULE.read_text()
        self.assertIn("enqueue_after_commit=True", source)
        self.assertNotIn("get_available_units_for_selection", source)
        self.assertNotIn("frappe.db.commit", source)


if __name__ == "__main__":
    unittest.main()
