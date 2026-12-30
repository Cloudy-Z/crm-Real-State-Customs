"""December app-installed forms contract; no bench needed.

Run with PYTHONPATH=tests python3 -m unittest test_december_layouts.
The Node harness executes the actual exported Desk scripts, not a copy.
"""
import ast
import copy
import json
from pathlib import Path
import subprocess
import types
import unittest

ROOT = Path(__file__).resolve().parents[1]
INSTALL = ROOT / "real_estate_crm_customs/install.py"
FIXTURE = ROOT / "real_estate_crm_customs/fixtures/custom_field.json"


def install_namespace():
    tree = ast.parse(INSTALL.read_text())
    # Omit Frappe imports and unrelated decorators; functions are invoked with
    # narrow fake infrastructure below, allowing the real helper bodies to run.
    tree.body = [node for node in tree.body if isinstance(node, (ast.Assign, ast.FunctionDef))]
    namespace = {"json": json}
    exec(compile(tree, str(INSTALL), "exec"), namespace)
    return namespace


def flatten(layout):
    return [field for section in layout for column in section["columns"] for field in column["fields"]]


class DecemberLayoutTests(unittest.TestCase):
    def setUp(self):
        self.ns = install_namespace()

    def test_exact_three_property_columns_in_general_and_owner_forms(self):
        core = ["unit_category", "inventory_type", "physical_unit_type", "destination", "developer", "project", "finishing_type", "delivery_date", "unit_number"]
        dimensions = ["floor", "number_of_floors", "bua", "area_uom", "land_area", "garden_area", "roof_area", "terrace_area"]
        specs = ["bedrooms", "bathrooms", "has_nanny_room", "has_driver_room", "has_storage_room", "has_parking", "status"]
        flags = ["fast_selling", "room_counts_confirmed", "installments_status", "is_empty_land"]
        self.assertEqual(self.ns["UNIT_CRITERIA_FIELDS"], core)
        self.assertEqual(self.ns["UNIT_DIMENSION_FIELDS"], dimensions)
        self.assertEqual(self.ns["UNIT_SPEC_FIELDS"], specs)
        self.assertEqual(self.ns["UNIT_EXTRA_FIELDS"], flags)
        layouts = self.ns["REAL_ESTATE_FIELD_LAYOUTS"]
        owner = self.ns["OWNER_UNIT_INTAKE_LAYOUT"]
        for layout in (layouts["Real Estate Unit-Quick Entry"]["layout"], layouts["Real Estate Unit-Data Fields"]["layout"], owner):
            fields = flatten(layout)
            property_section = next(section for section in layout if core[0] in flatten([section]))
            self.assertEqual([column["fields"] for column in property_section["columns"]], [core, dimensions, specs[:-1] if layout is owner else specs])
            flag_section = next(section for section in layout if flags[0] in flatten([section]))
            self.assertEqual(flatten([flag_section]), flags)
            self.assertEqual(len(fields), len(set(fields)))
            self.assertIn("listing_purpose", fields)
            self.assertIn("pricing_method", fields)
        for field in ("status", "listing_status", "unit_layout", "payment_sheet", "unit_photo", "building_design"):
            self.assertNotIn(field, flatten(owner))
        saved = flatten(layouts["Real Estate Unit-Data Fields"]["layout"])
        self.assertTrue({"unit_layout", "payment_sheet", "unit_photo", "building_design"} <= set(saved))
        self.assertNotIn("building_design", flatten(layouts["Real Estate Unit-Quick Entry"]["layout"]))

    def test_finance_contract_and_real_schema_fields(self):
        expected = ["over_type", "over_price", "paid", "remaining", "total_at_contract", "down_payment", "total_selling_price", "maintenance_included", "paid_maintenance", "remaining_maintenance", "total_maintenance", "rental_monthly_rate", "rental_daily_rate"]
        self.assertEqual(self.ns["UNIT_FINANCE_FIELDS"], expected)
        for layout in [self.ns["OWNER_UNIT_INTAKE_LAYOUT"]] + [settings["layout"] for settings in self.ns["REAL_ESTATE_FIELD_LAYOUTS"].values() if settings["doctype"] == "Real Estate Unit" and settings["type"] != "Side Panel"]:
            fields = flatten(layout)
            self.assertEqual([field for field in fields if field in expected], expected)
        for settings in self.ns["REAL_ESTATE_FIELD_LAYOUTS"].values():
            folder = settings["doctype"].lower().replace(" ", "_")
            schema = json.loads((ROOT / f"real_estate_crm_customs/real_estate_crm_customs/doctype/{folder}/{folder}.json").read_text())
            self.assertFalse(set(flatten(settings["layout"])) - {field["fieldname"] for field in schema["fields"]})
            self.assertIn(settings["type"], {"Quick Entry", "Data Fields", "Side Panel"})
        for kind in ("Quick Entry", "Data Fields"):
            self.assertIn("country", flatten(self.ns["REAL_ESTATE_FIELD_LAYOUTS"][f"Real Estate Destination-{kind}"]["layout"]))
            self.assertTrue({"can_exist_outside_compound", "room_counts_applicable", "is_land"} <= set(flatten(self.ns["REAL_ESTATE_FIELD_LAYOUTS"][f"Real Estate Unit Type-{kind}"]["layout"])))

    def test_buyer_investor_and_legacy_preferences_are_not_agent_inputs(self):
        fields = {row["fieldname"]: row for row in json.loads(FIXTURE.read_text()) if row["dt"] == "CRM Lead"}
        investor = fields["investor"]
        self.assertEqual(investor["fieldtype"], "Check")
        self.assertEqual(investor["depends_on"], "eval:doc.party_type == 'Buyer'")
        self.assertEqual(investor["in_standard_filter"], 1)
        self.assertNotIn("fast_selling", fields)
        for field in self.ns["LEGACY_LEAD_PREFERENCE_FIELDS"]:
            self.assertEqual(fields[field]["hidden"], 1)
            self.assertEqual(fields[field]["read_only"], 1)
        self.assertTrue({"party_type", "owner_intent", "investor"} <= set(self.ns["LEAD_REAL_ESTATE_LAYOUT_FIELDS"]))
        for doctype, names in self.ns["REAL_ESTATE_QUICK_FILTERS"].items():
            self.assertNotIn("listing_purpose", names)
            if doctype == "CRM Lead":
                self.assertNotIn("fast_selling", names)
                self.assertFalse(set(names) & set(self.ns["LEGACY_LEAD_PREFERENCE_FIELDS"]))
        unit_view = next(view for view in self.ns["REAL_ESTATE_STANDARD_VIEWS"] if view["dt"] == "Real Estate Unit")
        self.assertNotIn("listing_purpose", unit_view["rows"])
        self.assertNotIn("listing_purpose", [column["key"] for column in unit_view["columns"]])

    def test_selective_nested_settings_repair_preserves_filter_operands(self):
        original = {
            "columns": [{"key": "listing_purpose", "width": "9rem"}, {"key": "unit_number", "width": "13rem"}],
            "filters": {"and": [["Real Estate Unit", "listing_purpose", "=", "For Rent"], ["status", "=", "Available"], ["note", "=", "listing_purpose"]], "or": [["listing_purpose", "in", ["For Sale", "For Rent"]], ["owner_lead", "is", "set"]]},
            "rows": ["name", "listing_purpose", "unit_number"], "page_length": 80,
            "order_by": "listing_purpose asc, modified desc", "sort_by": "listing_purpose", "sort_order": "asc",
            "group_by_fields": ["listing_purpose", "status"],
            "notes": "listing_purpose", "label": "My saved view", "pinned": 1,
        }
        before = copy.deepcopy(original)
        updated, changed = self.ns["remove_retired_fields"](original, {"listing_purpose"})
        self.assertTrue(changed)
        self.assertEqual(original, before)
        self.assertEqual(updated["columns"], [{"key": "unit_number", "width": "13rem"}])
        self.assertEqual(updated["filters"]["and"], [["status", "=", "Available"], ["note", "=", "listing_purpose"]])
        self.assertEqual(updated["filters"]["or"], [["owner_lead", "is", "set"]])
        self.assertEqual(updated["rows"], ["name", "unit_number"])
        self.assertEqual(updated["group_by_fields"], ["status"])
        self.assertEqual(updated["order_by"], "modified desc")
        self.assertNotIn("sort_by", updated)
        for field in ("sort_order", "page_length", "notes", "label", "pinned"):
            self.assertEqual(updated[field], original[field])
        self.assertEqual(self.ns["remove_retired_fields"](updated, {"listing_purpose"}), (updated, False))
        self.assertIsNone(self.ns["_repair_json_setting"]("{broken", {"listing_purpose"}))
        self.assertIsNone(self.ns["_repair_json_setting"]('["unit_number"]', {"listing_purpose"}))

    def test_migration_changes_only_affected_settings_and_is_idempotent(self):
        class Row(dict):
            __getattr__ = dict.get
        view = Row(name="my-personal-view", dt="Real Estate Unit", columns=json.dumps([{"key": "listing_purpose"}, {"key": "unit_number", "width": "7rem"}]), rows='["name","listing_purpose","unit_number"]', filters='[["status","=","Available"]]', order_by="modified desc", label="Private", user="agent@example.test", pinned=1)
        untouched = Row(name="unrelated-view", dt="Real Estate Unit", columns='[{"key":"status"}]', rows='["name"]', filters='[]')
        broken = Row(name="broken-view", dt="Real Estate Unit", columns="{broken", rows='["name"]')
        data = {"CRM View Settings": [view, untouched, broken], "CRM Fields Layout": [], "CRM Global Settings": []}
        writes, logs = [], []
        class DB:
            def exists(self, doctype, name): return name in data if doctype == "DocType" else False
            def savepoint(self, name): pass
            def release_savepoint(self, name): pass
            def rollback(self, **kwargs): pass
            def set_value(self, doctype, name, values, **kwargs):
                self_outer.assertEqual(doctype, "CRM View Settings")
                self_outer.assertFalse(kwargs["update_modified"])
                writes.append((doctype, name, values.copy()))
                next(row for row in data[doctype] if row.name == name).update(values)
        self_outer = self
        self.ns["frappe"] = types.SimpleNamespace(db=DB(), get_meta=lambda _: types.SimpleNamespace(has_field=lambda field: field in view or field in ("columns", "rows", "filters")), get_all=lambda doctype, filters, **kwargs: [row for row in data[doctype] if row.dt == filters["dt"]], log_error=lambda **kwargs: logs.append(kwargs))
        self.ns["_repair_desk_personal_settings"] = lambda: None
        self.ns["retired_layout_fields"] = lambda dt: {"listing_purpose"} if dt == "Real Estate Unit" else set()
        before = copy.deepcopy(view)
        self.assertEqual(self.ns["repair_december_saved_views"](), 1)
        self.assertEqual(self.ns["repair_december_saved_views"](), 0)
        self.assertEqual(len(writes), 1)
        self.assertEqual(set(writes[0][2]), {"columns", "rows"})
        for field in ("filters", "order_by", "label", "user", "pinned"):
            self.assertEqual(view[field], before[field])
        self.assertTrue(logs)
        self.assertEqual(broken.columns, "{broken")

    def test_desk_settings_keep_newest_cache_and_repair_offline_preferences(self):
        class Row(dict):
            __getattr__ = dict.get
        stored = {
            "offline": {"List": {"filters": [["Real Estate Unit", "listing_purpose", "=", "For Rent"]], "page_length": 50}},
            "online": {"List": {"rows": ["listing_purpose", "name"], "page_length": 20}},
            "corrupt": "{broken",
        }
        newest = {"List": {"rows": ["name", "status"], "page_length": 100}, "last_view": "List"}
        cache_data = {b"Real Estate Unit::online": json.dumps(newest), b"Unrelated::user": '{"anything":true}'}
        writes = []
        class Field:
            def __eq__(self, value): return self
            def __and__(self, other): return self
        class Table:
            def __getattr__(self, key): return Field()
        class Query:
            def __init__(self, update=False): self.update = update
            def select(self, *args): return self
            def where(self, *args): return self
            def set(self, field, data): self.data = data; return self
            def run(self, **kwargs):
                if self.update:
                    writes.append(json.loads(self.data))
                    return []
                # The second doctype returns empty for this fixture.
                result = [Row(user=user, data=json.dumps(value) if not isinstance(value, str) else value) for user, value in stored.items()]
                stored.clear()
                return result
        class DB:
            def get_tables(self): return ["__UserSettings"]
            def savepoint(self, name): pass
            def release_savepoint(self, name): pass
            def rollback(self, **kwargs): self_outer.fail("Malformed JSON must be skipped before a savepoint")
        class Cache:
            def hgetall(self, key): return cache_data.copy()
            def hset(self, key, field, value): cache_data[field.encode()] = value
        logs = []
        self_outer = self
        self.ns["frappe"] = types.SimpleNamespace(db=DB(), qb=types.SimpleNamespace(Table=lambda _: Table(), from_=lambda _: Query(), update=lambda _: Query(True)), cache=Cache(), log_error=lambda **kwargs: logs.append(kwargs))
        self.ns["retired_layout_fields"] = lambda dt: {"listing_purpose"} if dt == "Real Estate Unit" else set()
        self.ns["_repair_desk_personal_settings"]()
        self.assertEqual(len(writes), 2)
        offline = next(value for value in writes if value != newest)
        self.assertEqual(offline["List"]["filters"], [])
        self.assertEqual(offline["List"]["page_length"], 50)
        self.assertIn(newest, writes)
        self.assertEqual(json.loads(cache_data[b"Real Estate Unit::online"]), newest)
        self.assertEqual(cache_data[b"Unrelated::user"], '{"anything":true}')
        self.assertTrue(logs)

    def test_install_and_migrate_share_contract_without_commits_or_publication(self):
        source = INSTALL.read_text()
        tree = ast.parse(source)
        functions = {node.name: ast.get_source_segment(source, node) for node in tree.body if isinstance(node, ast.FunctionDef)}
        self.assertIn("sync_real_estate_crm_defaults()", functions["after_install"])
        self.assertIn("sync_real_estate_crm_defaults()", functions["after_migrate"])
        self.assertIn("apply_december_layout_contract()", functions["sync_real_estate_crm_defaults"])
        self.assertNotIn("frappe.db.commit", source)
        script = self.ns["CRM_LEAD_PHONE_AND_ASSIGN_SCRIPT"]
        self.assertIn("owner_workflow.submit_owner_action", script)
        self.assertIn("owner_workflow.get_owner_workflow_context", script)
        self.assertIn("client_request_id: requestId", script)
        self.assertNotIn("api.create_resale_unit", script)
        self.assertNotIn("frappe.client.insert", script)
        self.assertIn("listing_purpose", script)
        self.assertNotIn("assign_property_unit", script)
        self.assertIn("default: lead, read_only: 1", script)
        self.assertIn("inventory_readiness.get_inventory_readiness", self.ns["REAL_ESTATE_UNIT_DEFAULTS_SCRIPT"])

    def test_installed_metadata_repairs_include_building_design_without_data_writes(self):
        setters, cache = {}, []
        fields = {"listing_purpose", "status", "unit_number", "unit_layout", "payment_sheet", "unit_photo", "building_design"}
        self.ns["frappe"] = types.SimpleNamespace(
            db=types.SimpleNamespace(exists=lambda dt, name: name == "Real Estate Unit"),
            get_meta=lambda dt: types.SimpleNamespace(has_field=lambda field: field in fields),
            clear_cache=lambda **kwargs: cache.append(kwargs))
        self.ns["make_property_setter"] = lambda dt, field, key, value, kind: setters.update({(dt, field, key): (value, kind)})
        self.ns["repair_december_saved_views"] = lambda: 0
        for _ in range(2):
            self.assertEqual(self.ns["apply_december_layout_contract"](), 0)
        self.assertEqual(setters[("Real Estate Unit", "unit_number", "label")], ("Unit Number", "Data"))
        for field in ("unit_layout", "payment_sheet", "unit_photo", "building_design"):
            self.assertEqual(setters[("Real Estate Unit", field, "depends_on")], ("eval:!doc.__islocal", "Data"))
        self.assertEqual(setters[("Real Estate Unit", "status", "read_only")], ("1", "Check"))
        self.assertEqual(setters[("Real Estate Unit", "listing_purpose", "hidden")], ("0", "Check"))

    def test_standard_layout_migration_preserves_manager_changes_and_skips_bad_json(self):
        writes, logs = [], []
        class Layout:
            def __init__(self, name, layout):
                self.name, self.layout = name, layout
            def save(self, **kwargs):
                writes.append((self.name, json.loads(self.layout)))
        history = json.loads((ROOT / "tests/fixtures/real_estate_default_history.json").read_text())
        data = {name: Layout(name, json.dumps(settings["layout"])) for name, settings in self.ns["REAL_ESTATE_FIELD_LAYOUTS"].items()}
        for kind in ("Quick Entry", "Data Fields"):
            name = f"Real Estate Unit-{kind}"
            data[name].layout = json.dumps(history["134448f"]["layouts"][name]["layout"])
        edited = "Real Estate Unit-Side Panel"
        manager = json.loads(data[edited].layout)
        manager[0]["label"] = "Manager's summary"
        manager[0]["columns"][0]["fields"].reverse()
        data[edited].layout = json.dumps(manager)
        empty = "Real Estate Destination-Quick Entry"
        data[empty].layout = "[]"  # Deliberate manager empty layout.
        malformed = "Real Estate Amenity-Data Fields"
        data[malformed].layout = "{broken"
        self.ns["get_or_create_fields_layout"] = lambda dt, kind: data[f"{dt}-{kind}"]
        self.ns["frappe"] = types.SimpleNamespace(log_error=lambda **kwargs: logs.append(kwargs))
        self.ns["ensure_real_estate_layouts"]()
        self.assertEqual(len(writes), 2)
        self.ns["ensure_real_estate_layouts"]()
        self.assertEqual(len(writes), 2)
        self.assertEqual(json.loads(data[edited].layout), manager)
        self.assertEqual(data[empty].layout, "[]")
        self.assertEqual(data[malformed].layout, "{broken")
        self.assertTrue(logs)
        for kind in ("Quick Entry", "Data Fields"):
            name = f"Real Estate Unit-{kind}"
            self.assertEqual(json.loads(data[name].layout), self.ns["REAL_ESTATE_FIELD_LAYOUTS"][name]["layout"])

    def test_desk_async_races_saved_land_links_and_new_draft_sanitizing(self):
        schema = json.loads((ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.json").read_text())
        prelude = "const metadata = " + json.dumps({field["fieldname"]: field for field in schema["fields"]}) + ";\n" + r"""
const assert = require('node:assert/strict');
let events;
const types = {
  CustomPlot: {unit_category:'CUSTOM',is_land:1,can_exist_outside_compound:1,room_counts_applicable:0},
  Apartment: {unit_category:'Residential',is_land:0,can_exist_outside_compound:0,room_counts_applicable:1},
  School: {unit_category:'Education',is_land:0,can_exist_outside_compound:1,room_counts_applicable:0},
};
Object.values(types).forEach(type => type.is_active=1);
const projects={A:{destination:'Cairo',developer:'D1'},B:{destination:'Coast',developer:'D2'}};
const waiting=[];
let deferred=false;
const tick=()=>new Promise(setImmediate);
global.__=s=>s;
const schema=(name)=>({revision:'test-r1',fields:{},type_settings:name&&types[name]?[{name,...types[name]}]:[]});
global.frappe={ui:{form:{on(dt,handlers){events=handlers;}}},
  call({args}){
    const name=args.unit_types[0];
    if(deferred) return new Promise(resolve=>waiting.push({name,resolve:(result)=>resolve({message:{revision:'test-r1',fields:{},type_settings:result.message?[{name,...result.message}]:[]}})}));
    return Promise.resolve({message:schema(name)});
  },
  db:{get_value(dt,name,fields){
    if(deferred) return new Promise(resolve=>waiting.push({dt,name,fields,resolve}));
    return Promise.resolve({message:dt==='Real Estate Unit Type'?types[name]:projects[name]});
  },async get_list(dt,args){return Object.entries(projects).filter(([name,row])=>row.destination===args.filters.destination).map(([name,row])=>({name,...row}));}}};
function makeForm(doc,isNew=false){
 const form={doc,fields_dict:{},is_new:()=>isNew,set_query(field,fn){this.fields_dict[field].get_query=fn;},
 set_df_property(field,key,value){this.fields_dict[field].df[key]=value;},
 async set_value(field,value){this.doc[field]=value;if(this._unitSelectors?.[field]) await this._unitSelectors[field]();}};
 for(const [field,df] of Object.entries(metadata)) form.fields_dict[field]={df:{...df}};
 return form;
}
"""
        checks = r"""
(async()=>{
  const f=makeForm({name:'SAVED-LAND',physical_unit_type:'CustomPlot',unit_category:'CUSTOM',project:'A',destination:'Cairo',developer:'D1',bua:77,bedrooms:3,floor:2,is_empty_land:0});
  const original=structuredClone(f.doc);
  events.onload(f);await tick();
  assert.deepEqual(f.doc,original,'binding must not erase existing data');
  assert.equal(f.fields_dict.project.df.hidden,false);
  assert.equal(f.fields_dict.developer.df.hidden,false);
  assert.equal(f.fields_dict.project.df.reqd,false);
  assert.equal(f.fields_dict.bedrooms.df.hidden,true);
  await events.validate(f);
  assert.deepEqual(f.doc,original,'saved hidden historical values survive normal save');
  await f.set_value('project',null);
  assert.equal(f.fields_dict.project.df.hidden,true);
  assert.equal(f.doc.destination,null);
  assert.equal(f.doc.developer,null);
  assert.equal(f.doc.bedrooms,3);
  await f.set_value('physical_unit_type','Apartment');
  assert.equal(f.fields_dict.project.df.hidden,false);
  assert.equal(f.fields_dict.project.df.reqd,true);
  assert.equal(f.fields_dict.bedrooms.df.hidden,false);
  assert.equal(f.fields_dict.is_empty_land.df.hidden,true);
  await f.set_value('physical_unit_type','CustomPlot');
  await f.set_value('is_empty_land',1);
  assert.equal(f.fields_dict.finishing_type.df.reqd,false);
  assert.equal(f.fields_dict.finishing_type.df.hidden,true);
  assert.equal(f.fields_dict.bua.df.hidden,true);
  assert.equal(f.doc.bua,77);

  // A late type response must not apply its category or land/room policy.
  deferred=true;
  const oldType=f.set_value('physical_unit_type','Apartment');await tick();
  const newType=f.set_value('physical_unit_type','CustomPlot');await tick();
  const plot=waiting.find(x=>x.name==='CustomPlot');plot.resolve({message:types.CustomPlot});await newType;
  const apartment=waiting.find(x=>x.name==='Apartment');apartment.resolve({message:types.Apartment});await oldType;
  assert.equal(f.doc.unit_category,'CUSTOM');
  assert.equal(f.doc.is_empty_land,0,'confirmation must not follow a type switch');
  assert.equal(f.fields_dict.project.df.hidden,true);
  assert.equal(f.fields_dict.bedrooms.df.hidden,true);
  waiting.length=0;

  // A delayed type lookup must not restore the previous category.
  const delayed=f.set_value('physical_unit_type','Apartment');await tick();
  const category=f.set_value('unit_category','Education');await tick();
  waiting[0].resolve({message:types.Apartment});await delayed;
  waiting[1].resolve({message:types.Apartment});await tick();
  waiting[2].resolve({message:null});await category;
  assert.equal(f.doc.unit_category,'Education');assert.equal(f.doc.physical_unit_type,null);
  waiting.length=0;

  // A -> B -> A is a generation race even when the final name matches.
  const first=f.set_value('project','A');await tick();
  const second=f.set_value('project','B');await tick();
  const third=f.set_value('project','A');await tick();
  waiting[2].resolve({message:projects.A});await third;
  waiting[1].resolve({message:projects.B});await second;
  waiting[0].resolve({message:{destination:'WRONG',developer:'WRONG'}});await first;
  assert.equal(f.doc.destination,'Cairo');assert.equal(f.doc.developer,'D1');
  waiting.length=0;

  // Rebinding a Form invalidates callbacks against its previous document.
  const previous=f.set_value('physical_unit_type','Apartment');await tick();
  f.doc={name:'OTHER',physical_unit_type:'CustomPlot',unit_category:'CUSTOM'};
  waiting[0].resolve({message:types.Apartment});await previous;
  assert.deepEqual(f.doc,{name:'OTHER',physical_unit_type:'CustomPlot',unit_category:'CUSTOM'});
  deferred=false;
  events.onload(f);await tick();

  const draft=makeForm({physical_unit_type:'CustomPlot',unit_category:'CUSTOM',destination:'Cairo',is_empty_land:1,finishing_type:'Fully Finished',bua:88,floor:2,bedrooms:3,has_parking:1,developer:'STALE',fast_selling:1},true);
  events.onload(draft);await tick();await events.validate(draft);
  for(const field of ['finishing_type','bua','floor','bedrooms','has_parking','developer']) assert(!(field in draft.doc),field);
  assert.equal(draft.doc.fast_selling,1);assert.equal(draft.doc.is_empty_land,1);
  const school=makeForm({physical_unit_type:'School',unit_category:'Education',is_empty_land:1,destination:'Cairo'},true);
  events.onload(school);await tick();await events.validate(school);
  assert(!('is_empty_land' in school.doc),'hidden stale empty-land confirmation is not submitted for another type');
  assert.equal(school.fields_dict.project.df.hidden,false);
  assert.equal(school.fields_dict.project.df.reqd,false);
  console.log('DESK_HARNESS_COMPLETE');
})().catch(error=>{console.error(error);process.exit(1);});
"""
        result = subprocess.run(["node", "-"], input=prelude + self.ns["REAL_ESTATE_UNIT_DEFAULTS_SCRIPT"] + checks, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DESK_HARNESS_COMPLETE", result.stdout)

    def test_desk_runtime_guided_owner_lock_and_selector_dependencies(self):
        script = self.ns["CRM_LEAD_PHONE_AND_ASSIGN_SCRIPT"]
        unit_schema = json.loads((ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.json").read_text())
        prelude = r"""
const assert = require('node:assert/strict');
const handlers = {};
const calls = [];
const dialogs = [];
const projects = {
  A: {destination:'Cairo',developer:'D1'}, B: {destination:'Coast',developer:'D2'}
};
const types = {Apartment:{unit_category:'Residential',can_exist_outside_compound:0,room_counts_applicable:1,is_land:0},
  Land:{unit_category:'Land',can_exist_outside_compound:1,room_counts_applicable:0,is_land:1},
  School:{unit_category:'Education',can_exist_outside_compound:1,room_counts_applicable:0,is_land:0},
  GasStation:{unit_category:'Commercial',can_exist_outside_compound:1,room_counts_applicable:0,is_land:0}};
Object.values(types).forEach(type => type.is_active=1);
let context = {allowed_actions:[{action_type:'Add Property',purpose:'Listing Intake'}]};
let reloaded = 0;
class Dialog {
  constructor(config) {
    this.config=config; this.doc=undefined; this.values={};this.fields_dict={};
    config.fields.forEach(df=>{if(df.fieldname){this.values[df.fieldname]=df.default;this.fields_dict[df.fieldname]={df};}});
    dialogs.push(this);
  }
  get_values(ignoreErrors) { assert.equal(ignoreErrors,true); return {...this.values}; }
  set_query(name, fn) { this.fields_dict[name].get_query=fn; }
  set_df_property(name,key,value) { this.fields_dict[name].df[key]=value; }
  async set_value(name,value) { this.values[name]=value; const change=this.fields_dict[name]?.df.onchange; if(change) await change(); }
  get_primary_btn(){return {prop(){}};}
  show(){}
  hide(){this.hidden=true;}
}
global.__ = (s)=>s;
global.frappe = {
  ui:{form:{on(dt,event){handlers[dt]=event;}},Dialog},
  model:{with_doctype(dt,cb){cb();}}, meta:{get_docfield(dt,name){return fieldMetadata[name];}},
  utils:{get_random(){return 'stable-request';}}, msgprint(){},
  db:{
    async get_list(dt,args){return Object.entries(projects).filter(([n,row])=>row.destination===args.filters.destination).map(([name,row])=>({name,...row}));},
    async get_value(dt,name,fields){return {message:dt==='Real Estate Unit Type'?types[name]:projects[name]};}
  },
  async call(args){
    calls.push(args);
    if(args.method.endsWith('get_form_schema')) {
      assert.equal(args.args.context,'Owner');assert.equal(args.args.inventory_type,'Resale');
      const name=args.args.unit_types[0];
      return {message:{revision:'test-r1',fields:{},type_settings:name?[{name,...types[name]}]:[]}};
    }
    return {message:args.method.endsWith('get_owner_workflow_context')?context:{}};
  }
};
const frm={doc:{name:'OWNER-1',party_type:'Owner'},is_new:()=>false,add_custom_button(label,fn){this.button=fn;},async reload_doc(){reloaded++;}};
"""
        checks = r"""
(async()=>{
  handlers['CRM Lead'].refresh(frm);
  await frm.button();
  const d=dialogs[0];
  assert(d);
  assert.equal(!!d.fields_dict.owner_lead.df.read_only,true);
  assert.equal(d.values.owner_lead,'OWNER-1');
  assert.equal(!!d.fields_dict.inventory_type.df.read_only,true);
  assert.equal(d.fields_dict.unit_number.df.label,'Unit Number');
  const sectionFields=[];let section;
  d.config.fields.forEach(df=>{
    if(df.fieldtype==='Section Break'){section={name:df.fieldname,columns:[[]]};sectionFields.push(section);}
    else if(df.fieldtype==='Column Break') section.columns.push([]);
    else section.columns.at(-1).push(df.fieldname);
  });
  assert.deepEqual(sectionFields.find(s=>s.name==='owner_unit_property_section').columns,expectedPropertyColumns);
  assert.deepEqual(sectionFields.find(s=>s.name==='owner_unit_flags_section').columns,[expectedFlags]);
  for(const field of ['status','unit_layout','payment_sheet','unit_photo','building_design']) assert(!d.fields_dict[field]);
  await d.set_value('physical_unit_type','Apartment');
  assert.equal(d.fields_dict.project.df.reqd,true);
  await d.set_value('physical_unit_type','Land');
  assert.equal(d.fields_dict.project.df.reqd,false);
  assert.equal(d.fields_dict.bedrooms.df.hidden,true);
  assert.equal(d.fields_dict.project.df.hidden,true);
  assert.equal(d.fields_dict.developer.df.hidden,true);
  for(const field of ['floor','number_of_floors','has_storage_room','has_parking','garden_area','terrace_area','roof_area','room_counts_confirmed']) assert.equal(d.fields_dict[field].df.hidden,true,field);
  assert.equal(d.fields_dict.is_empty_land.df.hidden,false);
  assert.equal(d.fields_dict.finishing_type.df.hidden,false);
  assert.equal(d.fields_dict.finishing_type.df.reqd,true);
  await d.set_value('is_empty_land',1);
  assert.equal(d.fields_dict.finishing_type.df.hidden,true);
  assert.equal(d.fields_dict.finishing_type.df.reqd,false);
  assert.equal(d.fields_dict.bua.df.hidden,true);
  assert.equal(d.fields_dict.bua.df.reqd,false);
  await d.set_value('is_empty_land',0);
  assert.equal(d.fields_dict.finishing_type.df.hidden,false);
  assert.equal(d.fields_dict.bua.df.hidden,false);
  for(const type of ['School','GasStation']) {
    await d.set_value('physical_unit_type',type);
    assert.equal(d.fields_dict.project.df.hidden,false);
    assert.equal(d.fields_dict.developer.df.hidden,false);
    assert.equal(d.fields_dict.project.df.reqd,false);
    assert.equal(d.fields_dict.developer.df.reqd,false);
    assert.equal(d.fields_dict.bedrooms.df.hidden,true);
    assert.equal(d.fields_dict.room_counts_confirmed.df.hidden,true);
    assert.equal(d.fields_dict.is_empty_land.df.hidden,true);
  }
  await d.set_value('physical_unit_type','Apartment');
  assert.equal(d.fields_dict.bedrooms.df.hidden,false);
  assert.equal(d.fields_dict.floor.df.hidden,false);
  assert.equal(d.fields_dict.has_parking.df.hidden,false);
  await d.set_value('physical_unit_type','Land');
  await d.set_value('destination','Cairo');
  assert.deepEqual(d.fields_dict.developer.get_query().filters.name,['in',['D1']]);
  await d.set_value('project','A');
  assert.equal(d.values.destination,'Cairo');assert.equal(d.values.developer,'D1');
  assert.equal(d.fields_dict.destination.df.read_only,true);
  assert.equal(d.fields_dict.project.df.hidden,false);
  assert.equal(d.fields_dict.developer.df.hidden,false);
  await d.set_value('project',null);
  assert.equal(d.values.destination,null);assert.equal(d.values.developer,null);
  assert.equal(d.fields_dict.destination.df.read_only,false);
  d.values={...d.values,owner_lead:'ATTACKER',inventory_type:'International',physical_unit_type:'Land',destination:'Coast',unit_number:'1',paid:0,over_price:'',remaining:undefined,maintenance_included:0,over_type:'Gross'};
  Object.assign(d.values,{is_empty_land:1,bua:99,finishing_type:'Fully Finished',bedrooms:4,bathrooms:2,room_counts_confirmed:1,floor:5,number_of_floors:2,garden_area:10,roof_area:20,terrace_area:30,has_storage_room:1,has_parking:1,developer:'STALE'});
  await d.config.primary_action({...d.values,unit_number:'STALE-SNAPSHOT'});
  const saved=calls.find(c=>c.method.endsWith('submit_owner_action'));
  assert(saved);assert.equal(saved.args.lead,'OWNER-1');
  assert.equal(saved.args.client_request_id,'stable-request');
  assert.equal(saved.args.payload.action_type,'Add Property');
  assert.equal(saved.args.payload.unit_data.paid,0);
  assert.equal(saved.args.payload.unit_data.unit_number,'1');
  assert.equal(saved.args.payload.unit_data.is_empty_land,1);
  for(const field of ['bua','finishing_type','bedrooms','bathrooms','room_counts_confirmed','floor','number_of_floors','garden_area','roof_area','terrace_area','has_storage_room','has_parking','developer']) assert(!(field in saved.args.payload.unit_data),field);
  for(const field of ['owner_lead','inventory_type','status','down_payment','over_price','remaining']) assert(!(field in saved.args.payload.unit_data));
  assert.equal(reloaded,1);
  await d.config.primary_action(d.values);
  assert.equal(calls.filter(c=>c.method.endsWith('submit_owner_action'))[1].args.client_request_id,'stable-request');
  // Submit must wait for pending master policy and filter the latest type.
  const getSchema=frappe.call;
  let resolveType;
  frappe.call=args=>{
    if(args.method.endsWith('get_form_schema') && !resolveType) return new Promise(resolve=>{resolveType=result=>resolve({message:{revision:'test-r1',fields:{},type_settings:[{name:args.args.unit_types[0],...result.message}]}});});
    return getSchema(args);
  };
  const typeChange=d.set_value('physical_unit_type','Apartment');
  await new Promise(setImmediate);
  const before=calls.filter(c=>c.method.endsWith('submit_owner_action')).length;
  const inFlight=d.config.primary_action({...d.values});
  await new Promise(setImmediate);
  assert.equal(calls.filter(c=>c.method.endsWith('submit_owner_action')).length,before);
  resolveType({message:types.Apartment});await typeChange;await inFlight;
  const last=calls.filter(c=>c.method.endsWith('submit_owner_action')).at(-1);
  assert.equal(last.args.payload.unit_data.physical_unit_type,'Apartment');
  assert(!('is_empty_land' in last.args.payload.unit_data));
  frappe.call=getSchema;
  // Manager policy applies to the same live Owner controls, not a rebuilt form.
  const ownerCall=frappe.call;
  let ownerRules={roof_area:{mode:'Hidden'},floor:{mode:'Required',label:'Storey'},fast_selling:{mode:'Read Only'}};
  frappe.call=async args=>{
    if(args.method.endsWith('get_form_schema')) {
      assert.equal(args.args.context,'Owner');assert.equal(args.args.inventory_type,'Resale');
      return {message:{revision:'owner-policy',fields:ownerRules,type_settings:[{name:args.args.unit_types[0],...types[args.args.unit_types[0]]}]}};
    }
    return ownerCall(args);
  };
  const preservedNumber=d.values.unit_number;
  await d._unitSelectors.retry();
  assert.equal(d.fields_dict.roof_area.df.hidden,true);
  assert.equal(d.fields_dict.roof_area.df.reqd,false);
  assert.equal(d.fields_dict.floor.df.reqd,true);
  assert.equal(d.fields_dict.floor.df.label,'Storey');
  d.values.roof_area=18;d.values.fast_selling=1;
  const ownerDraft=await d._unitSelectors.prepareSubmit();
  assert(!('roof_area' in ownerDraft));assert(!('fast_selling' in ownerDraft));
  assert.equal(d.values.unit_number,preservedNumber);
  ownerRules={floor:{mode:'Optional'}};
  await d._unitSelectors.prepareSubmit();
  assert.equal(d.fields_dict.roof_area.df.hidden,false);
  assert.equal(d.fields_dict.floor.df.reqd,false);
  assert.equal(d.fields_dict.floor.df.label,fieldMetadata.floor.label);
  frappe.call=ownerCall;
  context={current_action:{name:'CALL-1',action_type:'Call',purpose:'Initial Qualification'}};
  await frm.button();assert.equal(dialogs.length,1);
  const call=frappe.call;let resolveContext;
  frappe.call=args=>new Promise(resolve=>{resolveContext=resolve;});
  const staleOpen=frm.button();
  frm.doc={name:'OWNER-2',party_type:'Owner'};
  resolveContext({message:{allowed_actions:[{action_type:'Add Property',purpose:'Listing Intake'}]}});
  await staleOpen;assert.equal(dialogs.length,1,'late context for another Owner must not open a dialog');
  frappe.call=call;
  console.log('DESK_HARNESS_COMPLETE');
})().catch(error=>{console.error(error);process.exit(1);});
"""
        property_section = next(section for section in self.ns["OWNER_UNIT_INTAKE_LAYOUT"] if len(section["columns"]) == 3)
        constants = "const expectedPropertyColumns = " + json.dumps([column["fields"] for column in property_section["columns"]]) + ";\nconst expectedFlags = " + json.dumps(self.ns["UNIT_EXTRA_FIELDS"]) + ";\n"
        program = constants + "const fieldMetadata = " + json.dumps({field["fieldname"]: field for field in unit_schema["fields"]}) + ";\n" + prelude + script + checks
        result = subprocess.run(["node", "-"], input=program, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DESK_HARNESS_COMPLETE", result.stdout)

    def test_desk_readiness_ignores_stale_response(self):
        harness = r"""
const assert=require('node:assert/strict');
let handlers;const pending=[];const indicators=[];
global.__=s=>s;
global.frappe={ui:{form:{on(dt,event){handlers=event;}}},call(args){if(args.method.endsWith('get_form_schema'))return Promise.resolve({message:{revision:'test',fields:{},type_settings:[]}});return new Promise(resolve=>pending.push(resolve));}};
const frm={doc:{name:'U1',modified:'1',owner_lead:'OWNER'},is_new:()=>false,is_dirty:()=>false,set_df_property(){},dashboard:{add_indicator(label,color){const i={label,color,attr(key,value){this[key]=value;},remove(){this.removed=true;}};indicators.push(i);return i;}}};
"""
        checks = r"""
(async()=>{
  handlers.refresh(frm);
  frm.doc={...frm.doc,name:'U2',modified:'2'};
  handlers.refresh(frm);
  pending[0]({message:{ready:true,missing:[]}});await new Promise(setImmediate);
  assert.equal(indicators.length,0);
  pending[1]({message:{ready:false,missing:['unit_layout']}});await new Promise(setImmediate);
  assert.equal(indicators.length,1);assert.equal(indicators[0].label,'Inventory Incomplete');
  handlers.refresh(frm);assert.equal(indicators[0].removed,true);
  pending[2]({message:{ready:true,missing:[]}});await new Promise(setImmediate);
  assert.equal(indicators.length,2);assert.equal(indicators[1].color,'green');
  handlers.refresh(frm);
  pending[3]({message:{ready:true,missing:[],packet_ready:false,packet_missing:['building_design']}});await new Promise(setImmediate);
  assert.equal(indicators.length,4);
  assert.equal(indicators[2].label,'Inventory Ready');
  assert.equal(indicators[3].label,'Private Packet Incomplete');
  assert.equal(indicators[3].title,'building design');
  handlers.refresh(frm);assert.equal(indicators[3].removed,true);
  pending[4]({message:{ready:true,missing:[],packet_ready:true,packet_missing:[]}});await new Promise(setImmediate);
  assert.equal(indicators[5].label,'Private Packet Complete');
  console.log('DESK_HARNESS_COMPLETE');
})().catch(error=>{console.error(error);process.exit(1);});
"""
        result = subprocess.run(["node", "-"], input=harness + self.ns["REAL_ESTATE_UNIT_DEFAULTS_SCRIPT"] + checks, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DESK_HARNESS_COMPLETE", result.stdout)

    def test_desk_scripts_parse_in_node(self):
        for name in ("REAL_ESTATE_UNIT_DEFAULTS_SCRIPT", "CRM_LEAD_PHONE_AND_ASSIGN_SCRIPT"):
            result = subprocess.run(["node", "--check", "-"], input=self.ns[name], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
