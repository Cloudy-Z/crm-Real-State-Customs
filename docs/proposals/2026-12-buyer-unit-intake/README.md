# December Buyer requirements, Unit intake and matching

> **Enhanced pre-release:** See the [paired-branch guide and acceptance checklist](../../ENHANCED_PRE_RELEASE.md) for current workflows and upgrade precautions. Earlier release notes are historical.

The field lists and ranks below are defaults. See [manager configuration](../../CRM_CONTROL_PANEL.md) and the [editable resolver flow](../../diagrams/popup_policy.mmd) for permitted per-type changes. Structural, financial and private evidence rules still apply.

The December working tree implements linked Buyer alternatives, optional initial prices, standalone Unit intake, commercial readiness and internal reverse suggestions. This contract describes backend `main` and portal `develop`, reviewed on 29 December 2026, and supersedes the earlier proposal in this directory. Actual test, site-migration and deployment results belong in [release validation](../../RELEASE_VALIDATION.md).

Read the [technical guide](../../TECHNICAL_GUIDE.md) for the wider workflow and [Smart Match](../../SMART_MATCH.md) for forward and reverse matching. The editable [requirement model](requirement_model.mmd), [intake and matching flow](unit_matching.mmd) and [acceptance checklist](acceptance.md) describe the same contract. Neither repository adds a public website, catalogue, feed or publishing action.

## 29 December: impact of the revision

The review compared the requested changes to backend `134448f` and portal `cf31c63`. Buyer ordering, linked multi-select, optional initial pricing, Gross/Net calculations and automatic suggestions already existed. Reusing them keeps saved Buyer requests, amounts, matching thresholds and workflow transitions intact. The changes affect physical intake, what the Owner sees, and the evidence checklist. They do not create another listing lifecycle.

Upgrade the backend before serving the new portal. The post-model patch `patches/v16_0/land_unit_intake.py` seeds only known land masters. New sites use the same exact-name defaults in `master_data.py`. Review custom Unit Types manually. Existing Units are not marked empty, repriced, reassigned or renumbered. A previously complete future packet may now lack Building Design; check it again before any future export. No manual SQL or new public site is required.

## Tags and trusted Owner intake

Fast Selling belongs only to `Real Estate Unit.fast_selling`. Investor belongs only to Buyer `CRM Lead.investor`. Neither flag changes role, workflow status, priority, matching score or publication. There is no Seller role or Owner-level Fast Selling flag.

Owner Add Property fixes the current Owner and inventory source (`Resale`). The server derives them from the authorized Owner Lead and rejects conflicting Owner, source or status payloads. New intake starts Available. Ordinary Desk, portal, API and import updates cannot change or clear an assigned Owner. Legitimate first assignment of an unowned Unit remains subject to the inventory and Owner-role rules. This locks the Unit link, not the whole Lead or its guided actions.

Owner Add Property requires an Interested Owner and uses one atomic action path whether opened directly or from the current Add Property action. A different open Lead action must be completed first. Retrying the same client request does not duplicate intake or its successor.

## Buyer criteria and linked alternatives

`CRM Lead.party_type` remains the sole role authority; `Lead Interest` remains the requirement of record. The guided action places **Category: Buy / Rent** before this property block:

| Order | Agent sees | Buyer requirement | Physical Unit |
|---|---|---|---|
| 1 | Unit Category | Linked category/type alternatives | One category derived from Unit Type |
| 2 | Inventory Type | Resale, Primary, Rent or International | Resale, Primary or International |
| 3 | Unit Type | Linked types under selected categories | One `physical_unit_type` |
| 4 | Destination | At least one validated place alternative | One Destination |
| 5 | Developer | Optional restriction within each branch | Optional for standalone-eligible types |
| 6 | Compound | Optional Compound or Phase per branch | One Compound/Phase, or none when allowed |
| 7 | Finishing Status | Controlled preference | Actual `finishing_type` |
| 8 | Delivery Date | Latest acceptable date | Actual delivery date |
| 9 | No. of Beds | Optional minimum; blank is unconstrained, zero explicit | Actual count with room confirmation |
| 10 | Nanny | Any / Required | Actual room flag |

`Lead Interest Type Choice` stores `(unit_category, optional unit_type)`. `Lead Interest Place Choice` stores `(destination, optional developer, optional project)`. Rows within each list are OR alternatives. One type row **and** one place row must match; populated values within a row are AND conditions. The server validates links, relations and access. Flattened Link lists never become a Cartesian product.

A category-only or destination-only row leaves that branch open. A specific child replaces its broad parent unless `keep_broad` retains it. A Compound fills its actual parents without overwriting siblings. A parent Compound includes Phases; one Phase excludes siblings. Removing a parent removes only dependent choices. Use separate requirements for restrictions such as apartments only in Cairo and villas only at the coast.

Explicit empty lists clear a dimension; omission preserves saved choices. `preference_choices_version` distinguishes intentional clears from legacy scalar fallback. Scalar projections are populated only for a single choice, never by arbitrarily selecting one of several. Discovery, Requested edit and picker share the Vue criteria component. Historical Brokerage/Outsource rows remain readable; there is no duplicate Brokerage section or direct Add Interest button outside the action cycle.

Buy offers Resale, Primary and International. Rent maps to Resale inventory and stored rental-compatible purpose, not a new Rent master value. Domestic scope is Resale / Primary / Both; Both excludes International. Rent uses monthly rent budget. Purchase/down-payment/installment budgets preserve currency and presence flags. Unknown financing and different currencies earn no affordability credit.

Only International **Real Estate** matches Units, and only International inventory with the exact requested Country linked on Destination. Country is not inferred from a name. Other subtypes and non-property requests retain their questions but do not generate Unit suggestions. Unresolved historical geography is not an unrestricted cross-border request.

## Physical Unit and standalone identity

| Physical property column | Order on a wide screen |
|---|---|
| Core and location | Unit Category → Inventory Type → Unit Type → Destination → Developer → Compound → Finishing Status → Delivery Month → Unit Number (per contract) |
| Dimensions | Floor → Floors → built-up area (BUA), Area Unit, land, garden, roof and terrace areas |
| Specifications and status | No. of Beds → No. of Baths → Nanny → Driver → Storage → Parking → Availability Status |

The general Unit form shows workflow-controlled Availability Status. Owner Add Property omits it, locks the Owner and Resale source, and keeps Pricing Method. Available for exposes Sale and Rent toggles on one property. Owner intent is a default only. Fast Selling is a Unit tag. The Owner panel counts only tagged Units returned to the current user; it does not create an Owner flag.

The Unit Type master answers three independent questions. `can_exist_outside_compound` permits a standalone address, `room_counts_applicable` controls room data, and `is_land` permits the agent to confirm empty land. Never infer these from a translated label, a missing Compound, or zero rooms. Destination remains required. Gas stations and schools can be standalone without receiving the land exemption.

For standalone land, hide Developer and Compound on new intake. Keep a saved Compound link visible. Hide room details for non-room types. Land also omits floors, garden, roof, terrace, storage and parking. Only an explicit **Confirmed Empty Land** (`is_empty_land`) on a land type removes the need for BUA, finishing and layout. Enter a positive land area for commercial readiness. Resolve conflicting building or room values before confirming; do not clear historical data automatically. Unconfirmed land still needs finishing and a layout for the respective gates.

New Owner Units derive stored purpose from Sell / Rent / Sell or Rent; non-Owner inventory uses the sale default. Later Owner intent changes do not overwrite existing Unit-specific purpose. Existing rental and dual-purpose history is preserved.

`Real Estate Unit Type.can_exist_outside_compound` controls the Compound requirement. Exact app-owned land, gas/petrol station and school type identities seed standalone eligibility; custom types require manager configuration. `room_counts_applicable` defaults for Residential types. Standalone Units need an explicit Destination but may omit Developer/Compound. A selected Compound/Phase supplies canonical Developer and Destination. Removing it clears stale projections; no dummy masters are created.

New standalone SKUs use immutable `STND-########` identifiers. Compound inventory retains the compound/type/floor format. Frappe Series locking, bounded collision checks and unique keys protect identities. Unit Number is unique within its project, or Destination for standalone inventory, through a case-folded scoped identity key. Issued SKUs never change. Unknown room counts may save; commercial readiness requires confirmed non-negative integer bed/bath counts where applicable.

## Optional prices and Owner follow-up

Both **Owner Price** and **Agent Pricing** permit valid intake without sale or rent figures, through guided intake, Desk, API and import. Invalid, negative or non-finite supplied amounts fail. Blank price stays unknown, not a free asking price. Generic inserts cannot claim approval, legal evidence or workflow availability states.

Owner Price with all figures required by stored purpose proceeds to Documents Pending. If a required price is missing, it remains Pricing Requested with one Unit-scoped **Price Decision — Collect Owner Price** successor. Outcomes are Owner Set Price, Re-price or Declined, not acceptance of an absent proposal. Owner Set Price needs the applicable sale/rent amounts before Documents Collection. Re-price switches to Agent Pricing. A dual-purpose Owner listing needs both sides for full listing approval.

Agent Pricing remains Pricing Requested even if an indicative figure was entered. Its path is Agent Pricing — Price Proposal, then Owner Price Decision. The agent records a proposal and basis; the Owner accepts, sets a figure, requests re-pricing or declines. A proposal alone is not confirmed price approval. Ordinary imported Owner Units receive the same successor routing. Either pending-price path uses the existing Owner Lead Pricing rollup.

## Gross and Net financial calculation

`unit_financials.py` uses Decimal with component-first `ROUND_HALF_UP` rounding to two decimals. **Over Type: Net / Gross** is current; the old `over_is_gross` Check remains compatible. Let Paid be P, Remaining R and entered Over Price O:

- Original / Total at Contract = P + R.
- Net mode: Over Net = O. Gross mode: Over Net = (O − 0.05P − 0.025R) / 1.025. Too-small Gross Over is rejected.
- Property Tax = 0.025P; Total Price Net = P + Over Net + R; Commission = 0.025 × Total Price Net.
- Gross Over = Over Net + Property Tax + Commission. For Gross input, O is authoritative; a rounding residual is assigned to commission so visible components reconcile.
- Down Payment = P + Gross Over + Paid Maintenance only when Maintenance Included is checked.
- Total Selling Price = Down Payment + R. `total_gross` is its compatibility projection.
- Total Maintenance = Paid Maintenance + Remaining Maintenance. Remaining Maintenance never increases Down Payment or Total Selling Price.

For example, P = 1,000,000 and R = 2,000,000 give Original = 3,000,000. Net O = 200,000 yields tax 25,000 and commission 80,000. Gross Over is 305,000, Down Payment 1,305,000 and Total Selling Price 3,305,000. Gross O = 305,000 gives the same Over Net of 200,000 and the same totals. Including Paid Maintenance of 50,000 increases Down Payment to 1,355,000 and Total Selling Price to 3,355,000. Remaining Maintenance stays separate.

No sale inputs means blank sale projections and no sale-price presence. Only new Units or changed financial inputs recalculate. Status-only saves do not reprice history, derived totals cannot be edited directly, and Sold/Rented financial history is protected.

## Save, approval, readiness and private packet

| Decision | Required facts | Meaning |
|---|---|---|
| Save Unit | Valid identity, type, applicable finishing, delivery date, applicable geography and role/ownership rules | Internal record; initial prices and packet files may be absent |
| Owner listing approval | Applicable prices, private ownership proof/ID, signed private agreement with valid dates, guided action | Internal Listed lifecycle and verification schedule |
| Commercial readiness (`ready`, `missing`) | Saved, structurally complete, Available, usable transaction price and current Owner gate when owned | Internal matching/binding candidate, subject to access and request checks |
| Private packet (`packet_ready`, `packet_missing`) | Commercial readiness plus applicable layout, installment declaration/sheet and delivery-dependent photo or design | Internal dossier completeness only |

Commercial structure includes Unit Number/SKU, active category-consistent type, Destination, origin, applicable finishing, delivery date, Area Unit and positive BUA or land area. Applicable room counts must be confirmed. International stock needs verified Destination country. Resale needs an Owner. Owned stock must be Listed or in valid Verification Due grace and pass current evidence/agreement checks. The legacy blank-lifecycle helper is not commercial clearance. Primary and historical inventory also pass this gate; neither has a blanket exemption.

Buy readiness needs positive Total Selling Price with `sale_price_set`. Rent needs compatible Resale purpose and positive monthly or daily rent. A monthly rent comparison cannot use a daily figure. With no deal parameter, readiness checks every side of stored purpose. Missing marketing files and Unknown installments never block internal commercial readiness.

| Condition at the time of the check | Required private evidence |
|---|---|
| Every Unit except confirmed empty land | Unit-specific Layout (`unit_layout`), not a Compound plan |
| Outstanding installments or positive Remaining | Payment Sheet (`payment_sheet`) and a consistent Outstanding declaration |
| Ready to Move under the handover policy | Unit Pictures (`unit_photo`) |
| Awaiting handover | Building Design (`building_design`, PDF or supported image) |

These rules accumulate. **Empty land waives only Layout among the documents.** A future empty parcel with a balance still needs Building Design and a Payment Sheet. Once handover is confirmed the media requirement changes to Unit Pictures. A missing or invalid date blocks readiness; the server does not guess the media. Declare installments as None or Outstanding; Unknown is not proof of settlement. Missing marketing files do not block otherwise eligible internal matching. A complete packet is a private checklist for a future website, not permission to publish or expose attachments.

Files must be distinct private `/private/files/` File records attached to this exact Unit and evidence field, with valid content/type. Authorized current-user staged uploads are claimed transactionally. Cross-Unit files, duplicate URLs, broken content, public/remote URLs and legal-file aliases fail. Owner proof/ID/agreement have separate private Unit/evidence-area associations. Packet files stay private. Readiness returns reason codes, not private URLs or Owner details. No Guest endpoint, public derivative, feed, publication state or publish action is added.

Availability Verification offers **Review Documents** to move the Unit to Documents Pending and schedule Listing Documents. Use it to rebind older legal Files to the correct Unit/evidence area, replace missing evidence or renew an expired agreement. **Still Available** rechecks the legal/price gate before renewing verification; it cannot approve expired or missing evidence.

## Forward review and reverse suggestions

Forward Smart Match, manual selection and final binding share linked-alternative policy and live commercial readiness. Explicit type/place alternatives, minimum beds, Required Nanny and verified International country are hard constraints. Finishing/delivery can contribute score gaps unless strict search is requested. Each dimension earns its normal weight once. An empty result still permits a guided Requested Interest.

Unit changes queue after-commit jobs. `reverse_matching.py` uses bounded keyset pages, durable checkpoints and one unique pair per `(request, unit)`. Interested Buyers' active open Requested property requirements use the forward scoring policy. Automatic suggestions require a numeric score of at least 65 (Good), actual scored reasons and live eligibility; unscored pairs and daily-only rent are excluded. Reasons and gaps remain visible. Suggestions do not create linked Interests, Buyer counters, reservations, Events, messages or offers.

Five-minute repair revisits covered inventory for lost jobs, direct updates, File changes and date expiry. Install/migrate initializes boundary/indexes without enumerating inventory or generating old suggestions. Untouched history is silently baselined; new or meaningfully changed inventory becomes covered. Request/qualification changes invalidate and reconcile pairs. Reads re-evaluate both-side access, related Owner access and live eligibility.

Portal review opens the existing scoped **Match Requested Unit** action. Final submit locks and rechecks request, Unit, readiness, choices and access before creating Matched replacement Interests and fulfilling the request. No automatic Interest, fulfillment or WhatsApp occurs. Manual Smart Match remains available. See [Smart Match](../../SMART_MATCH.md) for maintained ranking and API details.

## Maintainability and release path

Keep normalization/relations in `preference_policy.py`, arithmetic in `unit_financials.py`, commercial/packet checks in `inventory_readiness.py`, legal File association in `owner_evidence.py`, and reverse lifecycle/permissions in `reverse_matching.py`. `api.py` and the Interest controller remain binding backstops. Vue `buyerCriteria.js`/`BuyerRequirementCriteria.vue` share criteria; `unitIntake.js` owns intake allowlists, locks and layout transforms. Do not duplicate policy in page-specific conditionals.

Additive post-model patches `unit_intake_financial_readiness` and `buyer_preference_choices` retain SKUs, totals/contracts, stored purpose and scalar fallbacks. They log unresolved records without inventing approval, room confirmation, installments or suggestions. Installed metadata repairs affected layouts/views while preserving unrelated user choices. Deploy/migrate backend before portal, configure workers/scheduler, and run the [acceptance checklist](acceptance.md). Record actual commands, SHAs and site outcomes in [release validation](../../RELEASE_VALIDATION.md); implementation is not a completed deployment.
