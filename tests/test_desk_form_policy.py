"""Policy adapters execute the actual install.py strings with Frappe-shaped controls."""
import copy
import json
import subprocess
import types
import unittest

from test_december_layouts import ROOT, install_namespace


class DeskFormPolicyTests(unittest.TestCase):
    def setUp(self):
        self.ns = install_namespace()
        self.history = json.loads((ROOT / "tests/fixtures/real_estate_default_history.json").read_text())

    def test_all_exact_historical_defaults_are_recognised_including_retired_repair(self):
        for release in self.history.values():
            for name, settings in release["layouts"].items():
                for layout in (settings["layout"], self.ns["remove_retired_fields"](settings["layout"], self.ns["retired_layout_fields"](settings["doctype"]))[0]):
                    self.assertIn(self.ns["_default_fingerprint"](layout), self.ns["KNOWN_REAL_ESTATE_LAYOUT_DEFAULTS"][name])
                    edited = copy.deepcopy(layout)
                    edited[0]["label"] = "Manager label"
                    self.assertNotIn(self.ns["_default_fingerprint"](edited), self.ns["KNOWN_REAL_ESTATE_LAYOUT_DEFAULTS"][name])

    def test_fresh_layout_seed_and_deliberately_empty_existing_layout(self):
        saved = []
        class Layout:
            layout = "[]"
            _real_estate_layout_seed = True
            def save(self, **kwargs): saved.append(json.loads(self.layout))
        docs = {name: Layout() for name in self.ns["REAL_ESTATE_FIELD_LAYOUTS"]}
        deliberately_empty = next(iter(docs))
        docs[deliberately_empty]._real_estate_layout_seed = False
        self.ns["get_or_create_fields_layout"] = lambda dt, kind: docs[f"{dt}-{kind}"]
        self.ns["ensure_real_estate_layouts"]()
        self.ns["ensure_real_estate_layouts"]()
        self.assertEqual(len(saved), len(docs) - 1)
        self.assertEqual(docs[deliberately_empty].layout, "[]")

    def test_standard_views_update_only_unmodified_attributes_and_seed_new(self):
        writes, inserts = [], []
        class View:
            def __init__(self, **kwargs): self.__dict__.update(kwargs)
            def save(self, **kwargs): writes.append(self.dt)
            def insert(self, **kwargs): inserts.append(self.dt); data[self.dt] = self
        old = next(row for row in self.history["1c6c40f"]["views"] if row["dt"] == "Real Estate Unit")
        columns = copy.deepcopy(old["columns"])
        columns[0]["width"] = "99rem"
        data = {"Real Estate Unit": View(dt="Real Estate Unit", columns=json.dumps(columns), rows=json.dumps(old["rows"]), label="Manager", icon="star", route_name="Custom", filters='[["status","=","Available"]]', public=0, pinned=0, order_by="unit_number asc", is_default=1)}
        class DB:
            def exists(self, dt, filters): return True if dt == "DocType" else filters["dt"] in data
        self.ns["frappe"] = types.SimpleNamespace(db=DB(), get_doc=lambda dt, filters: data[filters["dt"]], new_doc=lambda dt: View())
        self.ns["ensure_real_estate_standard_views"]()
        expected = next(row for row in self.ns["REAL_ESTATE_STANDARD_VIEWS"] if row["dt"] == "Real Estate Unit")
        self.assertEqual(json.loads(data["Real Estate Unit"].rows), expected["rows"])
        self.assertEqual(json.loads(data["Real Estate Unit"].columns), columns)
        for key, value in dict(label="Manager", icon="star", route_name="Custom", public=0, pinned=0, order_by="unit_number asc", is_default=1, filters='[["status","=","Available"]]').items():
            self.assertEqual(getattr(data["Real Estate Unit"], key), value)
        self.assertEqual(writes, ["Real Estate Unit"])
        self.assertEqual(len(inserts), len(self.ns["REAL_ESTATE_STANDARD_VIEWS"]) - 1)
        self.ns["ensure_real_estate_standard_views"]()
        self.assertEqual(writes, ["Real Estate Unit"])

    def test_actual_embedded_adapter_modes_order_labels_failures_and_revalidation(self):
        schema = json.loads((ROOT / "real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.json").read_text())
        program = "const metadata=" + json.dumps(schema["fields"]) + ";\n" + r"""
const assert=require('node:assert/strict');
const tick=()=>new Promise(setImmediate);
global.__=s=>s;
let rules={}, revision='r1', fail=false, deferred=false;
const calls=[],waiting=[],intros=[];
const types={A:{name:'A',unit_category:'Residential',is_active:1,is_land:0,room_counts_applicable:1,can_exist_outside_compound:1},
 L:{name:'L',unit_category:'Land',is_active:1,is_land:1,room_counts_applicable:0,can_exist_outside_compound:1}};
const response=args=>({message:{revision,fields:structuredClone(rules),type_settings:args.unit_types.map(name=>types[name]).filter(Boolean)}});
global.frappe={ui:{form:{on(){}}},call({method,args}){calls.push({method,args});if(fail)return Promise.reject(new Error('offline'));
 if(deferred)return new Promise(resolve=>waiting.push({args,resolve}));return Promise.resolve(response(args));},
 db:{get_list:async()=>[],get_value:async()=>({message:{}})}};
// Narrow jQuery/DOM shape used by Frappe v16 Section and Column. Moving
// wrappers preserves control identity and does not regenerate input listeners.
class Wrapper{
 constructor(key){this.key=key;this.length=1;this.node={key,children:[]};}
 get(){return this.node;}
 parent(){return this.container||{get:()=>null};}
 detach(){if(this.container){this.container.node.children=this.container.node.children.filter(x=>x!==this);this.container=null;}return this;}
 appendTo(parent){this.detach();this.container=parent;parent.node.children.push(this);return this;}
}
function make(doc,isNew=false){
 const form={doc,fields_dict:{},is_new:()=>isNew,set_intro:text=>intros.push(text),set_query(){},
 set_df_property(key,prop,value){this.fields_dict[key].df[prop]=value;},
 async set_value(key,value){this.doc[key]=value;if(this._unitSelectors?.[key])await this._unitSelectors[key]();},
 refresh_field(){}};
 const sections=[];let section,col;
 for(const df of metadata){
  if(df.fieldtype==='Section Break'){section={columns:[],fields_list:[]};sections.push(section);col={form:new Wrapper(df.fieldname+'-col1')};section.columns.push(col);continue;}
  if(df.fieldtype==='Column Break'){col={form:new Wrapper(df.fieldname)};section.columns.push(col);continue;}
  const field={df:{...df},section,$wrapper:new Wrapper(df.fieldname),parent:col.form.get(),input:{identity:df.fieldname}};
  field.$wrapper.appendTo(col.form);section.fields_list.push(field);form.fields_dict[df.fieldname]=field;
 }
 form.layout={sections,fields_list:sections.flatMap(s=>s.fields_list),refresh_sections(){}};return form;
}
""" + self.ns["UNIT_DEPENDENT_SELECTORS_SCRIPT"] + r"""
(async()=>{
 const f=make({name:'SAVED',physical_unit_type:'A',unit_category:'Residential',inventory_type:'Resale',floor:7,roof_area:15,fast_selling:1});
 const roof=f.fields_dict.roof_area, originalInput=roof.input;
 const selectors=bindUnitSelectors(f);await tick();
 assert.equal(calls.at(-1).args.context,'Unit');assert.deepEqual(calls.at(-1).args.unit_types,['A']);assert.deepEqual(calls.at(-1).args.unit_categories,[]);
 const general=f.fields_dict.floor.section;
 const core=general.columns[0].form.node.children.map(x=>x.key);
 assert(core.indexOf('unit_number')>core.indexOf('delivery_date'),'December native core rank');
 rules={roof_area:{mode:'Required',label:'Upper deck',column:3,position:1},floor:{mode:'Hidden'},fast_selling:{mode:'Read Only'}};
 await selectors.retry();
 assert.equal(roof.df.reqd,true);assert.equal(roof.df.label,'Upper deck');assert.equal(roof.$wrapper.parent(),general.columns[2].form);
 assert.equal(general.columns[2].form.node.children[0].key,'roof_area');assert.equal(roof.input,originalInput);
 assert.equal(f.fields_dict.floor.df.hidden,true);assert.equal(f.fields_dict.floor.df.reqd,false);assert.equal(f.fields_dict.floor.$wrapper.parent().get(),null);
 f.doc.fast_selling=0;await selectors.prepareSubmit();assert.equal(f.doc.fast_selling,1,'saved read-only value retained');assert.equal(f.doc.floor,7,'saved hidden value retained');
 // Validation fetches the newly published revision and resets old overrides.
 rules={roof_area:{mode:'Optional',label:'New deck'}};revision='r2';const before=calls.length;
 await selectors.prepareSubmit();assert(calls.length>before);assert.equal(roof.df.reqd,false);assert.equal(roof.df.label,'New deck');assert.equal(roof.$wrapper.parent(),general.columns[1].form);
 assert.equal(f.fields_dict.floor.df.hidden,false);assert.equal(f.fields_dict.floor.$wrapper.parent(),general.columns[1].form);
 rules={};await selectors.retry();assert.equal(roof.df.label,metadata.find(x=>x.fieldname==='roof_area').label);
 // No cross-section move even if a core-column request is returned for a flag.
 rules={fast_selling:{mode:'Optional',column:3,position:1}};await selectors.retry();assert.equal(f.fields_dict.fast_selling.section,general);
 const draft=make({physical_unit_type:'A',unit_category:'Residential',inventory_type:'Primary',floor:9,fast_selling:1},true);
 rules={floor:{mode:'Hidden'},fast_selling:{mode:'Read Only'}};const d=bindUnitSelectors(draft);await tick();
 const payload=await d.prepareSubmit();assert(!('floor' in payload));assert(!('fast_selling' in payload));
 assert.equal(calls.at(-1).args.inventory_type,'Primary');
 fail=true;await assert.rejects(d.prepareSubmit(),/Could not load/);assert(intros.some(x=>x.includes('Retry')));fail=false;
 await d.prepareSubmit();assert.equal(intros.at(-1),'');
 // Same physical type with changing origin still invalidates stale policy.
 deferred=true;rules={roof_area:{mode:'Hidden'}};
 const old=draft.set_value('inventory_type','Resale');await tick();
 const newer=draft.set_value('inventory_type','International');await tick();
 waiting[1].resolve({message:{revision:'new',fields:{roof_area:{mode:'Required'}},type_settings:[types.A]}});await newer;
 waiting[0].resolve({message:{revision:'old',fields:{roof_area:{mode:'Hidden'}},type_settings:[types.A]}});await old;
 assert.equal(draft.fields_dict.roof_area.df.reqd,true);assert.equal(draft.fields_dict.roof_area.df.hidden,false);deferred=false;
 // Explicit standalone-land geography overrides may show previously hidden Links.
 rules={project:{mode:'Required'},developer:{mode:'Optional'}};
 const land=make({physical_unit_type:'L',unit_category:'Land',inventory_type:'Resale'},true);const l=bindUnitSelectors(land);await tick();
 assert.equal(land.fields_dict.project.df.hidden,false);assert.equal(land.fields_dict.project.df.reqd,true);assert.equal(land.fields_dict.developer.df.hidden,false);
 rules={bedrooms:{mode:'Required'},floor:{mode:'Required'}};await l.retry();assert.equal(land.fields_dict.bedrooms.df.hidden,true);assert.equal(land.fields_dict.bedrooms.df.reqd,false);
 // Rebind retains original wrapper anchors even while controls are detached.
 rules={roof_area:{mode:'Hidden'}};await selectors.retry();assert.equal(roof.$wrapper.parent().get(),null);
 const rebound=bindUnitSelectors(f);rules={};await rebound.retry();assert.equal(roof.$wrapper.parent(),general.columns[1].form);assert.equal(roof.input,originalInput);
 // Empty explicit arrays still fetch global configuration.
 const blank=make({inventory_type:'Primary'},true);bindUnitSelectors(blank);await tick();assert.deepEqual(calls.at(-1).args.unit_types,[]);assert.deepEqual(calls.at(-1).args.unit_categories,[]);
 console.log('DESK_POLICY_HARNESS_COMPLETE');
})().catch(error=>{console.error(error);process.exit(1);});
"""
        result = subprocess.run(["node", "-"], input=program, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("DESK_POLICY_HARNESS_COMPLETE", result.stdout)


if __name__ == "__main__":
    unittest.main()
