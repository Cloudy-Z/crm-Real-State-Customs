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

    def test_exact_unit_criteria_and_extras_in_general_and_owner_forms(self):
        expected = ["unit_category", "inventory_type", "physical_unit_type", "destination", "developer", "project", "finishing_type", "delivery_date", "bedrooms", "has_nanny_room"]
        extras = ["floor", "number_of_floors", "bua", "area_uom", "land_area", "garden_area", "roof_area", "terrace_area", "bathrooms", "has_driver_room", "has_storage_room", "has_parking"]
        self.assertEqual(self.ns["UNIT_CRITERIA_FIELDS"], expected)
        layouts = self.ns["REAL_ESTATE_FIELD_LAYOUTS"]
        for layout in (layouts["Real Estate Unit-Quick Entry"]["layout"], layouts["Real Estate Unit-Data Fields"]["layout"], self.ns["OWNER_UNIT_INTAKE_LAYOUT"]):
            fields = flatten(layout)
            start = fields.index(expected[0])
            self.assertEqual(fields[start:start + len(expected)], expected)
            self.assertEqual(fields[start + len(expected):start + len(expected) + len(extras)], extras)
            self.assertEqual(len(fields), len(set(fields)))
            self.assertNotIn("listing_purpose", fields)
            self.assertIn("pricing_method", fields)
            self.assertIn("room_counts_confirmed", fields)
            self.assertIn("installments_status", fields)
            self.assertIn("fast_selling", fields)
        general = flatten(layouts["Real Estate Unit-Quick Entry"]["layout"])
        owner = flatten(self.ns["OWNER_UNIT_INTAKE_LAYOUT"])
        self.assertIn("status", general)
        self.assertNotIn("status", owner)
        for field in ("listing_status", "unit_layout", "payment_sheet", "unit_photo"):
            self.assertNotIn(field, owner)
        saved = flatten(layouts["Real Estate Unit-Data Fields"]["layout"])
        self.assertTrue({"unit_layout", "payment_sheet", "unit_photo"} <= set(saved))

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
            self.assertTrue({"can_exist_outside_compound", "room_counts_applicable"} <= set(flatten(self.ns["REAL_ESTATE_FIELD_LAYOUTS"][f"Real Estate Unit Type-{kind}"]["layout"])))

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
        self.assertNotIn("listing_purpose", script)
        self.assertNotIn("assign_property_unit", script)
        self.assertIn("default: lead, read_only: 1", script)
        self.assertIn("inventory_readiness.get_inventory_readiness", self.ns["REAL_ESTATE_UNIT_DEFAULTS_SCRIPT"])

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
const types = {Apartment:{unit_category:'Residential',can_exist_outside_compound:0,room_counts_applicable:1},
  Land:{unit_category:'Land',can_exist_outside_compound:1,room_counts_applicable:0}};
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
  async call(args){calls.push(args);return {message:args.method.endsWith('get_owner_workflow_context')?context:{}};}
};
const frm={doc:{name:'OWNER-1',party_type:'Owner'},is_new:()=>false,add_custom_button(label,fn){this.button=fn;},async reload_doc(){reloaded++;}};
"""
        checks = r"""
(async()=>{
  handlers['CRM Lead'].refresh(frm);
  await frm.button();
  const d=dialogs[0];
  assert(d);
  assert.equal(d.fields_dict.owner_lead.df.read_only,1);
  assert.equal(d.values.owner_lead,'OWNER-1');
  assert.equal(d.fields_dict.inventory_type.df.read_only,1);
  for(const field of ['status','listing_purpose','unit_layout','payment_sheet','unit_photo']) assert(!d.fields_dict[field]);
  await d.set_value('physical_unit_type','Apartment');
  assert.equal(d.fields_dict.project.df.reqd,true);
  await d.set_value('physical_unit_type','Land');
  assert.equal(d.fields_dict.project.df.reqd,false);
  assert.equal(d.fields_dict.bedrooms.df.hidden,true);
  await d.set_value('destination','Cairo');
  assert.deepEqual(d.fields_dict.developer.get_query().filters.name,['in',['D1']]);
  await d.set_value('project','A');
  assert.equal(d.values.destination,'Cairo');assert.equal(d.values.developer,'D1');
  assert.equal(d.fields_dict.destination.df.read_only,true);
  await d.set_value('project',null);
  assert.equal(d.values.destination,null);assert.equal(d.values.developer,null);
  assert.equal(d.fields_dict.destination.df.read_only,false);
  d.values={...d.values,owner_lead:'ATTACKER',inventory_type:'International',physical_unit_type:'Land',destination:'Coast',unit_number:'1',paid:0,over_price:'',remaining:undefined,maintenance_included:0,over_type:'Gross'};
  await d.config.primary_action(d.values);
  const saved=calls.find(c=>c.method.endsWith('submit_owner_action'));
  assert(saved);assert.equal(saved.args.lead,'OWNER-1');
  assert.equal(saved.args.client_request_id,'stable-request');
  assert.equal(saved.args.payload.action_type,'Add Property');
  assert.equal(saved.args.payload.unit_data.paid,0);
  for(const field of ['owner_lead','inventory_type','status','listing_purpose','down_payment','over_price','remaining']) assert(!(field in saved.args.payload.unit_data));
  assert.equal(reloaded,1);
  await d.config.primary_action(d.values);
  assert.equal(calls.filter(c=>c.method.endsWith('submit_owner_action'))[1].args.client_request_id,'stable-request');
  context={current_action:{name:'CALL-1',action_type:'Call',purpose:'Initial Qualification'}};
  await frm.button();assert.equal(dialogs.length,1);
})().catch(error=>{console.error(error);process.exit(1);});
"""
        program = "const fieldMetadata = " + json.dumps({field["fieldname"]: field for field in unit_schema["fields"]}) + ";\n" + prelude + script + checks
        result = subprocess.run(["node", "-"], input=program, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_desk_readiness_ignores_stale_response(self):
        harness = r"""
const assert=require('node:assert/strict');
let handlers;const pending=[];const indicators=[];
global.__=s=>s;
global.frappe={ui:{form:{on(dt,event){handlers=event;}}},call(){return new Promise(resolve=>pending.push(resolve));}};
const frm={doc:{name:'U1',modified:'1',owner_lead:'OWNER'},is_new:()=>false,is_dirty:()=>false,set_df_property(){},dashboard:{add_indicator(label,color){const i={label,color,attr(){},remove(){this.removed=true;}};indicators.push(i);return i;}}};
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
})().catch(error=>{console.error(error);process.exit(1);});
"""
        result = subprocess.run(["node", "-"], input=harness + self.ns["REAL_ESTATE_UNIT_DEFAULTS_SCRIPT"] + checks, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_desk_scripts_parse_in_node(self):
        for name in ("REAL_ESTATE_UNIT_DEFAULTS_SCRIPT", "CRM_LEAD_PHONE_AND_ASSIGN_SCRIPT"):
            result = subprocess.run(["node", "--check", "-"], input=self.ns[name], text=True, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
