# Buyer requests, property intake and website readiness

**Frappe v16 · paired `enhanced-pre-release` branches · 31 December 2026**

An agent can record a Buyer’s request without linking a Unit, and an Owner can supply a Unit before deciding its price. Neither action publishes a property. **List on Website** records an opt-in after the server verifies eligibility. The public website, feed and customer messaging are outside this release.

[Editable workflow diagram](diagrams/request_and_website.mmd) · [Control Panel](CRM_CONTROL_PANEL.md) · [Smart Match](SMART_MATCH.md) · [Release checks](RELEASE_VALIDATION.md) · [Portal implementation](https://github.com/Cloudy-Z/crm-Real-State/blob/enhanced-pre-release/docs/real-estate-december-intake.md)

## Record an unmatched Buyer request

1. Open a Buyer’s **Interest** tab. For an Interested Buyer with no competing open action, choose **Add new buyer interest**. During an initial call, choose **Answered → Interested** to enter the same flow. If a different action is already open, finish or resolve that action first.
2. Choose **Buy** or **Rent**. For a domestic purchase, the default search covers both Primary and Resale. Renting uses eligible Resale inventory and a monthly budget. Choose the Unit Category and one or more applicable Unit Types. For International, choose the subtype and country; non-property requests do not search inventory.
3. Click each Destination card once to select it. Click again or remove its chip to deselect it. Search filters the cards. Refine Developer and Compound for each destination, then enter applicable finishing, delivery month, bedrooms, Nanny and budgets. The form does not require a Next Action to let you fill these fields.
4. Review matching Units if useful. Search alone creates nothing. Select one or more suitable Units, or choose **Requested Unit — No Suitable Match** to record demand without an inventory link. This choice clears any provisional selection. It does not mean the Buyer rejected an offer or lost interest.
5. Choose the next action and timing. **Do Now** opens the next result form immediately. **Start Call** is the only step that opens the dialer; a save or retry cannot place a call. **Schedule for Later** requires a future date and time and creates a linked Event instead of opening the result form.
6. Click **Submit Action** once. For an unmatched request, check that the request appears once, the Lead reflects the current workflow and the intended follow-up is visible. In an isolated new-request case the status is **Requested**. A different active Interest can affect a multi-Interest Lead’s overall stage.

There are no intermediate Saves. Changing a result removes inactive sections from the form and validation. For example, switching an answered follow-up to **Wrong Number** must not leave the old outcome or its Next Action mandatory.

**Example:** choose New Cairo → Developer A → Compound A, and leave North Coast broad. A North Coast Unit need not belong to Developer A. Each place row is an alternative; values within one row must agree. Editing search results does not rewrite a saved request. Edit an unlocked request before matching, and choose **Finish this request** only if you want to stop looking.

## Why New Request showed “DocType None not found”

The failing field was not a missing DocType definition on the site. A Sales User’s submission reached `submit_lead_action_bundle`, then `complete_lead_action` and `get_lead_action_context`. The action context needed to rebuild the Interest choices and workboard before Frappe could return the response. It passed a database row from `get_all(fields=["*"])` to `frappe.has_permission(..., doc=row)`. That dictionary lacked the Document metadata used by Frappe v16’s permission checks. The framework tried to resolve a DocType named `None`. Administrator bypassed that permission path, so an Administrator-only test missed the defect.

The fix in [`api.py`](../real_estate_crm_customs/api.py), `_visible_interests`, constructs a Frappe Document from each trusted server row with `frappe.get_doc(dict(row, doctype="Lead Interest"))`. It checks record access and uses bulk permission-filtered reads for linked Units and Owners. Context, workboard and action decisions share that result. Do not trust a client-supplied DocType, bypass permissions or issue one new Unit query per card. The compatibility child `Lead Interested Unit` also accepts International scope so a legitimate International request can complete its separate mirror write.

The Buyer action locks the Lead and uses one request ID. The Interest, compatibility row, Lead state, action and applicable successor/Event share a transaction. An exception before commit rolls back that transaction. Replaying an accepted ID returns the original saved successor and Event, not a new plan from the edited browser draft. An immediate successor opens only if it is still open and unscheduled.

### Diagnose a similar report

1. Reproduce as the affected role on staging. Record the Lead ID, time and action, not a customer’s phone, private URL or session token.
2. In the browser Network panel, select the failing POST. For Buyer requests look for `real_estate_crm_customs.api.submit_lead_action_bundle`. Distinguish a rejected save from a successful POST followed by a failed refresh. The optional telemetry `is_enabled` request is not a save endpoint.
3. Read the first application frame above Frappe’s permission or metadata lookup in the traceback. Verify the type and DocType of the object passed to `has_permission`; do not log the entire record. Test both Administrator and Sales User, then a user denied the related Unit or Owner.
4. Check the number of Interests, action executions and linked Events before retrying. A plain `frappe.client.insert` does **not** share the Buyer request-ID guarantee. No Lead deletion, database reset or manual SQL is needed for this fix.

| What the agent sees | What to do |
|---|---|
| Validation or permission rejection | Keep the draft, correct the active field or access issue and resubmit. Do not invent values for hidden fields. |
| Buyer or Owner action response lost | Retry in the original action dialog with its retained request ID. Check the recovered result; changing the draft does not amend an accepted action. |
| **Save not confirmed** on generic creation | Check the list or record first. Start a fresh attempt only after confirming it was not created. |
| Saved, but a callback, link or navigation failed | Open the saved record and repair the follow-up only. Do not repeat the insert. |
| Call Log → Create Lead | The server locks the Call Log and reuses a readable linked Lead. The default mobile is the incoming caller or outgoing destination. An explicit valid mobile takes precedence. |

## Add a Unit or an Owner property

Open **Real Estate Units → New** or **Owner → Properties → Add Property**. An Owner must be Interested and cannot have another conflicting action. Owner intake locks the current Owner and Resale source, keeps Pricing Method and omits Availability. **Available for** expresses Sale, Rent or both without a duplicate Listing Purpose field. Investor belongs to the Buyer; Fast Selling belongs to the Unit.

| Stage | What appears and why |
|---|---|
| Classification | Unit Category, inventory source and the filtered Unit Type. A sole valid child can be selected following an explicit parent change. Opening a historical record does not overwrite it. |
| Location | Destination plus the applicable Developer and Compound. Standalone eligibility, land classification and whether room counts apply are independent Unit Type settings. |
| Property details | Contract Unit Number, delivery month (`YYYY-MM`), applicable finishing, floors, areas and specifications. Confirm empty land explicitly. A blank Compound or zero bedrooms never establishes vacancy. |
| Pricing and documents | Enter known numbers or leave pricing deferred. Upload the available private files. Leave **List on Website** off for internal intake. |

The live preview estimates **Original Total = Paid + Remaining**, **Down Payment = Paid + Gross Over + applicable paid maintenance**, and **Actual Selling Price = Down Payment + Remaining**. Remaining maintenance stays separate. The server resolves Net/Gross rules and computes the saved amounts. Missing price is not zero. An unpriced Owner Price intake leads to **Collect Owner Price** rather than an invented quote.

## Set website requirements without rebuilding the portal

A Sales Manager, System Manager or Administrator opens **Settings → Customization → Real Estate Control Panel**. Select the form context and scope to change supported fields. For instance, keep Destination as **Visual Cards**, set a three-column desktop grid, show badges, then use pill chips for finishing and a segmented control for Buy/Rent. Searchable choices are available on supported fields. The catalog controls what can change. A label or widget never changes a stored Link, a permission or a required workflow transition.

Open **Website listing documents**. These are the [shipped defaults](../real_estate_crm_customs/listing_policy.default.json), not fixed Vue conditions:

| Evidence | Required by default | When it does not apply |
|---|---|---|
| Layout (Floor Plan) | All ordinary Units, including land with a building | Confirmed empty land only |
| Payment Sheet | Positive Remaining **or** explicitly Outstanding installments | No positive balance and no outstanding declaration. A missing price alone does not trigger it. |
| Unit Pictures | Ready to Move | Awaiting delivery under the default mapping |
| Building Design | Off Plan, Due this month, Overdue or Legacy Ready (Unconfirmed) | Confirmed Ready to Move under the default mapping |

**Examples:** a paid, delivered apartment needs Layout and Pictures. An undelivered apartment with a balance needs Layout, Building Design and Payment Sheet. A confirmed empty plot awaiting handover with no outstanding installments needs Building Design under the default rules. The land exception removes only Layout.

Delivery uses the site month and handover policy. Confirmed mode requires actual handover confirmation. Calendar mode uses the delivery month. If a status is in both groups, select **Ready to Move wins** (default), **Awaiting handover wins** or explicitly require both. A signed contract date is not a delivery date.

To add an energy certificate, create a document with a stable key such as `energy_certificate`, choose a trigger and set it to **Warning** while collecting files. Preview, **Review & activate**, and reopen a Unit. Making it required later can pause previously eligible records. The manager can exclude readable Unit Types, change labels without breaking stored evidence, and disable a rule using `never`. Do not rename stored keys to change display text.

### What gets stored

- The **Real Estate CRM Settings** Single stores `revision`, `form_rules`, `market_rules`, `listing_policy` and their previous snapshots. Presentation attributes are `widget`, `grid_columns` and `badge`. Listing policy contains `rtm_statuses`, `pending_statuses`, `precedence` and `documents[]`. Each row has `key`, `label`, `trigger`, `exclude_empty_land`, `exclude_types` and `severity`.
- `form_policy.save_configuration` validates a manager’s expected revision and current master references. A stale editor must reload. **Restore previous** affects all three policy groups, not one field. Blank new-site settings use defaults. If nonempty settings are malformed, eligibility is blocked; review the proposed replacement and explicitly activate it. Reading the screen cannot repair stored data.
- **Real Estate Unit** stores `list_on_website`, `website_unlisted_reason` and `website_documents`. Standard uploads use their existing Unit fields. Additional **Real Estate Website Document** rows identify a document by `document_key` and `file`. The private File binds to the parent Unit and `website_documents.<key>`, not an editable label or row number.

## Save internally or opt in

**Internal save:** keep the switch off and use one final **Create** or **Save**. Normal identity, permission and evidence checks still apply. Missing marketing files alone do not prevent internal matching. Matching still requires commercial readiness for the requested transaction. An automatic suggestion is not an offer, message or reservation.

**Website opt-in:** turn the switch on once. Click or drop a separate file into each missing required card, then save once. Uploads stage private Files; they do not create the Unit early. Canceling can leave an unbound private upload. An existing, commercially ready Unit with all files already attached needs just the switch and Save. A warning is advisory. An Owner listing still needs verified legal proof, agreement, availability and approved pricing. A dual Sale/Rent website listing requires approval on both sides.

The Unit controller rechecks the current policy on normal Desk, CRM, API and import saves. New invalid opt-ins are refused. If a previously opted-in Unit becomes invalid, the actual correction is saved, the flag is cleared and a reason is recorded. File and policy changes schedule checks after commit; a daily job also checks listed Units in bounded pages. Repair does not automatically opt a Unit back in.

On the Units list, **Missing Docs (X)** counts required gaps. **Commercial review needed** means the packet alone is insufficient. **Ready for Website** reports eligibility, not publication. A future connector must require live readiness and an active opt-in. It must never export private evidence URLs.

## Developer map

| Responsibility | Start here |
|---|---|
| Buyer action, workboard and replay | [`api.py`](../real_estate_crm_customs/api.py): `submit_lead_action_bundle`, `_bundle_idempotent_result`, `_visible_interests`, `get_lead_action_context` |
| Form configuration and effective schemas | [`form_policy.py`](../real_estate_crm_customs/form_policy.py), [`interest_form_policy.py`](../real_estate_crm_customs/interest_form_policy.py); portal `RealEstateControlPanel.vue`, `PresentationPolicyEditor.vue`, `ListingPolicyEditor.vue` |
| Shared staged forms | Portal `frontend/src/pages/Lead.vue`, `RealEstateForm.vue`, `components/LeadUnifiedActionDialog.vue`, `BuyerRequirementCriteria.vue`, `Controls/PropertyChoice.vue`, `PropertyField/`, `UnitIntakeLayout.vue` |
| Evidence and scope | [`listing_policy.py`](../real_estate_crm_customs/listing_policy.py), [`listing_evidence.py`](../real_estate_crm_customs/listing_evidence.py), [`owner_evidence.py`](../real_estate_crm_customs/owner_evidence.py), [`Unit controller`](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py) |
| Readiness and rechecks | [`website_listing.py`](../real_estate_crm_customs/website_listing.py): `get_listing_policy`, `preview_listing`, `list_readiness` (up to 100 names), `validate_website_listing`, `recheck_listed`; [`bulk prefetch`](../real_estate_crm_customs/readiness_batch.py) and [`hooks`](../real_estate_crm_customs/hooks.py) |
| Popup lifecycle | Portal `utils/popupSubmission.js`, `components/Modals/FieldLayoutDialog.vue`, `CallLogDetailModal.vue`, `composables/doctypeModal.js` and `data/document.js` |

## Staging sign-off

Use paired revisions from both repositories. Install CRM before the custom app on a new site. On upgrades, back up staging, migrate with the new backend, rebuild the portal assets, restart normal workers and hard-refresh the browser. Check the long queue and scheduler. Do not run fixture scripts on a live site.

- [ ] As a **Sales User**, create an unmatched request with two destinations. Verify one Interest, one final POST and one follow-up. Repeat on another Lead through an answered initial call. Compare with Administrator.
- [ ] Test immediate and scheduled timing. First click on Answered must work. Change Completed to Wrong Number; old Next Action fields must disappear. Verify the scheduled Event time in the site timezone.
- [ ] Reject a mismatched International country, correct it in the same draft and submit. Test Rent and International non-property requests separately. Confirm restricted Users cannot see unrelated Units or Owners.
- [ ] Simulate a validation error, a double click, a lost response and a failed navigation. Verify the correct recovery path for action bundles versus generic inserts. Test both Call Log directions.
- [ ] Save unpriced Primary and Owner Units with the switch off. Switch apartment to standalone land. Check that hidden fields neither block submission nor erase historical links.
- [ ] Exercise the three document examples above. Try a private file belonging to a different Unit, a public URL and a missing file. None should count. Restore valid files and opt in again explicitly.
- [ ] Change a manager warning to required in staging, check the list and pause reason, then restore. Attempt an edit from a stale second manager tab. Verify cache refresh and scheduled workers with the actual storage provider.
- [ ] Repeat on a physical Android phone and iPhone. Check short screens, keyboard, scrolling, file selection and dialer handoff. Browser viewport checks do not test phone hardware.

For isolated regression, see [`check_request_cycle.py`](../tools/check_request_cycle.py) and [`check_website_listing.py`](../tools/check_website_listing.py). Both require a disposable `.localhost` bench, use the real v16 dispatcher and roll back their fixtures. See [release validation](RELEASE_VALIDATION.md) for what was actually run.
