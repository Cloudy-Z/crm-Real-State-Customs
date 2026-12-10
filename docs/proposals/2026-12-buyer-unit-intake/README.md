# Buyer requirements, Unit intake and automatic matching

**10 December 2026 · Proposed for approval · Frappe v16.** An agent should be able to save a Unit before the Owner knows the price. Saving it, making it available to Buyers, and publishing it on a website are three different decisions. This proposal changes no deployed forms, records or statuses.

Reviewed against [backend `1c6c40f`](https://github.com/Cloudy-Z/crm-Real-State-Customs/tree/1c6c40f) and [portal `6474cf88`](https://github.com/Cloudy-Z/crm-Real-State/tree/6474cf88). The [technical guide](../../TECHNICAL_GUIDE.md) describes the released application. The [acceptance checklist](acceptance.md) and editable [requirement model](requirement_model.mmd) and [intake and matching flow](unit_matching.mmd) describe the proposed change.

## Decisions for approval

1. **Fast Selling:** place it on the Owner Lead, paired with Investor on the Buyer Lead. Neither tag changes role, status, priority or website visibility. Under this default a tagged Owner's individual Units do not inherit the tag. If only one particular property is being sold urgently, put Fast Selling on the Unit instead. “Seller” is a heading, not an eleventh Buyer field.
2. **Financial reference:** keep the existing calculation and the financial fields listed below. The earlier supplied `fields.docx` is available; the WhatsApp version has not been verified. Confirm it is the same layout or supply the message before changing financial rules.
3. **Website destination:** specify the public site, app or feed that will consume listings. Neither repository has a public property catalogue. Implement the readiness check in the custom app; enable no public feed until its destination and publishing permissions are agreed.

Approval of the rest of this design can stand separately from the website integration. The proposed agent role for publishing is a specifically authorized listing manager. Automatic matching produces internal suggestions, never automatic offers.

## Buyer: one requirement per search, many acceptable choices

Keep `CRM Lead.party_type` as the sole role and `Lead Interest` as the requirement of record. In the guided action, label `deal_type` **Category: Buy / Rent**. Put it above the property criteria. Remove the agent-facing **Interest Requirement (Brokerage Request)** section and duplicate Lead-level preference inputs. Do not remove the ability to record an unmet request or read historic Brokerage and Outsource rows. Keep notes, international details, conditional Currency budgets and Next Action in their own parts of the dialog. Search comes after preferences; final submit remains atomic.

Inside the criteria block use this order. The second field doubles as the requested four-way Interest Requirement selector; do not add a second control for the same choice. The underlying values differ between a requirement and a physical Unit.

| # | Agent sees | Buyer requirement | Physical Unit |
|---|---|---|---|
| 1 | Unit Category | One or more linked categories | `unit_category`, consistent with the Unit Type |
| 2 | Inventory Type | Resale, Primary, Rent or International, compatible with Category | `inventory_type`: Resale, Primary or International |
| 3 | Unit Type | Multiple linked types under the selected categories | `physical_unit_type`, one linked type |
| 4 | Destination | One or more linked destinations; at least one on a property request | `destination`, one location |
| 5 | Developer | Optional; multiple developers operating in the chosen destinations | `developer`; optional for a standalone-eligible type |
| 6 | Compound | Optional; multiple Compounds or specific Phases under valid parents | `project`; one Compound/Phase, or none for an eligible type |
| 7 | Finishing Status | Controlled choice mapped to `requested_finishing_type` | `finishing_type`; label change only |
| 8 | Delivery Date | Latest acceptable date, `requested_delivery_date` | `delivery_date`; readiness derived from it |
| 9 | No. of Beds | New optional minimum. Blank means no constraint; zero can be explicit | `bedrooms`, actual count |
| 10 | Nanny | New preference: Any / Required. Blank or Any must not mean “must not have” | `has_nanny_room`, actual room flag |

For **Buy**, offer Resale, Primary and International. For **Rent**, select Rent and map it to `deal_type=Rent`, origin Resale and a rental-compatible listing. Keep monthly rent budget, not total purchase price. Do not add Rent to the inventory master or rewrite historical deal types. For domestic purchases keep the existing optional Smart Match scope (Both / Primary / Resale) separate from the request label. Both does not include International. Preserve monthly-installment and down-payment budgets and the flags that distinguish blank Currency from zero.

International still asks for country and subtype. Stocks, Charity Work and other non-property interests stay on their own track. Only International **Real Estate** can produce Unit suggestions. Before enabling it, extend the inventory query, request action and final binding guards, which currently restrict inventory matching to domestic categories. Add a real country link on Destination or an equivalent verified geographic source. The current country check refers to a field missing from the app's Destination DocType. Do not infer country from a city name, and do not match an unresolved historical location across borders.

## Dependent choices without false combinations

Persist each chosen `(category, optional type)` and `(destination, optional developer, optional compound/phase)` as validated, linked child rows on the standalone Interest. Use a category-only or destination-only row when the agent deliberately leaves that branch open. When a specific child is chosen, replace its unrestricted parent row unless the agent explicitly keeps that broader choice. Do not turn a flattened list into every possible combination. One of the selected type alternatives **and** one of the selected location alternatives must apply. Within each alternative, all its populated values must agree.

Example: a Buyer chooses an apartment in Compound A in New Cairo or another selected Compound B in North Coast. Both locations remain in the same request. Selecting B must not replace Cairo's Developer. Removing North Coast removes only the choices that depend on it. If the Buyer intentionally wants different *types* in different *locations* (for example, apartments only in Cairo and villas only at the coast), use two requirements; separate type and place lists do not express that restriction.

Derive the Developer choices from accessible Compounds in the selected Destinations. Narrow Compounds by Destination and any Developer selected for that branch. A Compound can fill its actual parents without overwriting siblings. An explicit parent Compound includes its Phases; a specified Phase includes only itself. Use the same relations at lookup, preview, save and final selection. An explicit empty array clears a saved filter; an omitted field means no override. Do not serialize arrays into the existing scalar Link fields.

## Unit and Add Property

A Unit is one asset with one type and one location. Show the same ten fields in the same order with single-value controls. Keep Unit Number as identity outside that block. Follow it with **Floor** (the Unit's floor), **Floors** (number of floors), **Areas** (BUA, land, garden, roof and terrace plus unit of measure), **No. of Baths**, **Driver**, **Storage**, **Parking**, and **Availability Status**. Availability belongs on the general Unit form. Omit it from Owner Listing Intake; the server sets a new intake to Available. Reserved, Sold and Rented remain workflow decisions.

Move the Compound requirement from the unconditional DocType flag into a server rule based on a Unit Type master flag, e.g. `can_exist_outside_compound`. Seed and document the applicable Land, Gas Station and School types by master identity. A compound-bound type must select a valid project with consistent Developer and Destination. For a standalone type require an explicit Destination; Developer and Compound may both be empty. A selected project still supplies the canonical geography. Clear stale projections when the last project is removed. Do not add dummy developers or compounds to pass validation.

Keep all issued SKUs. For new standalone Units reserve a distinct immutable prefix and use a concurrency-safe sequence with a database uniqueness constraint and bounded retry. Do not use a mutable place name or blank project as identity. Enforce Unit Number uniqueness within the project for compound inventory, and within the Destination's standalone inventory otherwise. Verify the importer, Desk create, portal Quick Entry, API, project-to-Unit sync and filters use the same rules. Current schema also requires bed/bath counts; do not describe a missing count as a recorded zero or require fabricated room counts for non-residential types. Make applicability explicit in UI and server validation.

## Owner intake and pricing

Keep **Pricing Method: Owner Price / Agent Pricing**. The guided intake must show the current Owner read-only and take the authoritative Owner from the checked Lead, not a client field. Reject conflicting payloads. Once ownership exists, ordinary updates through portal, Desk, API and import cannot change or clear it. Preserve legitimate first assignment of an unowned Unit under existing inventory/role rules. This locks the Unit's Owner link, not the entire CRM Lead record or its guided actions.

Remove **Listing Purpose** from every agent-facing view and form: Desk layouts and scripts, portal quick entry, Unit form, list columns and filters, cards, picker and saved-view configuration. Keep the stored `listing_purpose` for correct matching and Sold versus Rented closing. Derive it on new Owner Units from Sell / Rent / Sell or Rent; apply the existing non-Owner sale default. Do not overwrite a Unit's existing value when the Owner changes intent later. For an Owner offering different Units on different terms, preserve existing Unit-specific values; any new per-Unit override requires a separate authorized workflow, not a resurrected Listing Purpose input.

Allow any valid new Unit to be saved without a sale or rent price, from all entry points. Preserve which amounts were supplied rather than displaying a calculated zero as an asking price. Reject invalid or negative inputs. A dual-purpose Unit with only one side priced is incomplete for the Owner's full listing gate. Owner Price with no figure should enter a pricing follow-up for **the Owner to supply a figure**, not Agent Pricing and not a false Documents Pending completion. Reuse the Owner Lead's existing Pricing rollup; if a new Unit-level pending reason/state is used, give it exactly one successor action. Agent Pricing retains proposal and Owner decision. Receipt of the relevant prices moves the Unit to Documents Pending. Owner verification still controls internal Listed status.

The current financial group is Paid (Resale only), Over Price, Over Is Gross, derived Over Net and Down Payment, Remaining, tax, commission, net/gross totals, maintenance and monthly/daily rent. `unit_financials.py` currently computes Down Payment as Paid + entered Over Price. Net = Paid + Over Net + Remaining; tax = 2.5% of Paid; commission = 2.5% of net; gross = net + tax + commission. Keep server rounding and the Gross Over reverse calculation. Do not introduce a different formula from an unverified message.

## Internal listing versus website publication

| Decision | Required | Result |
|---|---|---|
| Save Unit | Valid identity, type, applicable location and ownership. Price and public marketing media can be absent. | Internal inventory record only. |
| Show to a Buyer | Available; correct inventory origin, transaction, usable price and existing Owner listing eligibility. An owned listing still needs the private proof/ID/agreement gate and valid verification. Unknown price is not a zero-price bargain. | Eligible for internal search or suggestion, subject to access. No automatic publication. |
| Publish to website | Separate authorized decision. Require internal marketability, Unit-specific layout/floor plan, a payment sheet if installments remain, and at least one photo if Ready to Move. | Only approved public fields and marketing media go to the specified site. |

Track installments as unknown / none / outstanding, or use an equally reliable verified schedule. Positive remaining installments require the sheet. A missing Currency value that happens to read as zero must not prove that installments are settled. Require confirmation before publishing if the state is unknown. Determine RTM using the effective delivery date in the site's time zone (today or earlier). A generic Compound master plan is not a floor plan for the Unit.

Verify the attachment exists, belongs to the Unit and has the right evidence type and permission. Keep payment sheets internal by default. Owner ID, title, signed agreements, contracts and private file URLs must never enter a website response. Publish only explicitly approved marketing copies of layouts/photos and an allowlist of public fields. Use a separate publication state; an agent seeing `Listed` in the CRM is not publication approval. Recheck on read/export and retract on reservation, sale, withdrawal, loss of evidence, expired eligibility or the RTM date arriving without photos. Legacy blank listing state is not permission to publish. No Guest access to the raw Unit DocType is required.

## New Unit → existing Buyer requests

After a Unit insert commits, queue a Frappe job for that Unit. An unpriced or unapproved Unit produces no actionable suggestion. Queue it again when its price, eligibility or match criteria change. Cover updates made through workflow services and import, not just Vue saves. Invalidate stale results when a request closes, is edited, or a Unit becomes unavailable. Use bounded indexed batches with a stable cursor; do not call the capped interactive picker once per Buyer or silently skip later requests.

Start with Interested Buyers' active, open property requests in `Requested`. Exclude already-linked candidates for the same Buyer and deal, terminal/superseded rows, and incompatible purpose or origin. Enforce valid geography including country for International, and explicit allowed alternatives. For automatic suggestions honor minimum beds and Required Nanny; unknown data cannot meet an explicit requirement. Rank the remaining Units with the same explainable policy as forward Smart Match. Proposed initial automatic cutoff: the existing **Good** band or better (65/100); lower-scoring alternatives stay available in manual search. Unscored pairs are not automatic suggestions. Do not use unknown finance facts or cross-currency prices as evidence of affordability. Expose reasons and gaps to the reviewing agent.

Store one suggestion per `(request, unit)` behind a unique key. Repeated events update the same row. A suggestion is not a Matched Interest, a fulfilled request, a Buyer counted on the Unit, a reservation, a message or an offer. List or count suggestions only for agents who can read both sides. When an agent chooses a suggestion, call the existing scoped **Match Requested Unit** action with the authorized selection. Under lock, recheck access, open state, eligibility and price before creating replacement Interests and fulfilling the request in the existing transaction. Dismissal affects only that suggestion. Preserve a manual route when no suggestion qualifies.

## Changes by source and release path

| Current source | Change after approval |
|---|---|
| `requirement_policy.py`, `api.py` (`_validate_requirement_relations`, `get_available_units_for_selection`, `_score_property_match`, `get_smart_matched_units`), `doctype/lead_interest` | Normalize one requirement representation for preview, submit, forward and reverse scores. The current picker accepts single links and the current binding checks are narrower than the picker for Phases. Cover both. |
| `doctype/real_estate_unit`, `doctype/real_estate_project`, `unit_taxonomy.py`, `master_data.py` | Replace unconditional `project`/SKU requirements, direct project projections and unconditional intake price constraints. Validate new records as well as edits. |
| `owner_workflow.py` (`_create_owner_unit`, `_listing_gate_errors`, `unit_is_buyer_eligible`), `interest_workflow.py` | Separate price follow-up, internal listing and website eligibility. Internal eligibility currently admits legacy blank lifecycle rows: do not use that exception to advertise new drafts or publish old records. Keep fulfillment and Buyer rollups in the action engine. |
| `install.py`, `hooks.py`, fixtures, a new v16 patch | Install and upgrade DocTypes, fields, indexes, layouts, jobs, tag choices and default views from app code. Repair only affected saved-view expressions/columns, preserving unrelated preferences. Do not ask for manual SQL. |
| Portal `Lead.vue`, `LeadUnifiedActionDialog.vue`, `UnitSelectionDialog.vue`, `RealEstateForm.vue`, `OwnerListingWorkflow.vue`, `utils/interestWorkflow.js` and `utils/realEstate.js` | Replace scalar preference controls; use the common layout contract for Unit versus Owner intake. Add suggestion review to the existing action flow. Never expose raw marketing or legal attachments via a generic form serializer. |

Use an additive, idempotent migration: convert valid scalar preferences to one linked choice per dimension, retain legacy scalar fields as read fallbacks, report unresolved parents and avoid broadening ambiguous requests. Do not select one arbitrary value when an older client cannot represent several; fail explicitly or require a portal upgrade for those edits. Preserve all SKUs, price evidence, status history, legacy requests, views and signed contracts. Keep single-valued clients readable during rollout. No match jobs or messages should be fired by backfill until explicitly enabled after migration. Deploy and migrate the backend before the portal; use the [acceptance checklist](acceptance.md) on staging before enabling automatic suggestions or website publication.
