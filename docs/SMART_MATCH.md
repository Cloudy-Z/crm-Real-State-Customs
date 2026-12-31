# Smart Match: Buyer requirements and internal Unit suggestions

> **Enhanced pre-release:** See the [paired-branch guide and acceptance checklist](ENHANCED_PRE_RELEASE.md) for current workflows and upgrade precautions. Earlier release notes are historical.

Smart Match ranks commercially ready inventory against a Buyer's requirements. Linked type and location choices, explicit minimum beds, and a required nanny room remain hard constraints in both Smart Match and Exact filters. Price, finishing, delivery, and unknown financing affect the Smart score; Exact filters add exclusions. Commercial readiness is independent of the optional private marketing packet.

Matching produces internal search results or suggestions. It does not link a Unit, fulfill a request, send an offer, reserve inventory, create a follow-up action, or publish anything to a website. Those business changes require the agent's approved workflow submission.

The custom app owns the rules. The CRM portal collects the criteria and shows the results. The source links below point to both implementations and their tests. For current progressive widgets and private website eligibility, see [progressive forms and listing](PROGRESSIVE_FORMS_AND_LISTING.md) and the [editable request/website flow](diagrams/request_and_website.mmd). The website flag/checklist never changes matching eligibility or scoring; no public feed or connector is included.

## How the popup configuration affects search

The [Real Estate Control Panel](CRM_CONTROL_PANEL.md) supplies one **Interest** policy for discovery, Requested edit and the Smart Match picker. `buyerCriteria.js` builds type, broad-category and inventory arguments. `BuyerRequirementCriteria.vue` applies the resolved labels, order and visibility. A required field blocks an incomplete final request, not a search. `interest_form_policy.py` checks saves after relation normalization. The search and reverse-ranking functions still use actual criteria, not labels or layout positions.

If Apartment requires minimum beds but Land hides the field, selecting both makes the shared field optional. A minimum entered anyway still applies to all candidates. Split the request when the minimum should apply to apartments alone. Hiding a previously saved criterion does not delete it, relax matching, recalculate offers or rewrite active suggestions.

Catalog-approved `widget`, `grid_columns` and `badge` attributes also reach the actual discovery/edit/picker criteria through `PropertyChoice`, not only manager preview. Cards, pills, segmented choices and searchable grids preserve canonical values. Destination remains a searchable card grid. Buyer classification/transaction fields allow presentation changes only; their identity, label and order remain fixed. Inheritance is Global → Category → Type, general → exact inventory; a shared alternative keeps a presentation attribute only when all branches agree. Active readable master choices come from `get_requirement_choice_options`, never counts from hidden Units. Late replies are discarded and lookup errors retain the draft with retry controls.

## Where the behavior lives

The forward entry point is [`api.get_smart_matched_units`](../real_estate_crm_customs/api.py). It builds a requirement profile, calls [`get_available_units_for_selection`](../real_estate_crm_customs/api.py), and ranks eligible candidates with [`_score_property_match`](../real_estate_crm_customs/api.py). [`_effective_unit_price`](../real_estate_crm_customs/api.py) defines the comparable sale or rental amount.

[`preference_policy.py`](../real_estate_crm_customs/preference_policy.py) owns linked-choice normalization and validation. Its `evaluate_candidate` function applies shared hard constraints. `match_profile` selects the matching alternative for scoring, and `score_candidate` delegates reverse ranking to the forward scorer. There is no separate reverse scoring formula.

[`inventory_readiness.py`](../real_estate_crm_customs/inventory_readiness.py) separates `_commercial_missing` and `unit_is_inventory_ready` from `inventory_readiness`, which also reports private-packet completeness. [`reverse_matching.py`](../real_estate_crm_customs/reverse_matching.py) owns suggestion eligibility, events, durable repair, authorized reads, and dismissal. [`hooks.py`](../real_estate_crm_customs/hooks.py) registers install/migrate initialization, document events, permissions, and the scheduler.

The portal uses [`BuyerRequirementCriteria.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/BuyerRequirementCriteria.vue) for linked choices. [`LeadUnifiedActionDialog.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/LeadUnifiedActionDialog.vue) previews unsaved requirements and submits the final action bundle. [`UnitSelectionDialog.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/Modals/UnitSelectionDialog.vue) returns pending selections to its caller without writing Interests. [`BuyerRequirementEditDialog.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/Modals/BuyerRequirementEditDialog.vue) saves an unlocked request through the managed update API.

[`LeadInterestWorkboard.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/LeadInterestWorkboard.vue) displays each independent Interest snapshot and its [`BuyerUnitSuggestions.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/BuyerUnitSuggestions.vue) panel. Shared portal normalization lives in [`buyerCriteria.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/utils/buyerCriteria.js) and [`interestWorkflow.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/utils/interestWorkflow.js).

## Independent requests and linked alternatives

Pass `interest` to match one saved `Lead Interest`. [`_lead_property_match_profile`](../real_estate_crm_customs/api.py) loads that exact snapshot. Missing values on it remain missing; they are not filled from another Interest, the Lead's current preferences, or a selected Unit's price. Lead defaults are used when there is no scoped Interest. Explicit preview arguments can adjust the working profile without saving it.

The portal's `requestSnapshot` follows the same rule for persisted Interests. Its pending picker draft takes precedence over saved criteria, including explicit clears. Editing one request preserves its sibling requests and the Lead defaults.

The two choice lists have these semantics:

- `type_choices` is an OR list of allowed `{unit_category, unit_type}` rows.
- `place_choices` is an OR list of allowed `{destination, developer, project}` rows.
- Populated fields within one row are ANDed. A candidate must pass both choice lists when they are populated.

For example, these location alternatives allow Cairo / Developer A / Compound A **or** Coast / Developer B / Phase B. They do not allow Cairo combined with Developer B. The server resolves a Compound's actual Destination and Developer within its own branch, checks readable masters, and rejects conflicting parents.

```json
{
  "type_choices": [
    {"unit_category": "Residential", "unit_type": "Apartment"},
    {"unit_category": "Residential", "unit_type": "Villa"}
  ],
  "place_choices": [
    {"destination": "Cairo", "developer": "Developer A", "project": "Compound A"},
    {"destination": "Coast", "developer": "Developer B", "project": "Phase B"}
  ],
  "min_beds": 2,
  "nanny": "Required"
}
```

Use actual master record names, not display labels. Every property request needs at least one canonical Destination. A selected Compound includes its Phases; a selected Phase includes only itself. A type alternative can leave `unit_type` blank to allow any type in its category. A place alternative can leave Developer and Compound blank to allow anywhere in that Destination.

Selecting a child normally replaces its broader parent alternative. The portal's **Also accept any type** and **Also accept anywhere here** controls deliberately retain the broad row with `keep_broad: 1`. Removing a parent removes its own dependent branches, not unrelated alternatives.

Type choices and place choices are independent dimensions. To express “Apartment only in Cairo, Villa only on the Coast,” create separate requirements. One request with both types and both places accepts either type in either allowed place.

`choices`, `normalize_snapshot`, and `sync_scalar_projections` preserve legacy singleton records. An omitted choice list inherits the existing choices during a managed edit. An explicit `[]` clears that dimension instead of reviving old scalar fields. A property request still cannot be saved without a Destination. Multiple alternatives do not get collapsed into an arbitrary scalar Link. Older scalar-only clients are rejected when an edit would overwrite several saved alternatives.

See [`test_buyer_preference_choices.py`](../tests/test_buyer_preference_choices.py) and [`buyerCriteria.test.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/tests/unit/buyerCriteria.test.js) for branch-local parents, Phase inclusion, explicit clears, and legacy compatibility.

## Smart Match versus Exact filters

Both modes require accessible, commercially ready inventory. Both keep the selected transaction and inventory scope. Both enforce linked type/place alternatives, International Country, explicit minimum beds, and required nanny room. A high score cannot rescue a failure of these gates.

Minimum beds is optional. Blank means no bedroom preference; `0` is an explicit minimum, not a blank. An explicit minimum cannot be satisfied by an unknown bedroom count or a count marked unconfirmed. Counts must be non-negative whole numbers. `nanny` accepts `Any` or `Required`; `Any` permits either presence or absence. `Required` needs a positively confirmed `has_nanny_room` value.

In Smart Match, a candidate can remain visible when its price is above budget, its finishing differs, or delivery is later than requested. Those facts change the score and comparison messages. Unknown payment-plan facts earn no affordability points. Smart Match does not relax linked type or place choices to find an approximate substitute.

With `strict_filters: 1`, the API additionally filters by the requested finishing, price bounds, and latest delivery month. A specified maximum budget requires comparable currency. A specified down-payment or monthly-installment limit excludes every candidate while verified financing comparison is unavailable, including an explicit zero limit. The response labels this mode `Exact Filters` and returns `financing_available: false`.

The shared `evaluate_candidate(..., strict=True)` also checks finishing and delivery. The public forward endpoint applies its extra strict gates in `get_smart_matched_units` and the inventory selector. Final inventory binding rechecks hard constraints and readiness; it does not convert a soft Smart budget or delivery preference into a guaranteed acceptance condition.

The manual search has no minimum score cutoff. It can return `Possible`, `Alternative`, or `Unscored` rows after the hard gates pass. It ranks a bounded candidate pool: the selector reads up to 500 recently modified accessible Units before its application-level readiness and preference checks. Results are clamped to 10–500, with a default of 100. This is not an exhaustive ranked scan of a larger inventory.

## Scope, purchase, rent, and International requests

[`requirement_policy.inventory_categories`](../real_estate_crm_customs/requirement_policy.py) defines domestic purchase scopes: `Resale`, `Primary`, and `Both`. `Both` means Resale plus Primary; it never includes International inventory. Both is the new domestic purchase default. The request category is retained for compatibility. Matched inventory Interests record each selected Unit's actual origin.

The portal asks for Buy or Rent and defaults to the domestic market. A new domestic purchase searches both sources unless a manager changes the default. Preserve historical restrictions. For rentals, compare the monthly rent budget only against a confirmed monthly rate.

Buy requires `For Sale` or `For Sale or Rent` inventory. Rent requires `For Rent` or `For Sale or Rent`, and always searches owner-listed Resale Units. A daily-only rate is not a monthly quote. It gives no monthly affordability credit and is excluded from monthly reverse suggestions.

International property matching requires `interest_category: "International"`, `international_type: "Real Estate"`, and a selected Country. It searches International inventory only. The Destination's stored Country must exactly match that Country; names are not used to infer geography. International Stocks, Charity Work, and other non-property requests do not search Units. Outsource requests do not match inventory.

The progressive popup waits for International subtype and Country before property matching. Saved subtype/Country and criteria stay locked during Match Requested Unit. Non-property subtypes omit new property criteria rather than leaking old property choices into the payload. The legacy `Lead Interested Unit.inventory_search_scope` Select now accepts International so a valid standalone write can complete its compatibility mirror; the mirror remains non-authoritative. Historical domestic restrictions stay intact. Before promoting a legacy Brokerage Request to domestic inventory, edit the unlocked request to set its main Buy/Rent budget. The server rejects promotion without it rather than inventing a budget.

See [`test_owner_rename_and_rentals.py`](../tests/test_owner_rename_and_rentals.py) for Rent normalization and [`test_reverse_matching.py`](../tests/test_reverse_matching.py) for reverse monthly-rate and exact-Country gates.

## Scores, weights, and explanations

`_score_property_match` computes `round(100 × earned_weight / applicable_weight)`. Only requested scoring dimensions enter the denominator. Adding more alternatives does not multiply their weights. `match_profile` uses the first matching branch in each dimension for the normal scoring contribution.

The scoring dimensions are:

- Destination or legacy location: 30.
- Unit Type, or Unit Category when no type is requested: 22.
- Compound: 16.
- Developer: 12.
- Finishing: 10.
- Price range or maximum total/monthly-rent budget: 30.
- Down-payment limit: 12, with no earned points while financing is unknown.
- Monthly-installment limit: 12, also with no earned points while financing is unknown.
- Latest delivery month: 12.

Beds and nanny are eligibility checks, not additional weighted dimensions. Inventory origin and transaction are gates, not scoring bonuses.

Canonical Destination equality earns its full weight. The retained legacy location scorer uses text similarity. Text comparisons for type, Compound, Developer, and finishing give full credit for normalized equality. Substring matches receive a ratio of 0.85. Otherwise the ratio is the larger of token overlap and 0.8 times `SequenceMatcher` similarity. Ratios at least 0.8 produce “matches”; ratios at least 0.4 produce “is similar.” Lower ratios produce a gap. These similarity calculations do not bypass the earlier exact linked-choice gates.

The budget contribution uses these rules:

- Inside the requested range, or at/below the maximum: full budget weight.
- Above the maximum by up to 10%: 75% of budget weight.
- Above 10% and up to 20%: 45% of budget weight.
- More than 20% above the maximum: no budget points.
- Below a specified minimum: `max(0.4, price / minimum)` of budget weight, with a below-range gap.
- Missing comparable price or different/unknown currency: no budget points, with `Price comparison unavailable`.

Delivery on or before the deadline earns its full weight. Late or unknown delivery earns none. A criterion the Buyer did not specify is omitted rather than counted as a failed match.

Levels are `Excellent` from 85, `Good` from 65, `Possible` from 40, and `Alternative` below 40. No applicable scoring dimensions gives `match_score: null` and `Unscored`. The scorer returns at most four reasons and three gaps. Forward results sort by score descending, then effective price ascending, then Unit name.

For a request that specifies only Destination, Unit Type, and maximum budget, the applicable weight is 82. Exact type/place fit with a price 10% over budget scores 91. At 20% over, it scores 80. A currency mismatch with those same type/place facts scores 63. Exact type/place and total-budget fit with both optional financing limits specified scores 77 because those unknown limits add weight without earned points. Read the affordability messages even when the level is Excellent.

## Money, unknown values, and installment tri-state

[`requirement_snapshot` and `requirement_amount`](../real_estate_crm_customs/requirement_policy.py) distinguish an absent budget from explicit zero. Each persisted amount has a corresponding `*_set` flag. A database Currency default of zero with a false presence flag means unspecified. A true flag with zero means a real zero ceiling. Values must be finite, non-negative monetary amounts; the normalizer rounds them to two decimal places.

The comparable Buy amount is positive `total_selling_price`, then positive legacy `total_gross`, then positive legacy `price`. Commercial Buy readiness still requires `sale_price_set` and a positive `total_selling_price`; a legacy fallback alone does not make a Unit ready. [`set_financial_values`](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py) derives that total from sale inputs. Blank or database-default-zero inputs do not establish a free quote. Paid maintenance alone does not establish a sale price.

[`calculate_unit_financials`](../real_estate_crm_customs/unit_financials.py) calculates actual selling price from down payment plus Remaining, including already-paid maintenance only when selected. Remaining maintenance is not added to that selling price. These Unit calculations do not establish a verified Buyer financing plan. Smart Match currently leaves down-payment and monthly-installment comparison unknown even when a calculated Unit `down_payment` or a payment-sheet attachment exists.

The Unit's `installments_status` has three values: `Unknown`, `None`, and `Outstanding`. Unknown never proves fully paid. A positive Remaining balance requires Outstanding for packet consistency. This tri-state controls private-packet completeness; it does not block commercial matching. A payment sheet is not parsed into verified installment affordability.

Forward search labels inventory amounts with the configured site currency. Reverse evaluation uses a Unit currency when present, otherwise the site currency. The Buyer's selected currency is never copied onto inventory to manufacture a match. There is no exchange-rate conversion. Missing or different currencies prevent a positive price comparison. The portal asks for Budget Currency when money is entered and no configured default is available.

The response's `affordability` object separates total budget, down payment, monthly installment, and delivery. Total budget reports `Within budget`, `Over budget`, `Not specified`, or `Unknown`. Financing reports `Unknown financing` for a specified limit and `Not specified` otherwise. See [`test_budget_presence.py`](../tests/test_budget_presence.py), [`test_unit_financials.py`](../tests/test_unit_financials.py), and the finance tests in [`test_approved_api_behavior.py`](../tests/test_approved_api_behavior.py#L619).

## Commercial readiness and the optional private packet

Saving a Unit is not readiness approval. The Unit controller allows unpriced drafts while keeping structural validation, derived financial outputs, immutable Owner/SKU rules and workflow-controlled lifecycle fields. New Unit and Owner intake progress through classification, location, property details, then pricing/documents without intermediate writes. The shared Listing Documents section replaces raw evidence fields on those paths and saved Unit edits. Private uploads can be staged before save and claimed in the final transaction. Keep List on Website off to save internally without required marketing documents. See [`unitIntake.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/utils/unitIntake.js) and the [`Unit controller`](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py).

`unit_is_inventory_ready(unit, deal_type)` checks commercial facts only. It does not read marketing files in matching batches. The checks include saved identity and SKU, an active Unit Type with consistent category, finishing, a valid delivery date, canonical geography, area units, and positive built-up or land area. A Compound is required unless the Unit Type permits standalone inventory. Room-applicable types require explicitly confirmed non-negative whole bedroom and bathroom counts. Land types can be ready without fabricated room counts.

The Unit must be Available with no closing or sold Interest. It needs a compatible listing purpose and the applicable positive price. A general readiness read checks both sides of `For Sale or Rent`; passing `Buy` or `Rent` checks that transaction's requirements. Owner listing approval can separately require prices for the stored listing purpose.

Resale needs an Owner. Primary inventory must not have one. Owner-linked inventory needs `Listed` or `Verification Due`, valid private ownership/identity/agreement evidence, and a non-expired agreement. Commercial readiness rejects blank legacy Owner lifecycle status. It also requires a valid `next_verification_due` no earlier than 14 days before the current site date, including when the stored state still says Listed. See `_commercial_missing` and the live Owner gates in [`owner_workflow.py`](../real_estate_crm_customs/owner_workflow.py).

`inventory_readiness` returns commercial and packet fields, plus per-transaction `side_readiness` when no deal is supplied. For example:

```json
{
  "ready": true,
  "missing": [],
  "packet_ready": false,
  "packet_missing": ["unit_layout", "installments_status", "unit_photo"]
}
```

`ready` and `missing` describe commercial eligibility. `packet_ready` requires that eligibility plus packet completeness. `packet_missing` includes commercial failures and any packet gaps.

The shared `document_checklist` evaluates the published listing policy for packet, preview, website validation and list readiness. These are portable defaults; managers can change the triggers, severity and exclusions through the Control Panel:

| Condition at the time of the check | Default required private evidence |
|---|---|
| Every Unit except confirmed empty land | Unit-specific Layout (`unit_layout`), not a Compound plan |
| Outstanding installments or positive Remaining | Payment Sheet (`payment_sheet`) |
| Ready to Move under the handover policy | Unit Pictures (`unit_photo`) |
| Awaiting handover | Building Design (`building_design`, PDF or supported image) |

By default, empty land waives only Layout among the documents. A pending parcel with a balance still needs Building Design and Payment Sheet. Confirmed mode changes media to Unit Pictures only after actual manager-confirmed handover. Calendar mode is a manager opt-in. A missing or invalid delivery date blocks commercial readiness. Declare installments as None or Outstanding for packet quality; positive Remaining with another declaration adds a packet-consistency gap. Unknown alone does not require a sheet or prove settlement. Packet declaration gaps are separate from website-document checks. Missing marketing files never block otherwise eligible internal matching.

For example, an otherwise eligible standalone Residential Land Unit with positive land area, no finishing and no documents can match only after explicit empty-land confirmation. With pending handover and installments None, `ready` can be true while `packet_missing` contains just `building_design`. In Confirmed mode, the calendar advancing does not replace that requirement with `unit_photo`; actual confirmation does. A conventional parcel without confirmation does not get the exemption.

`reverse_matching._fingerprint` includes the explicit confirmation because it can change commercial eligibility. An unchecked value retains the earlier signature. Building Design does not influence the score or trigger a new match. The eligibility rule lives in `inventory_readiness._structural_missing`; the delivery and document rules live in `inventory_readiness.inventory_readiness`.

Optional files may be absent on save. New/changed files must pass `validate_inventory_evidence`: separate private File records bound to the exact Unit/field, supported type and valid content. Public/remote URLs, duplicate aliases, another Unit's attachments and legal files reused as marketing evidence are rejected. Current-user staged private uploads are claimed transactionally under File locks. Unchanged saved unavailable references may survive workflow saves, but never count as readiness. Custom evidence uses parent binding `website_documents.<document_key>` and cannot move between Units/keys or reuse another actor's staged upload. Readiness APIs return reason codes/labels, not evidence URLs or Owner documents.

The Unit form [`RealEstateForm.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/pages/RealEstateForm.vue) shows commercial status and the shared Listing Documents section; [`OwnerListingWorkflow.vue`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/src/components/OwnerListingWorkflow.vue) directs agents there for current document/website checks. Unit lists use batched website-readiness badges. Linked-Buyer/view metrics, website readiness and internal suggestion counts are different quantities. `count_suggestions(unit=...)` remains a separate permission-safe API. Packet completeness alone grants no website approval or public File access.

The separation is exercised by `test_internal_inventory_can_be_ready_without_marketing_packet` in [`test_unit_intake_readiness.py`](../tests/test_unit_intake_readiness.py).

## Private website readiness, precedence and repeat checks

`listing_policy.default.json` owns the portable document defaults. Managers publish document rules together with form/market rules under one revision, and restore all three together. Triggers are always/outstanding/rtm/pending/never; severity is required or warning. Exact Unit Type and confirmed-empty-land exclusions are explicit. All four built-in keys remain stable; custom keys are safe lowercase identifiers, not DocFields or legal/structural aliases. A warning does not block eligibility.

The policy maps derived delivery statuses to rtm and pending groups. Defaults put Ready to Move in rtm and Off Plan, Due this month, Overdue and Legacy Ready (Unconfirmed) in pending. For an overlap, precedence rtm suppresses pending, pending suppresses rtm, and both requires both groups' applicable documents. Always/outstanding rules still accumulate. Default precedence is rtm. Actual active handover mode and site date drive these checks, never a contract date or stale stored label.

`list_on_website` defaults off. A new opt-in must pass live commercial readiness, required documents and applicable Owner approval. Owned dual listings need both advertised sides approved/priced even when internal transaction-specific matching can proceed on one side. Website readiness also reads available bytes for verified Owner proof/ID and the private agreement. File deletion/provider loss is missing evidence, never approval. Saving an already-opted-in Unit that becomes invalid pauses the flag with `website_unlisted_reason` instead of blocking a genuine sale, withdrawal or price correction.

`website_listing.recheck_listed` repeats live eligibility daily and after committed File/policy/handover-mode changes. It locks current opt-ins in name order, checks bounded 100-row pages with request-local prefetch and queues continuations after commit. It only pauses flag/reason; it never reprices history or opts in again. Agents must explicitly opt in after repair. A future connector must evaluate live readiness and opt-in together. No public catalogue/feed, connector, legal-file export or attachment-download endpoint is implemented.

Authenticated APIs in `real_estate_crm_customs.website_listing` are:

| Method | Scope and response |
|---|---|
| `get_listing_policy()` | Authorized Unit read/create; policy, revision, handover mode, site date and delivery labels. |
| `preview_listing(values)` | Allowlisted draft overlay. A saved name requires Unit/Owner read; unnamed drafts report commercial review on save. Returns document keys/labels/attachment booleans, missing labels, warnings, blocker codes, ready, listed and revision. No writes or claims. |
| `list_readiness(names)` | Up to 100 names with Unit read; inaccessible/missing Units and inaccessible Owners are omitted. Per-name missing/warnings/blockers/ready/listed only. |

`listed` is current website eligibility plus opt-in, not a public-feed result. These responses expose no File URLs, Owner contacts or legal attachments. Portal preview keeps staged input private, discards late replies, validates response shape and offers retry. Internal saves with opt-in off do not depend on successful website preview. Standard File download permissions still apply.

## Reverse suggestions, stale rows, and permissions

`reverse_matching._request_is_open` requires an Interested Buyer, an active Requested requirement, and no linked Unit, replacement, or deletion-request state. Domestic requests must be open Request records in Resale, Primary, or Brokerage Request. International requests must be Real Estate requests with an open or blank request status. Canonical location alternatives are required; ambiguous legacy geography does not become a global search.

`_evaluate` applies the request's scope and transaction, shared hard preferences, and current commercial readiness. It excludes a Unit already linked to that Buyer for the same deal, including historical blank-deal purchase bindings. A reverse suggestion needs a finite score of at least 65 and at least one real scoring reason. Unscored and lower-scoring candidates remain available only through manual search when otherwise eligible.

A suggestion is one deterministic `(Interest, Unit)` pair. `pair_key` hashes that pair, and the schema makes it unique. Workers update the same row rather than creating duplicates. Suggestions and matching state are service-owned records. Generic create/write access and imports are blocked by the [`suggestion controller`](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_match_suggestion/real_estate_match_suggestion.py) and its [`schema`](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_match_suggestion/real_estate_match_suggestion.json).

`get_suggestions` and `count_suggestions` require login and an authorized Buyer or Unit scope. An Interest scope must belong to the supplied Buyer. Each visible pair requires read access to the Buyer, Interest, Unit, and the Unit's Owner Lead when present. Generic document/list/report permission hooks enforce access on those same sides without a capped list of permitted IDs.

The dedicated list and count APIs use `_visible_suggestions` to re-evaluate every active, non-dismissed stored candidate against current data. A Unit sold by a direct write, expired Owner verification, a changed requirement, or lost permissions can therefore disappear before the repair worker updates the stored row. Returned scores and explanations come from this live evaluation. `evaluated_at` remains the persisted evaluation timestamp. Use these APIs for operational suggestions and counts; a raw generic report row is not a fresh matching verdict.

`dismiss_suggestion` hides only that pair. Subsequent worker refreshes preserve its dismissal. The current suggestion panel offers Refresh and guided review; it does not expose a dismissal button. Its Refresh reloads authorized stored candidates and live-validates them. It does not trigger a global matching job.

## Events, scheduler repair, and historical inventory

Unit insert/update/change events invalidate affected active suggestions in the transaction and enqueue matching after commit on the `long` queue. Interest changes invalidate their suggestions and reconcile covered inventory. A new Unit binding also invalidates that Buyer/Unit pair. Buyer role or interest-status changes trigger reconciliation. Attached File changes invalidate their Unit's suggestions and enqueue a refresh without activating untouched historical inventory.

`hooks.py` schedules `repair_suggestions` every five minutes. Each tick advances a durable round-robin Unit-name cursor through at most 25 Units. Each `process_unit` job locks one Unit, then locks individual Interests. It checks existing suggestion rows first, then scans active Requested requirements in pages of 100. Continuations enqueue after commit. Request reconciliation visits covered Unit states in pages of 25. There is no reverse 500-request cutoff.

Persistent state records the fingerprint, coverage, cursors, repair phase, and completion time. Retries use the deterministic pair key. Failed transactional pages do not advance their committed checkpoint. Covered Units are re-evaluated on later sweeps even if their fingerprint or modified time is unchanged. This repairs missed hooks, direct database changes, File changes, and date-based expiry. One five-minute tick is not a promise that all inventory has been swept; queue load and inventory size determine completion.

`initialize_matching` runs after install and migration. It adds indexes and establishes the control boundary; it does not enumerate Units or enqueue matching. Old inventory is silently baselined rather than mass-backfilled. New Units, meaningful document edits, and later matching-field fingerprint changes activate coverage. View counters and modified timestamps alone do not activate inventory. Migration advances a baseline epoch so additive migration changes do not activate previously observed, uncovered history. Request edits reconcile only covered inventory.

Do not call initialization as a routine repair or reset the control boundary/cursors by hand. Use normal approved inventory edits or the bounded repair entry point. Events and repair skip install, migration, patch, and setup-wizard maintenance flags. Scheduler and `long` workers must be running for asynchronous generation; manual forward matching remains synchronous.

## Agent workflow and final submission

1. Open the Buyer and the appropriate guided action. Select Buy or Rent, then the Inventory Type. Add linked type and location alternatives, followed by optional finishing, delivery, beds, and nanny preferences. Set the applicable budget and currency.
2. Click **Find Matching Units** before choosing a Next Action if needed. It previews the unsaved draft. Inspect price source, score reasons, gaps, and the separate affordability messages. Toggle **Exact filters only** when strict exclusions are intended.
3. Select one or more Units. The picker only returns a pending choice. Opening a Unit may log a portal view; it does not create a Buyer Interest. Cancelling discards the pending dialog selection.
4. If no suitable inventory exists in a new property flow, choose **Requested Unit — No Suitable Match**. Final submission stores independent demand without a Unit. A Match Requested Unit action instead requires actual inventory selection.
5. Review Internal Unit Suggestions on an active Requested Interest. **Review in guided action** requires the allowed Add Interest / Match Requested Unit action and no conflicting current action. It prefills that exact request and a draft Unit selection.
6. Choose **Keep searching** or **Finish this request** explicitly after selecting Units. Complete required next-action details and use final **Submit**. The approved bundle promotes matched inventory Interests; only Finish this request fulfills the source request. Offers remain a separate explicit workflow action.

[`submit_lead_action_bundle`](../real_estate_crm_customs/api.py) processes one Frappe transaction with an idempotency key. For Match Requested Unit, it requires exactly one Requested Interest and readable scope. It locks selected Units, checks current permissions and readiness, and enforces the saved request's hard preferences before applying the submitted snapshot. An incompatible change in a draft cannot silently override the saved request's hard conditions. Save an unlocked requirement edit first when those conditions need changing.

The bundle creates or reuses inventory Interests. With `fulfill_request: 1`, it transitions the source to Fulfilled and records replacement links; otherwise the request stays open. Validation failure rolls back the bundle. Replay returns the saved action and same-Lead successor instead of creating a follow-up from a retried draft. The preview and stored suggestion are not final authorization. Direct requirement edits use [`update_interest_record`](../real_estate_crm_customs/api.py); they cannot link inventory or change category and require an unlocked Requested Interest.

The unified popup blocks repeat submit and close while saving, retains errors/drafts and preserves the bundle request key for retry. Shared create popups separately use `popupSubmission.js`: fresh parent draft, target doctype forced after hooks, parent identity stripped while child metadata/`__newname` survive. An unconfirmed plain insert blocks blind retry; a successful save followed by callback/navigation failure remains saved. Owner meeting cancellation has no successor; dedicated reschedule requires current action, future time, optimistic version and a replay key that returns the same replacement.

## Operating examples

Run these read calls in an authenticated CRM browser session or an authorized Frappe integration. Replace the illustrative record names with names the current user can read. These calls do not create Interests or offers.

```javascript
// Preview one saved request with an unsaved budget adjustment.
const preview = await frappe.call({
  method: 'real_estate_crm_customs.api.get_smart_matched_units',
  args: {
    lead: 'BUYER-001',
    interest: 'INTEREST-001',
    interest_category: 'Resale',
    inventory_search_scope: 'Both',
    deal_type: 'Buy',
    max_price: 5000000,
    budget_currency: 'EGP',
    strict_filters: 0,
    page_length: 100,
  },
})
console.log(preview.message.units)

// Read current internal suggestions for that exact Buyer/request.
const suggestions = await frappe.call({
  method: 'real_estate_crm_customs.reverse_matching.get_suggestions',
  args: { lead: 'BUYER-001', interest: 'INTEREST-001' },
})
console.log(suggestions.message)

// Check one Unit's Buy-side commercial and packet gaps separately.
const readiness = await frappe.call({
  method: 'real_estate_crm_customs.inventory_readiness.get_inventory_readiness',
  args: { unit: 'UNIT-001', deal_type: 'Buy' },
})
console.log(readiness.message)

// Optional Unit-scoped live count; it does not count linked Buyers.
const count = await frappe.call({
  method: 'real_estate_crm_customs.reverse_matching.count_suggestions',
  args: { unit: 'UNIT-001' },
})
console.log(count.message)
```

To preview explicit alternatives, pass `type_choices`, `place_choices`, `min_beds`, and `nanny` from the earlier JSON example to the forward API. Use `[]` deliberately to clear a type dimension. Do not send a comma-separated list into a scalar Link. To see strict-finance behavior, repeat a Buy preview with `strict_filters: 1` and `down_payment_budget: 0`; unknown financing excludes the candidates rather than treating zero as unspecified.

An operator can request one bounded repair tick from the site's Bench environment:

```bash
# Enqueues internal repair work; requires the existing scheduler/worker setup.
bench --site SITE execute real_estate_crm_customs.reverse_matching.repair_suggestions

# Inspect scheduler and worker health using the deployment's normal Bench tooling.
bench doctor
```

The repair call writes matching state and suggestion work only. It is not a backfill command, offer sender, publication command, or action planner. Do not use privileged Bench output to judge an agent's visibility; verify reads again as that agent.

## Demonstration with disposable records

Use a test site and existing valid masters. These steps describe a demo; they do not seed or change production data.

1. Create two independent Buyer requests with different budgets or destinations. Give one request two linked place branches. Confirm that reopening it preserves both branches and that editing it leaves the other request unchanged.
2. Prepare commercially ready Units through the normal Unit and Owner workflows. Keep one eligible Unit without a marketing layout or photo and with installment status Unknown. Its commercial result should be ready while its packet result shows the missing items.
3. Preview the request in Smart mode. Confirm that a wrong type/place branch, insufficient beds, or missing required nanny room never appears. Use a valid Compound and its Phases to demonstrate parent inclusion and sibling-Phase exclusion.
4. Compare an over-budget Unit in Smart and Exact modes. Add an explicit financing limit and show the Unknown financing message in Smart mode, followed by an empty Exact result. Compare daily-only and monthly rentals to show the manual estimate and reverse monthly-rate requirement.
5. Save a request with no selected Unit, then create or meaningfully edit matching inventory after matching has been initialized. Allow the after-commit worker and any continuation pages to finish. Review the internal suggestion without submitting; no Interest should be linked and the request should remain Requested.
6. Cancel the guided review, then reopen it and submit a valid bundle with Finish this request. Confirm Fulfilled and the selected inventory Interests. Repeat on another request with Keep searching and confirm it stays Requested. No offer is sent or Unit reserved merely by matching.
7. With a separate still-open request, remove current eligibility or read permission and refresh the dedicated suggestion list and count. They should hide the pair immediately. Run bounded repair to reconcile stored activity, then restore eligibility through the approved workflow if desired.

## Troubleshooting

### No manual results

Check the exact Interest ID and its saved snapshot first. Verify scope, transaction, listing purpose, International subtype/Country, and linked branch tuples. Clear Exact filters to distinguish a hard eligibility failure from a soft preference. Search text is still a filter. The bounded 500-Unit candidate pool can also omit older inventory in a large catalog.

Read `get_inventory_readiness` for the selected transaction. `ready: false` is a commercial gate; `packet_ready: false` alone is not. Correct missing price, geography, confirmed room counts, positive area, Owner lifecycle/evidence, or stale verification through the normal workflow. A legacy total or an Available status by itself does not prove readiness. Check both Unit and Owner Lead read access.

### Exact results disappear after entering financing

Specified down-payment and monthly-installment limits cannot be satisfied with the current unknown financing model. Clear Exact filters to review candidates with truthful unknown messages. Adding a payment sheet, setting installments to None, or reading a calculated down payment does not enable financing comparison.

### Manual results exist but reverse suggestions do not

Reverse requires an open active Requested requirement under an Interested Buyer, canonical geography, a score of at least 65, and no existing same-Buyer/same-deal inventory binding. Check dismissal and the actual monthly-rate requirement for rentals. Untouched historical inventory is not automatically backfilled. Verify the control record, Unit coverage state, cron registration, `long` worker, failed jobs, and remaining cursor pages. Panel Refresh reads candidates; it does not generate missing ones.

### A stale row or count appears in an administrative report

Raw stored suggestion rows can lag behind reality. The dedicated `get_suggestions` and `count_suggestions` APIs enforce live validity and permission checks. Repair later updates persistent activity. Do not replace these APIs with `get_all`, a raw SQL count, or a cached score in portal code.

### A selected Unit fails final submission

The Unit may have been sold, reserved, repriced into an unready state, made inaccessible, or changed outside the saved hard preferences after preview. Reload the request and Unit, refresh matching, and review the current facts. A suggestion draft is only a prefill; final submission rechecks under locks. Do not bypass the failure by directly creating an Interest or editing service-owned suggestions.

### Choices disappear or an older client refuses an edit

Confirm canonical master names and parent relationships. A child selection normally replaces its broad parent; retain the broad alternative explicitly when intended. `[]` is a clear, not an omitted value. Upgrade scalar-only clients before editing a request with multiple alternatives. Portal lookup loaders discard late replies from older parent selections instead of overwriting newer choices.

### Sales User action context fails with `DocType None`

The v16 User Permission path needs a Document's doctype/meta and linked children. Raw `get_all` row dictionaries lack them; Administrator bypasses that branch. `_visible_interests` hydrates trusted database snapshots as Lead Interest Documents before checking permission, then shares readable Interest/Unit/Owner rows across context projections. Keep those permissions intact and test as Sales User with linked User Permissions. A null doctype in a create payload is a separate popup-sanitization issue, not grounds to bypass backend permission checks.

### Optional evidence is rejected

Use a separate supported private upload for each evidence field, attached to the right Unit and field or staged by the current user. Check file bytes, privacy, ownership, duplicate URLs, and attachment bindings. Owner ID, ownership proof, and agreements cannot double as marketing evidence. Missing optional files leave packet gaps; malformed supplied files can still block a save.

## Tests and verification commands

The backend suites use pure policies, extracted API functions, and Frappe doubles; they run without a Bench site. They cover matching policy, transactional/permission behavior, readiness, explicit budget presence, and Unit calculations. Run them from the customization repository:

```bash
cd crm-Real-State-Customs
for suite in test_buyer_preference_choices test_reverse_matching \
  test_unit_intake_readiness test_budget_presence \
  test_approved_api_behavior test_unit_financials; do
  PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
    -s tests -p "${suite}.py" -v || break
done
```

The portal suites are [`buyerCriteria.test.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/tests/unit/buyerCriteria.test.js), [`buyerFlow.test.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/tests/unit/buyerFlow.test.js), and [`unitIntake.test.js`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/frontend/tests/unit/unitIntake.test.js). They cover linked alternatives, draft preview before Next Action, suggestion prefill, one final atomic bundle, managed edits, stale lookups, and Unit intake controls.

```bash
cd crm-Real-State/frontend
yarn test:run tests/unit/buyerCriteria.test.js \
  tests/unit/buyerFlow.test.js tests/unit/unitIntake.test.js
```

The earlier documentation pass recorded successful runs of the listed backend suites and three portal suites. That is historical verification, not a result for the current working tree. This documentation update did not run application suites. Current targets also include control-panel extension, listing policy/evidence, website legal evidence, Buyer recovery and Owner popup backend tests, plus property-field, progressive dependency, listing-documents, website-listing and shared-popup frontend tests. Real v16 Sales User/User Permission, File-provider, worker/scheduler and complete guided-workflow checks remain separate release gates.
