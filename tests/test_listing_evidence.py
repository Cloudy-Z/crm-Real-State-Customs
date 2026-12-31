"""Private website evidence security tests without a Frappe bench/site."""

from copy import deepcopy
from datetime import date
from io import BytesIO
import importlib.util
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch

from real_estate_crm_customs import listing_policy

APP = Path(__file__).resolve().parents[1] / "real_estate_crm_customs"


class ValidationError(ValueError):
    pass


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class Unit(Row):
    def get_doc_before_save(self):
        return self.get("_previous")


class FakeFrappe(types.ModuleType):
    ValidationError = ValidationError

    def __init__(self):
        super().__init__("frappe")
        self._ = lambda value: value
        self.files = {}
        self.contents = {}
        self.session = Row(user="agent@example.com")
        self.queries = []
        self.doc_calls = []
        self.locks = []
        self.updates = []
        self.race = None
        self.settings = Row(listing_policy=None)
        self.children = {}
        self.db = types.SimpleNamespace(sql=self.sql, set_value=self.set_value,
            get_value=lambda doctype, name, fields, **kwargs: self.children.get(name))

    def whitelist(self, **kwargs):
        return lambda method: method

    def throw(self, message, exc):
        raise exc(message)

    def get_cached_doc(self, *args):
        return self.settings

    def get_all(self, doctype, filters, **kwargs):
        self.queries.append((doctype, filters, kwargs))
        return [row.copy() for row in self.files.values() if row["file_url"] == filters["file_url"]]

    def get_doc(self, *args):
        self.doc_calls.append(args)
        name = args[0]["name"] if isinstance(args[0], dict) else args[1]
        def get_content():
            content = self.contents[name]
            if isinstance(content, Exception):
                raise content
            return content
        return types.SimpleNamespace(get_content=get_content)

    def sql(self, query, args):
        self.locks.append((query, args))
        if self.race:
            self.race(args[0])

    def set_value(self, doctype, name, values, **kwargs):
        self.updates.append((doctype, name, values, kwargs))
        self.files[name].update(values)


def load_evidence(fake):
    utils = types.ModuleType("frappe.utils")
    utils.getdate = lambda value: date.fromisoformat(str(value))
    utils.nowdate = lambda: "2028-06-15"
    modules = {"frappe": fake, "frappe.utils": utils}
    with patch.dict(sys.modules, modules):
        spec = importlib.util.spec_from_file_location("website_inventory_helpers_test", APP / "inventory_readiness.py")
        inventory = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(inventory)
        with patch.dict(sys.modules, {"real_estate_crm_customs.inventory_readiness": inventory}):
            spec = importlib.util.spec_from_file_location("website_evidence_test", APP / "listing_evidence.py")
            evidence = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(evidence)
    return evidence


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.fake = FakeFrappe()
        self.evidence = load_evidence(self.fake)
        self.policy = listing_policy.get_policy({})
        self.rule = {"key": "energy_certificate", "label": "Energy Certificate", "trigger": "always",
                     "exclude_empty_land": False, "exclude_types": [], "severity": "required"}
        self.policy["documents"].append(self.rule)
        self.fake.settings.listing_policy = json.dumps(self.policy)
        self.unit = Unit(name="U1", website_documents=[Row(document_key="energy_certificate", file="/private/files/energy.pdf")])
        self.file()

    def file(self, name="energy", key="energy_certificate", url="/private/files/energy.pdf", **changes):
        row = Row(name=name, file_url=url, is_private=1, owner=self.fake.session.user,
                  attached_to_doctype="Real Estate Unit", attached_to_name="U1",
                  attached_to_field=self.evidence.extra_evidence_field(key))
        row.update(changes)
        self.fake.files[name] = row
        self.fake.contents[name] = b"%PDF-1.7\nwebsite document\n%%EOF"
        return row

    def validate(self, unit=None, policy=None):
        with patch.dict(sys.modules, {"frappe": self.fake}):
            self.evidence.validate_extra_evidence(unit or self.unit, policy or self.policy)

    def attach(self):
        with patch.dict(sys.modules, {"frappe": self.fake}):
            self.evidence.attach_extra_evidence(self.unit)

    def test_exact_field_naming_and_saved_bound_content_valid(self):
        self.assertEqual(self.evidence.extra_evidence_field("energy_certificate"), "website_documents.energy_certificate")
        self.validate()
        self.assertEqual(self.evidence.valid_extra_keys(self.unit), {"energy_certificate"})
        for key in ("unit_layout", "file", "owner_documents", "__proto__", "bad/key"):
            with self.assertRaises(ValueError):
                self.evidence.extra_evidence_field(key)

    def test_missing_custom_uploads_do_not_block_internal_drafts(self):
        self.unit.website_documents = []
        self.validate()
        self.attach()
        self.assertEqual(self.evidence.valid_extra_keys(self.unit), set())
        self.assertFalse(self.fake.locks)

    def test_unbound_current_actor_staged_only_on_save_then_locked_claim(self):
        row = self.fake.files["energy"]
        row.update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        self.validate()
        self.assertEqual(self.evidence.valid_extra_keys(self.unit), set())
        self.assertEqual(self.evidence.valid_extra_keys(self.unit, allow_staged=True), {"energy_certificate"})
        self.attach()
        self.assertEqual(row.attached_to_name, "U1")
        self.assertEqual(row.attached_to_field, "website_documents.energy_certificate")
        self.assertIn("for update", self.fake.locks[0][0])
        self.assertEqual(self.fake.updates[0][3], {"update_modified": False})
        self.assertEqual(self.evidence.valid_extra_keys(self.unit), {"energy_certificate"})
        self.attach()
        self.assertEqual(len(self.fake.updates), 1)

    def test_unsaved_exact_key_draft_upload_claims_but_generic_table_does_not(self):
        row = self.fake.files["energy"]
        row.attached_to_name = None
        self.validate()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.attach()
        for field in ("website_documents", "website_documents.other_certificate", "unit_layout", None):
            row.update(attached_to_name=None, attached_to_doctype="Real Estate Unit", attached_to_field=field)
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.validate()
        self.unit.name = None
        row.update(attached_to_doctype=None, attached_to_field=None)
        self.validate()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        with self.assertRaisesRegex(ValidationError, "Save the Unit"):
            self.attach()

    def test_other_users_guest_and_partial_staged_bindings_rejected(self):
        row = self.fake.files["energy"]
        base = deepcopy(row)
        for changes in ({"attached_to_name": None, "owner": "other@example.com"},
                        {"attached_to_doctype": None, "attached_to_name": None, "attached_to_field": "website_documents.energy_certificate"},
                        {"attached_to_doctype": "Real Estate Project", "attached_to_name": None},
                        {"attached_to_doctype": None, "attached_to_name": "U1"}):
            self.fake.files["energy"] = Row(dict(base, **changes))
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.validate()
            self.assertFalse(self.evidence.valid_extra_keys(self.unit, allow_staged=True))
        self.fake.files["energy"] = Row(dict(base, attached_to_doctype=None, attached_to_name=None, attached_to_field=None, owner="Guest"))
        self.fake.session.user = "Guest"
        with self.assertRaises(ValidationError):
            self.validate()

    def test_existing_unit_key_or_legal_file_never_rebound(self):
        base = deepcopy(self.fake.files["energy"])
        for changes in ({"attached_to_name": "U2"}, {"attached_to_field": "website_documents.other"},
                        {"attached_to_doctype": "Real Estate Website Document"},
                        {"attached_to_field": "unit_layout"}, {"attached_to_field": "owner_documents"},
                        {"attached_to_field": "listing_agreement_file"}):
            self.fake.files["energy"] = Row(dict(base, **changes))
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.validate()
            self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.assertFalse(self.fake.doc_calls, "Never load bytes for another Unit/key binding.")
        self.assertFalse(self.fake.updates)

    def test_url_duplicates_private_public_and_missing_rows_fail_closed(self):
        self.file(name="duplicate", is_private=0)
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        with self.assertRaises(ValidationError):
            self.validate()
        self.fake.files.pop("duplicate")
        self.fake.files["energy"].is_private = 0
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.fake.files.clear()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))

    def test_duplicate_custom_keys_and_files_are_rejected_and_not_counted(self):
        self.unit.website_documents.append(Row(self.unit.website_documents[0]))
        with self.assertRaisesRegex(ValidationError, "unique document key"):
            self.validate()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.unit.website_documents[-1].document_key = "inspection_report"
        self.policy["documents"].append(dict(self.rule, key="inspection_report", label="Inspection Report"))
        with self.assertRaisesRegex(ValidationError, "separate private File"):
            self.validate()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))

    def test_aliasing_builtins_or_legal_blocks_only_custom_evidence_path(self):
        for field in ("unit_layout", "payment_sheet", "unit_photo", "building_design", "listing_agreement_file",
                      "ownership_document_file", "owner_id_document_file", "contract_file"):
            self.unit[field] = self.unit.website_documents[0].file
            with self.subTest(field=field), self.assertRaisesRegex(ValidationError, "separate private File"):
                self.validate()
            self.assertFalse(self.evidence.valid_extra_keys(self.unit))
            self.unit.pop(field)
        self.unit.owner_documents = [Row(file=self.unit.website_documents[0].file)]
        with self.assertRaises(ValidationError):
            self.validate()
        # Existing built-ins are neither required nor revalidated by this module.
        self.unit = Unit(name="U1", website_documents=[], unit_layout="https://old.test/plan.pdf")
        self.validate()

    def test_builtin_reserved_and_unconfigured_keys_cannot_be_new_child_rows(self):
        for key in ("unit_layout", "owner_documents", "listing_agreement_file", "__proto__", "other_certificate"):
            self.unit.website_documents[0].document_key = key
            with self.subTest(key=key), self.assertRaises(ValidationError):
                self.validate()

    def test_disallowed_external_traversal_and_malformed_urls(self):
        for url in ("https://host/private/files/energy.pdf", "/files/energy.pdf", "/private/files/../energy.pdf",
                    "/private/files/%2e%2e%2fenergy.pdf", "/private/files/sub/energy.pdf", "/private/files/energy.pdf?x=1",
                    "/private/files/energy.pdf#alias", "/private/files/energy.exe", "/private/files/evil\\energy.pdf",
                    "/private/files/energy\n.pdf", None, {}, ""):
            self.unit.website_documents[0].file = url
            with self.subTest(url=url), self.assertRaises(ValidationError):
                self.validate()
            self.assertFalse(self.evidence.valid_extra_keys(self.unit))

    def test_actual_content_and_storage_errors_checked_not_only_extension(self):
        for content in (b"fake pdf", b"", b"<html>legal page</html>", FileNotFoundError("gone"), b"x" * (25 * 1024 * 1024 + 1)):
            self.fake.contents["energy"] = content
            with self.subTest(content_type=type(content)), self.assertRaises(ValidationError):
                self.validate()
            self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.unit.website_documents[0].file = "/private/files/energy.png"
        self.fake.files["energy"].file_url = self.unit.website_documents[0].file
        self.fake.contents["energy"] = b"%PDF-1.7"
        with self.assertRaises(ValidationError):
            self.validate()
        from PIL import Image
        stream = BytesIO()
        Image.new("RGB", (4, 4), "white").save(stream, format="PNG")
        self.fake.contents["energy"] = stream.getvalue()
        self.validate()
        self.assertEqual(self.evidence.valid_extra_keys(self.unit), {"energy_certificate"})

    def test_removed_rule_preserves_only_unchanged_saved_bound_file(self):
        previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        self.unit._previous = previous
        self.policy["documents"].pop()
        self.fake.settings.listing_policy = json.dumps(self.policy)
        self.validate()
        self.attach()
        self.assertFalse(self.fake.updates)
        self.assertEqual(self.evidence.valid_extra_keys(self.unit), {"energy_certificate"})
        self.unit.website_documents[0].file = "/private/files/new.pdf"
        self.file(name="new", url="/private/files/new.pdf")
        with self.assertRaisesRegex(ValidationError, "not configured"):
            self.validate()
        self.unit.website_documents[0].file = "/private/files/energy.pdf"
        self.fake.files["energy"].update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        with self.assertRaisesRegex(ValidationError, "not configured"):
            self.validate()

    def test_removed_rule_cannot_be_introduced_on_existing_unit_without_saved_row(self):
        self.policy["documents"].pop()
        for previous in (None, Unit(name="U1", website_documents=[]), Unit(name="U2", website_documents=self.unit.website_documents)):
            self.unit._previous = previous
            with self.subTest(previous=previous), self.assertRaisesRegex(ValidationError, "not configured"):
                self.validate()

    def test_deleted_saved_file_does_not_block_unrelated_save_but_never_counts_ready(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        self.fake.files.clear()
        self.validate()
        self.attach()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.assertFalse(self.fake.updates)
        self.policy["documents"].pop()
        self.fake.settings.listing_policy = json.dumps(self.policy)
        self.validate()
        self.attach()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))

    def test_unavailable_saved_content_can_survive_but_new_and_rebound_cannot(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        self.fake.contents["energy"] = FileNotFoundError("offloaded object missing")
        self.validate()
        self.attach()
        self.assertFalse(self.evidence.valid_extra_keys(self.unit))
        self.fake.files["energy"].attached_to_name = "OTHER"
        self.fake.doc_calls.clear()
        with self.assertRaises(ValidationError):
            self.validate()
        self.assertFalse(self.fake.doc_calls)
        self.fake.files["energy"].attached_to_name = "U1"
        self.unit._previous = None
        with self.assertRaises(ValidationError):
            self.validate()

    def test_corrupt_unchanged_private_history_survives_but_never_counts(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        for configured in (True, False):
            if not configured:
                self.policy["documents"].pop()
                self.fake.settings.listing_policy = json.dumps(self.policy)
            for content in (b"corrupt pdf", b"", b"<html>error</html>", None):
                self.fake.contents["energy"] = content
                with self.subTest(configured=configured, content=content):
                    self.validate()
                    self.attach()
                    self.assertFalse(self.evidence.valid_extra_keys(self.unit))
                    self.assertFalse(self.fake.updates)

    def test_corrupt_history_cannot_be_replaced_rebound_or_made_public(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        self.fake.contents["energy"] = b"corrupt pdf"
        original = Row(self.fake.files["energy"])
        for changes in ({"attached_to_name": "OTHER"}, {"attached_to_field": "website_documents.other"},
                        {"is_private": 0}, {"attached_to_doctype": "CRM Lead"},
                        {"attached_to_doctype": None, "attached_to_name": None, "attached_to_field": None}):
            self.fake.files["energy"] = Row(dict(original, **changes))
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.validate()
            with self.assertRaises(ValidationError):
                self.attach()
        self.fake.files["energy"] = original
        self.file(name="duplicate", is_private=0)
        with self.assertRaises(ValidationError):
            self.validate()
        self.fake.files.pop("duplicate")
        self.unit.website_documents[0].file = "/private/files/replacement.pdf"
        self.file(name="replacement", url="/private/files/replacement.pdf")
        self.fake.contents["replacement"] = b"corrupt pdf"
        with self.assertRaises(ValidationError):
            self.validate()
        with self.assertRaises(ValidationError):
            self.attach()
        self.assertFalse(self.fake.updates)

    def test_saved_content_loss_under_claim_lock_survives_without_rebinding(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        for content in (b"corrupt pdf", FileNotFoundError("object removed")):
            self.fake.contents["energy"] = b"%PDF-1.7"
            self.fake.race = lambda name: self.fake.contents.update(energy=content)
            with self.subTest(content_type=type(content)):
                self.attach()
                self.assertFalse(self.evidence.valid_extra_keys(self.unit))
                self.assertFalse(self.fake.updates)
        self.fake.contents["energy"] = b"%PDF-1.7"
        self.fake.race = lambda name: self.fake.files["energy"].update(attached_to_name="OTHER")
        with self.assertRaises(ValidationError):
            self.attach()
        self.assertFalse(self.fake.updates)

    def test_corrupt_saved_file_identity_replacement_under_lock_is_rejected(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        def race(name):
            self.fake.files.pop(name)
            self.file(name="replacement")
            self.fake.contents["replacement"] = b"corrupt pdf"
        self.fake.race = race
        with self.assertRaises(ValidationError):
            self.attach()
        self.assertFalse(self.fake.updates)

    def test_removed_corrupt_history_cannot_be_rebound_or_made_public(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        self.policy["documents"].pop()
        self.fake.settings.listing_policy = json.dumps(self.policy)
        self.fake.contents["energy"] = b"corrupt pdf"
        original = Row(self.fake.files["energy"])
        for changes in ({"attached_to_name": "OTHER"}, {"attached_to_field": "website_documents.other"},
                        {"is_private": 0}, {"attached_to_name": None}):
            self.fake.files["energy"] = Row(dict(original, **changes))
            with self.subTest(changes=changes), self.assertRaises(ValidationError):
                self.validate()
            with self.assertRaises(ValidationError):
                self.attach()
        self.assertFalse(self.fake.updates)

    def test_removed_key_validation_bypasses_stale_read_only_batch(self):
        self.unit._previous = Unit(name="U1", website_documents=[Row(self.unit.website_documents[0])])
        self.policy["documents"].pop()
        batch = types.ModuleType("real_estate_crm_customs.readiness_batch")
        batch.active_batch = lambda: self.fail("Removed-row save must not use batch.")
        with patch.dict(sys.modules, {batch.__name__: batch}):
            self.validate()

    def test_child_row_identity_cannot_come_from_another_unit_or_table(self):
        self.unit.website_documents[0].name = "child-1"
        for saved in (Row(parent="U2", parenttype="Real Estate Unit", parentfield="website_documents"),
                      Row(parent="U1", parenttype="CRM Lead", parentfield="website_documents"),
                      Row(parent="U1", parenttype="Real Estate Unit", parentfield="owner_documents")):
            self.fake.children["child-1"] = saved
            with self.subTest(saved=saved), self.assertRaisesRegex(ValidationError, "another parent"):
                self.validate()
        self.fake.children["child-1"] = Row(parent="U1", parenttype="Real Estate Unit", parentfield="website_documents")
        self.validate()
        self.fake.children.clear()
        self.unit.website_documents[0].name = "new-child"
        self.validate()
        self.unit.website_documents[0].parent = "U2"
        with self.assertRaisesRegex(ValidationError, "another parent"):
            self.validate()

    def test_policy_disabled_custom_still_validates_optional_supplied_file(self):
        self.policy["documents"][-1]["trigger"] = "never"
        self.validate()
        self.fake.contents["energy"] = b"fake"
        with self.assertRaises(ValidationError):
            self.validate()

    def test_claim_rechecks_file_binding_under_lock_losing_race_never_rebinds(self):
        row = self.fake.files["energy"]
        row.update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        def race(name):
            row.update(attached_to_doctype="Real Estate Unit", attached_to_name="OTHER", attached_to_field="website_documents.energy_certificate")
        self.fake.race = race
        with self.assertRaisesRegex(ValidationError, "attached elsewhere|changed"):
            self.attach()
        self.assertEqual(row.attached_to_name, "OTHER")
        self.assertFalse(self.fake.updates)
        self.assertTrue(self.fake.locks)

    def test_claim_rechecks_content_and_duplicate_url_under_lock(self):
        for race in (lambda name: self.fake.contents.update(energy=b"corrupt"),
                     lambda name: self.file(name="duplicate")):
            self.fake.files.pop("duplicate", None)
            self.fake.contents["energy"] = b"%PDF-1.7"
            self.fake.files["energy"].update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
            self.fake.race = race
            with self.assertRaises(ValidationError):
                self.attach()
            self.assertFalse(self.fake.updates)

    def test_claim_denies_unconfigured_key_even_if_directly_called(self):
        self.fake.settings.listing_policy = json.dumps(listing_policy.get_policy({}))
        self.fake.files["energy"].update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        with self.assertRaisesRegex(ValidationError, "not configured"):
            self.attach()
        self.assertFalse(self.fake.updates)

    def test_batch_reads_use_full_row_file_document_not_query_by_name(self):
        batch = types.ModuleType("real_estate_crm_customs.readiness_batch")
        batch.active_batch = lambda: Row(files={"/private/files/energy.pdf": [Row(self.fake.files["energy"])]})
        with patch.dict(sys.modules, {batch.__name__: batch}):
            self.assertEqual(self.evidence.valid_extra_keys(self.unit), {"energy_certificate"})
        self.assertFalse(self.fake.queries)
        self.assertEqual(len(self.fake.doc_calls[0]), 1)
        self.assertEqual(self.fake.doc_calls[0][0]["doctype"], "File")
        self.assertEqual(self.fake.doc_calls[0][0]["name"], "energy")

    def test_batch_and_single_reads_have_identical_validation(self):
        batch = types.ModuleType("real_estate_crm_customs.readiness_batch")
        for changes in ({}, {"attached_to_name": "OTHER"}, {"attached_to_field": "unit_layout"}, {"is_private": 0}):
            original = Row(self.fake.files["energy"])
            self.fake.files["energy"].update(changes)
            expected = self.evidence.valid_extra_keys(self.unit)
            batch.active_batch = lambda: Row(files={"/private/files/energy.pdf": [Row(self.fake.files["energy"])]})
            with patch.dict(sys.modules, {batch.__name__: batch}):
                self.assertEqual(self.evidence.valid_extra_keys(self.unit), expected)
            self.fake.files["energy"] = original
        batch.active_batch = lambda: Row(files={"/private/files/energy.pdf": [Row(self.fake.files["energy"]), Row(self.fake.files["energy"])]})
        with patch.dict(sys.modules, {batch.__name__: batch}):
            self.assertFalse(self.evidence.valid_extra_keys(self.unit))

    def test_validation_and_claim_never_trust_read_only_batch(self):
        batch = types.ModuleType("real_estate_crm_customs.readiness_batch")
        batch.active_batch = lambda: self.fail("Claims/validation must not consult read-only batch.")
        self.fake.files["energy"].update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        with patch.dict(sys.modules, {batch.__name__: batch}):
            self.validate()
            self.assertEqual(self.evidence.valid_extra_keys(self.unit, allow_staged=True), {"energy_certificate"})
            self.attach()
        self.assertTrue(self.fake.updates)

    def test_malformed_child_rows_and_bound_size_fail_closed(self):
        for rows in ([None], ["malformed"], [Row(document_key=[], file={})], {"document_key": "bad"},
                     [Row(self.unit.website_documents[0])] * (listing_policy.MAX_DOCUMENTS + 1)):
            self.unit.website_documents = rows
            with self.subTest(rows_type=type(rows)), self.assertRaises(ValidationError):
                self.validate()
            self.assertFalse(self.evidence.valid_extra_keys(self.unit))

    def test_schema_has_exactly_required_custom_key_and_attach_fields_and_controller(self):
        folder = APP / "real_estate_crm_customs/doctype/real_estate_website_document"
        schema = json.loads((folder / "real_estate_website_document.json").read_text())
        self.assertEqual(schema["field_order"], ["document_key", "file"])
        self.assertEqual([(field["fieldname"], field["fieldtype"], field["reqd"]) for field in schema["fields"]],
                         [("document_key", "Data", 1), ("file", "Attach", 1)])
        self.assertEqual(schema["istable"], 1)
        self.assertEqual(schema["permissions"], [])
        self.assertEqual(schema["allow_import"], 0)
        self.assertIn("class RealEstateWebsiteDocument(Document)", (folder / "real_estate_website_document.py").read_text())
        self.assertTrue((folder / "__init__.py").exists())


if __name__ == "__main__":
    unittest.main()
