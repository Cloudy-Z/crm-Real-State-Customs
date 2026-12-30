"""Explicit empty-land intake and additive master migration; no bench required."""

import ast
import configparser
from pathlib import Path
import types
import unittest
from unittest.mock import patch

from test_unit_intake_readiness import APP, Doc, Error, Frappe, Row, load_controller


UNIT_DIR = APP / "real_estate_crm_customs/doctype/real_estate_unit"
TYPE_DIR = APP / "real_estate_crm_customs/doctype/real_estate_unit_type"
PATCH_NAME = "real_estate_crm_customs.patches.v16_0.land_unit_intake"


def schema(path):
    import json
    return json.loads(path.read_text())


def master_rules(fake):
    path = APP / "master_data.py"
    nodes = [node for node in ast.parse(path.read_text()).body
             if isinstance(node, (ast.Assign, ast.FunctionDef))]
    namespace = {"frappe": fake}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
    return namespace


class LandSchemaTests(unittest.TestCase):
    def test_native_desk_core_is_exactly_three_columns_before_metadata(self):
        unit = schema(UNIT_DIR / "real_estate_unit.json")
        order = unit["field_order"]
        fields = {field["fieldname"]: field for field in unit["fields"]}
        expected = [
            ["unit_category", "inventory_type", "physical_unit_type", "destination",
             "developer", "project", "finishing_type", "delivery_date", "unit_number"],
            ["floor", "number_of_floors", "bua", "area_uom", "land_area", "garden_area",
             "roof_area", "terrace_area"],
            ["bedrooms", "bathrooms", "has_nanny_room", "has_driver_room",
             "has_storage_room", "has_parking", "status"],
        ]
        columns = [[]]
        for name in order[1:order.index("ownership_section")]:
            if fields[name]["fieldtype"] == "Column Break":
                columns.append([])
            else:
                self.assertNotEqual(fields[name]["fieldtype"], "Section Break")
                columns[-1].append(name)
        self.assertEqual(columns, expected)
        self.assertEqual(fields["unit_number"]["label"], "Unit Number (per contract)")
        self.assertEqual(fields["unit_number"]["reqd"], 1)
        self.assertEqual(set(order), set(fields))
        self.assertEqual(len(order), len(set(order)))
        for name in ("is_empty_land", "fast_selling", "room_counts_confirmed",
                     "master_compound", "delivery_status", "owner_lead", "sku"):
            self.assertGreater(order.index(name), order.index("ownership_section"))

    def test_finishing_is_conditional_without_retroactive_mandatory_metadata(self):
        unit = schema(UNIT_DIR / "real_estate_unit.json")
        fields = {field["fieldname"]: field for field in unit["fields"]}
        self.assertFalse(fields["finishing_type"].get("reqd"))
        # Frappe v16 defaults a Select to its first option even on API insert.
        self.assertEqual(fields["finishing_type"]["options"].split("\n")[0], "")
        self.assertEqual(fields["finishing_type"]["mandatory_depends_on"],
                         "eval:doc.__islocal && !doc.is_empty_land")
        self.assertEqual(fields["finishing_type"]["depends_on"], "eval:!doc.is_empty_land")
        self.assertEqual(fields["finishing_type"]["read_only_depends_on"], "eval:!!doc.is_empty_land")
        self.assertEqual(fields["is_empty_land"]["fieldtype"], "Check")
        self.assertEqual(fields["is_empty_land"]["default"], "0")
        self.assertFalse(fields["is_empty_land"].get("read_only"))

    def test_building_design_matches_private_layout_attachment_contract(self):
        fields = {field["fieldname"]: field for field in schema(UNIT_DIR / "real_estate_unit.json")["fields"]}
        self.assertEqual(fields["building_design"]["fieldtype"], "Attach")
        self.assertIn("Private", fields["building_design"]["description"])
        for name in ("unit_layout", "building_design", "payment_sheet", "unit_photo"):
            self.assertFalse(fields[name].get("reqd"))
            self.assertFalse(fields[name].get("mandatory_depends_on"))

    def test_finance_and_pricing_remain_optional_and_ordered(self):
        unit = schema(UNIT_DIR / "real_estate_unit.json")
        order = unit["field_order"]
        fields = {field["fieldname"]: field for field in unit["fields"]}
        finance = ["financial_information_section", "paid", "remaining", "total_at_contract",
                   "over_price", "over_type", "over_is_gross", "over_net", "over_gross", "down_payment",
                   "column_break_financial", "property_tax", "commission", "total_price_net",
                   "maintenance_included", "paid_maintenance", "remaining_maintenance", "total_maintenance",
                   "total_selling_price", "total_gross", "sale_price_set", "maintenance", "price"]
        self.assertEqual(order[order.index(finance[0]):order.index("rental_information_section")], finance)
        self.assertEqual(fields["pricing_method"]["options"], "\nOwner Price\nAgent Pricing")
        for name in ("paid", "remaining", "over_price", "rental_monthly_rate", "rental_daily_rate", "project", "developer"):
            self.assertFalse(fields[name].get("reqd"))
        self.assertFalse(fields["listing_purpose"].get("hidden"))

    def test_land_applicability_is_manager_editable_and_other_flags_retained(self):
        unit_type = schema(TYPE_DIR / "real_estate_unit_type.json")
        fields = {field["fieldname"]: field for field in unit_type["fields"]}
        self.assertEqual(fields["is_land"]["fieldtype"], "Check")
        self.assertEqual(fields["is_land"]["default"], "0")
        self.assertFalse(fields["is_land"].get("read_only"))
        for name in ("can_exist_outside_compound", "room_counts_applicable"):
            self.assertIn(name, fields)
        permissions = {row["role"]: row for row in unit_type["permissions"]}
        self.assertTrue(permissions["Sales Manager"]["write"])
        self.assertTrue(permissions["System Manager"]["write"])
        self.assertFalse(permissions["Sales User"].get("write"))


class ExplicitLandIntakeTests(unittest.TestCase):
    def setUp(self):
        self.fake = Frappe()
        self.addCleanup(self.fake.fixture_dir.cleanup)
        self.fake.db.types["Residential Land"].is_land = 1
        self.fake.db.types["Apartment"].is_land = 0
        self.rules = load_controller(self.fake)

    def land(self, **values):
        defaults = dict(_new=True, physical_unit_type="Residential Land", is_empty_land=1,
                        delivery_date="2027-01-01", destination="Cairo", project=None,
                        inventory_type="Primary", unit_number="PLOT-01")
        defaults.update(values)
        return Doc(**defaults)

    def test_only_explicit_confirmed_land_waives_finishing(self):
        for flag in (1, "1", True):
            doc = self.land(is_empty_land=flag)
            self.rules["validate_empty_land"](doc)
            self.rules["validate_new_unit_completeness"](doc)
        for flag in (None, "", 0, "0", False):
            with self.subTest(flag=flag), self.assertRaisesRegex(Error, "Finishing Type"):
                self.rules["validate_new_unit_completeness"](self.land(is_empty_land=flag))

    def test_non_land_or_missing_type_cannot_bypass_checklist(self):
        for unit_type in ("Apartment", "Land Resort", None):
            doc = self.land(physical_unit_type=unit_type)
            self.assertFalse(self.rules["is_confirmed_empty_land"](doc))
            with self.subTest(unit_type=unit_type), self.assertRaisesRegex(Error, "only for a land"):
                self.rules["validate_unit"](doc)
        for flag in ("true", "yes", 2, "2"):
            with self.subTest(flag=flag), self.assertRaisesRegex(Error, "checkbox"):
                self.rules["validate_empty_land"](self.land(is_empty_land=flag))

    def test_confirmed_land_still_requires_type_and_delivery(self):
        with self.assertRaisesRegex(Error, "Delivery Date"):
            self.rules["validate_new_unit_completeness"](self.land(delivery_date=None))
        with self.assertRaisesRegex(Error, "Unit Type"):
                self.rules["validate_new_unit_completeness"](self.land(physical_unit_type=None))

    def test_new_empty_land_rejects_positive_building_and_room_details(self):
        for is_new in (True, False):
            for name in ("bua", "bedrooms", "bathrooms", "floor", "number_of_floors", "has_nanny_room", "has_driver_room", "has_storage_room"):
                with self.subTest(field=name, is_new=is_new), self.assertRaisesRegex(Error, "cannot have a positive"):
                    self.rules["validate_empty_land"](self.land(_new=is_new, **{name: 1}))
        for name in ("bua", "bedrooms", "bathrooms"):
            for value in ("NaN", "Infinity", "bad"):
                with self.subTest(field=name, value=value), self.assertRaises(Error):
                    self.rules["validate_empty_land"](self.land(**{name: value}))

    def test_blank_zero_and_land_area_do_not_invent_room_details(self):
        doc = self.land(bua=0, bedrooms=None, bathrooms=0, number_of_floors=0,
                        has_nanny_room=0, has_driver_room=0, has_storage_room=0, land_area=500,
                        finishing_type=None, paid=None, over_price=None, remaining=None)
        before = dict(doc)
        self.rules["validate_empty_land"](doc)
        self.rules["validate_new_unit_completeness"](doc)
        self.assertEqual(dict(doc), before)
        self.rules["set_financial_values"](doc)
        self.assertIsNone(doc.total_selling_price)
        self.assertEqual(doc.sale_price_set, 0)

    def test_existing_land_details_and_linked_compound_are_never_wiped(self):
        doc = self.land(_new=False, project="P1", developer="Dev", bua=250, bedrooms=3,
                        bathrooms=2, number_of_floors=2, has_nanny_room=1, finishing_type=None)
        before = dict(doc)
        with self.assertRaisesRegex(Error, "cannot have a positive"):
            self.rules["validate_empty_land"](doc)
        self.assertEqual(dict(doc), before)
        doc.is_empty_land = 0
        before = dict(doc)
        self.rules["validate_empty_land"](doc)
        self.rules["validate_new_unit_completeness"](doc)
        self.assertEqual(dict(doc), before)
        legacy = self.land(_new=False, is_empty_land=0, project="P1", finishing_type=None)
        self.rules["validate_empty_land"](legacy)
        self.rules["validate_new_unit_completeness"](legacy)

    def test_ordinary_land_keeps_finishing_and_may_have_building_details(self):
        doc = self.land(is_empty_land=0, bua=100, bedrooms=2, finishing_type="Core & Shell")
        self.rules["validate_empty_land"](doc)
        self.rules["validate_new_unit_completeness"](doc)
        doc.is_empty_land = None
        self.rules["validate_empty_land"](doc)

    def test_type_defaults_never_set_the_individual_unit_empty_flag(self):
        doc = self.land(is_empty_land=0)
        self.rules["set_dynamic_defaults"](doc)
        self.rules["sync_unit_category"](doc)
        self.assertEqual(doc.is_empty_land, 0)


class LandMigrationTests(unittest.TestCase):
    def setUp(self):
        self.rows = {
            "Land": Row(name="Land", is_land=0, can_exist_outside_compound=0, room_counts_applicable=1),
            "Residential Land": Row(name="Residential Land", is_land=0, can_exist_outside_compound=0, room_counts_applicable=1),
            "Tourism Development Land": Row(name="Tourism Development Land", is_land=0),
            "Land Resort": Row(name="Land Resort", is_land=0),
            "Manager Custom Plot": Row(name="Manager Custom Plot", is_land=1),
        }
        self.calls = []
        self.logs = []
        self.fail = None
        self.exists = True
        self.has_field = True

        def set_value(doctype, name, field, value, **kwargs):
            self.calls.append((doctype, name, field, value, kwargs))
            if name == self.fail:
                raise Error("bad row")
            self.rows[name][field] = value

        self.fake = types.SimpleNamespace(
            db=types.SimpleNamespace(exists=lambda *args: self.exists,
                                     set_value=set_value, savepoint=lambda *args: None,
                                     rollback=lambda **kwargs: None),
            get_meta=lambda *args: types.SimpleNamespace(has_field=lambda *args: self.has_field),
            get_all=lambda *args, **kwargs: list(self.rows.values()),
            log_error=lambda **kwargs: self.logs.append(kwargs),
        )
        self.rules = master_rules(self.fake)

    def test_exact_land_catalog_includes_all_known_land_types_not_fuzzy_names(self):
        from real_estate_crm_customs.unit_taxonomy import DEFAULT_UNIT_CATEGORIES
        defaults = self.rules["unit_type_intake_defaults"]
        land_types = next(types for category, _code, types in DEFAULT_UNIT_CATEGORIES if category == "Land / Plots")
        for name, _code in land_types:
            with self.subTest(name=name):
                self.assertEqual(defaults(name, "Land / Plots")["is_land"], 1)
                self.assertEqual(defaults(name, "Land / Plots")["room_counts_applicable"], 0)
                self.assertEqual(defaults(name, "Land / Plots")["can_exist_outside_compound"], 1)
        for name in ("Land", "Tourism Development Land"):
            self.assertEqual(defaults(name)["is_land"], 1)
        for name in ("Land Resort", "School on Land", "Custom Plot", "land", " Residential Land "):
            self.assertEqual(defaults(name, "Land / Plots")["is_land"], 0)
        for name in ("Gas Station", "Private School"):
            self.assertEqual(defaults(name)["is_land"], 0)
            self.assertEqual(defaults(name)["can_exist_outside_compound"], 1)
        self.assertEqual(defaults("Apartment", "Residential")["room_counts_applicable"], 1)

    def test_upgrade_is_idempotent_updates_only_land_master_flag(self):
        initialize = self.rules["ensure_land_type_defaults"]
        self.assertEqual(initialize(), 3)
        self.assertEqual(initialize(), 0)
        self.assertEqual(len(self.calls), 3)
        for doctype, name, field, value, kwargs in self.calls:
            self.assertEqual(doctype, "Real Estate Unit Type")
            self.assertEqual(field, "is_land")
            self.assertEqual(value, 1)
            self.assertFalse(kwargs["update_modified"])
        self.assertEqual(self.rows["Land"]["can_exist_outside_compound"], 0)
        self.assertEqual(self.rows["Land"]["room_counts_applicable"], 1)
        self.assertEqual(self.rows["Land Resort"]["is_land"], 0)
        self.assertEqual(self.rows["Manager Custom Plot"]["is_land"], 1)

    def test_partial_upgrade_logs_one_failure_and_continues(self):
        self.fail = "Land"
        self.assertEqual(self.rules["ensure_land_type_defaults"](), 2)
        self.assertEqual(len(self.logs), 1)
        self.assertIn("Land", self.logs[0]["message"])

    def test_absent_model_or_column_is_safe(self):
        self.exists = False
        self.assertEqual(self.rules["ensure_land_type_defaults"](), 0)
        self.exists = True
        self.has_field = False
        self.assertEqual(self.rules["ensure_land_type_defaults"](), 0)
        self.assertEqual(self.calls, [])

    def test_new_patch_is_registered_post_model_and_never_touches_units(self):
        parser = configparser.ConfigParser(allow_no_value=True)
        parser.read(APP / "patches.txt")
        self.assertIn(PATCH_NAME, parser["post_model_sync"])
        self.assertNotIn(PATCH_NAME, parser["pre_model_sync"])
        source = (APP / "patches/v16_0/land_unit_intake.py").read_text()
        self.assertNotIn("frappe.db.commit", source)
        self.assertNotIn("set_financial_values", source)
        self.assertNotIn("is_empty_land", source)
        self.assertIn("ensure_land_type_defaults()", source)

    def test_fresh_taxonomy_creation_uses_same_flags_without_touching_existing(self):
        created = []
        self.fake.db.get_value = lambda *args, **kwargs: None
        self.fake.get_doc = lambda values: types.SimpleNamespace(
            insert=lambda **kwargs: created.append(dict(values)))
        self.rules["ensure_default_unit_categories"]()
        by_name = {row["unit_type_name"]: row for row in created if row["doctype"] == "Real Estate Unit Type"}
        self.assertEqual(by_name["Residential Land"]["is_land"], 1)
        self.assertEqual(by_name["Apartment"]["is_land"], 0)
        self.assertNotIn("is_empty_land", by_name["Residential Land"])

    def test_legacy_land_master_creation_has_exact_defaults(self):
        created = []
        self.fake.db.exists = lambda *args: False
        self.fake.get_doc = lambda values: types.SimpleNamespace(
            insert=lambda **kwargs: created.append(dict(values)))
        self.assertEqual(self.rules["ensure_legacy_unit_type"]("Land"), "Land")
        self.assertEqual(created[0]["is_land"], 1)
        self.assertEqual(created[0]["can_exist_outside_compound"], 1)
        self.assertEqual(created[0]["room_counts_applicable"], 0)


class OwnerIntakeLandTests(unittest.TestCase):
    def test_owner_intake_accepts_empty_land_and_design_from_editable_metadata(self):
        path = APP / "owner_workflow.py"
        nodes = [node for node in ast.parse(path.read_text()).body
                 if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name) and target.id == "UNIT_CREATION_FORBIDDEN_FIELDS" for target in node.targets)
                 or isinstance(node, ast.FunctionDef) and node.name == "_create_owner_unit"]
        fields = [Row(fieldname=field["fieldname"], fieldtype=field["fieldtype"], read_only=field.get("read_only", 0))
                  for field in schema(UNIT_DIR / "real_estate_unit.json")["fields"]]
        values = {}
        unit = Doc(name="U1", _new=True)
        unit.insert = lambda: values.update(dict(unit))
        fake = types.SimpleNamespace(get_meta=lambda *args: Row(fields=fields),
                                     get_doc=lambda data: (unit.update(data) or unit),
                                     throw=lambda message, *args: (_ for _ in ()).throw(Error(message)),
                                     ValidationError=Error, PermissionError=Error)
        from contextlib import nullcontext
        namespace = dict(frappe=fake, _=lambda text: text, _parse_object=lambda value, *args: value,
                         unit_mutation_context=lambda *args: nullcontext(),
                         _initial_listing_status=lambda unit: "Pricing Requested",
                         _listing_sides=lambda unit: {"Buy"}, _side_price_present=lambda unit, side: False,
                         refresh_unit_interest_counters=lambda *args, **kwargs: None)
        exec(compile(ast.Module(body=nodes, type_ignores=[]), str(path), "exec"), namespace)
        controller_name = "real_estate_crm_customs.real_estate_crm_customs.doctype.real_estate_unit.real_estate_unit"
        controller = types.ModuleType(controller_name)
        controller.default_listing_purpose = lambda *args: "For Sale"
        controller.set_dynamic_defaults = lambda unit: None
        controller.set_financial_values = lambda unit: None
        with patch.dict("sys.modules", {controller_name: controller}):
            namespace["_create_owner_unit"](Doc(name="OWNER1"), {
                "unit_number": "PLOT-1", "physical_unit_type": "Residential Land", "is_empty_land": 1,
                "building_design": "/private/files/design.pdf"})
        self.assertEqual(values["is_empty_land"], 1)
        self.assertEqual(values["building_design"], "/private/files/design.pdf")
        self.assertEqual(values["owner_lead"], "OWNER1")
        self.assertEqual(values["inventory_type"], "Resale")


if __name__ == "__main__":
    unittest.main()
