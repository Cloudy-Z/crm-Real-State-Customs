"""Contract tests for popup policies, with a permission-aware master query double."""

import importlib.util
import json
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch

APP = Path(__file__).resolve().parents[1] / "real_estate_crm_customs"


def rule(key="bua", mode="Required", **changes):
    return dict(
        {
            "scope": "Global",
            "target": "",
            "field_key": key,
            "mode": mode,
            "context": "Unit",
            "inventory_type": "",
            "label": "",
            "column": 0,
            "position": 0,
        },
        **changes,
    )


class FormPolicyTest(unittest.TestCase):
    def setUp(self):
        self.queries = []
        self.doc = types.SimpleNamespace(form_rules="[]", revision="r1", previous_rules=None)
        self.fake = types.SimpleNamespace(
            session=types.SimpleNamespace(user="agent"),
            get_roles=lambda: ["Sales User"],
            _=lambda s: s,
            ValidationError=ValueError,
            PermissionError=PermissionError,
            has_permission=lambda *args: True,
            whitelist=lambda **kw: lambda fn: fn,
            throw=self.throw,
            get_cached_doc=lambda *args: self.doc,
            get_all=self.query,
            get_list=self.query,
        )
        spec = importlib.util.spec_from_file_location("popup_test", APP / "form_policy.py")
        self.p = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, frappe=self.fake):
            spec.loader.exec_module(self.p)
        self.catalog = {
            "Unit": [
                {
                    "key": "bua",
                    "column": 2,
                    "modes": ["Default", "Required", "Optional", "Hidden", "Read Only"],
                },
                {"key": "paid", "column": 0, "modes": ["Default"]},
            ],
            "Interest": [
                {"key": "min_beds", "column": 0, "modes": ["Default", "Hidden", "Required", "Optional"]}
            ],
        }

    @staticmethod
    def throw(message, exc):
        raise exc(message)

    def query(self, dt, filters, pluck=None, **kwargs):
        self.queries.append(dt)
        if "unit_category" in filters:
            if "Homes" not in filters["unit_category"][1]:
                return []
            return [{"name": n, "unit_category": "Homes"} for n in ("Apartment", "Villa")]
        rows = [
            {
                "name": n,
                "unit_category": "Homes",
                "is_active": 1,
                "room_counts_applicable": 1,
                "can_exist_outside_compound": int(n == "Plot"),
            }
            for n in filters["name"][1]
            if n not in ("denied", "inactive")
        ]
        return [r[pluck] for r in rows] if pluck else rows

    def publish(self, *rules):
        self.doc.form_rules = json.dumps(rules)

    def test_no_config_no_invented_fields_or_master_reads(self):
        self.assertEqual(
            self.p.get_form_schema("Interest"), {"revision": "r1", "fields": {}, "type_settings": [],
                "market": {"buy_scope": "Both", "resale_rent": True, "independent_pricing": True,
                           "evidence_review": "Agent", "handover_mode": "Confirmed"}}
        )
        self.assertFalse(self.queries)

    def test_inherit_each_attribute_and_owner_source(self):
        self.publish(
            rule(label="Base", position=60),
            rule(scope="Category", target="Homes", mode="Optional", column=2),
            rule(scope="Type", target="Villa", mode="Default", label="Size"),
            rule(scope="Type", target="Villa", mode="Read Only", inventory_type="Resale"),
            rule(scope="Type", target="Villa", mode="Hidden", context="Owner", inventory_type="Resale"),
        )
        unit = self.p.resolve("Unit", ["Villa"], ["Homes"], "Rent")["fields"]["bua"]
        self.assertEqual(unit, {"mode": "Read Only", "column": 2, "position": 60, "label": "Size"})
        self.assertEqual(self.p.resolve("Owner", ["Villa"])["fields"]["bua"], dict(unit, mode="Hidden"))
        self.assertEqual(
            self.p.resolve("Unit", ["Villa"], inventory_type="Primary")["fields"]["bua"]["mode"], "Optional"
        )
        self.assertEqual(self.p.resolve("Interest", ["Villa"])["fields"], {})

    def test_scope_merge_includes_broad_alternatives(self):
        self.publish(
            rule(
                "min_beds", "Hidden", context="Interest", scope="Type", target="Plot", label="A", position=20
            ),
            rule(
                "min_beds",
                "Required",
                context="Interest",
                scope="Type",
                target="Villa",
                label="B",
                position=20,
            ),
        )
        pick = lambda t, c=None: self.p.resolve("Interest", t, c)["fields"]["min_beds"]
        self.assertEqual(
            pick(["Villa", "Plot"]), {"mode": "Optional", "label": "", "column": 0, "position": 20}
        )
        self.assertEqual(
            pick(["Villa"], ["Other"]), {"mode": "Optional", "label": "", "column": 0, "position": 0}
        )
        self.assertEqual(pick(["Plot"])["mode"], "Hidden")
        self.assertEqual(pick(["Villa"])["mode"], "Required")

    def test_category_only_accounts_for_active_type_exceptions_without_exposing_them(self):
        self.publish(
            rule("nanny", "Hidden", context="Interest", scope="Category", target="Homes"),
            rule("nanny", "Required", context="Interest", scope="Type", target="Villa"),
        )
        schema = self.p.get_form_schema("Interest", [], ["Homes"])
        self.assertEqual(schema["fields"]["nanny"]["mode"], "Optional")
        self.assertEqual(schema["type_settings"], [])
        self.assertEqual(self.queries, [self.p.CATEGORY, self.p.TYPE])
        self.assertEqual(self.p.resolve("Interest", [], ["Homes"]), schema)

    def test_all_branches_agree(self):
        for mode in ("Hidden", "Required"):
            self.publish(rule("nanny", mode, context="Interest", label="Shared"))
            self.assertEqual(self.p.resolve("Interest", ["Villa", "Plot"])["fields"]["nanny"]["mode"], mode)

    def test_bulk_lookups_and_access(self):
        result = self.p.get_form_schema("Interest", json.dumps([str(n) for n in range(100)]), ["Other"])
        self.assertEqual(len(self.queries), 2)
        self.assertEqual(len(result["type_settings"]), 100)
        for name in ("denied", "inactive"):
            with self.assertRaises(PermissionError):
                self.p.get_form_schema("Unit", [name])
        with self.assertRaises(ValueError):
            self.p.get_form_schema("Unit", ["Villa"], ["Other"])
        with self.assertRaises(ValueError):
            self.p.get_form_schema("Owner", ["Villa", "Apartment"])

    def test_cannot_hide_mandatory_compound(self):
        self.publish(rule("project", "Hidden"))
        self.assertEqual(self.p.resolve("Unit", ["Villa"])["fields"]["project"]["mode"], "Default")
        self.assertEqual(self.p.resolve("Unit", ["Plot"])["fields"]["project"]["mode"], "Hidden")

    def test_nonmanager_and_guest_rejected(self):
        for fn, args in (
            (self.p.get_configuration, ()),
            (self.p.save_configuration, ([], "r1")),
            (self.p.restore_configuration, ("r1",)),
            (self.p.get_form_schema, ("Unit", [], [], "", [])),
        ):
            with self.assertRaises(PermissionError):
                fn(*args)
        self.fake.session.user = "Guest"
        with self.assertRaises(PermissionError):
            self.p.get_form_schema("Unit")

    def test_only_safe_rules(self):
        for invalid in [
            rule(label="<b>"),
            rule(label="x" * 61),
            rule(label="x\ny"),
            rule(position=-1),
            rule(column=4),
            rule(position=True),
            rule(position=1.5),
            rule(mode="Eval"),
            rule("paid"),
            rule("paid", "Default", column=2),
            rule("owner_lead", "Hidden"),
            rule("min_beds", "Read Only", context="Interest"),
            rule(scope="Type", target="denied"),
            rule(target="Unexpected"),
            rule(inventory_type="Rent"),
            rule(script="unsafe"),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.p._normalize([invalid], self.catalog)
        with self.assertRaises(ValueError):
            self.p._normalize([rule(), rule()], self.catalog)
        valid = rule(scope="Type", target="Villa", label="مساحة الوحدة", position=999, column=1)
        self.assertEqual(self.p._normalize(json.dumps([valid, rule(mode="Default")]), self.catalog), [valid])

    def test_no_arbitrary_payload_structures(self):
        for bad in [None, "{}", "{", [None], [rule()] * 3001]:
            with self.assertRaises(ValueError):
                self.p._normalize(bad, self.catalog)

    def test_scope_applicability_and_explicit_zero(self):
        for key in ["floor", "bathrooms", "has_nanny_room", "bua"]:
            self.assertFalse(self.p._applicable({"is_empty_land": 1}, {"is_land": 1}, key))
        self.assertTrue(self.p._applicable({}, {"is_land": 1}, "bua"))
        self.assertTrue(self.p._present("floor", 0, {}))
        self.assertFalse(self.p._present("bedrooms", 0, {}))
        self.assertTrue(self.p._present("bedrooms", 0, {"room_counts_confirmed": 1}))
        for val in (None, "", 0, "0.0", -1, "Infinity", "NaN"):
            self.assertFalse(self.p._present("bua", val, {}))

    def test_market_settings_versioning_restore_and_invalid_values(self):
        self.fake.session.user = "Administrator"
        self.fake.clear_document_cache = lambda *_: None
        self.doc.save = lambda **_: None
        self.p._locked_settings = lambda: self.doc
        self.p._catalog = lambda: self.catalog
        prior = self.p.get_configuration()
        policy = {**prior["market"], "handover_mode": "Calendar", "resale_rent": False}
        rechecks = []
        self.p._schedule_listing_recheck = lambda: rechecks.append(self.doc.revision)
        published = self.p.save_configuration([], "r1", json.dumps(policy))
        self.assertEqual(self.p.get_form_schema("Interest")["market"], policy)
        self.assertNotEqual(published["revision"], "r1")
        with self.assertRaises(ValueError):
            self.p.save_configuration([], "r1", policy)
        self.assertEqual(self.p.restore_configuration(published["revision"])["market"], prior["market"])
        self.assertEqual(rechecks, [published["revision"], self.doc.revision])
        for invalid in [{"buy_scope": "Rent"}, {"resale_rent": 1}, {"handover_mode": ""}, {"other": True}]:
            with self.assertRaises(ValueError):
                self.p.normalize_market(invalid)

    def test_settings_single_has_no_generic_write_or_import(self):
        path = APP / "real_estate_crm_customs/doctype/real_estate_crm_settings/real_estate_crm_settings.json"
        doc = json.loads(path.read_text())
        self.assertTrue(doc["issingle"] and doc["track_changes"])
        self.assertFalse(doc["allow_import"])
        self.assertEqual({r["role"] for r in doc["permissions"]}, {"System Manager", "Sales Manager"})
        self.assertFalse(any(r.get("write") for r in doc["permissions"]))
        self.assertTrue(all(f["read_only"] for f in doc["fields"]))
