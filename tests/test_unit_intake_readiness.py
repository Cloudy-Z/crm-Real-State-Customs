"""December Unit domain tests; no bench/site required."""

import ast
from datetime import date
from decimal import Decimal, InvalidOperation
import hashlib
import importlib.util
import json
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

from real_estate_crm_customs.unit_financials import UnitFinancialError, calculate_unit_financials

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / "real_estate_crm_customs"
UNIT_PATH = APP / "real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py"


class Error(Exception):
    pass


class Row(dict):
    __getattr__ = dict.get
    __setattr__ = dict.__setitem__


class Meta:
    def has_field(self, key):
        return True

    def get_label(self, key):
        return key


class Doc(Row):
    def __init__(self, **values):
        super().__init__(values)
        self.setdefault("_new", False)
        self.setdefault("_changed", set())
        self.meta = Meta()

    def is_new(self):
        return self["_new"]

    def has_value_changed(self, field):
        return field in self["_changed"]

    def get_doc_before_save(self):
        return self.get("_previous")

    def set(self, key, value):
        self[key] = value

    def check_permission(self, permission):
        if self.get("_denied"):
            raise Error("Permission denied")


class DB:
    def __init__(self):
        self.types = {
            "Apartment": Row(name="Apartment", is_active=1, unit_category="Residential", can_exist_outside_compound=0, room_counts_applicable=1),
            "Residential Land": Row(name="Residential Land", is_land=1, is_active=1, unit_category="Land / Plots", can_exist_outside_compound=1, room_counts_applicable=0),
        }
        self.projects = {"P1": Row(name="P1", destination="Cairo", developer="Dev")}
        self.files = {}
        self.docs = {}
        self.duplicate = None
        self.sql_calls = []
        self.updates = []
        self.owner_intent = "Sell"
        self.series = {}

    def get_value(self, doctype, name, fields=None, as_dict=False):
        if doctype == "Real Estate Unit Type":
            row = self.types.get(name)
        elif doctype == "Real Estate Project":
            row = self.projects.get(name)
        elif doctype == "Real Estate Destination":
            row = Row(name=name, country="Egypt") if name in ("Cairo", "Coast") else None
        elif doctype == "CRM Lead":
            row = Row(owner_intent=self.owner_intent, party_type="Owner")
        elif doctype == "Real Estate Unit":
            return self.duplicate
        else:
            return None
        if as_dict:
            return row
        return row.get(fields) if row else None

    def exists(self, doctype, filters=None):
        if doctype == "Real Estate Unit Type":
            return filters in self.types
        if doctype == "Real Estate Destination":
            return filters in ("Cairo", "Coast")
        if doctype == "Real Estate Unit":
            return False
        return True

    def has_column(self, *args):
        return True

    def sql(self, query, values=None):
        self.sql_calls.append((query, values))
        return []

    def set_value(self, doctype, name, values, *args, **kwargs):
        self.updates.append((doctype, name, values))
        if doctype == "File":
            self.files[name].update(values)


class Frappe(types.ModuleType):
    ValidationError = Error
    PermissionError = Error
    DoesNotExistError = Error

    def __init__(self):
        super().__init__("frappe")
        self.db = DB()
        self.session = Row(user="agent@example.com")
        self.flags = Row(in_migrate=False)
        self._ = lambda text: text
        self.fixture_dir = tempfile.TemporaryDirectory()
        self.pdf_path = Path(self.fixture_dir.name) / "layout.pdf"
        self.pdf_path.write_bytes(b"%PDF-1.7\nfixture\n%%EOF")
        self.image_path = Path(self.fixture_dir.name) / "photo.png"
        from PIL import Image
        Image.new("RGB", (4, 4), "white").save(self.image_path)

    def throw(self, message, exc=None):
        raise Error(message)

    def whitelist(self):
        return lambda method: method

    def get_meta(self, doctype):
        return Meta()

    def get_all(self, doctype, filters=None, fields=None, **kwargs):
        if doctype == "File":
            return [row for row in self.db.files.values() if row.get("file_url") == filters["file_url"]]
        return []

    def get_doc(self, doctype, name):
        if doctype == "File":
            row = self.db.files[name]
            path = self.image_path if row.get("file_url", "").endswith((".jpg", ".png")) else self.pdf_path
            def content():
                if row.get("broken"):
                    raise FileNotFoundError("File has been removed")
                return path.read_bytes()
            return types.SimpleNamespace(get_content=content)
        return self.db.docs[name]


def getdate(value):
    return date.fromisoformat(str(value)) if not isinstance(value, date) else value


def load_readiness(fake):
    utils = types.ModuleType("frappe.utils")
    utils.getdate = getdate
    utils.nowdate = lambda: "2026-12-10"
    with patch.dict(sys.modules, {"frappe": fake, "frappe.utils": utils}):
        spec = importlib.util.spec_from_file_location("unit_readiness_under_test", APP / "inventory_readiness.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    return module


def load_controller(fake):
    tree = ast.parse(UNIT_PATH.read_text())
    nodes = [node for node in tree.body if isinstance(node, (ast.Assign, ast.ClassDef, ast.FunctionDef))]
    module = ast.Module(body=nodes, type_ignores=[])
    ast.fix_missing_locations(module)
    ns = dict(frappe=fake, _=lambda text: text, Document=Doc, Decimal=Decimal,
              InvalidOperation=InvalidOperation, re=re, hashlib=hashlib,
              UnitFinancialError=UnitFinancialError, calculate_unit_financials=calculate_unit_financials,
              unit_mutation_active=lambda: False, is_owner_role=lambda value: value == "Owner", OWNER_ROLE="Owner",
              market_rules=lambda: {"independent_pricing": True, "resale_rent": True},
              getdate=getdate, nowdate=lambda: "2026-12-10")
    exec(compile(module, str(UNIT_PATH), "exec"), ns)
    return ns


class UnitDomainTests(unittest.TestCase):
    def setUp(self):
        self.fake = Frappe()
        self.addCleanup(self.fake.fixture_dir.cleanup)
        self.ns = load_controller(self.fake)

    def test_unpriced_sale_rent_and_dual_purpose_can_save(self):
        for purpose in ("For Sale", "For Rent", "For Sale or Rent"):
            doc = Doc(_new=True, inventory_type="Resale", owner_lead="O", listing_purpose=purpose)
            self.ns["set_financial_values"](doc)
            self.ns["validate_listing_purpose"](doc)
            self.ns["validate_rental_rates"](doc)
            self.assertIsNone(doc.total_selling_price)
            self.assertIsNone(doc.total_gross)
            self.assertEqual(doc.sale_price_set, 0)

    def test_currency_default_zeros_do_not_establish_a_price(self):
        doc = Doc(_new=True, paid=0, remaining=0, over_price=0)
        self.ns["set_financial_values"](doc)
        self.assertIsNone(doc.total_selling_price)
        self.assertEqual(doc.sale_price_set, 0)

    def test_paid_maintenance_alone_does_not_establish_sale_price(self):
        for values in ({}, {"paid": 0, "over_price": 0, "remaining": 0, "sale_price_set": 1}):
            doc = Doc(_new=True, paid_maintenance=100, maintenance_included=1, **values)
            self.ns["set_financial_values"](doc)
            self.assertIsNone(doc.total_selling_price)
            self.assertEqual(doc.sale_price_set, 0)
            self.assertEqual(doc.total_maintenance, 100)

    def test_legacy_flag_and_explicit_over_type_changes(self):
        doc = Doc(_new=True, paid=100, over_price=81.25, remaining=1000, over_is_gross="1")
        self.ns["set_financial_values"](doc)
        self.assertEqual(doc.over_type, "Gross")
        self.assertEqual(doc.over_net, 50)
        doc._new = False
        doc._changed = {"over_is_gross"}
        doc.over_is_gross = 0
        self.ns["set_financial_values"](doc)
        self.assertEqual(doc.over_type, "Net")
        self.assertEqual(doc.over_net, 81.25)

    def test_status_only_edit_preserves_historical_blank_or_existing_totals(self):
        for total in (None, 1234):
            doc = Doc(_new=False, status="Available", project=None, physical_unit_type=None,
                      total_gross=total, total_selling_price=None, _changed={"delivery_date"}, delivery_date="2027-01-01")
            self.ns["RealEstateUnit"].before_validate(doc)
            self.assertEqual(doc.total_gross, total)
            self.assertIsNone(doc.total_selling_price)

    def test_closed_financials_and_derived_total_tampering_are_rejected(self):
        for previous in (Doc(status="Sold"), Doc(status="Rented"), Doc(status="Available", sold_interest="I1")):
            doc = Doc(_previous=previous, _changed={"over_price"})
            with self.assertRaisesRegex(Error, "Historical closed"):
                self.ns["validate_financial_mutation"](doc)
        with self.assertRaisesRegex(Error, "calculated"):
            self.ns["validate_financial_mutation"](Doc(_previous=Doc(status="Available"), _changed={"total_gross"}))

    def test_owner_initial_assignment_allowed_but_change_or_clear_rejected(self):
        for owner in (None, "O2"):
            with self.assertRaisesRegex(Error, "cannot be changed"):
                self.ns["validate_owner_immutability"](Doc(owner_lead=owner, _previous=Doc(owner_lead="O1"), _changed={"owner_lead"}))
        self.ns["validate_owner_immutability"](Doc(owner_lead="O1", _previous=Doc(owner_lead=None), _changed={"owner_lead"}))

    def test_standalone_requires_configured_type_and_explicit_destination(self):
        self.ns["validate_unit_location"](Doc(physical_unit_type="Residential Land", destination="Cairo"))
        for doc in (Doc(physical_unit_type="Apartment", destination="Cairo"), Doc(physical_unit_type="Residential Land")):
            with self.assertRaises(Error):
                self.ns["validate_unit_location"](doc)

    def test_project_removal_clears_stale_projections_and_requires_explicit_place(self):
        doc = Doc(project=None, destination="Cairo", developer="Dev", master_compound="P1",
                  _previous=Doc(project="P1", destination="Cairo"))
        self.ns["set_parent_projections"](doc)
        self.assertIsNone(doc.destination)
        self.assertIsNone(doc.developer)
        self.assertIsNone(doc.master_compound)
        doc.destination = "Coast"
        self.ns["set_parent_projections"](doc)
        self.assertEqual(doc.destination, "Coast")

    def test_standalone_number_identity_is_scoped_to_destination(self):
        one = Doc(unit_number=" A1 ", destination="Cairo", project=None)
        two = Doc(unit_number="A1", destination="Coast", project=None)
        self.ns["validate_unit_number"](one)
        self.ns["validate_unit_number"](two)
        self.assertNotEqual(one.unit_identity_key, two.unit_identity_key)
        self.assertTrue(any("for update" in query for query, _args in self.fake.db.sql_calls))
        self.fake.db.duplicate = "OTHER"
        with self.assertRaisesRegex(Error, "already exists"):
            self.ns["validate_unit_number"](one)

    def test_standalone_sku_uses_atomic_series_and_stable_namespace(self):
        naming = types.ModuleType("frappe.model.naming")
        def getseries(key, width):
            self.fake.db.series[key] = self.fake.db.series.get(key, 0) + 1
            return str(self.fake.db.series[key]).zfill(width)
        naming.getseries = getseries
        with patch.dict(sys.modules, {"frappe.model.naming": naming}):
            first = self.ns["generate_unit_sku"](Doc(project=None, physical_unit_type="Residential Land"))
            second = self.ns["generate_unit_sku"](Doc(project=None, physical_unit_type="Residential Land", destination="Coast"))
        self.assertEqual(first, "STND-00000001")
        self.assertEqual(second, "STND-00000002")

    def test_ordinary_owner_insert_cannot_mark_itself_listed_or_sold(self):
        doc = Doc(_new=True, owner_lead="O1", listing_status="Listed", listing_purpose="For Sale")
        self.ns["initialize_owner_intake"](doc)
        self.assertEqual(doc.listing_status, "Pricing Requested")
        self.assertEqual(doc.pricing_method, "Owner Price")
        doc = Doc(_new=True, owner_lead="O1", listing_purpose="For Sale", total_selling_price=100)
        self.ns["initialize_owner_intake"](doc)
        self.assertEqual(doc.listing_status, "Documents Pending")
        with self.assertRaisesRegex(Error, "start Available"):
            self.ns["initialize_owner_intake"](Doc(_new=True, owner_lead="O1", status="Sold"))

    def test_owner_listing_approval_keeps_positive_sale_and_rent_price_gate(self):
        from test_owner_listing_workflow import owner_rules, Row as OwnerRow

        rules, _fake = owner_rules()
        gate = rules["_listing_gate_errors"]
        for purpose in ("For Sale", "For Rent", "For Sale or Rent"):
            unit = OwnerRow(listing_purpose=purpose, total_selling_price=None,
                            rental_monthly_rate=None, owner_documents=[])
            self.assertTrue(any("price" in message.lower() for message in gate(unit)))
        dual = OwnerRow(listing_purpose="For Sale or Rent", sale_price_status="Approved", total_selling_price=100,
                        rental_monthly_rate=None, owner_documents=[])
        self.assertFalse(any("price" in message.lower() for message in gate(dual)))
        dual["rental_monthly_rate"] = 10
        self.assertFalse(any("price" in message.lower() for message in gate(dual)))

    def test_non_finite_negative_and_fractional_counts_rejected(self):
        for field, value in (("bedrooms", -1), ("bathrooms", 1.5), ("bua", "NaN"), ("land_area", "bad")):
            with self.subTest(field=field), self.assertRaises(Error):
                self.ns["validate_non_negative_details"](Doc(**{field: value}))
        for value in ("NaN", "Infinity", "bad", -1):
            with self.subTest(value=value), self.assertRaises(Error):
                self.ns["validate_rental_rates"](Doc(listing_purpose="For Rent", rental_monthly_rate=value))


class ReadinessTests(unittest.TestCase):
    def setUp(self):
        self.fake = Frappe()
        self.addCleanup(self.fake.fixture_dir.cleanup)
        self.mod = load_readiness(self.fake)
        self.unit = Doc(name="U1", unit_number="A1", sku="P1-APT-01", physical_unit_type="Apartment",
            unit_category="Residential", destination="Cairo", developer="Dev", project="P1",
            inventory_type="Primary", finishing_type="Fully Finished", delivery_date="2027-01-01",
            status="Available", listing_purpose="For Sale", sale_price_set=1, total_selling_price=100,
            area_uom="Sq M", bua=100, bedrooms=0, bathrooms=1, room_counts_confirmed=1,
            installments_status="None", remaining=0, unit_layout="/private/files/layout.pdf")
        self.file("layout", "unit_layout", self.unit.unit_layout)
        self.fake.db.docs["U1"] = self.unit

    def file(self, name, field, url, **overrides):
        row = Row(name=name, file_url=url, is_private=1, owner=self.fake.session.user,
                  attached_to_doctype="Real Estate Unit", attached_to_name="U1", attached_to_field=field)
        row.update(overrides)
        self.fake.db.files[name] = row
        return row

    def test_offplan_needs_private_building_design_but_not_a_photo_or_sheet(self):
        result = self.mod.inventory_readiness(self.unit)
        self.assertEqual(result, {"ready": True, "missing": [], "side_readiness": {"Buy": {"ready": True, "missing": []}}, "packet_ready": False, "packet_missing": ["building_design"]})
        self.unit.building_design = "/private/files/design.pdf"
        row = self.file("design", "building_design", self.unit.building_design)
        self.assertTrue(self.mod.inventory_readiness(self.unit)["packet_ready"])
        for facts in ({"is_private": 0}, {"attached_to_name": "U2"}, {"attached_to_field": "unit_layout"}, {"broken": True}):
            with self.subTest(facts=facts):
                self.fake.db.files["design"] = Row(**dict(row, **facts))
                self.assertIn("building_design", self.mod.inventory_readiness(self.unit)["packet_missing"])
                with self.assertRaises(Error):
                    self.mod.validate_inventory_evidence(self.unit)
        self.assertTrue(self.mod.unit_is_inventory_ready(self.unit, "Buy"))

    def test_explicit_empty_land_only_waives_layout_and_finishing(self):
        self.unit.update(project=None, developer=None, physical_unit_type="Residential Land", unit_category="Land / Plots",
                         bua=0, land_area=650, bedrooms=0, bathrooms=0, unit_layout=None, finishing_type=None)
        result = self.mod.inventory_readiness(self.unit)
        self.assertIn("unit_layout", result["packet_missing"])
        self.assertIn("finishing_type", result["missing"])
        self.unit.is_empty_land = 1
        result = self.mod.inventory_readiness(self.unit)
        self.assertTrue(result["ready"])
        self.assertEqual(result["packet_missing"], ["building_design"])
        self.unit.delivery_date = "2026-12-10"
        self.unit.handover_confirmed = 1
        self.unit.installments_status = "Outstanding"
        self.assertEqual(set(self.mod.inventory_readiness(self.unit)["packet_missing"]), {"unit_photo", "payment_sheet"})
        self.unit.unit_photo = "/private/files/rtm.jpg"
        self.unit.payment_sheet = "/private/files/sheet.pdf"
        self.file("rtm", "unit_photo", self.unit.unit_photo)
        self.file("sheet", "payment_sheet", self.unit.payment_sheet)
        self.assertTrue(self.mod.inventory_readiness(self.unit)["packet_ready"])
        self.unit.bua = 80
        self.assertIn("empty_land_consistency", self.mod.inventory_readiness(self.unit)["missing"])

    def test_misclassified_empty_land_and_aliased_layout_never_waive_evidence(self):
        self.unit.update(is_empty_land=1, bua=0, land_area=100, bedrooms=0, bathrooms=0, unit_layout=None)
        result = self.mod.inventory_readiness(self.unit)
        self.assertFalse(result["ready"])
        self.assertIn("unit_layout", result["packet_missing"])
        self.unit.update(is_empty_land=0, building_design="/private/files/layout.pdf", unit_layout="/private/files/layout.pdf")
        with self.assertRaises(Error):
            self.mod.validate_inventory_evidence(self.unit)
        self.assertEqual(set(self.mod.inventory_readiness(self.unit)["packet_missing"]), {"unit_layout", "building_design"})

    def test_invalid_date_never_guesses_a_media_type(self):
        for value in (None, "not-a-date", "0000-00-00"):
            with self.subTest(value=value):
                self.unit.delivery_date = value
                result = self.mod.inventory_readiness(self.unit)
                self.assertIn("valid_delivery_date" if value else "delivery_date", result["missing"])
                self.assertFalse({"building_design", "unit_photo"}.intersection(result["packet_missing"]))

    def test_empty_land_requires_area_and_active_consistent_type(self):
        self.unit.update(physical_unit_type="Residential Land", unit_category="Land / Plots", is_empty_land=1,
                         bedrooms=0, bathrooms=0, bua=0, land_area=0, unit_layout=None)
        self.assertIn("positive_area", self.mod.inventory_readiness(self.unit)["missing"])
        self.unit.land_area = 150
        self.unit.unit_category = "Residential"
        self.assertIn("unit_layout", self.mod.inventory_readiness(self.unit)["packet_missing"])
        self.unit.unit_category = "Land / Plots"
        self.fake.db.types["Residential Land"].is_active = 0
        self.assertIn("unit_layout", self.mod.inventory_readiness(self.unit)["packet_missing"])

    def test_date_rollover_is_live_not_stored_delivery_status(self):
        self.unit.delivery_status = "Off Plan"
        self.unit.delivery_date = "2026-12-10"
        self.unit.handover_confirmed = 1
        self.assertTrue(self.mod.unit_is_inventory_ready(self.unit))
        self.assertIn("unit_photo", self.mod.inventory_readiness(self.unit)["packet_missing"])
        self.assertFalse(self.mod.inventory_readiness(self.unit)["packet_ready"])
        self.unit.unit_photo = "/private/files/photo.jpg"
        self.file("photo", "unit_photo", self.unit.unit_photo)
        self.assertTrue(self.mod.unit_is_inventory_ready(self.unit))
        self.fake.db.files["photo"]["is_private"] = 0
        self.assertIn("unit_photo", self.mod.inventory_readiness(self.unit)["packet_missing"])

    def test_internal_inventory_can_be_ready_without_marketing_packet(self):
        self.unit.unit_layout = None
        self.unit.installments_status = "Unknown"
        self.unit.remaining = 50
        self.unit.delivery_date = "2026-12-10"
        self.unit.handover_confirmed = 1
        result = self.mod.inventory_readiness(self.unit)
        self.assertTrue(result["ready"])
        self.assertEqual(result["missing"], [])
        self.assertFalse(result["packet_ready"])
        for reason in ("unit_layout", "payment_sheet", "installments_status", "unit_photo"):
            self.assertIn(reason, result["packet_missing"])

    def test_remaining_installments_require_sheet_even_if_claimed_none(self):
        self.unit.remaining = 50
        missing = self.mod.inventory_readiness(self.unit)["packet_missing"]
        self.assertIn("payment_sheet", missing)
        self.assertIn("installments_status_consistency", missing)
        self.unit.installments_status = "Outstanding"
        self.unit.payment_sheet = "/private/files/sheet.pdf"
        self.file("sheet", "payment_sheet", self.unit.payment_sheet)
        self.assertTrue(self.mod.unit_is_inventory_ready(self.unit))

    def test_unknown_installments_and_legacy_rows_never_silently_ready(self):
        self.unit.installments_status = None
        self.assertIn("installments_status", self.mod.inventory_readiness(self.unit)["packet_missing"])
        legacy = Doc(name="OLD", status="Available", total_gross=100)
        result = self.mod.inventory_readiness(legacy)
        self.assertFalse(result["ready"])
        self.assertIn("unit_layout", result["packet_missing"])
        self.assertIn("installments_status", result["packet_missing"])

    def test_unavailable_unpriced_or_unconfirmed_rooms_not_ready(self):
        for values, reason in (({"status": "Reserved"}, "available"), ({"status": "Sold"}, "available"),
            ({"sale_price_set": 0}, "positive_sale_price"), ({"total_selling_price": 0}, "positive_sale_price"),
            ({"room_counts_confirmed": 0}, "room_counts_confirmed"), ({"bedrooms": None}, "bedrooms")):
            unit = Doc(**dict(self.unit, **values))
            self.assertIn(reason, self.mod.inventory_readiness(unit)["missing"])

    def test_standalone_land_does_not_need_fabricated_room_counts(self):
        self.unit.update(project=None, developer=None, physical_unit_type="Residential Land", unit_category="Land / Plots",
                         room_counts_confirmed=0, bedrooms=None, bathrooms=None)
        self.assertTrue(self.mod.unit_is_inventory_ready(self.unit))

    def test_external_broken_wrong_unit_or_wrong_evidence_file_fails_closed(self):
        for overrides in ({"attached_to_name": "OTHER"}, {"attached_to_doctype": "Real Estate Project"},
                          {"attached_to_field": "listing_agreement_file"}, {"is_private": 0}, {"broken": True}):
            with self.subTest(overrides=overrides):
                original = Row(self.fake.db.files["layout"])
                self.fake.db.files["layout"].update(overrides)
                self.assertIn("unit_layout", self.mod.inventory_readiness(self.unit)["packet_missing"])
                self.fake.db.files["layout"] = original
        self.unit.unit_layout = "https://external.test/plan.pdf"
        self.assertIn("unit_layout", self.mod.inventory_readiness(self.unit)["packet_missing"])

    def test_mislabeled_photo_or_pdf_bytes_do_not_satisfy_evidence(self):
        self.unit.delivery_date = "2026-12-10"
        self.unit.handover_confirmed = 1
        self.unit.unit_photo = "/private/files/photo.jpg"
        self.file("photo", "unit_photo", self.unit.unit_photo)
        self.fake.image_path.write_text("This is not an image")
        self.assertIn("unit_photo", self.mod.inventory_readiness(self.unit)["packet_missing"])
        self.fake.pdf_path.write_text("This is not a PDF")
        self.assertIn("unit_layout", self.mod.inventory_readiness(self.unit)["packet_missing"])

    def test_private_unbound_current_user_upload_can_save_then_is_claimed(self):
        row = self.fake.db.files["layout"]
        row.update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None)
        self.mod.validate_inventory_evidence(self.unit)
        self.assertIn("unit_layout", self.mod.inventory_readiness(self.unit)["packet_missing"])
        self.mod.attach_inventory_evidence(self.unit)
        self.assertEqual(row.attached_to_name, "U1")
        self.assertEqual(row.attached_to_field, "unit_layout")
        self.assertTrue(self.mod.unit_is_inventory_ready(self.unit))

    def test_other_users_staged_upload_and_legal_alias_cannot_be_claimed(self):
        row = self.fake.db.files["layout"]
        row.update(attached_to_doctype=None, attached_to_name=None, attached_to_field=None, owner="other@example.com")
        with self.assertRaises(Error):
            self.mod.validate_inventory_evidence(self.unit)
        row.owner = self.fake.session.user
        self.unit.listing_agreement_file = self.unit.unit_layout
        with self.assertRaises(Error):
            self.mod.validate_inventory_evidence(self.unit)

    def test_draft_bound_upload_is_claimable_but_unsaved_draft_never_ready(self):
        row = self.fake.db.files["layout"]
        row.update(attached_to_name=None)
        self.mod.validate_inventory_evidence(self.unit)
        self.mod.attach_inventory_evidence(self.unit)
        self.unit._new = True
        self.assertIn("saved_unit", self.mod.inventory_readiness(self.unit)["missing"])

    def test_dual_purpose_checks_both_unless_deal_type_specified(self):
        self.unit.update(inventory_type="Resale", owner_lead="O1", listing_status="Listed",
                         next_verification_due="2027-01-01",
                         listing_purpose="For Sale or Rent", rental_monthly_rate=None)
        owner = types.ModuleType("real_estate_crm_customs.owner_workflow")
        owner.unit_is_buyer_eligible = lambda unit: True
        owner._listing_gate_errors = lambda unit, deal_type=None: []
        with patch.dict(sys.modules, {"real_estate_crm_customs.owner_workflow": owner}):
            self.assertIn("positive_rent", self.mod.inventory_readiness(self.unit)["missing"])
            self.assertTrue(self.mod.unit_is_inventory_ready(self.unit, "Buy"))
            self.unit.rental_monthly_rate = 50
            self.assertTrue(self.mod.unit_is_inventory_ready(self.unit))
            self.unit.listing_status = None
            self.assertIn("owner_listing_status", self.mod.inventory_readiness(self.unit)["missing"])
            self.unit.listing_status = "Listed"
            owner._listing_gate_errors = lambda unit, deal_type=None: ["expired agreement"]
            self.assertIn("owner_listing_eligibility", self.mod.inventory_readiness(self.unit)["missing"])
            self.unit.next_verification_due = "2026-11-01"
            self.assertIn("owner_verification_current", self.mod.inventory_readiness(self.unit)["missing"])

    def test_read_api_is_permission_checked_and_returns_no_private_urls(self):
        result = self.mod.get_inventory_readiness("U1")
        self.assertEqual(set(result), {"ready", "missing", "side_readiness", "packet_ready", "packet_missing"})
        self.assertNotIn("/private/", json.dumps(result))
        self.unit._denied = True
        with self.assertRaises(Error):
            self.mod.get_inventory_readiness("U1")
        self.fake.session.user = "Guest"
        with self.assertRaises(Error):
            self.mod.get_inventory_readiness("U1")


class SchemaAndMigrationTests(unittest.TestCase):
    def test_unit_schema_contract(self):
        schema = json.loads(UNIT_PATH.with_suffix(".json").read_text())
        fields = {field["fieldname"]: field for field in schema["fields"]}
        for field in ("project", "bedrooms", "bathrooms", "paid", "over_price", "remaining"):
            self.assertFalse(fields[field].get("reqd"))
            self.assertFalse(fields[field].get("mandatory_depends_on"))
        self.assertEqual(fields["over_type"]["options"], "\nNet\nGross")
        self.assertEqual(fields["unit_identity_key"]["unique"], 1)
        self.assertEqual(fields["sku"]["unique"], 1)
        self.assertFalse(fields["listing_purpose"].get("hidden"))
        self.assertEqual(fields["reentry_hold"]["fieldtype"], "Check")
        self.assertEqual(fields["reentry_hold"]["read_only"], 1)
        self.assertEqual(fields["fast_selling"]["fieldtype"], "Check")
        for field in ("total_selling_price", "total_at_contract", "over_gross", "total_maintenance"):
            self.assertEqual(fields[field]["read_only"], 1)
        self.assertEqual(set(schema["field_order"]), set(fields))

    def test_patch_never_reprices_or_auto_approves_history(self):
        source = (APP / "patches/v16_0/unit_intake_financial_readiness.py").read_text()
        self.assertNotIn("calculate_unit_financials(", source)
        self.assertNotIn('"total_gross"', source)
        self.assertNotIn('"total_selling_price"', source)
        self.assertNotIn('"sale_price_set"', source)
        self.assertNotIn("frappe.db.commit", source)
        self.assertIn("savepoint", source)
        self.assertIn("update_modified=False", source)


if __name__ == "__main__":
    unittest.main()
