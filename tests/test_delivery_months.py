import ast
from datetime import date
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from real_estate_crm_customs.delivery_policy import (
    DeliveryError, delivery_value, delivery_month, delivery_state,
    within_delivery_deadline, normalize_document_delivery, is_handed_over,
)
from real_estate_crm_customs.requirement_policy import delivery_date, signature_date, RequirementError

ROOT = Path(__file__).resolve().parents[1]


class Doc(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__
    def is_new(self):
        return not self.get("previous")
    def get_doc_before_save(self):
        return self.get("previous")


class DeliveryMonthTests(unittest.TestCase):
    def test_valid_months_and_historical_dates(self):
        self.assertEqual(delivery_date("2028-06"), "2028-06")
        self.assertEqual(delivery_date("2028-06-29"), "2028-06-29")
        self.assertEqual(delivery_month(date(2028, 6, 29)), "2028-06")
        for value in ("2028-00", "2028-13", "0000-06", "2028", "June 2028", "2028-02-30", "2028-06-01T12:00:00", True):
            with self.subTest(value=value), self.assertRaises(RequirementError):
                delivery_date(value)

    def test_month_deadlines_and_december_rollover(self):
        self.assertTrue(within_delivery_deadline("2028-06-29", "2028-06-01"))
        self.assertTrue(within_delivery_deadline("2028-06", "2028-06"))
        self.assertFalse(within_delivery_deadline("2028-07-01", "2028-06-29"))
        self.assertTrue(within_delivery_deadline("2028-12", "2029-01"))
        self.assertFalse(within_delivery_deadline("2029-01", "2028-12"))
        self.assertFalse(within_delivery_deadline(None, "2028-06"))
        self.assertFalse(within_delivery_deadline("invalid", "2028-06"))

    def test_exact_signatures_are_not_months(self):
        self.assertEqual(signature_date("2028-06-29"), "2028-06-29")
        with self.assertRaises(RequirementError):
            signature_date("2028-06")

    def test_calendar_alone_never_confirms_handover_by_default(self):
        self.assertEqual(delivery_state("2028-06", "2028-06-29")["delivery_status"], "Due this month")
        self.assertEqual(delivery_state("2028-06", "2028-07-01")["delivery_status"], "Overdue")
        self.assertEqual(delivery_state("2028-08", "2028-07-01")["delivery_status"], "Off Plan")
        state = delivery_state("2028-06", "2028-07-01", confirmed=True)
        self.assertEqual(state, {"delivery_status": "Ready to Move", "delivery_timing_status": "Overdue"})
        self.assertEqual(delivery_state("2028-06", "2028-06-01", mode="Calendar")["delivery_status"], "Ready to Move")

    def test_legacy_readiness_is_not_confirmation_or_photo_evidence(self):
        self.assertEqual(delivery_state("2028-06", "2028-07-01", legacy_ready=True)["delivery_status"], "Legacy Ready (Unconfirmed)")
        unit = Doc(delivery_date="2028-06", delivery_status="Ready to Move", delivery_legacy_ready=1)
        self.assertFalse(is_handed_over(unit, "2028-07-01", mode="Confirmed"))
        unit.handover_confirmed = 1
        self.assertTrue(is_handed_over(unit, "2028-07-01", mode="Confirmed"))
        unit.handover_confirmed = 0
        self.assertTrue(is_handed_over(unit, "2028-07-01", mode="Calendar"))

    def test_untouched_and_same_month_edits_preserve_historical_exact_day(self):
        doc = Doc(delivery_date="2028-06", previous=Doc(delivery_date="2028-06-29"))
        normalize_document_delivery(doc)
        self.assertEqual(doc.delivery_date, "2028-06-29")
        self.assertEqual(doc.delivery_month, "2028-06")
        doc.delivery_date = "2028-07"
        normalize_document_delivery(doc)
        self.assertEqual(doc.delivery_date, "2028-07")
        self.assertEqual(doc.delivery_month, "2028-07")

    def test_market_defaults_use_get_without_frappe_dependency(self):
        module = types.ModuleType("real_estate_crm_customs.market_policy")
        module.market_rules = lambda: {}
        with patch.dict(sys.modules, {module.__name__: module}):
            self.assertFalse(is_handed_over(Doc(delivery_date="2028-06"), "2028-07-01"))
            module.market_rules = lambda: {"handover_mode": "Calendar"}
            self.assertTrue(is_handed_over(Doc(delivery_date="2028-06"), "2028-07-01"))

    def test_schema_migration_and_exact_non_delivery_fields(self):
        import json
        app = ROOT / "real_estate_crm_customs"
        for name, field in (("real_estate_unit", "delivery_date"), ("lead_interest", "requested_delivery_date"), ("lead_interested_unit", "requested_delivery_date"), ("real_estate_compound_phase", "delivery_date")):
            schema = json.loads((app / f"real_estate_crm_customs/doctype/{name}/{name}.json").read_text())
            fields = {row["fieldname"]: row for row in schema["fields"]}
            self.assertEqual(fields[field]["fieldtype"], "Data")
            self.assertEqual(fields[field.replace("date", "month")]["search_index"], 1)
        interest = json.loads((app / "real_estate_crm_customs/doctype/lead_interest/lead_interest.json").read_text())
        fields = {row["fieldname"]: row for row in interest["fields"]}
        self.assertEqual(fields["contract_signed_date"]["fieldtype"], "Date")
        self.assertIn("real_estate_crm_customs.patches.v16_0.delivery_months_and_handover", (app / "patches.txt").read_text())

    def test_manager_confirmation_guard_requires_actual_nonfuture_day(self):
        path = ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py"
        tree = ast.parse(path.read_text())
        fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "set_delivery_status")
        fake = types.SimpleNamespace(flags=types.SimpleNamespace(in_migrate=False),
            session=types.SimpleNamespace(user="manager"), PermissionError=ValueError, ValidationError=ValueError,
            get_roles=lambda: ["Sales User"])
        def throw(message, *args):
            raise ValueError(message)
        fake.throw = throw
        ns = {"frappe": fake, "_": lambda text: text, "nowdate": lambda: "2028-07-01"}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), ns)
        module = types.ModuleType("real_estate_crm_customs.market_policy")
        module.market_rules = lambda: {"handover_mode": "Confirmed"}
        with patch.dict(sys.modules, {module.__name__: module}):
            doc = Doc(delivery_date="2028-06", handover_confirmed=1, handover_confirmed_on="2028-06-29")
            with self.assertRaisesRegex(ValueError, "manager"):
                ns["set_delivery_status"](doc)
            fake.get_roles = lambda: ["Sales Manager"]
            doc.handover_confirmed_on = None
            ns["set_delivery_status"](doc)
            self.assertEqual(doc.handover_confirmed_on, "2028-07-01")
            doc.handover_confirmed_on = "2028-06"
            with self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
                ns["set_delivery_status"](doc)
            doc.handover_confirmed_on = "2028-07-02"
            with self.assertRaisesRegex(ValueError, "non-future"):
                ns["set_delivery_status"](doc)
            doc.handover_confirmed_on = "2028-06-29"
            ns["set_delivery_status"](doc)
            self.assertEqual(doc.handover_confirmed_by, "manager")
            self.assertEqual(doc.delivery_status, "Ready to Move")
            self.assertEqual(doc.delivery_timing_status, "Overdue")

    def test_refresh_uses_policy_without_automatic_confirmation_or_commit(self):
        path = ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py"
        tree = ast.parse(path.read_text())
        fn = next(node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "refresh_delivery_statuses")
        source = ast.get_source_segment(path.read_text(), fn)
        self.assertIn("delivery_state", source)
        self.assertIn("update_modified=False", source)
        self.assertNotIn("current_date", source)
        self.assertNotIn("commit(", source)


if __name__ == "__main__":
    unittest.main()
