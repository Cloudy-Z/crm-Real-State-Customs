# AGENTS.md — Real Estate CRM knowledge base for AI agents

### Enhanced pre-release · 30 December 2026

Use the paired `enhanced-pre-release` branches. Start with [the branch handoff](docs/ENHANCED_PRE_RELEASE.md) and its acceptance checklist. These rules supersede earlier December examples. Do not push these changes to `main` or `develop` or deploy without separate authorization.

- Runtime market policy comes from `market_policy.py`, the Settings Single and the same version-locked publication API as form rules. New domestic purchases default to Both. Keep historic scope and each selected Unit’s actual source. Use active Buyer + Unit + transaction for identity. Saved matching criteria are locked; edit before matching. Finish a request only by explicit choice.
- `delivery_policy.py` and `MonthPicker.vue` use `YYYY-MM` and indexed month projections. Preserve historic full dates. Never parse a contract signature as a delivery month. Default to manager-confirmed handover. Forecast alone is not readiness.
- Offer preparation is not dispatch. Confirm through `confirm_lead_offer_sent`; keep both linked calendars and Unit showing rows synchronized. Matched is an active stage. Prior wins never outrank active work.
- Owner defaults do not override Sale/Rent choices. Verify evidence explicitly. Per-side approval, shared legal proof and the physical lock are separate. Reservation cancels stale Unit tasks; release reconciles them. A lease release hold requires Owner reconfirmation and has no grace period.

### 31 December: current working-tree safeguards

Read [progressive forms and listing](docs/PROGRESSIVE_FORMS_AND_LISTING.md), the [request/website diagram](docs/diagrams/request_and_website.mmd) and the [Control Panel guide](docs/CRM_CONTROL_PANEL.md). This is implementation documentation, not a deployment or test-pass claim. Earlier dated examples remain history; the rules below supersede contradictory baseline statements.

- **Frappe v16 Sales User `DocType None`:** `get_all` returns row dictionaries without Document metadata. Passing those rows to `has_permission(..., doc=row)` breaks the non-Administrator User Permission path, which needs `doc.doctype`, `doc.meta` and linked children. Administrator short-circuits that path. `_visible_interests` hydrates trusted database snapshots with `frappe.get_doc(dict(row, doctype="Lead Interest"))`, checks Interest access and bulk-loads readable Units/Owners once for all popup projections. Never fix this with `ignore_permissions`, Administrator-only tests or metadata from the browser. Retest Sales User with linked User Permissions and inaccessible Unit/Owner rows.
- **International and legacy:** International Real Estate needs subtype, exact verified Country and canonical property choices; Stocks/Charity are non-property. The `Lead Interested Unit.inventory_search_scope` mirror now accepts International so a valid standalone write cannot fail during dual-write. The mirror remains non-authoritative. Preserve historical domestic scope. A legacy Brokerage Request needs its main budget set through unlocked edit before linking domestic inventory.
- **Replay and popups:** Buyer bundle retry returns the saved same-Lead successor instead of reconstructing one. Owner meetings require explicit Completed/Cancelled; cancellation creates no successor. Owner reschedule uses `client_request_id`, `expected_modified`, current action checks and future time validation; the same successful request returns its saved replacement without duplication. Shared create popups reseed drafts, strip only parent identity and force the explicit doctype after hooks. Preserve child metadata and `__newname`. Block double-submit and close/unmount while saving, retain errors/drafts, distinguish post-save callback failure from failed save, and never blindly retry an unconfirmed plain `frappe.client.insert`.
- **Progressive presentation:** Unit and Owner intake reveal Classification → Location → Property details → Pricing & documents without intermediate writes. `PropertyChoice`, `PropertyField` and shared Buyer criteria consume catalog-approved `widget`, `grid_columns` and `badge` attributes. Destination remains a searchable card grid. Presentation never changes values, domain validation or permissions. Metadata/read-only locks, integer counts, current dependencies and late-reply guards still apply; live financial preview is only an estimate.
- **Website rules:** `listing_policy.default.json` owns portable defaults. Publish/restore form, market and `listing_policy` in one revision; omitted policies are preserved. Required/warning documents use always/outstanding/rtm/pending/never, exact Type and confirmed-empty-land exclusions, and explicit rtm/pending/both overlap precedence. Keep built-in keys; custom keys use a safe namespace. No scripts or legal/identity aliases.
- **Readiness and privacy:** Internal commercial `ready` stays independent of optional marketing evidence. The shared Listing Documents section replaces raw fields on new Unit, Owner intake and saved edits. `list_on_website` defaults off; opt-in requires current commercial facts, Owner legal evidence with available bytes and both approved sides of a dual listing. Existing invalid opt-ins are paused with `website_unlisted_reason`, never allowed to block legitimate workflow saves. Daily bounded and after-commit File/policy checks repeat live eligibility; they never re-enable opt-in or reprice history.
- **Files and APIs:** Private staged uploads bind transactionally to the exact Unit/field; extras bind to `website_documents.<document_key>` on the parent, not a child row. Reject aliases, public/remote URLs, cross-Unit/key theft and malformed new evidence. Unchanged saved unavailable evidence may survive workflow saves but never proves readiness. `website_listing.get_listing_policy`, `preview_listing` and `list_readiness` are authenticated read APIs; batch at most 100 names and omit inaccessible Units/Owners. Return labels/codes, never private URLs, legal documents or contact data. No public catalogue, feed, connector or attachment-export endpoint exists.
- **Repeated Owner evidence saves:** `_owner_evidence_snapshot` compares persisted child values, not object identity. Ignore only v16-stamped `modified`/`modified_by`; retain row names/order/parent/proof/custom fields. The narrow persisted-zero/None normalization applies only to blank commission/proposal projections after insert, never nonzero edits. Ordinary Unit saves must not claim legal evidence changes; real changes still use the Owner workflow, and live website checks fail closed on missing bytes.
- **Policy recovery:** Empty settings use the shipped JSON. Malformed nonempty settings block eligibility; manager configuration returns `listing_policy_invalid` and runtime reads return `policy_invalid`. Explicit review and activation can replace malformed data, even with identical defaults. Reads and omitted policy arguments must not perform repairs. Recheck after commit; do not auto-relist.
- **Portal handoff:** Compact and desktop Lead routes share `pages/Lead.vue`, guided actions and permissions. Do Now opens the saved result form; only Start Call dials. The portal's Call Log endpoint locks/reuses the Lead link, defaults to the customer's incoming `from` or outgoing `to`, and preserves an explicit mobile. Do not retry a plain insert whose response was lost. See the paired portal `AGENTS.md` for the callback and navigation contract.

This file is the working memory of the project. Read it fully before you change anything in this repository or in the CRM fork. It records the business model, the rules that must never be broken, how the code is organised, how to make each kind of change safely, and the mistakes that already happened so they are not repeated.

The human-readable explanation of the same system is in [`docs/TECHNICAL_GUIDE.md`](docs/TECHNICAL_GUIDE.md). Editable Mermaid diagrams are in [`docs/diagrams/`](docs/diagrams/).

> Snapshot: December implementation, reviewed 29 December 2026, backend `main` and portal `develop`. Actual commands, counts, site migrations and deployments belong in [release validation](docs/RELEASE_VALIDATION.md). If code and docs disagree, inspect the code and update the affected contract together.

### 29 December: manager-configured popups

Read the [Control Panel operator and API guide](docs/CRM_CONTROL_PANEL.md) first. The sections below describe the **baseline**, not a second source of mandatory, order or label rules. Managers edit a safe catalog in CRM Settings or from a saved Unit Type. Never add a per-type switch by translated name, expose a script editor, write settings directly, or reset manager layouts on migration. One published revision is shared across users. Scope order is Global → Category → Type, general then exact inventory, Unit then Owner at each level. Interest is a separate shared context for discovery, requirement edit and Smart Match. Require agreement across alternative types before hiding or requiring a shared criterion.

`form_policy.py` owns the catalog, whitelisted reads, preview, locked publication, restore, master guards and Unit validation. The **Real Estate CRM Settings** Single is manager-readable, change-tracked and non-importable. Use the trusted `owner_intake` operation, not a payload flag. `interest_form_policy.py` guards the canonical requirement snapshot, not searches. Preserve existing pricing, status, permission and private evidence controls. Re-run settings and Desk tests, fresh installation and repeated migrations with manager changes.

### 29 December: physical intake and document checks

Keep Buyer’s ten ordered criteria separate from the three physical columns. The first ends with contract Unit Number, the second groups floors and areas, and the third ends with workflow-controlled Availability (omit this in Owner intake). Derive Fast Selling badges and count from readable Units only. Never create a competing Lead field.

Use the active Unit Type’s `is_land`, `room_counts_applicable` and `can_exist_outside_compound` independently. Do not infer vacancy. Only explicit `is_empty_land` on valid land permits missing finishing and layout. Require positive land area for commercial use, preserve stored project links and never silently erase historic fields. Keep Destination and issued SKU protections.

Recheck `packet_ready` separately from `ready`. The published listing policy now supplies document requirements; its defaults are Layout except confirmed empty land, Payment Sheet when outstanding, Building Design until handover and Unit Pictures when Ready to Move, even for empty land. Never serialize private File URLs through readiness. The v16 patch `patches/v16_0/land_unit_intake.py` sets master defaults only. Keep a blank first Finishing Status option to prevent Frappe defaulting to Core & Shell. Exercise fresh install, repeat migration, Owner intake and reverse matching when changing `install.py`, the Unit controller or `inventory_readiness.py`.

### December contract

Read the [implemented December contract](docs/proposals/2026-12-buyer-unit-intake/README.md), [Smart Match guide](docs/SMART_MATCH.md) and [acceptance checklist](docs/proposals/2026-12-buyer-unit-intake/acceptance.md) before editing criteria, Unit intake, pricing or suggestions. Fast Selling is Unit-only; Investor is Buyer-only. Owner intake locks current Owner and Resale source. Either pricing path may start without a figure; unpriced Owner Price uses **Price Decision — Collect Owner Price**, not an agent proposal.

Buyer type/place child rows are OR alternatives within each dimension and AND across dimensions. Save, Owner approval, commercial readiness, private packet completeness and website opt-in are separate. Commercial readiness is independent of optional packet media/installments and applies to Primary and historical inventory too. Private website eligibility is implemented; no public site/feed connector is included. Reverse suggestions remain internal candidates reviewed through the existing scoped action; they never create offers or Interests automatically.

When behavior changes, update both agent guides, the technical guide, relevant Mermaid sources and acceptance cases in the same release. Do not present earlier October test totals as December verification.


---

## 1. What the system is

This system is a real-estate brokerage and developer CRM built on **Frappe Framework v16** and **Frappe CRM**, hosted on **Frappe Cloud**. It tracks Buyer Leads, Owner Leads (property owners), inventory Units, Compounds and Phases, Developers and Destinations. Each Buyer requirement and each Unit offered to a Buyer moves through its own workflow, from first call to signed contract.

It is split into two repositories that are deployed to the same site.

| Repository | Branch | Role |
|---|---|---|
| `Cloudy-Z/crm-Real-State-Customs` (this repo, app `real_estate_crm_customs`) | `main` | **Backend authority.** DocTypes, controllers, whitelisted API, workflow rules, Smart Match, migrations, fixtures, install/migrate setup, Desk client scripts. |
| `Cloudy-Z/crm-Real-State` (Frappe CRM fork, app `crm`) | `develop` | **Portal UI** at `/crm` (Vue 3 + frappe-ui + Tailwind + Vite). Lead page, unified action dialog, Smart Match picker, real-estate list/form pages, sidebars, Data Import map. Changes to upstream CRM Python are kept minimal. |

Rule: business rules and data-model changes go in **this app**. UI goes in the **CRM fork**. The frontend never enforces a rule that the server does not also enforce.

## 2. Glossary

| Term in UI | Technical name | Meaning |
|---|---|---|
| Lead | `CRM Lead` | A person. Its role comes from `party_type`. |
| Party Role | `CRM Lead.party_type` | Exactly `Buyer` or `Owner`. The **only** role field. |
| Owner / Owner Lead | `party_type = "Owner"` | Property owner who lists Units. Was called **Seller** before 28 Oct 2026. Stored `Seller` values are migrated to `Owner`. Portal list `/crm/owners`; old `/crm/sellers` links redirect there. |
| Compound | `Real Estate Project` | A compound, or a Phase of one (`record_type = Compound | Phase`, `parent_compound`). |
| Unit | `Real Estate Unit` | Inventory item with a generated SKU. |
| Interest | `Lead Interest` (standalone DocType) | One Buyer requirement or one Unit offered to a Buyer. It has its own workflow status, history and lock. |
| Action | `Lead Action Execution` | A planned or completed agent action (Call, Meeting, Showing, Send Offer, Closing, ...). |
| Workboard | `LeadInterestWorkboard.vue` | Per-Interest rows with row-level action menus. |
| Smart Match | `get_smart_matched_units` | Scored, explainable inventory matching for an Interest. |
| Legacy mirror | `Lead Interested Unit` (child table `interested_in_units`) | Compatibility copy only. **Never authoritative.** |

## 3. Non-negotiable invariants

Breaking any of these has already caused production incidents or violates an explicit user decision.

1. **`party_type` is the only Lead role authority.** Values are `Buyer` or `Owner`. `custom_type` and `lead_type` were removed; they may only appear inside migration/repair code. Use `party_roles.py` helpers (`normalize_party_role`, `is_owner_role`, `OWNER_ROLE`), never string literals scattered in code. Legacy `Seller` input is normalised to `Owner`.
2. **Unit ownership is Owner-only.** `Real Estate Unit.owner_lead` may only point to an Owner Lead. A Buyer is linked to Units **only through `Lead Interest`**. A Lead that owns Units cannot change its role, and a Buyer that has Interests cannot change its role.
3. **`Lead Interest` is the workflow authority.** Each Interest has its own `workflow_status`, transitions (`Lead Interest Transition`), and lock. The child table `Lead Interested Unit` is a dual-write mirror for old screens. Do not read state from it, and do not promote it back to authority.
4. **Lead `status` is a read-only rollup.** Agents never set it. Buyer status is recomputed from Interests by `_rollup_target()` in `interest_workflow.py`; Owner status is derived only from owned Units by `reconcile_owner_lead_rollup()` in `owner_workflow.py`. Used statuses are `New`, `Fresh Lead`, `Requested`, `Matched`, `Pricing`, `Documents Pending`, `Listed`, `Offer Sent`, `Negotiating`, `Closing`, and `Closed Won`. Never use a Buyer Interest to drive an Owner Lead or an Owner Unit to drive a Buyer Lead.
5. **Qualification is separate from status.** `interest_status` (`Interested` / `Not Interested`) is read-only for agents. Only a Sales Manager or System Manager can change it, through `requalify_lead`.
6. **Interests are created only by the workflow.** Direct inserts are blocked unless the code runs inside `interest_creation_context()` (`workflow_context.py`). Do not add "Add Interest" buttons outside the action cycle.
7. **One popup, one atomic submit.** A Buyer action is entered in `LeadUnifiedActionDialog.vue`. Its fields are revealed in sequence and saved with **one** call, `submit_lead_action_bundle`. Agents must be able to fill every requirement field **before** choosing the Next Action. Next Action is validated only at final submit, and only when the workflow requires it. Never remove that final validation.
8. **Notes and comments are optional** on actions.
9. **Closing means a signed contract.** `Closing` comes before `Closed Won`. `Closed Won` needs `contract_reference` **and** `contract_signed_date`. The contract attachment is optional and always **private**. Do not replay or re-run historical action migrations over signed or terminal rows.
10. **Meeting purposes are exactly** `Explore Meeting` (any category), `Owner Meeting` (Resale Unit with an Owner Lead), and `Developer Meeting` (Primary Unit with a Developer). There is no general meeting.
11. **Destination is required** on property requirements. Budgets are Currency, with `*_set` presence flags so that blank is not treated as zero.
12. **Rent exists only under Resale.** Inventory Type is `Resale | Primary | International`. `Listing Purpose` is `For Sale | For Rent | For Sale or Rent`. Interest `deal_type` is `Buy | Rent`. A signed Rent deal makes the Unit `Rented`, not `Sold`.
13. **Unit financial formula** (`unit_financials.py`, Decimal, ROUND_HALF_UP): Original = Paid + Remaining. Net Over is entered directly or reverse-calculated from Gross Over as `(Over Price − 0.05 × Paid − 0.025 × Remaining) / 1.025`. Tax = 2.5% of Paid; Total Price Net = Paid + Over Net + Remaining; commission = 2.5% of Total Price Net. Gross Over = Over Net + tax + commission. Down = Paid + Gross Over + Paid Maintenance only when included. Total Selling Price = Down + Remaining (`total_gross` compatibility). Remaining Maintenance is separate. Gross-entry rounding residual reconciles to commission. Missing inputs stay unknown; never reprice historical Sold/Rented records or status-only saves. See the [worked example](docs/proposals/2026-12-buyer-unit-intake/README.md#gross-and-net-financial-calculation).
14. **Commercial eligibility is server-enforced.** `inventory_readiness.py` checks saved/Available structure, active type/geography, positive area, applicable confirmed room counts and transaction price. Owned inventory additionally needs current Listed/Verification Due eligibility and private Unit-bound proof/ID/agreement. Blank Owner lifecycle is not clearance. Primary and historical Units also pass this gate. `ready`/`missing` are independent of private `packet_ready`/`packet_missing`. Website opt-in adds current required documents and stricter Owner checks; it never grants public File access or creates a feed.

15. **Migrations are additive and idempotent.** Never drop columns or delete user data in a patch. Never call `frappe.db.commit()` in code reachable from `after_migrate`. Wrap per-record repair in savepoints and log skipped records instead of failing the whole migrate.
16. **The user's process:** for complex workflow or data changes, first deliver a design with **editable Mermaid** diagrams. Get approval, then code. Review every affected DocType JSON, controller, API, patch and UI **before** editing to avoid repeated field/schema failures.

## 4. Repository map (backend)

```
real_estate_crm_customs/
  hooks.py                 after_install/after_migrate, scheduler, doc_events, fixtures
  api.py                    whitelisted API, action engine, Smart Match, guards
  interest_workflow.py     Interest lifecycle: ALLOWED_TRANSITIONS, locks, closing, Buyer Lead rollup, legacy promotion
  owner_workflow.py        Owner Lead/Unit acquisition, pricing, documents, listing gate, view/count APIs, daily verification
  preference_policy.py     linked alternatives, relation validation, shared candidate/profile policy
  inventory_readiness.py   commercial readiness and separate private packet completeness
  owner_evidence.py        private legal File association/claim rules
  form_policy.py           safe form/presentation catalog; shared configuration publication
  listing_policy.py        portable website document policy and pure trigger resolver
  listing_policy.default.json  app-owned website checklist defaults
  listing_evidence.py      private custom evidence with exact parent Unit/key binding
  website_listing.py       authenticated readiness reads, opt-in validation and pause repair
  readiness_batch.py       request-local master/child/File prefetch for bounded reads
  reverse_matching.py      after-commit suggestions, durable cursors, live permissions and repair
  requirement_policy.py    pure validators: currency/presence flags, delivery date, scope, deal type, listing purposes
  party_roles.py           canonical role helpers (Buyer/Owner, legacy Seller alias)
  lead_role_migration.py   role repair, saved-view filter/route repair, enforce_canonical_party_role_schema
  workflow_context.py      request-local guards: interest_creation_context, interest/unit mutation contexts
  unit_financials.py       Decimal financial formula
  unit_taxonomy.py         DEFAULT_UNIT_CATEGORIES (16 categories with their Unit Types)
  master_data.py           idempotent seeding of Unit Types / Unit Categories
  migration_policy.py      pure helpers used by patches (normalisation decisions)
  install.py               custom fields, statuses, property setters, Desk client scripts, portal layouts/views/quick filters
  fixtures/custom_field.json   CRM Lead + User custom fields (synced by fixtures)
  patches.txt              [pre_model_sync] / [post_model_sync] sections (both headers required)
  patches/v16_0/*.py       additive, idempotent patches
  real_estate_crm_customs/doctype/   JSON + same-name .py controller each
tests/                     pure-Python policy/schema tests (no bench needed)
docs/                      TECHNICAL_GUIDE.md, diagrams/*.mmd, proposals/
tools/compound_import/     workbook builder/verifier for Compound + Phase + Amenity import
```

Key DocTypes (all in module `Real Estate CRM Customs`):

| DocType | Notes |
|---|---|
| `Real Estate Unit` | `allow_import`, `track_changes`, `track_views`. Owner listing fields are workflow-controlled: pricing method/status, proposal, documents, agreement, verification dates and Buyer counters. Read-only projections include master compound, SKU, financial totals, delivery status, closing links and counters. Compound geography is projected; standalone types require explicit Destination. Fast Selling is Unit-only; assigned Owner is immutable. Website opt-in defaults off and has a server pause reason. Children: `Unit Scheduled Showing`, `Real Estate Unit Document`, `Real Estate Website Document`. |
| `Real Estate Project` (Compound) | `allow_import`, `track_changes`. `record_type` Compound/Phase. A Phase inherits Developer and Destination from `parent_compound`. Status is optional. Old `phases` child table is legacy and read-only. Child: `Real Estate Compound Amenity`, `Real Estate Compound Unit Type`. |
| `Property Developer` | Only `developer_name` is required. `founded_year` is an optional **Date** (label "Founded In"). Founders child rows are optional; empty rows are dropped. |
| `Real Estate Destination`, `Real Estate Amenity`, `Real Estate Unit Type`, `Real Estate Unit Category` | Importable masters. Unit Type links to a Unit Category. |
| `Lead Interest` | `track_changes`. Required: lead, record_type, category, deal_type, workflow_status. Holds the requirement snapshot, contract fields, replacement links, and deletion-request fields. |
| `Lead Interest Type Choice`, `Lead Interest Place Choice` | Child rows for validated type/place alternatives; scalar fallback only for legacy records. |
| `Real Estate Match Suggestion`, `Real Estate Matching State` | Internal pair candidates and durable matching cursors/control boundary; not importable or a workflow Interest. |
| `Lead Interest Transition`, `Lead Status Transition` | Audit logs. Never importable. |
| `Lead Action Execution` + child `Lead Action Interest Scope` | Action records. `scope_type` is Lead, Interest, Batch or Unit. Buyer scope uses Interests; Owner Unit actions never carry Interest scopes. `client_request_id` makes submits idempotent. `seller_lead` is labelled "Related Owner Lead" (fieldname kept for compatibility). |
| `Real Estate Website Document` | Non-importable Unit child table for stable `document_key` and private File. No child identity or parent may be copied from another Unit. |
| `Lead Interested Unit` | Legacy mirror child table on CRM Lead. |

Import policy: the 7 masters are importable. Workflow and audit DocTypes (Interest, Action, Transitions, Scopes) are **not** importable, and a schema-contract test enforces this.

## 5. Workflow model

### 5.1 Lead origin and qualification
- A Lead starts as **New** (created manually or by import) or **Fresh Lead** (created through the API or a campaign). The origin is stored in `workflow_origin_status` / `previous_status`. If neither is set, the code falls back to `Fresh Lead` when `source` is set, otherwise `New`.
- `lead_age` is a read-only Data field refreshed every hour by `api.update_all_lead_ages` (format `3d 4h`).
- No-answer logic: each No Answer increases `no_answer_consecutive_count` (current streak) and `no_answer_total_count` (lifetime). An Answered call resets only the streak. `last_call_outcome` and `last_call_at` record the latest call. The call log keeps every No Answer.
- WhatsApp: the agent types a subject, the system records it (`record_whatsapp_subject`), and then opens the chat.

### 5.2 Allowed Lead-level actions (`_allowed_action_definitions`, api.py)
- **Owner Leads use the independent `owner_workflow.py` action service**, not the Buyer action engine. Its Lead-level actions are Initial Qualification Call, Add Property, General Follow-up, and Explore Meeting; Unit-level actions are Agent Pricing, Price Decision (including Collect Owner Price), Listing Documents and Availability Verification.
- Buyer that is not yet Interested: only **Call → Initial Qualification**.
- Interested Buyer: **Add Interest** (Requirements Discovery), **Call** (General Follow-up), **Meeting** (Explore Meeting), plus **Send Offer** (Batch) when there are Matched Interests with no open action.

### 5.3 Interest lifecycle (`ALLOWED_TRANSITIONS`, interest_workflow.py)

```
Requested        -> Matched, Superseded, Fulfilled, Cancelled
Matched          -> Offer Sent, Superseded, Cancelled
Offer Sent       -> Offer Viewed, Offer Accepted, Rejected, Superseded
Offer Viewed     -> Offer Accepted, Rejected, Superseded
Offer Accepted   -> Negotiating, Showing Scheduled, Closing, Rejected, Superseded
Negotiating      -> Showing Scheduled, Closing, Rejected, Superseded
Showing Scheduled-> Shown - Interested, Shown - Considering, Negotiating, Rejected
Shown - Considering -> Negotiating, Showing Scheduled, Shown - Interested, Rejected
Shown - Interested  -> Negotiating, Showing Scheduled, Closing, Rejected
Closing          -> Negotiating, Rejected, Closed Won
Terminal: Closed Won, Rejected, Superseded, Fulfilled, Cancelled
```

Row actions per state are defined in `_allowed_interest_action_definitions` (api.py). An Interest on a Unit that is Sold or Rented, or Reserved by **another** Interest, has no actions.

### 5.4 Lead status rollup (`_rollup_target`)
Active stages take priority: Closing → Negotiating → Offer Sent → Matched → Requested. Only without active work can an evidence-backed signed deal yield Closed Won. Otherwise use the New/Fresh origin. Rejecting one option does not end qualification. See the [rollup diagram](docs/diagrams/lead_status_rollup.mmd).

### 5.5 Next Action rule (`_next_action_is_required`)
- Not required when the outcome is Rescheduled, or after a batch Send Offer (each offered row gets its own menu instead).
- Initial Qualification call: required for retryable no-answer outcomes, or when the Lead was qualified as Interested.
- Otherwise: required while any Interest in the action's scope is still active, or, for Lead-scoped actions, while the Lead is Interested.

### 5.6 Owner linkage from the Buyer cycle
- When an **Owner Meeting** is planned, an Event is created on the Unit's Owner Lead.
- When a **Showing** is planned, a row is appended to `Unit.scheduled_showings` and an Event is created on the Owner Lead.

### 5.7 Closing and Unit status
- `begin_interest_closing`: allowed only from Offer Accepted, Negotiating or Shown - Interested, and only when the Unit is Available. It locks the **Unit first, then the Interest**, sets the Unit to `Reserved`, and sets `closing_interest`.
- `finalize_interest_contract`: requires the contract reference and signed date. It sets the Interest to Closed Won and the Unit to `Sold` (Buy) or `Rented` (Rent), and sets `sold_interest`. A replay with the same values is a no-op; a replay with different values raises an error.
- `abandon_interest_closing(target="Negotiating" | "Rejected")`: returns the Unit to `Available` and moves the Interest to the target. Any other target is rejected.
- `release_rented_unit` (manager only): moves a Rented Unit back to Available but marks its Owner listing Verification Due and creates/reconciles an Owner confirmation action before it becomes Buyer-matchable again.
- Agents cannot set Unit status to Reserved, Sold or Rented by hand.

### 5.8 Smart Match and reverse suggestions

Use [docs/SMART_MATCH.md](docs/SMART_MATCH.md) for maintained ranking, APIs and examples. Forward picker, manual binding and reverse evaluation share `preference_policy.py` and the live commercial readiness gate. Explicit type/place alternatives, minimum beds, Required Nanny and International country are hard constraints. Compound includes Phases; one Phase excludes siblings. Domestic scope is Resale / Primary / Both; Rent is Resale only; International Real Estate requires exact verified Country.

Weights remain Destination 30, Budget 30, Unit Type 22, Compound 16, Developer 12, Delivery 12 and Finishing 10. Entered down-payment/monthly-installment budgets each add applicable weight 12 but unknown financing earns no credit. Each dimension scores once, not once per selected option. Levels: Excellent ≥85, Good ≥65, Possible ≥40, otherwise Alternative; no scored criteria means Unscored. Unknown prices/financing and mismatched currencies never become affordability facts.

Reverse suggestions require Good or better with actual reasons, an open active Requested property Interest and an Interested Buyer. They are unique per request/Unit, generated after commit in durable bounded pages, repaired every five minutes and checked live on read. Install/migrate initializes indexes/boundary without historical match backfill. Suggestion access requires request, Buyer, Unit and related Owner access. Review uses Match Requested Unit and final atomic revalidation; no automatic Interest, counter, reservation, offer or Event.

### 5.9 Permissions
- "Manager" means `System Manager` or `Sales Manager` (`_is_manager`).
- Manager-only actions: `requalify_lead`, `review_interest_deletion`, `release_rented_unit`.
- Deleting an Interest goes through a request (`request_interest_deletion` creates a ToDo), followed by a manager decision.
- `_lock_lead_workflow` uses `SELECT ... FOR UPDATE` on the Lead row to serialise Buyer workflow writes. `owner_workflow._lock_lead` / `_lock_unit` provide the same serialization for Owner actions.

### 5.10 Retired endpoints
These still exist only to throw "Use the current scoped workflow action form": `schedule_next_action`, `log_meeting_result`, `send_offer_to_lead`, `mark_lead_negotiating`, `mark_unit_interest_lost`. Do not revive them. All Buyer writes go through `plan_lead_action`, `start_lead_action`, `complete_lead_action`, `cancel_lead_action` and `submit_lead_action_bundle`.

## 6. Install and migrate lifecycle (Frappe v16)

Order inside `bench migrate`:
1. `[pre_model_sync]` patches.
2. DocType JSON sync.
3. `[post_model_sync]` patches.
4. Fixtures (Custom Fields on CRM Lead and User).
5. `after_migrate` → `sync_real_estate_crm_defaults()`.

Consequences:
- A post-model patch **cannot rely on fixture Custom Fields** (for example `CRM Lead.party_type`) existing yet. Guard with `frappe.db.has_column` / `meta.has_field`, or re-run the idempotent part from `after_migrate`. `closing_requirements_and_meetings.execute()` is re-run there for exactly this reason.
- Changing a field type that needs a data conversion requires a **pre_model_sync** patch. Example: `convert_developer_founded_year_to_date` turns integers like `2005` into `2005-01-01`, because strict MariaDB refuses the Int→Date column change otherwise.
- Frappe re-syncs a DocType JSON when its file hash or `modified` stamp changes. Bump `"modified"` whenever you edit a DocType JSON.
- `sync_real_estate_crm_defaults()` runs: module def, default Unit Types, Lead custom fields, User agent fields, Lead statuses, phone field cleanup, status read-only Property Setter, Desk client scripts, portal defaults (layouts, standard views, quick filters), standalone Interest backfill, then the closing patch re-run. `after_install` also seeds Unit Categories **once**; later migrations never re-create categories a user deleted.

`patches.txt` must contain **both** section headers. Current order:

```
[pre_model_sync]
real_estate_crm_customs.patches.v0_0_1.setup_crm_lead_customizations
real_estate_crm_customs.patches.v16_0.convert_developer_founded_year_to_date
[post_model_sync]
real_estate_crm_customs.patches.v16_0.unify_real_estate_fields
real_estate_crm_customs.patches.v16_0.remove_legacy_lead_role_fields
real_estate_crm_customs.patches.v16_0.repair_historical_lead_roles
real_estate_crm_customs.patches.v16_0.repair_legacy_lead_view_filters
real_estate_crm_customs.patches.v16_0.repair_legacy_lead_view_schema
real_estate_crm_customs.patches.v16_0.closing_requirements_and_meetings
real_estate_crm_customs.patches.v16_0.compound_phases_and_unit_categories
real_estate_crm_customs.patches.v16_0.rename_seller_to_owner_and_rentals
real_estate_crm_customs.patches.v16_0.owner_unit_listing_workflow
real_estate_crm_customs.patches.v16_0.unit_intake_financial_readiness
real_estate_crm_customs.patches.v16_0.buyer_preference_choices
```

A Frappe patch runs once per site (it is recorded in `Patch Log`). To run new logic, add a **new** patch line. Do not edit an old patch and expect it to run again.

## 7. How to make common changes

### Add or change a field on a custom DocType
1. Read the DocType JSON, its controller, every API/serializer that lists its fields, `install.py` layouts/views/quick filters, frontend config (`frontend/src/utils/realEstate.js`), and tests that assert the schema.
2. Edit the JSON at text level so the original formatting is preserved (some files are compact, some expanded). Add the field to `field_order` and bump `modified`.
3. Validate with a strict parser: `orjson` (Frappe's parser) rejects things `json` accepts.
4. If old rows need values, add a new idempotent post-model patch that uses ORM or portable SQL (no MariaDB-only `UPDATE ... JOIN`).
5. Update `install.py` layouts (Desk and portal), list columns and quick filters if the field should be visible.
6. Add or adjust tests in `tests/test_schema_contract.py` and the feature test file.

### Add a field to CRM Lead
Add it to `fixtures/custom_field.json` **and** to the fixture name filter in `hooks.py`. Mind `insert_after` ordering: a cycle broke a migration before. Remember that fixtures sync **after** post-model patches.

### Add a new DocType
Every DocType, including child tables, needs a JSON file **and** a same-name Python controller module (`class X(Document): pass` is enough). Missing child controllers broke v16 sync once. `link_filters` must be four-value rows: `[[doctype, field, operator, value]]`. Decide `allow_import` / `track_changes` explicitly; schema tests lock these flags.

### Change a workflow rule
Change `ALLOWED_TRANSITIONS` or the action definitions in one place. Update the rollup only if a new state must affect Lead status. Then update the matrix in `docs/TECHNICAL_GUIDE.md` and `docs/diagrams/interest_state_machine.mmd`, and add tests in `tests/test_closing_services.py` / `tests/test_action_contracts.py`.

### Add a portal real-estate master page
Add an entry to `REAL_ESTATE_ENTITIES` in `frontend/src/utils/realEstate.js` (routes, list columns, summary fields). Add it to `AppSidebar.vue` and `MobileSidebar.vue`, to the Data Import map (shared helper in realEstate.js), and to the backend master list in `api.py` / `install.py`. Update `tests/unit/realEstateConfig.test.js`.

## 8. Verification commands

Backend (no bench required; pure tests use fake `frappe` modules):

```bash
cd crm-Real-State-Customs
PYTHONPATH=tests python3 -m unittest discover -s tests -p 'test_*.py'
python3 -m venv /tmp/oj && /tmp/oj/bin/pip install -q orjson
/tmp/oj/bin/python -c "import orjson,glob;[orjson.loads(open(f,'rb').read()) for f in glob.glob('real_estate_crm_customs/**/*.json',recursive=True)];print('json ok')"
python3 -m py_compile $(git ls-files '*.py')
git diff --check
```

Frontend (Yarn lockfile; **do not** commit pnpm/npm artifacts; restore `frontend/auto-imports.d.ts` and `components.d.ts` if the build regenerates them):

```bash
cd crm-Real-State/frontend
yarn install --frozen-lockfile
yarn test:run
npx eslint <changed files>
yarn build          # vite build --base=/assets/crm/frontend/ && copy-html-entry
git checkout -- auto-imports.d.ts components.d.ts   # if only regenerated
```

See [release validation](docs/RELEASE_VALIDATION.md) for actual December results; command examples are not pass claims. Use a disposable v16 bench for actual migrations and ORM checks; pure tests alone do not certify a Cloud deployment.

## 9. Deployment

1. Push the backend to `main`. Deploy the custom app on Frappe Cloud **first** and let migrate finish.
2. Push the CRM fork to `develop`. Deploy it **second** (rebuilds the portal assets).
3. In the browser, hard refresh (Ctrl+Shift+R) or clear the service worker cache.
4. Run the acceptance checklist of the relevant release guide.

## 10. Incident log: what went wrong and the lesson

| Symptom | Real cause | Fix / lesson |
|---|---|---|
| `Value missing for CRM Lead: Mobile No.` / `Phone` while WhatsApp was filled | Duplicate phone fields with competing `reqd` Property Setters | One phone field kept (`mobile_no`, fieldtype Phone). Property Setters for reqd/hidden/unique/length are cleaned by `enforce_crm_lead_phone_mandatory`. |
| `Please select a country code for field whatsapp_number` | Frappe validates **every** Phone-type field with `phonenumbers` and needs `+CC` | Portal `PhoneInput.vue` (libphonenumber-js) stores the Desk format `+CC-NUMBER`, for example `+20-1070009839`. |
| Internal Server Error when entering `+20...` | `phonenumbers` Python package not installed (ImportError) | Declared in `pyproject.toml` dependencies. |
| `'Mobile No.' will get truncated, max 11` | Old `length` Property Setter made the column `varchar(11)` | Property Setter removed and column restored to the Phone default `varchar(140)`, done by install code, not manual SQL. |
| Phone looked wrong only in the portal | The portal had no Phone control; Desk did | Built `PhoneInput.vue` to read and write the same format as Desk, with no data migration. |
| `You are not permitted to access this resource. Login to access` / `frappe.client.insert is not whitelisted` (seen as Administrator) | `frappe.is_whitelisted()` shows this one combined message when the method is not whitelisted **or the request runs as Guest**. `frappe.client.insert` is whitelisted, so the real cause is a lost/expired session or a request sent without the session cookie | Check the session first (log out and in, check `frappe.session.user` in the Network response). Do not add whitelists for core methods. |
| Sales User action context raises `DocType None`, while Administrator works | A raw database row without doctype/meta was passed as `doc` to v16 permission checking; Administrator bypassed the failing branch | Hydrate trusted rows as `Lead Interest` Documents in `_visible_interests`; retain live Interest/Unit/Owner permissions and test a Sales User with linked User Permissions. A create payload with a missing doctype is a separate bug: force the target after hooks. |
| A popup retry creates a duplicate or loses its draft | Reused cached parent identity, unguarded submit/close or treating a missing insert reply as definite failure | Reseed/sanitize new parents, preserve child metadata, gate submit and close, and check the saved record before retrying plain insert. Workflow retries reuse their saved request key/successor. |
| Buyer/Seller lists both showed Sellers | Duplicate role fields (`custom_type`, `lead_type`) and one shared `Leads` route that cached query filters | Single `party_type`, historical repair patches, dedicated Buyers/Owners routes. |
| Administrator alone saw an empty Lead list | Their private `CRM View Settings` still filtered/columned on the removed `custom_type` | Patch rewrites saved-view filters, columns and rows to `party_type`. Check user-owned views when only one user is affected. |
| Patch registry read as an app name | `patches.txt` lacked a complete section header | Both `[pre_model_sync]` and `[post_model_sync]` are required; a test enforces it. |
| v16 sync failed on child DocType | Child DocType had no Python controller | Every DocType needs a controller file; a test enforces it. |
| Link filter tuple validation error | `link_filters` used object syntax | Use four-value rows. |
| Fresh v16 CRM install fails on duplicate Email Template reference_doctype | Frappe v16 already owns that field | Portal crm/install.py adds only fields missing from current meta, preserving core fields. |
| Owner price/document action raises TimestampMismatch | Nested Unit save refreshes Owner Lead rollup before the outer action saves its Lead copy | Preserve timestamp synchronization across the shared action path; cover with real v16 QA and record results in release validation. |
| `after_migrate` stopped on one bad Interest (Resale vs Primary) | Migration copied contradictory legacy data | Derive the category from the Unit, use per-record savepoints, log and continue. |
| Developer JSON failed to parse after a GitHub web edit | Hand edit left invalid JSON that Frappe's `orjson` rejects | Always validate JSON with orjson. Int→Date needed a pre-model conversion patch. |
| `A Developer requires at least one founder.` | Controller rule plus required child field | Only Developer Name is required; empty founder rows are dropped. |
| Requirement fields could not be typed until Next Action was chosen | Link dropdown buttons inside `<form>` had no `type`, so they defaulted to `submit` and triggered final validation | `type="button"` on Autocomplete buttons; regression tests in `autocompleteFormSafety.test.js`. |
| `Cannot read properties of null (reading 'action_type')` on "Start now" (`Lead.vue`) | The page read the planned action from a response that was still empty when "Do now" ran | Fixed in the fork (`6a6ab4e3`, `e575b11e`, `eaef924e`), later replaced by the atomic single-submit bundle (backend `4568f36`). Never dereference an optional action result. |
| Unused Lead statuses still offered after deleting all Leads | `CRM Lead Status` records (including upstream CRM defaults) remain until removed explicitly | Migrate references before retiring a status. `ensure_real_estate_lead_statuses` upserts every used Buyer and Owner status, including Pricing, Documents Pending and Listed. |

General diagnosis method: find the exact lifecycle phase that fails (patch discovery, DocType sync, fixtures, `after_migrate`, request). Read the server traceback in Frappe Cloud → Site → Error Logs, or in the browser Network tab (`exc` field). Trace every input that reaches the failing validator, then reproduce it in a pure test before fixing.

## 11. Owner workflow — implemented contract

- **Service:** `owner_workflow.py` is intentionally separate from Buyer `Lead Interest` lifecycle. Both write `Lead Action Execution`, but Owner Unit actions use `scope_type = Unit` and are excluded from Interest-scope migration.
- **Cycle:** Initial qualification call → full sectioned Add Property intake → either Agent Pricing → Price Decision, or Owner Price → Collect Owner Price when missing → Documents Collection → Listed → recurring Availability Verification every three months. Notes remain optional; each completed row creates at most one successor action/Event.
- **Evidence gate:** Listing requires a sale/rent price appropriate to Listing Purpose, ownership proof, Owner ID/passport, agreement type and signed date. Required proof/ID/agreement uploads must be private, distinct and correctly Unit-bound. Packet layout/sheet/photo/design files are optional for commercial readiness and remain private. No scheduler marks a Unit available by itself.
- **Visibility:** `unit_is_buyer_eligible()` supplies the Owner lifecycle check inside the stricter commercial readiness policy used by Smart Match, manual selection and direct binding. `LeadInterest.validate` is the final backstop.
- **Buyer linkage:** Buyer Owner Meetings and Showings continue to create their Owner Lead/Unit projections. Buyer closing and lease-release events refresh Owner rollups without changing Buyer authority.
- **Quarterly job:** `run_daily_listing_verification` changes a due Listed Unit to Verification Due, creates exactly one open verification action/Event, and logs a manager-visible comment after seven overdue days. After 14 days it is no longer matched to newly created Buyer Interests.
- **Insights:** `Lead Interest` hooks refresh distinct active/total Buyer counts on each linked Unit. Portal Unit forms call `log_unit_view` because `frappe.client.get` does not write View Log; the form displays view and Buyer counters.
- **Evidence recovery:** Availability Verification → Review Documents moves to Documents Pending for legal File rebinding/renewal. Still Available rechecks legal/price evidence and cannot approve an expired/missing agreement.
- **Add Property entry:** Interested Owner only; direct/current-open Add Property both use the atomic Owner action service, while a different open Lead action blocks intake. Preserve the nested rollup timestamp synchronization so real Frappe saves do not raise TimestampMismatch.
- **Manager recovery:** Only a manager may reactivate Withdrawn Units or return a Rented Unit to market; the latter requires fresh Owner verification.

## 12. Working style expected by the user

- The user writes in English mixed with Arabic. "استمرار" means "continue".
- Give an editable visual design (Mermaid) before complex changes, and do the full review before editing.
- Prefer industry best practice, cite sources when claiming it, and adapt it to this CRM.
- Fix things in the app (install/patches), not by asking the user to run SQL on the live database.
- Make fresh installs clean: the same code path must work on a new site and on an upgraded one.
- After a fix, explain the cause, the fix and the method, and give a retest checklist.
- Commits: conventional messages (`feat:`, `fix:`, `docs:`, `test:`) with the trailer `Co-authored-by: Manus <dev-agent@manus.ai>`.
