"""Focused listing policy tests; no Frappe installation or bench required."""

from copy import deepcopy
from datetime import date
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import types
import unittest
from unittest.mock import patch

from real_estate_crm_customs import listing_policy as policy

APP = Path(__file__).resolve().parents[1] / "real_estate_crm_customs"


def extra_rule(key="energy_certificate", **changes):
    return dict(key=key, label="Energy Certificate", trigger="always", exclude_empty_land=False,
                exclude_types=[], severity="required", **changes)


class PolicyTests(unittest.TestCase):
    def setUp(self):
        self.default = policy.get_policy({})
        self.queries = []
        self.fake = types.ModuleType("frappe")
        self.fake.ValidationError = type("ValidationError", (ValueError,), {})
        self.fake.get_list = self.query
        self.fake.get_all = lambda *args, **kwargs: self.fail("Never bypass Unit Type permissions.")

    def query(self, doctype, filters, pluck=None, **kwargs):
        self.queries.append((doctype, filters, pluck, kwargs))
        return [name for name in filters["name"][1] if name not in ("Denied", "Missing")]

    def normalize(self, value):
        with patch.dict(sys.modules, {"frappe": self.fake}):
            return policy.normalize_policy(value)

    def invalid(self, value, message):
        with patch.dict(sys.modules, {"frappe": self.fake}), self.assertRaisesRegex(self.fake.ValidationError, message):
            policy.normalize_policy(value)

    def test_portable_defaults_are_the_only_business_defaults(self):
        self.assertEqual(self.default, json.loads(policy.DEFAULT_POLICY_PATH.read_text()))
        self.assertEqual(set(self.default), {"precedence", "rtm_statuses", "pending_statuses", "documents"})
        self.assertEqual({row["key"] for row in self.default["documents"]}, policy.BUILTIN_KEYS)
        self.assertEqual(self.normalize(json.dumps(self.default)), self.default)
        self.assertFalse(self.queries)

    def test_default_json_cached_once_and_returns_fresh_copies(self):
        policy._default_policy.cache_clear()
        with patch.object(Path, "read_text", autospec=True, return_value=json.dumps(self.default)) as read:
            first = policy.get_policy({})
            first["documents"][0]["label"] = "Mutated"
            first["documents"][0]["exclude_types"].append("Mutated")
            second = policy.get_policy({})
        self.assertEqual(read.call_count, 1)
        self.assertEqual(second, self.default)

    def test_get_policy_accepts_doc_long_text_and_dict_without_permissions(self):
        configured = deepcopy(self.default)
        configured["precedence"] = "both"
        configured["documents"][0]["exclude_types"] = ["Denied"]
        for settings in ({"listing_policy": configured}, {"listing_policy": json.dumps(configured)},
                         types.SimpleNamespace(listing_policy=json.dumps(configured))):
            with patch.dict(sys.modules, {"frappe": self.fake}):
                self.assertEqual(policy.get_policy(settings), configured)
        self.assertFalse(self.queries)

    def test_unknown_settings_and_invalid_runtime_policy_fall_back(self):
        for settings in (None, {}, object(), "old settings", {"listing_policy": "[invalid"},
                         {"listing_policy": {}}, {"listing_policy": []}, {"listing_policy": "null"}):
            with self.subTest(settings=settings):
                self.assertEqual(policy.get_policy(settings), self.default)
        configured = deepcopy(self.default)
        configured["documents"][0]["label"] = "Site layout"
        self.fake.get_cached_doc = lambda *args: types.SimpleNamespace(listing_policy=json.dumps(configured))
        with patch.dict(sys.modules, {"frappe": self.fake}):
            self.assertEqual(policy.get_policy(), configured)
        def missing(*args):
            raise RuntimeError("Settings not installed yet")
        self.fake.get_cached_doc = missing
        with patch.dict(sys.modules, {"frappe": self.fake}):
            self.assertEqual(policy.get_policy(), self.default)

    def test_pure_import_get_policy_and_evaluate_without_frappe(self):
        script = """
import sys
sys.modules['frappe'] = None
from real_estate_crm_customs.listing_policy import get_policy, applicable_documents
p = get_policy()
assert [r['key'] for r in applicable_documents({'delivery_date':'2028-06'}, p,
    today='2028-05-01', handover_mode='Confirmed', confirmed_empty=False)] == ['unit_layout','building_design']
"""
        result = subprocess.run([sys.executable, "-c", script], cwd=APP.parent, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_builtins_can_be_renamed_disabled_excluded_or_warning(self):
        for rule in self.default["documents"]:
            rule.update(label="Optional " + rule["key"], trigger="never", exclude_empty_land=True,
                        exclude_types=["Apartment"], severity="warning")
        result = self.normalize(self.default)
        self.assertEqual(result, self.default)
        self.assertEqual(len(self.queries), 1)
        self.default["documents"].pop()
        self.invalid(self.default, "built-ins")

    def test_all_four_builtins_still_required_when_replaced_by_custom(self):
        self.default["documents"][-1] = extra_rule()
        self.invalid(self.default, "building_design")

    def test_permissioned_exclusions_are_checked_once_for_all_rows(self):
        self.default["documents"][0]["exclude_types"] = ["Villa", "Apartment"]
        self.default["documents"][1]["exclude_types"] = ["Villa"]
        self.normalize(self.default)
        self.assertEqual(self.queries, [("Real Estate Unit Type", {"name": ["in", ["Apartment", "Villa"]]}, "name", {"limit_page_length": 0})])
        for name in ("Denied", "Missing"):
            self.default["documents"][0]["exclude_types"] = [name]
            self.invalid(self.default, "missing or inaccessible")
        self.fake.get_list = lambda *args, **kwargs: (_ for _ in ()).throw(PermissionError("denied"))
        self.invalid(self.default, "read permissions")

    def test_exact_wire_keys_no_scripts_or_partial_rules(self):
        for values in ([], None, 1, "not json", '{"precedence":"rtm","precedence":"both"}',
                       dict(self.default, script="eval(1)"), {k: v for k, v in self.default.items() if k != "precedence"}):
            self.invalid(values, "Listing document policy")
        for change in ({"code": "exec()"}, {"trigger": "remaining > 0"}, {"severity": "optional"},
                       {"exclude_empty_land": 1}, {"exclude_empty_land": "true"}):
            values = deepcopy(self.default)
            values["documents"][0].update(change)
            self.invalid(values, "Listing document policy")

    def test_slug_reserved_and_malicious_custom_keys(self):
        for key in ("constructor", "prototype", "__proto__", "owner_documents", "listing_agreement_file", "file",
                    "ownership_proof", "unit_layout.photo", "bad-key", "Upper", " key", "1doc", "x" * 61,
                    "a/b", "<script>", "eval", "exec", "javascript:alert", None, [], {}):
            values = deepcopy(self.default)
            values["documents"].append(extra_rule())
            values["documents"][-1]["key"] = key
            with self.subTest(key=key):
                self.invalid(values, "safe lowercase slug")
        values = deepcopy(self.default)
        values["documents"].append(extra_rule())
        self.assertEqual(self.normalize(values), values)

    def test_unique_keys_labels_and_plain_text(self):
        values = deepcopy(self.default)
        values["documents"].append(deepcopy(values["documents"][0]))
        self.invalid(values, "key .* repeated")
        for label in ("payment sheet", " Payment Sheet ", "<b>Certificate</b>", "${unit}", "Bad\nLabel", "\u202eHidden", "x" * 101, ""):
            values = deepcopy(self.default)
            values["documents"].append(extra_rule())
            values["documents"][-1]["label"] = label
            self.invalid(values, "label|Label")
        values = deepcopy(self.default)
        values["documents"][0]["label"] = "  Floor plan  "
        self.assertEqual(self.normalize(values)["documents"][0]["label"], "Floor plan")

    def test_bounded_arrays_and_json_size(self):
        values = deepcopy(self.default)
        values["documents"] += [dict(extra_rule(), key=f"doc_{n}", label=f"Document {n}") for n in range(47)]
        self.invalid(values, "at most 50")
        values = deepcopy(self.default)
        values["documents"][0]["exclude_types"] = [f"Type {n}" for n in range(101)]
        self.invalid(values, "at most 100")
        values["documents"][0]["exclude_types"] = ["Type", "Type"]
        self.invalid(values, "repeat a Unit Type")
        values["documents"][0]["exclude_types"] = [123]
        self.invalid(values, "Unit Type")
        self.invalid(" " * (policy.MAX_JSON_BYTES + 1), "must not exceed")

    def test_status_vocabulary_uniqueness_precedence_and_disabling_groups(self):
        for field, value in (("rtm_statuses", ["RTM"]), ("pending_statuses", ["Sold"]),
                             ("rtm_statuses", ["Ready to Move", "Ready to Move"]),
                             ("pending_statuses", [True]), ("precedence", "latest"), ("rtm_statuses", "Ready to Move")):
            self.invalid(dict(self.default, **{field: value}), "Listing document policy")
        self.default.update(rtm_statuses=[], pending_statuses=[])
        self.assertEqual(self.normalize(self.default), self.default)


class ApplicabilityTests(unittest.TestCase):
    def setUp(self):
        self.policy = policy.get_policy({})

    def applicable(self, unit, **kwargs):
        return policy.applicable_documents(unit, self.policy, today=kwargs.get("today", "2028-06-15"),
            handover_mode=kwargs.get("mode", "Confirmed"), confirmed_empty=kwargs.get("empty", False))

    def keys(self, unit, **kwargs):
        return {row["key"] for row in self.applicable(unit, **kwargs)}

    def test_default_rules_accumulate_with_confirmed_empty_exception(self):
        unit = {"delivery_date": "2028-07", "remaining": 5}
        self.assertEqual(self.keys(unit), {"unit_layout", "payment_sheet", "building_design"})
        self.assertEqual(self.keys(unit, empty=True), {"payment_sheet", "building_design"})
        unit["handover_confirmed"] = 1
        self.assertEqual(self.keys(unit, empty=True), {"payment_sheet", "unit_photo"})
        # A claimed flag/type name is not independent proof of empty land.
        self.assertIn("unit_layout", self.keys(dict(unit, is_empty_land=1, physical_unit_type="Empty Land")))

    def test_positive_remaining_or_explicit_outstanding_without_price_guessing(self):
        for value in (0, "0", None, "", "NaN", "Infinity", -1, "bad", True, False):
            self.assertNotIn("payment_sheet", self.keys({"remaining": value, "installments_status": "Unknown"}))
        for value in (1, "0.01", "1e2"):
            self.assertIn("payment_sheet", self.keys({"remaining": value, "installments_status": "None"}))
        for value in (0, None, "bad"):
            self.assertIn("payment_sheet", self.keys({"remaining": value, "installments_status": "Outstanding"}))
        self.assertNotIn("payment_sheet", self.keys({"remaining_maintenance": 200, "monthly_installment": 100, "total_gross": 10000}))

    def test_live_confirmed_calendar_and_explicit_legacy_not_cached_label(self):
        unit = {"delivery_date": "2028-06-30", "delivery_status": "Ready to Move"}
        self.assertIn("building_design", self.keys(unit))
        self.assertNotIn("unit_photo", self.keys(unit))
        self.assertIn("unit_photo", self.keys(unit, mode="Calendar"))
        unit["delivery_legacy_ready"] = "1"
        self.assertIn("building_design", self.keys(unit))
        unit["handover_confirmed"] = "1"
        self.assertIn("unit_photo", self.keys(unit))

    def test_invalid_or_missing_date_never_guesses_delivery_documents(self):
        for value in (None, "", "garbage", "2028-13", "2028-02-30", "2028-06-01T12:00:00", True):
            for confirmed in (0, 1):
                with self.subTest(value=value, confirmed=confirmed):
                    self.assertEqual(self.keys({"delivery_date": value, "handover_confirmed": confirmed}), {"unit_layout"})
        for today in (None, "bad", "2028-13"):
            self.assertEqual(self.keys({"delivery_date": "2028-06", "handover_confirmed": 1}, today=today), {"unit_layout"})
        self.assertEqual(self.keys({"delivery_date": "2028-06"}, mode="unknown"), {"unit_layout"})

    def test_configured_status_overlap_has_three_explicit_precedences(self):
        self.policy["rtm_statuses"] = ["Due this month"]
        self.policy["pending_statuses"] = ["Due this month"]
        for precedence, expected in (("rtm", {"unit_layout", "unit_photo"}),
                                      ("pending", {"unit_layout", "building_design"}),
                                      ("both", {"unit_layout", "unit_photo", "building_design"})):
            self.policy["precedence"] = precedence
            self.assertEqual(self.keys({"delivery_date": "2028-06"}), expected)

    def test_status_mapping_changes_are_data_and_custom_severity_is_preserved(self):
        self.policy["rtm_statuses"] = ["Legacy Ready (Unconfirmed)"]
        self.policy["pending_statuses"] = []
        self.policy["documents"].append(dict(extra_rule(), severity="warning", trigger="rtm"))
        rows = self.applicable({"delivery_date": "2028-06", "delivery_legacy_ready": 1})
        self.assertEqual({row["key"] for row in rows}, {"unit_layout", "unit_photo", "energy_certificate"})
        self.assertTrue(rows[-1]["custom"])
        self.assertEqual(rows[-1]["severity"], "warning")
        self.assertTrue(all(not row["custom"] for row in rows[:-1]))

    def test_type_exclusions_exact_not_translated_guesses_and_input_is_not_mutated(self):
        self.policy["documents"][0]["exclude_types"] = ["Plot"]
        self.assertNotIn("unit_layout", self.keys({"physical_unit_type": "Plot"}))
        self.assertIn("unit_layout", self.keys({"physical_unit_type": "plot"}))
        before = deepcopy(self.policy)
        rows = self.applicable({})
        rows[0]["exclude_types"].append("Changed")
        self.assertEqual(self.policy, before)

    def test_month_rollover_and_historical_day_use_same_policy(self):
        self.assertIn("building_design", self.keys({"delivery_date": "2029-01"}, today="2028-12-31", mode="Calendar"))
        self.assertIn("unit_photo", self.keys({"delivery_date": "2029-01-29"}, today=date(2029, 1, 1), mode="Calendar"))


if __name__ == "__main__":
    unittest.main()
