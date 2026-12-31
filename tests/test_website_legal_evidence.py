"""Website legal-proof availability using local fixture bytes, without a site."""

from contextlib import ExitStack
from copy import deepcopy
from datetime import date
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from test_listing_evidence import APP, FakeFrappe, Row, ValidationError
from test_owner_listing_workflow import owner_rules
from real_estate_crm_customs import listing_policy


class PermissionError(Exception):
    pass


class Unit(Row):
    def is_new(self):
        return self.get("_new", False)

    def get_doc_before_save(self):
        return self.get("_previous")

    def check_permission(self, permission):
        if self.get("_denied"):
            raise PermissionError("Denied")

    def as_dict(self):
        return deepcopy(self)


class WebsiteFrappe(FakeFrappe):
    PermissionError = PermissionError

    def __init__(self, directory):
        super().__init__()
        self.directory = Path(directory)
        self.units = {}
        self.paths = {}
        self.failures = {}
        self.flags = Row()
        self.owner = Unit(name="O1")
        self.denied_owners = False
        self.file_value_calls = []
        self.unit_type = Row(name="Residential Land", unit_category="Land / Plots", is_active=1,
                             is_land=1, room_counts_applicable=0, can_exist_outside_compound=1)
        self.settings = Row(listing_policy=None, revision="1", market_rules=None)
        self.db.get_value = self.get_value
        self.db.exists = lambda doctype, name: doctype == "Real Estate Destination" and name == "Cairo"
        self.db.get_values = self.get_values

    def has_permission(self, doctype, *args, **kwargs):
        return self.session.user != "Guest" and not (doctype == "CRM Lead" and self.denied_owners)

    def get_value(self, doctype, name, fields=None, **kwargs):
        if doctype == "File":
            self.file_value_calls.append(name)
            return Row(self.files[name]) if name in self.files else None
        if doctype == "Real Estate Unit Type":
            return self.unit_type
        return None

    def get_all(self, doctype, filters, **kwargs):
        self.queries.append((doctype, filters, kwargs))
        if doctype == "File":
            value = filters["file_url"]
            rows = [Row(row) for row in self.files.values()
                    if row.file_url in value[1]] if isinstance(value, list) else [
                        Row(row) for row in self.files.values() if row.file_url == value]
            if "is_private" in filters:
                rows = [row for row in rows if row.is_private == filters["is_private"]]
            return [row.name for row in rows] if kwargs.get("pluck") else rows
        if doctype == "Real Estate Unit Type":
            return [self.unit_type]
        if doctype == "Real Estate Destination":
            return [Row(name="Cairo", country="Egypt", is_active=1)]
        if doctype in ("Real Estate Unit Document", "Real Estate Website Document"):
            field = filters["parentfield"]
            return [dict(row, parent=name) for name, unit in self.units.items()
                    if name in filters["parent"][1] for row in unit.get(field) or []]
        return []

    def get_list(self, doctype, **kwargs):
        names = kwargs["filters"]["name"][1]
        if doctype == "CRM Lead":
            return [] if self.denied_owners else ["O1"]
        return [deepcopy(unit) for name, unit in self.units.items() if name in names]

    def get_values(self, doctype, filters, *args, **kwargs):
        return [deepcopy(unit) for name, unit in sorted(self.units.items())
                if unit.list_on_website and ("name" not in filters or name in filters["name"][1])]

    def get_doc(self, *args):
        self.doc_calls.append(args)
        if isinstance(args[0], dict) or args[0] == "File":
            name = args[0]["name"] if isinstance(args[0], dict) else args[1]
            def get_content():
                if name in self.failures:
                    raise self.failures[name]
                return self.paths[name].read_bytes()
            return types.SimpleNamespace(get_content=get_content)
        return self.owner if args[0] == "CRM Lead" else self.units[args[1]]

    def set_value(self, doctype, name, values, **kwargs):
        self.updates.append((doctype, name, values, kwargs))
        (self.files if doctype == "File" else self.units)[name].update(values)


def load_module(filename, fake):
    spec = importlib.util.spec_from_file_location("website_legal_" + filename, APP / (filename + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class WebsiteLegalEvidenceTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.fake = WebsiteFrappe(directory.name)
        stack = ExitStack()
        self.addCleanup(stack.close)
        utils = types.ModuleType("frappe.utils")
        utils.getdate = lambda value: value if isinstance(value, date) else date.fromisoformat(str(value))
        utils.nowdate = lambda: "2026-10-29"
        stack.enter_context(patch.dict(sys.modules, {"frappe": self.fake, "frappe.utils": utils}))
        self.owner_evidence = load_module("owner_evidence", self.fake)
        owner = types.ModuleType("real_estate_crm_customs.owner_workflow")
        rules, _ = owner_rules()
        rules["owner_file_allowed"] = self.owner_evidence.owner_file_allowed
        for name, value in rules.items():
            if name.startswith("_") or name.startswith("REQUIRED_") or name == "unit_is_buyer_eligible":
                setattr(owner, name, value)
        stack.enter_context(patch.dict(sys.modules, {
            "real_estate_crm_customs.owner_evidence": self.owner_evidence,
            "real_estate_crm_customs.owner_workflow": owner,
        }))
        inventory = load_module("inventory_readiness", self.fake)
        stack.enter_context(patch.dict(sys.modules, {"real_estate_crm_customs.inventory_readiness": inventory}))
        self.extra_evidence = load_module("listing_evidence", self.fake)
        stack.enter_context(patch.dict(sys.modules, {"real_estate_crm_customs.listing_evidence": self.extra_evidence}))
        market = load_module("market_policy", self.fake)
        stack.enter_context(patch.dict(sys.modules, {"real_estate_crm_customs.market_policy": market}))
        self.website = load_module("website_listing", self.fake)
        self.unit = Unit(name="U1", unit_number="A1", sku="STND-1", physical_unit_type="Residential Land",
                         unit_category="Land / Plots", is_empty_land=1, land_area=500, area_uom="Sq M",
                         destination="Cairo", inventory_type="Resale", delivery_date="2028-06",
                         status="Available", listing_purpose="For Sale", sale_price_set=1,
                         total_selling_price=100, sale_price_status="Approved", listing_status="Listed",
                         owner_lead="O1", next_verification_due="2027-01-01", list_on_website=1,
                         evidence_verified_by=self.fake.session.user, evidence_verified_on="2026-10-01",
                         listing_agreement_type="Exclusive", listing_agreement_signed_on="2026-10-01",
                         listing_agreement_expires_on="2027-10-01", website_documents=[])
        self.unit.owner_documents = [Row(document_type=kind, document_status="Verified", received_on="2026-10-01",
                                             file=self.file(name, "owner_documents")) for kind, name in (
            ("Ownership Contract", "proof"), ("Owner National ID / Passport", "id"))]
        self.unit.listing_agreement_file = self.file("agreement", "listing_agreement_file")
        self.unit.building_design = self.file("design", "building_design")
        self.unit._previous = Unit(name="U1", list_on_website=1)
        self.fake.units[self.unit.name] = self.unit

    def file(self, name, field):
        url = "/private/files/" + name + ".pdf"
        self.fake.files[name] = Row(name=name, file_url=url, is_private=1, owner=self.fake.session.user,
                                    attached_to_doctype="Real Estate Unit", attached_to_name="U1",
                                    attached_to_field=field)
        path = self.fake.directory / (name + ".pdf")
        path.write_bytes(b"%PDF-1.7\nprivate fixture\n%%EOF")
        self.fake.paths[name] = path
        return url

    def preview(self):
        return self.website.preview_listing({"name": "U1"})

    def batch(self):
        return self.website.list_readiness(["U1"])["U1"]

    def test_existing_legal_bytes_work_and_results_never_leak_urls(self):
        for result in (self.preview(), self.batch()):
            self.assertTrue(result["ready"])
            self.assertTrue(result["listed"])
            self.assertNotIn("/private/", json.dumps(result))
        self.assertEqual(self.website.recheck_listed(names=["U1"]), 0)
        self.assertFalse(self.fake.updates)
        self.assertFalse(self.fake.locks)

    def test_corrupt_policy_blocks_publication_but_not_drafts_or_corrections(self):
        self.fake.settings.listing_policy = '{"broken":'
        for result in (self.preview(), self.batch()):
            self.assertFalse(result["ready"])
            self.assertFalse(result["listed"])
            self.assertIn("listing_policy_invalid", result["blockers"])
        self.website.validate_website_listing(self.unit)
        self.assertFalse(self.unit.list_on_website)
        self.unit._previous = Unit(name="U1", list_on_website=0)
        self.website.validate_website_listing(self.unit)
        self.unit.list_on_website = 1
        with self.assertRaisesRegex(ValidationError, "Cannot list"):
            self.website.validate_website_listing(self.unit)
        self.fake.settings.listing_policy = ""
        self.assertTrue(self.batch()["ready"])

    def test_each_missing_physical_legal_object_fails_preview_batch_and_recheck(self):
        for name, reason in (("proof", "owner_ownership_file_available"), ("id", "owner_id_file_available"),
                             ("agreement", "owner_agreement_file_available")):
            with self.subTest(name=name):
                content = self.fake.paths[name].read_bytes()
                self.fake.paths[name].unlink()
                for result in (self.preview(), self.batch()):
                    self.assertFalse(result["ready"])
                    self.assertFalse(result["listed"])
                    self.assertIn(reason, result["blockers"])
                    self.assertNotIn("/private/", json.dumps(result))
                self.assertEqual(self.website.recheck_listed(names=["U1"]), 1)
                self.assertEqual(self.website.recheck_listed(names=["U1"]), 0)
                self.assertFalse(self.unit.list_on_website)
                self.assertIn(reason.replace("_", " "), self.unit.website_unlisted_reason)
                self.fake.paths[name].write_bytes(content)
                self.unit.list_on_website = 1

    def test_empty_nonbytes_and_provider_outages_fail_closed(self):
        self.fake.paths["id"].write_bytes(b"")
        self.assertFalse(self.batch()["listed"])
        self.fake.paths["id"].write_bytes(b"private ID")
        for error in (OSError("storage unavailable"), PermissionError("provider denied")):
            self.fake.failures["id"] = error
            with self.subTest(error=type(error)):
                self.assertFalse(self.preview()["ready"])
                self.assertFalse(self.batch()["listed"])
        self.fake.failures.clear()
        with patch.object(self.fake, "get_doc", return_value=types.SimpleNamespace(get_content=lambda: None)):
            self.assertFalse(self.owner_evidence.owner_file_available(self.unit, self.unit.listing_agreement_file,
                                                                      "listing_agreement_file"))

    def test_internal_save_and_withdrawal_survive_but_new_optin_is_rejected(self):
        self.fake.paths["proof"].unlink()
        self.website.validate_website_listing(self.unit)
        self.assertEqual(self.unit.list_on_website, 0)
        self.assertIn("owner ownership file available", self.unit.website_unlisted_reason)
        self.unit._previous = Unit(name="U1", list_on_website=0)
        self.website.validate_website_listing(self.unit)
        self.unit.list_on_website = 1
        with self.assertRaisesRegex(ValidationError, "Cannot list"):
            self.website.validate_website_listing(self.unit)
        self.unit.list_on_website = 0
        self.website.validate_website_listing(self.unit)
        self.assertFalse(self.fake.locks)
        self.assertFalse(self.fake.updates)

    def test_unavailable_legal_content_does_not_change_internal_metadata_gate_or_claim(self):
        self.fake.paths["proof"].unlink()
        url = self.unit.owner_documents[0].file
        self.assertTrue(self.owner_evidence.owner_file_allowed(self.unit, url, "owner_documents"))
        self.assertTrue(self.owner_evidence.owner_file_allowed(self.unit, url, "owner_documents", claim=True))
        self.assertFalse(self.owner_evidence.owner_file_available(self.unit, url, "owner_documents"))
        self.assertFalse(self.fake.updates)

    def test_bound_private_unique_metadata_is_checked_before_loading_legal_bytes(self):
        original = Row(self.fake.files["proof"])
        for changes in ({"attached_to_name": "OTHER"}, {"attached_to_field": "unit_layout"},
                        {"attached_to_doctype": "CRM Lead"}, {"is_private": 0},
                        {"attached_to_name": None}):
            self.fake.files["proof"] = Row(dict(original, **changes))
            self.fake.doc_calls.clear()
            with self.subTest(changes=changes):
                self.assertFalse(self.owner_evidence.owner_file_available(self.unit, original.file_url, "owner_documents"))
                self.assertFalse(self.fake.doc_calls)
        self.fake.files["proof"] = original
        self.fake.files["duplicate"] = Row(dict(original, name="duplicate", is_private=0))
        self.assertFalse(self.preview()["listed"])
        self.assertFalse(self.batch()["listed"])
        self.fake.files.pop("duplicate")
        self.fake.files.pop("proof")
        self.assertFalse(self.preview()["listed"])
        self.assertFalse(self.batch()["listed"])
        self.assertFalse(self.fake.updates)

    def test_required_ownership_alternatives_need_one_verified_available_file(self):
        self.fake.paths["proof"].unlink()
        alternative = Row(document_type="Title Deed / Registration", document_status="Received", received_on="2026-10-01",
                          file=self.file("title", "owner_documents"))
        self.unit.owner_documents.append(alternative)
        self.assertIn("owner_ownership_file_available", self.batch()["blockers"])
        alternative.document_status = "Verified"
        alternative.received_on = "2027-01-01"
        self.assertIn("owner_ownership_file_available", self.batch()["blockers"])
        alternative.received_on = "2026-10-01"
        self.assertTrue(self.batch()["listed"])

    def test_bulk_metadata_and_full_row_documents_avoid_file_metadata_n_plus_one(self):
        self.fake.queries.clear()
        self.fake.doc_calls.clear()
        self.fake.file_value_calls.clear()
        self.assertTrue(self.batch()["listed"])
        file_queries = [query for query in self.fake.queries if query[0] == "File"]
        self.assertEqual(len(file_queries), 1)
        self.assertEqual(file_queries[0][1]["file_url"][0], "in")
        self.assertFalse(self.fake.file_value_calls)
        self.assertTrue(self.fake.doc_calls)
        self.assertTrue(all(len(args) == 1 and args[0]["doctype"] == "File" for args in self.fake.doc_calls))
        self.fake.queries.clear()
        self.fake.doc_calls.clear()
        self.fake.file_value_calls.clear()
        self.assertEqual(self.website.recheck_listed(names=["U1"]), 0)
        self.assertEqual(len([query for query in self.fake.queries if query[0] == "File"]), 1)
        self.assertFalse(self.fake.file_value_calls)
        self.assertTrue(all(len(args) == 1 for args in self.fake.doc_calls))

    def test_multiple_units_share_one_bulk_file_metadata_lookup(self):
        for unit_name in ("U2", "U3"):
            unit = deepcopy(self.unit)
            unit.name = unit_name
            for index, row in enumerate(unit.owner_documents):
                name = unit_name + "-proof-" + str(index)
                row.file = self.file(name, "owner_documents")
                self.fake.files[name].attached_to_name = unit_name
            for field in ("listing_agreement_file", "building_design"):
                name = unit_name + "-" + field
                unit[field] = self.file(name, field)
                self.fake.files[name].attached_to_name = unit_name
            self.fake.units[unit_name] = unit
        self.fake.queries.clear()
        self.fake.doc_calls.clear()
        self.fake.file_value_calls.clear()
        results = self.website.list_readiness(["U1", "U2", "U3"])
        self.assertEqual(set(results), {"U1", "U2", "U3"})
        self.assertTrue(all(result["listed"] for result in results.values()))
        self.assertEqual(len([query for query in self.fake.queries if query[0] == "File"]), 1)
        self.assertFalse(self.fake.file_value_calls)
        self.assertEqual(len(self.fake.doc_calls), 12)
        self.assertTrue(all(len(args) == 1 for args in self.fake.doc_calls))

    def test_corrupt_custom_history_never_blocks_withdrawal_closing_or_unrelated_save(self):
        policy = listing_policy.get_policy({})
        policy["documents"].append(dict(key="energy_certificate", label="Energy Certificate", trigger="always",
                                         exclude_empty_land=False, exclude_types=[], severity="required"))
        self.fake.settings.listing_policy = json.dumps(policy)
        url = self.file("energy", "website_documents.energy_certificate")
        self.unit.website_documents = [Row(document_key="energy_certificate", file=url)]
        self.unit._previous = Unit(name="U1", list_on_website=1, website_documents=deepcopy(self.unit.website_documents))
        self.fake.paths["energy"].write_bytes(b"corrupt custom evidence")
        for status, listing_status in (("Available", "Listed"), ("Available", "Withdrawn"),
                                       ("Reserved", "Listed"), ("Sold", "Listed"), ("Rented", "Listed")):
            self.unit.update(status=status, listing_status=listing_status, list_on_website=1)
            with self.subTest(status=status, listing_status=listing_status):
                self.website.validate_website_listing(self.unit)
                self.extra_evidence.attach_extra_evidence(self.unit)
                self.assertFalse(self.unit.list_on_website)
                self.assertIn("Energy Certificate", self.unit.website_unlisted_reason)
                self.assertFalse(self.extra_evidence.valid_extra_keys(self.unit))
                self.assertFalse(self.fake.updates)
        self.unit.list_on_website = 0
        self.website.validate_website_listing(self.unit)
        self.extra_evidence.attach_extra_evidence(self.unit)
        self.unit.website_documents[0].file = self.file("replacement", "website_documents.energy_certificate")
        self.fake.paths["replacement"].write_bytes(b"corrupt replacement")
        with self.assertRaises(ValidationError):
            self.website.validate_website_listing(self.unit)
        self.assertFalse(self.fake.updates)

    def test_permissions_still_gate_preview_and_bulk_readiness(self):
        self.unit._denied = True
        with self.assertRaises(PermissionError):
            self.preview()
        self.unit._denied = False
        self.fake.owner._denied = True
        with self.assertRaises(PermissionError):
            self.preview()
        self.fake.denied_owners = True
        self.assertEqual(self.website.list_readiness(["U1"]), {})
        self.fake.session.user = "Guest"
        with self.assertRaises(PermissionError):
            self.website.list_readiness(["U1"])


if __name__ == "__main__":
    unittest.main()
