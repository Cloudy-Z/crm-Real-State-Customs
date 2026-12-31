"""Focused extensions; the existing popup-policy regression tests stay unchanged."""

import json
import sys
import types
import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from real_estate_crm_customs import listing_policy

import test_form_policy as baseline

APP, rule = baseline.APP, baseline.rule


DEFAULT_POLICY = listing_policy.get_policy(types.SimpleNamespace(listing_policy=None), strict=True)


class ControlPanelExtensionTest(unittest.TestCase):
    def setUp(self):
        fixture = baseline.FormPolicyTest()
        fixture.setUp()
        self.p, self.fake, self.doc = fixture.p, fixture.fake, fixture.doc
        self.catalog = deepcopy(fixture.catalog)
        presentation = {
            "widgets": ["", "cards", "pills", "segmented", "search"],
            "grid_columns": [0, 1, 2, 3, 4],
            "badges": ["", "show", "hide"],
        }
        self.catalog["Unit"].extend(
            [
                {"key": "bedrooms", "column": 3, "modes": ["Default"], **presentation},
                {
                    "key": "destination",
                    "column": 1,
                    "modes": ["Default"],
                    "presentation_only": True,
                    **presentation,
                    "widgets": ["", "cards", "search"],
                },
            ]
        )
        self.catalog["Interest"][0].update(presentation)
        self.catalog["Owner"] = deepcopy(self.catalog["Unit"])
        self.fake.session.user = "Administrator"
        self.fake.flags = types.SimpleNamespace(in_install=False, in_migrate=False, in_uninstall=False)
        self.fake.clear_document_cache = Mock()
        self.doc.save = Mock()
        self.p._locked_settings = lambda: self.doc
        self.p._catalog = lambda: self.catalog
        self.p._schedule_listing_recheck = Mock()
        frappe_patch = patch.dict(sys.modules, {"frappe": self.fake})
        frappe_patch.start()
        self.addCleanup(frappe_patch.stop)

    def test_sparse_historical_wire_and_presentation_only_rows(self):
        historical = rule()
        self.assertEqual(self.p._normalize([historical], self.catalog), [historical])
        row = rule("bedrooms", "Default", widget="pills", grid_columns=4, badge="hide")
        self.assertEqual(self.p._normalize([row], self.catalog), [row])
        self.assertEqual(
            self.p._normalize(
                [rule("bedrooms", "Default", widget="", grid_columns=0, badge="")],
                self.catalog,
            ),
            [],
        )
        safe = rule("destination", "Default", widget="search", grid_columns=2)
        self.assertEqual(self.p._normalize([safe], self.catalog), [safe])

    def test_exact_presentation_validation_and_identity_locks(self):
        for patch_values in (
            {"widget": "dropdown"},
            {"widget": None},
            {"grid_columns": True},
            {"grid_columns": 1.5},
            {"grid_columns": "2"},
            {"grid_columns": -1},
            {"grid_columns": 5},
            {"badge": "yes"},
            {"badge": False},
        ):
            with self.subTest(patch=patch_values), self.assertRaises(ValueError):
                self.p._normalize([rule("bedrooms", "Default", **patch_values)], self.catalog)
        for key in ("bua", "paid"):
            with self.assertRaises(ValueError):
                self.p._normalize([rule(key, "Default", widget="cards")], self.catalog)
        for changes in (
            {"mode": "Required"},
            {"position": 20},
            {"column": 2},
            {"label": "Place"},
            {"widget": "pills"},
            {"widget": "segmented"},
        ):
            invalid = rule(
                "destination",
                "Default",
                **{k: v for k, v in changes.items() if k != "mode"},
            )
            invalid.update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.p._normalize([invalid], self.catalog)

    def test_scope_source_context_inheritance_and_reset(self):
        rows = [
            rule("bedrooms", "Default", widget="cards", grid_columns=2, badge="show"),
            rule("bedrooms", "Default", scope="Category", target="Homes", widget="pills"),
            rule(
                "bedrooms",
                "Default",
                scope="Type",
                target="Villa",
                grid_columns=4,
                inventory_type="Resale",
            ),
            rule(
                "bedrooms",
                "Default",
                scope="Type",
                target="Villa",
                badge="hide",
                context="Owner",
            ),
        ]
        self.doc.form_rules = json.dumps(rows)
        unit = self.p.resolve("Unit", ["Villa"], inventory_type="Resale")["fields"]["bedrooms"]
        self.assertEqual((unit["widget"], unit["grid_columns"], unit["badge"]), ("pills", 4, "show"))
        owner = self.p.resolve("Owner", ["Villa"])["fields"]["bedrooms"]
        self.assertEqual(
            (owner["widget"], owner["grid_columns"], owner["badge"]),
            ("pills", 4, "hide"),
        )
        preview = self.p.resolve("Unit", ["Villa"], inventory_type="Resale", preview_rules=rows[:-2])[
            "fields"
        ]["bedrooms"]
        self.assertEqual(preview["grid_columns"], 2)
        self.assertEqual(json.loads(self.doc.form_rules), rows)

    def test_multi_branch_merge_retains_only_agreed_presentation(self):
        self.doc.form_rules = json.dumps(
            [
                rule(
                    "min_beds",
                    "Default",
                    context="Interest",
                    scope="Type",
                    target=target,
                    widget=widget,
                    grid_columns=3,
                    badge="show",
                )
                for target, widget in (("Villa", "cards"), ("Plot", "pills"))
            ]
        )
        field = self.p.resolve("Interest", ["Villa", "Plot"])["fields"]["min_beds"]
        self.assertNotIn("widget", field)
        self.assertEqual(field["grid_columns"], 3)
        self.assertEqual(field["badge"], "show")
        self.assertEqual(field["mode"], "Default")

    def test_catalog_only_supports_allowlisted_editable_choices(self):
        # Test the actual catalog against installer arrays without importing the installer.
        install = types.SimpleNamespace(
            UNIT_CRITERIA_FIELDS=[
                "unit_category",
                "inventory_type",
                "physical_unit_type",
                "destination",
                "developer",
                "project",
                "finishing_type",
                "delivery_date",
                "unit_number",
            ],
            UNIT_DIMENSION_FIELDS=["bua", "area_uom"],
            UNIT_SPEC_FIELDS=["bedrooms", "bathrooms", "has_nanny_room", "status"],
            UNIT_EXTRA_FIELDS=[
                "fast_selling",
                "room_counts_confirmed",
                "installments_status",
                "is_empty_land",
            ],
            UNIT_FINANCE_FIELDS=["over_type", "paid", "maintenance_included"],
        )

        def get_field(key):
            fieldtype = (
                "Data"
                if key == "unit_number"
                else "Date"
                if key == "delivery_date"
                else "Currency"
                if key in ("paid", "bua")
                else "Link"
            )
            return types.SimpleNamespace(fieldtype=fieldtype, read_only=0)

        self.fake.get_meta = lambda _: types.SimpleNamespace(
            has_field=lambda _: True, get_label=lambda key: key, get_field=get_field
        )
        original = baseline.FormPolicyTest()
        original.setUp()
        original.p.frappe = self.fake
        with patch.dict(sys.modules, {"real_estate_crm_customs.install": install}):
            catalog = original.p._catalog()
        for context in ("Unit", "Owner"):
            fields = {row["key"]: row for row in catalog[context]}
            self.assertIn("widgets", fields["listing_purpose"])
            for key in ("paid", "bua", "unit_number", "delivery_date"):
                self.assertNotIn("widgets", fields[key])
            self.assertEqual(fields["destination"]["widgets"], ["", "cards", "search"])
            self.assertFalse(fields["physical_unit_type"]["presentation_only"])
            self.assertEqual(fields["physical_unit_type"]["modes"], ["Default"])
        interest = {row["key"]: row for row in catalog["Interest"]}
        for key in (
            "unit_category",
            "inventory_type",
            "unit_type",
            "destination",
            "deal_type",
        ):
            self.assertTrue(interest[key]["presentation_only"])
            self.assertEqual(interest[key]["modes"], ["Default"])
        self.assertNotIn("widgets", interest["delivery_date"])
        self.assertFalse(
            original.p._presentation_catalog(
                "developer", types.SimpleNamespace(fieldtype="Link", read_only=1)
            )
        )

    def test_listing_policy_only_save_noop_restore_and_shared_revision(self):
        before = self.p.get_configuration()
        self.assertEqual(before["listing_policy"], DEFAULT_POLICY)
        self.assertFalse(before["listing_policy_invalid"])
        next_policy = deepcopy(DEFAULT_POLICY)
        next_policy["documents"][0]["label"] = "Floor Plan"
        next_policy["precedence"] = "both"
        saved = self.p.save_configuration([], "r1", listing_policy=json.dumps(next_policy))
        self.assertEqual(saved["listing_policy"], next_policy)
        self.assertNotEqual(saved["revision"], "r1")
        self.assertEqual(json.loads(self.doc.previous_listing_policy), DEFAULT_POLICY)
        self.doc.save.assert_called_once_with(ignore_permissions=True)
        self.fake.clear_document_cache.assert_called_once_with(self.p.SETTINGS, self.p.SETTINGS)
        self.p._schedule_listing_recheck.assert_called_once_with()
        self.doc.save.reset_mock()
        self.p._schedule_listing_recheck.reset_mock()
        self.assertEqual(
            self.p.save_configuration([], saved["revision"], listing_policy=next_policy)["revision"],
            saved["revision"],
        )
        self.doc.save.assert_not_called()
        self.p._schedule_listing_recheck.assert_not_called()
        with self.assertRaisesRegex(ValueError, "Another manager"):
            self.p.save_configuration([], "r1", listing_policy=next_policy)
        restored = self.p.restore_configuration(saved["revision"])
        self.assertEqual(restored["listing_policy"], DEFAULT_POLICY)
        self.assertEqual(json.loads(self.doc.previous_listing_policy), next_policy)
        self.p._schedule_listing_recheck.assert_called_once_with()

    def test_omitted_listing_keeps_raw_storage_and_only_handover_schedules(self):
        raw = json.dumps(DEFAULT_POLICY, indent=2)
        self.doc.listing_policy = raw
        saved = self.p.save_configuration([rule()], "r1")
        self.assertEqual(self.doc.listing_policy, raw)
        self.p._schedule_listing_recheck.assert_not_called()
        market = {**saved["market"], "resale_rent": False}
        changed = self.p.save_configuration([rule()], saved["revision"], market=market)
        self.p._schedule_listing_recheck.assert_not_called()
        market["handover_mode"] = "Calendar"
        self.p.save_configuration([rule()], changed["revision"], market=market)
        self.p._schedule_listing_recheck.assert_called_once_with()
        self.assertEqual(self.doc.listing_policy, raw)

    def test_configuration_flags_only_invalid_nonempty_saved_policy_without_writes(self):
        for raw, invalid in (
            (None, False),
            ("", False),
            (json.dumps(DEFAULT_POLICY), False),
            ("[invalid", True),
            ("{}", True),
            ("null", True),
            (" ", True),
        ):
            with self.subTest(raw=raw):
                self.doc.listing_policy = raw
                with patch.object(listing_policy, "get_policy", wraps=listing_policy.get_policy) as read:
                    configuration = self.p.get_configuration()
                self.assertEqual(read.call_args_list[0], unittest.mock.call(self.doc, strict=True))
                self.assertEqual(configuration["listing_policy"], DEFAULT_POLICY)
                self.assertEqual(configuration["listing_policy_invalid"], invalid)
                self.assertEqual(configuration["revision"], "r1")
                self.assertEqual(self.doc.listing_policy, raw)
        self.doc.save.assert_not_called()
        self.fake.clear_document_cache.assert_not_called()
        self.p._schedule_listing_recheck.assert_not_called()
        with patch.object(listing_policy, "get_policy", side_effect=RuntimeError("service failed")):
            with self.assertRaisesRegex(RuntimeError, "service failed"):
                self.p.get_configuration()

    def test_omitted_invalid_listing_never_repairs_raw_setting(self):
        raw = "[invalid"
        self.doc.listing_policy = raw
        unchanged = self.p.save_configuration([], "r1")
        self.assertEqual(unchanged["revision"], "r1")
        self.assertTrue(unchanged["listing_policy_invalid"])
        self.doc.save.assert_not_called()
        changed = self.p.save_configuration([rule()], "r1")
        self.assertNotEqual(changed["revision"], "r1")
        self.assertTrue(changed["listing_policy_invalid"])
        self.assertEqual(self.doc.listing_policy, raw)
        self.doc.save.assert_called_once_with(ignore_permissions=True)
        self.p._schedule_listing_recheck.assert_not_called()

    def test_explicit_defaults_repair_invalid_policy_with_cas_revision_and_recheck(self):
        raw = "{}"
        self.doc.listing_policy = raw
        proposed = self.p.get_configuration()["listing_policy"]
        with self.assertRaisesRegex(ValueError, "Another manager"):
            self.p.save_configuration([], "stale", listing_policy=proposed)
        with self.assertRaises(ValueError):
            self.p.save_configuration([], "r1", listing_policy={"precedence": "bad"})
        self.assertEqual(self.doc.listing_policy, raw)
        self.doc.save.assert_not_called()
        repaired = self.p.save_configuration([], "r1", listing_policy=json.dumps(proposed))
        self.assertFalse(repaired["listing_policy_invalid"])
        self.assertEqual(repaired["listing_policy"], proposed)
        self.assertEqual(json.loads(self.doc.listing_policy), proposed)
        self.assertEqual(json.loads(self.doc.previous_listing_policy), DEFAULT_POLICY)
        self.assertNotEqual(repaired["revision"], "r1")
        self.doc.save.assert_called_once_with(ignore_permissions=True)
        self.fake.clear_document_cache.assert_called_once_with(self.p.SETTINGS, self.p.SETTINGS)
        self.p._schedule_listing_recheck.assert_called_once_with()
        self.doc.save.reset_mock()
        self.p._schedule_listing_recheck.reset_mock()
        self.assertEqual(
            self.p.save_configuration([], repaired["revision"], listing_policy=proposed)["revision"],
            repaired["revision"],
        )
        self.assertEqual(
            self.p.restore_configuration(repaired["revision"])["revision"], repaired["revision"]
        )
        self.doc.save.assert_not_called()
        self.p._schedule_listing_recheck.assert_not_called()

    def test_invalid_listing_or_missing_exclusion_fails_before_save(self):
        missing = deepcopy(DEFAULT_POLICY)
        missing["documents"][0]["exclude_types"] = ["denied"]
        for policy in (
            {"precedence": "bad"},
            missing,
        ):
            with self.assertRaises(ValueError):
                self.p.save_configuration([], "r1", listing_policy=policy)
        self.doc.save.assert_not_called()
        self.fake.clear_document_cache.assert_not_called()
        self.p._schedule_listing_recheck.assert_not_called()
        self.assertEqual(self.doc.revision, "r1")

    def test_listing_exclusion_publication_validates_all_targets_once(self):
        policy = deepcopy(DEFAULT_POLICY)
        policy["documents"][0]["exclude_types"] = ["Villa", "Plot"]
        policy["documents"][1]["exclude_types"] = ["Villa"]
        self.fake.get_list = Mock(wraps=self.fake.get_list)
        self.p.save_configuration([], "r1", listing_policy=policy)
        self.fake.get_list.assert_called_once_with(
            self.p.TYPE,
            filters={"name": ["in", ["Plot", "Villa"]]},
            pluck="name",
            limit_page_length=0,
        )

    def test_master_guard_protects_active_exclusions_only(self):
        policy = deepcopy(DEFAULT_POLICY)
        policy["documents"][0]["exclude_types"] = ["Villa"]
        self.doc.listing_policy = json.dumps(policy)
        master = types.SimpleNamespace(doctype=self.p.TYPE, name="Villa")
        for event in ("on_trash", "before_rename"):
            with self.assertRaisesRegex(ValueError, "listing document exclusions"):
                self.p.guard_target(master, event)
        policy["documents"][0]["trigger"] = "never"
        self.doc.listing_policy = json.dumps(policy)
        self.p.guard_target(master)
        self.fake.flags.in_migrate = True
        policy["documents"][0]["trigger"] = "always"
        self.doc.listing_policy = json.dumps(policy)
        self.p.guard_target(master)

    def test_scheduler_delegates_after_commit_to_website_service(self):
        scheduler = Mock()
        original = baseline.FormPolicyTest()
        original.setUp()
        with patch.dict(
            sys.modules,
            {"real_estate_crm_customs.website_listing": types.SimpleNamespace(schedule_recheck=scheduler)},
        ):
            original.p._schedule_listing_recheck()
        scheduler.assert_called_once_with()

    def test_supplied_listing_service_normalizes_exact_wire_and_preserves_omission(self):
        with patch.dict(sys.modules, {"frappe": self.fake}):
            initial = self.p.get_configuration()
            updated = deepcopy(initial["listing_policy"])
            updated["documents"].append(
                {
                    "key": "survey_certificate",
                    "label": "Survey Certificate",
                    "trigger": "always",
                    "exclude_empty_land": False,
                    "exclude_types": ["Villa"],
                    "severity": "warning",
                }
            )
            published = self.p.save_configuration([], "r1", listing_policy=json.dumps(updated))
            self.assertEqual(published["listing_policy"], listing_policy.normalize_policy(updated))
            raw = self.doc.listing_policy
            changed = self.p.save_configuration([rule()], published["revision"])
            self.assertEqual(self.doc.listing_policy, raw)
            invalid = deepcopy(updated)
            invalid["rtm_statuses"] = ["Available"]
            with self.assertRaisesRegex(ValueError, "unsupported delivery status"):
                self.p.save_configuration([rule()], changed["revision"], listing_policy=invalid)
            self.assertEqual(self.doc.listing_policy, raw)

    def test_settings_fields_hidden_readonly_and_long_text(self):
        path = APP / "real_estate_crm_customs/doctype/real_estate_crm_settings/real_estate_crm_settings.json"
        schema = json.loads(path.read_text())
        fields = {field["fieldname"]: field for field in schema["fields"]}
        for key in ("listing_policy", "previous_listing_policy"):
            self.assertIn(key, schema["field_order"])
            self.assertEqual(fields[key]["fieldtype"], "Long Text")
            self.assertEqual((fields[key]["hidden"], fields[key]["read_only"]), (1, 1))
