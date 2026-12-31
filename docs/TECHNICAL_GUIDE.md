# Real Estate CRM: Technical Guide

> **Enhanced pre-release:** See the [paired-branch guide and acceptance checklist](ENHANCED_PRE_RELEASE.md) for current workflows and upgrade precautions. Earlier release notes are historical.

**Audience:** developers, implementers, administrators, and anyone who needs to understand how the system works.
**Snapshot:** Current paired working-tree documentation, 31 December 2026. The `enhanced-pre-release` branches extend the earlier backend `main` / portal `develop` baseline. Release/deployment needs separate authorization; release the paired backend before portal assets. Actual checks, branch SHAs and deployments are in [release validation](RELEASE_VALIDATION.md).
**Companion files:** [`AGENTS.md`](../AGENTS.md) is the condensed rulebook for AI coding agents. The editable diagrams in [`diagrams/`](diagrams/) are the sources for every diagram in this guide.

The [December contract](proposals/2026-12-buyer-unit-intake/README.md), [editable flow](proposals/2026-12-buyer-unit-intake/unit_matching.mmd), [data model](proposals/2026-12-buyer-unit-intake/requirement_model.mmd) and [acceptance checklist](proposals/2026-12-buyer-unit-intake/acceptance.md) describe linked choices, intake and readiness. [Smart Match](SMART_MATCH.md) maintains matching details. [Progressive forms and listing](PROGRESSIVE_FORMS_AND_LISTING.md) and the [editable request/website flow](diagrams/request_and_website.mmd) describe the current extension. Internal commercial readiness, private packet completeness and website opt-in are separate. No public website connector, feed or attachment-export endpoint is included.

---

## Form configuration and runtime policy

Use the [manager guide](CRM_CONTROL_PANEL.md) and [editable policy flow](diagrams/popup_policy.mmd) for examples and permissions. The default form descriptions below apply when no override is active. The Vue editor obtains its field catalog from `form_policy.get_configuration`. A permission-checked runtime lookup combines type metadata and field overrides, with cached site settings and bulk reads for selected masters. Permissions and selected master rows are never cached as an unrestricted global response.

The manager API locks the settings record, checks `expected_revision`, validates rules and references, stores previous snapshots and invalidates the document cache. Form, market and listing-document policy share one revision and restore operation. Omitted optional policies are preserved. The standard app sync installs the non-importable **Real Estate CRM Settings** Single on upgrades and new sites. No manual start-up SQL or resaving each type is required. `install.py` preserves custom master layouts and list preferences when upgrading recognized shipped defaults. Native Desk reorders within the actual section and available columns; it cannot create missing columns or cross native tabs. Review a customized layout before making a removed input mandatory.

Unit/Owner validation runs on the actual Unit, including Data Import. Only the server's guided intake context gets the Owner overlay. Existing evidence, counter and workflow operations do not reopen intake. `interest_form_policy.py` validates normalized property requirements. New hidden values are refused; untouched historical facts stay stored. Form/presentation policy does not change scoring, legal requirements or the financial engine. The separate listing policy configures website-document requirements without weakening privacy or commercial/Owner approval.

Supported choice fields accept `widget` (`cards`, `pills`, `segmented`, `search`), `grid_columns` (1–4; 0 inherits) and `badge` (`show`, `hide`; blank inherits). The safe catalog restricts each attribute. Destination remains a card grid with in-grid search. Buyer classification/transaction fields and Unit/Owner listing-purpose/pricing-method fields permit presentation changes only; their identity, labels, order and workflow locks remain fixed. Global → Category → Type, general → exact inventory and Unit → Owner inheritance also applies to presentation. Shared Buyer alternatives retain an attribute only when all branches agree.

The Vue `PropertyChoice` control and `PropertyField` renderer apply this policy to real runtime forms. Shared per-layout choice loading uses active, permission-readable masters and preserves Link restrictions. Saved unavailable values remain visible and disabled; stale responses never erase newer choices. Integer shortcuts preserve zero and allow larger nonnegative whole numbers. Unit/Owner intake uses Classification → Location → Property details → Pricing & documents without intermediate writes. Current layout, type schema and Compound/Owner dependencies must resolve before save; failures expose retry controls and retain the draft. Live financial totals are estimates; Python owns saved calculations. Native Desk remains metadata-driven.

## Contents

1. [Purpose and scope](#1-purpose-and-scope)
2. [Architecture](#2-architecture)
3. [Business concepts](#3-business-concepts)
4. [Data model](#4-data-model)
5. [Buyer workflow](#5-buyer-workflow)
6. [Interest lifecycle](#6-interest-lifecycle)
7. [Lead status rollup](#7-lead-status-rollup)
8. [Owners and Units](#8-owners-and-units)
9. [Closing and Unit status](#9-closing-and-unit-status)
10. [Smart Match](#10-smart-match)
11. [Compounds, Phases and the master data](#11-compounds-phases-and-the-master-data)
12. [Sale and Rent](#12-sale-and-rent)
13. [Phone and WhatsApp numbers](#13-phone-and-whatsapp-numbers)
14. [Permissions](#14-permissions)
15. [Backend code tour](#15-backend-code-tour)
16. [Frontend code tour](#16-frontend-code-tour)
17. [API reference](#17-api-reference)
18. [Installation, migration and patches](#18-installation-migration-and-patches)
19. [Importing data](#19-importing-data)
20. [Testing](#20-testing)
21. [Deployment](#21-deployment)
22. [Troubleshooting](#22-troubleshooting)
23. [Change history](#23-change-history)
24. [Implementation status](#24-implementation-status)

---

## 1. Purpose and scope

The system is a CRM for a real-estate brokerage that also sells developer (primary) inventory. It is built on **Frappe Framework v16** and **Frappe CRM**, and runs on **Frappe Cloud**. It answers four everyday questions for a sales team:

- **Who is this person?** A Lead is either a **Buyer** (someone looking for a property) or an **Owner** (someone who lists a property).
- **What does the Buyer want?** Every requirement and every Unit offered to the Buyer is an independent **Interest** with its own progress.
- **What should the agent do next?** The system guides the agent through allowed actions, with a planned next action when the workflow requires one.
- **What inventory fits?** **Smart Match** ranks available Units against the Buyer's requirement and explains every score.

Standard Frappe CRM features (Deals, Contacts, Organizations, telephony, email) still exist. The real-estate features are added by a separate custom app, so the CRM fork can keep following upstream with minimal conflicts.

## 2. Architecture

The site runs two Frappe apps from two Git repositories.

| | Custom app | CRM fork |
|---|---|---|
| Repository | `Cloudy-Z/crm-Real-State-Customs` | `Cloudy-Z/crm-Real-State` |
| Frappe app name | `real_estate_crm_customs` | `crm` |
| Branch | `main` | `develop` |
| Owns | Data model, business rules, workflow engine, Smart Match, migrations, Desk scripts, portal layouts | The `/crm` portal (Vue 3, frappe-ui, Tailwind, Vite) |

```mermaid
%% Two repositories, one Frappe v16 site; no public catalogue/feed.
flowchart LR
    subgraph Browser["Authorized agent browser"]
        Portal["CRM portal /crm<br/>Vue 3 and frappe-ui; repo develop"]
        Desk["Frappe Desk /app and Data Import"]
    end
    subgraph Site["Frappe v16 site"]
        CRM["CRM app: Leads, views and imports"]
        subgraph Custom["real_estate_crm_customs; backend main"]
            API["api.py: scoped actions, Smart Match and final guards"]
            IW["interest_workflow.py: Buyer lifecycle, locks, closing and rollup"]
            OW["owner_workflow.py: intake, price follow-up, approval and verification"]
            PREF["preference_policy.py and requirement_policy.py<br/>linked alternatives and shared scoring profile"]
            READY["inventory_readiness.py and owner_evidence.py<br/>commercial readiness versus private packet; safe File association"]
            RM["reverse_matching.py<br/>after-commit jobs, durable checkpoints and live permission checks"]
            MONEY["unit_financials.py: rounded Net/Gross and maintenance"]
            DT["DocTypes: masters, Interests, choices, actions, audits<br/>suggestions and matching state"]
            INSTALL["Install, additive patches and fixtures<br/>metadata/views; no historical suggestion backfill"]
            SCHED["Scheduler: five-minute repair<br/>hourly Lead age; daily delivery and Owner verification"]
        end
        DB[("Database and private File records")]
    end
    Portal --> API
    Portal --> OW
    Portal --> RM
    Desk --> DT
    API --> IW
    API --> OW
    API --> PREF
    API --> READY
    RM --> PREF
    RM --> READY
    DT --> MONEY
    DT --> READY
    IW --> DT
    OW --> DT
    DT --> DB
    CRM --> DB
    INSTALL --> DT
    INSTALL --> CRM
    DT -->|after commit| RM
    SCHED --> RM
    SCHED --> OW
```

Design principles:

- **The server is the authority.** Every rule shown in the UI is enforced again in Python. The UI only makes the rule convenient.
- **Additive customisation.** CRM Lead is extended with Custom Fields (fixtures), Property Setters and hooks. Upstream CRM DocType JSON is not edited for business fields.
- **Small pure modules.** Rules that do not need the database (roles, money, requirement validation, migration decisions) live in pure modules, so they can be unit-tested without a Frappe bench.
- **One transaction per agent submit.** The unified action form saves everything in one request. If any validation fails, everything rolls back together.

## 3. Business concepts

| Concept | Description |
|---|---|
| **Lead** | A person in `CRM Lead`. Its **Party Role** (`party_type`) is `Buyer` or `Owner`. This is the only role field. |
| **Buyer** | Looks for a property to buy or rent. Moves through the guided action cycle. |
| **Owner** | Owns one or more Units and lists them for sale, rent, or both (`owner_intent`). Called "Seller" before 28 Oct 2026. |
| **Unit** | A property in inventory: `Primary` (developer stock), `Resale` (owner stock), or `International`. |
| **Compound** | A residential project. A Compound may have **Phases**, which are themselves Compound records with `record_type = Phase`. |
| **Developer** | The company that builds Compounds. |
| **Destination** | The area or city (for example New Cairo or North Coast). Required on every property requirement. |
| **Interest** | One Buyer requirement (Requested) or one Unit offered to a Buyer (Matched and later states). Each Interest progresses on its own. |
| **Action** | Something the agent does or plans to do: Call, Add Interest, Meeting, Showing, Send Offer, Offer Decision, Negotiation Follow-up, Closing. |
| **Lead status** | A read-only pipeline summary: Buyer status comes from Interests; Owner status comes from owned Unit listing/commercial facts. |
| **Qualification** | `interest_status` = Interested / Not Interested. A separate read-only flag. |

## 4. Data model

```mermaid
%% December working-tree model. Project is optional only for eligible Unit Types.
erDiagram
    CRM_LEAD ||--o{ LEAD_INTEREST : "Buyer requirements and linked Units"
    CRM_LEAD ||--o{ LEAD_ACTION_EXECUTION : "guided actions"
    CRM_LEAD o|--o{ REAL_ESTATE_UNIT : "Owner only; assigned link immutable"
    CRM_LEAD ||--o{ LEAD_STATUS_TRANSITION : "status audit"
    LEAD_INTEREST }o--o| REAL_ESTATE_UNIT : "inventory binding"
    LEAD_INTEREST ||--o{ LEAD_INTEREST_TRANSITION : "row audit"
    LEAD_INTEREST ||--o{ LEAD_INTEREST_TYPE_CHOICE : "OR type alternatives"
    LEAD_INTEREST ||--o{ LEAD_INTEREST_PLACE_CHOICE : "OR place alternatives"
    LEAD_INTEREST_TYPE_CHOICE }o--o| REAL_ESTATE_UNIT_TYPE : "optional specific type"
    LEAD_INTEREST_TYPE_CHOICE }o--o| REAL_ESTATE_UNIT_CATEGORY : "category"
    LEAD_INTEREST_PLACE_CHOICE }o--|| REAL_ESTATE_DESTINATION : "required in each branch"
    LEAD_INTEREST_PLACE_CHOICE }o--o| PROPERTY_DEVELOPER : "optional restriction"
    LEAD_INTEREST_PLACE_CHOICE }o--o| REAL_ESTATE_PROJECT : "optional Compound or Phase"
    LEAD_INTEREST ||--o{ REAL_ESTATE_MATCH_SUGGESTION : "candidate request"
    REAL_ESTATE_UNIT ||--o{ REAL_ESTATE_MATCH_SUGGESTION : "candidate Unit"
    REAL_ESTATE_UNIT o|--o| REAL_ESTATE_MATCHING_STATE : "durable cursor and fingerprint"
    LEAD_ACTION_EXECUTION ||--o{ LEAD_ACTION_INTEREST_SCOPE : "Buyer scope children"
    LEAD_ACTION_INTEREST_SCOPE }o--|| LEAD_INTEREST : "locks"
    LEAD_ACTION_EXECUTION }o--o| EVENT : "calendar projection"
    LEAD_ACTION_EXECUTION }o--o| REAL_ESTATE_UNIT : "Owner Unit scope"
    REAL_ESTATE_UNIT ||--o{ UNIT_SCHEDULED_SHOWING : "showing projection"
    REAL_ESTATE_UNIT ||--o{ REAL_ESTATE_UNIT_DOCUMENT : "private legal evidence"
    REAL_ESTATE_UNIT ||--o{ REAL_ESTATE_WEBSITE_DOCUMENT : "private custom document keys"
    REAL_ESTATE_UNIT ||--o{ FILE : "distinct private legal or packet fields"
    REAL_ESTATE_UNIT }o--o| REAL_ESTATE_PROJECT : "optional for standalone types"
    REAL_ESTATE_UNIT }o--|| REAL_ESTATE_DESTINATION : "one actual location"
    REAL_ESTATE_UNIT }o--|| REAL_ESTATE_UNIT_TYPE : "one physical type"
    REAL_ESTATE_UNIT_TYPE }o--o| REAL_ESTATE_UNIT_CATEGORY : "category"
    REAL_ESTATE_PROJECT }o--o| REAL_ESTATE_PROJECT : "Phase parent Compound"
    REAL_ESTATE_PROJECT }o--o| PROPERTY_DEVELOPER : "canonical Developer"
    REAL_ESTATE_PROJECT }o--o| REAL_ESTATE_DESTINATION : "canonical Destination"
    REAL_ESTATE_DESTINATION }o--o| COUNTRY : "International country authority"
    REAL_ESTATE_PROJECT ||--o{ COMPOUND_AMENITY : "amenity children"
    COMPOUND_AMENITY }o--|| REAL_ESTATE_AMENITY : "amenity"
    PROPERTY_DEVELOPER ||--o{ DEVELOPER_FOUNDER : "optional founder children"
    CRM_LEAD {
        Select party_type "Buyer or Owner only"
        Select status "read-only role-specific rollup"
        Check investor "Buyer only"
        Select owner_intent "defaults new Unit purpose only"
    }
    LEAD_INTEREST {
        Select record_type "Inventory Unit or Request or legacy subtype"
        Select deal_type "Buy or Rent"
        Select workflow_status "workflow authority"
        Int preference_choices_version "explicit clears versus legacy fallback"
        Int requested_min_beds "presence flag distinguishes blank and zero"
        Select requested_nanny "Any or Required"
        Data contract_reference
        Date contract_signed_date
    }
    REAL_ESTATE_UNIT {
        Data sku "immutable; STND namespace for standalone"
        Data unit_identity_key "unique scoped Unit Number hash"
        Check fast_selling "Unit only"
        Select inventory_type "Resale or Primary or International"
        Select listing_purpose "Sale/Rent choices; workflow guards retained"
        Select status "Available or Reserved or Sold or Rented"
        Select listing_status "separate Owner approval lifecycle"
        Check room_counts_confirmed
        Check sale_price_set
        Select over_type "Net or Gross"
        Currency total_selling_price "server calculated"
        Select installments_status "packet declaration only"
        Check is_empty_land "explicit declaration"
        Attach unit_layout "private; default except confirmed empty land"
        Attach payment_sheet "private; default when outstanding"
        Attach unit_photo "private; default after handover"
        Attach building_design "private; default pending handover"
        Check list_on_website "default off; live eligibility required"
        SmallText website_unlisted_reason "server pause reason"
    }
    REAL_ESTATE_WEBSITE_DOCUMENT {
        Data document_key "stable custom policy key"
        Attach file "private; bound to parent Unit and key"
    }
    REAL_ESTATE_UNIT_TYPE {
        Check can_exist_outside_compound
        Check room_counts_applicable
        Check is_land "type permits empty confirmation"
    }
    REAL_ESTATE_MATCH_SUGGESTION {
        Data pair_key "unique request and Unit"
        Float score "numeric Good or better"
        Check is_active
        Check dismissed
    }
```

### 4.1 DocTypes of the custom app

| DocType | Kind | Import | Change log | Purpose and key rules |
|---|---|---|---|---|
| Real Estate Unit | Master | Yes | Yes (views tracked too) | Inventory plus Owner listing lifecycle, private evidence/agreement rows, verification dates and active/total Buyer counters. SKU, master compound, totals and delivery status are calculated. Compound geography is projected; eligible standalone Units use explicit Destination. Assigned Owner is immutable; Fast Selling belongs here only. |
| Real Estate Project (shown as **Compound**) | Master | Yes | Yes | `record_type` Compound or Phase. A Phase needs `parent_compound` and inherits Developer and Destination from it. Status is optional. |
| Property Developer | Master | Yes | No | Only Developer Name is required. Founded In is an optional date. Founders are optional. |
| Real Estate Destination | Master | Yes | No | Areas/cities with Country Link for verified International matching. |
| Real Estate Unit Category | Master | Yes | No | 16 default categories seeded on first install (for example Residential, Commercial, Administrative). |
| Real Estate Unit Type | Master | Yes | No | Linked to a Unit Category; carries can_exist_outside_compound and room_counts_applicable. Its abbreviation is used in compound SKUs. |
| Real Estate Amenity | Master | Yes | No | Compound amenities. |
| Lead Interest | Workflow | **No** | Yes | The workflow authority for each requirement or offered Unit. Created only by the workflow. |
| Lead Interest Type Choice / Lead Interest Place Choice | Child of Interest | No | — | Validated type/place OR alternatives, AND across dimensions. |
| Real Estate Match Suggestion / Real Estate Matching State | Internal matching | No | — | Unique candidate pairs and durable repair cursors/boundary, not Interests or offers. |
| Lead Action Execution | Workflow | **No** | No | Planned and completed actions. |
| Lead Action Interest Scope | Child | No | — | Which Interests an action covers and locks. |
| Lead Interest Transition / Lead Status Transition | Audit | **No** | — | Append-only history of every state change. |
| Unit Scheduled Showing | Child of Unit | — | — | Showings planned for the Unit. |
| Real Estate Unit Document | Child of Unit | — | — | Owner ownership/ID/legal evidence; files must be private. |
| Real Estate Website Document | Child of Unit | No | — | Stable custom document key/private File rows; File binds to parent Unit and `website_documents.<document_key>`. No cross-Unit/key rebinding. |
| Real Estate Compound Amenity / Compound Unit Type | Child of Compound | — | — | Amenities and available Unit Types. |
| Real Estate Compound Phase | Child of Compound | — | — | **Legacy**, read-only. Phases are now Compound records. |
| Property Developer Founder | Child of Developer | — | — | Optional. Fully empty rows are dropped on save. |
| Lead Interested Unit | Child of CRM Lead | — | — | **Legacy compatibility mirror**. Never used for decisions. |

### 4.2 Fields added to CRM Lead (fixtures)

| Field | Type | Notes |
|---|---|---|
| `party_type` | Select Buyer / Owner | The only role field. Cannot change while the Lead owns Units or has Interests. |
| `owner_intent` | Select Sell / Rent / Sell or Rent | Owners only. Default for new Units; existing Unit purpose remains unchanged. |
| `investor` | Check | Buyer-only flag; does not change role, status or matching score. Fast Selling is Unit-only. |
| `whatsapp_number` | Phone | Stored in Desk format `+CC-NUMBER`. |
| `interest_status` | Select Interested / Not Interested | Read-only for agents. |
| `lead_age` | Data, read-only | Refreshed hourly, for example `3d 4h`. |
| `no_answer_consecutive_count`, `no_answer_total_count` | Int | Current streak and lifetime total. |
| `last_call_outcome`, `last_call_at` | Select / Datetime | Latest call. |
| `workflow_origin_status` | Data | New or Fresh Lead. The Lead returns to it when nothing is active. |
| Historical budget/preference fields | Currency / Link | Compatibility fallback only; active criteria are entered in the guided Interest workflow, not a competing Lead Data block. |

Users get agent fields (agent WhatsApp number and email), so actions can be sent from the agent's own channels.

### 4.3 Unit money fields and identity

`unit_financials.py` uses Decimal and component-first half-up rounding. Original / Total at Contract = Paid + Remaining. Over Type is Net or Gross; legacy `over_is_gross` stays compatible. For Net input, Over Net = entered Over Price. For Gross input, Over Net = (Over Price − 5% × Paid − 2.5% × Remaining) / 1.025; too-small input is rejected.

Tax = Paid × 2.5%. Total Price Net = Paid + Over Net + Remaining. Commission = Total Price Net × 2.5%. Gross Over = Over Net + tax + commission. In Gross mode, entered Over Price is authoritative and the rounding residual goes to commission.

Down Payment = Paid + Gross Over + Paid Maintenance only when Maintenance Included is checked. Total Selling Price = Down Payment + Remaining; `total_gross` mirrors it for compatibility. Total Maintenance = Paid Maintenance + Remaining Maintenance. Remaining Maintenance is never added to Down or selling price. Blank sale inputs stay unknown with no sale-price presence. Only new Units/changed inputs recalculate; status-only saves and closed financial history are protected.

Example: Paid 1,000,000 and Remaining 2,000,000 give Original 3,000,000. Net Over 200,000 produces tax 25,000 and commission 80,000. Gross Over is 305,000, Down 1,305,000 and Total Selling Price 3,305,000. Entering Gross Over 305,000 gives the same results. Including Paid Maintenance 50,000 makes Down 1,355,000 and Total Selling Price 3,355,000; Remaining Maintenance stays separate.

#### Unit and Add Property fields

| Physical property column | Order on a wide screen |
|---|---|
| Core and location | Unit Category → Inventory Type → Unit Type → Destination → Developer → Compound → Finishing Status → Delivery Month → Unit Number (per contract) |
| Dimensions | Floor → Floors → built-up area (BUA), Area Unit, land, garden, roof and terrace areas |
| Specifications and status | No. of Beds → No. of Baths → Nanny → Driver → Storage → Parking → Availability Status |

The general Unit form shows workflow-controlled Availability Status. Owner Add Property omits it, locks the Owner and Resale source, and keeps Pricing Method. Available for exposes Sale and Rent toggles on one property. Owner intent is a default only. Fast Selling is a Unit tag. The Owner panel counts only tagged Units returned to the current user; it does not create an Owner flag.

The Unit Type master answers three independent questions. `can_exist_outside_compound` permits a standalone address, `room_counts_applicable` controls room data, and `is_land` permits the agent to confirm empty land. Never infer these from a translated label, a missing Compound, or zero rooms. Destination remains required. Gas stations and schools can be standalone without receiving the land exemption.

For standalone land, hide Developer and Compound on new intake. Keep a saved Compound link visible. Hide room details for non-room types. Land also omits floors, garden, roof, terrace, storage and parking. Only an explicit **Confirmed Empty Land** (`is_empty_land`) on a land type removes the need for BUA, finishing and layout. Enter a positive land area for commercial readiness. Resolve conflicting building or room values before confirming; do not clear historical data automatically. Unconfirmed land still needs finishing and a layout for the respective gates.

On v16, a Select can silently take its first option. Keep an empty first option for `finishing_type`; otherwise a blank plot acquires Core & Shell and ordinary missing finishing can pass unnoticed. The DocType and controller decide validity, not form visibility. `install.py` supplies the Data Fields, Quick Entry and Desk interactions. `master_data.py` and `patches/v16_0/land_unit_intake.py` initialize the exact known land types without inferring anything about individual Units.

Compound SKUs keep `{compound code}-{type code}-{floor code}-{serial:04d}`. Standalone Units use `STND-########`. Series locking, bounded collision checks and unique keys protect new records. Issued SKUs are immutable. Unit Number is scoped to project, or Destination for standalone inventory. The type flag `can_exist_outside_compound` determines whether Compound is required; room applicability/confirmation is separate from a recorded zero.

## 5. Buyer workflow

### 5.1 Entry
A Lead created by hand or by import starts as **New**. A Lead created through the API or a campaign starts as **Fresh Lead**. A new Lead can only be contacted: **Call** or **WhatsApp**. For WhatsApp, the agent types a subject first; the system records it as a Communication and then opens WhatsApp.

### 5.2 Calls and no-answer counters
Every call needs a contact result. **No Answer** adds 1 to the current streak and 1 to the lifetime total. **Answered** resets only the streak. The call log keeps every attempt, so history is never lost.

### 5.3 The unified action form
All Buyer actions are recorded in a single popup (`LeadUnifiedActionDialog.vue`). Fields appear step by step, and nothing is saved until the final **Submit**:

1. Choose the action (or open the planned one) and choose **Do now** or **Schedule**.
2. Enter the result (for example call Answered, then Interested).
3. If Interested, enter Category Buy/Rent, then Unit Category → Market → Unit Type → Destination → Developer → Compound → Finishing Status → Delivery Month → No. of Beds → Nanny. Keep conditional budgets/International details separate. Linked type/place alternatives preserve branches rather than flattening Links.
4. Run Smart Match and multi-select Units, or record a **Request** when nothing in inventory fits. Outsourced and international requests have their own fields.
5. Choose the **Next Action**. It is required at final submit when the workflow needs a successor.
6. Submit. The action result, requirement, Interests, audit rows, Event and next action are saved in **one transaction** (`submit_lead_action_bundle`). A `client_request_id` makes a double click or a retry safe.

Notes are optional on every action. All fields can be filled before the Next Action is chosen.

```mermaid
%% Buyer guided action cycle as implemented in the unified action dialog
%% (LeadUnifiedActionDialog.vue) and submit_lead_action_bundle() in api.py.
%% One popup, fields revealed step by step, ONE final atomic submit.
flowchart TD
    A(["Buyer Lead enters: New or Fresh Lead"]) --> B{"Agent action"}
    B -- "WhatsApp (subject recorded, chat opens)" --> W["WhatsApp logged<br/>no status change"]
    W --> B
    B -- "Call" --> C{"Call result"}
    C -- "No Answer" --> NA["no-answer streak +1, lifetime total +1<br/>Next Action required"]
    C -- "Wrong Number / Invalid - Disconnected" --> NA2["recorded; correct number or change channel"]
    NA --> B
    NA2 --> B
    C -- "Answered" --> D{"Interested?"}
    D -- "Not Interested" --> NI["interest_status = Not Interested<br/>commercial actions blocked;<br/>only a manager can requalify"]
    D -- "Interested" --> R["Requirements in the same popup<br/>Category Buy / Rent; ordered property criteria<br/>linked type/place alternatives, finishing, delivery, beds, Nanny<br/>conditional budgets and International details"]
    R --> SM["Commercially ready Smart Match; select several Units<br/>domestic scope or verified International Real Estate"]
    SM -- "units selected" --> M["one active Matched Interest per Unit and transaction"]
    SM -- "no suitable unit" --> RQ["Requested Interest<br/>(requirements snapshot kept)"]
    M --> NX["Next Action (required at final submit):<br/>Call, Explore Meeting, Send Offer, ..."]
    RQ --> NX
    RQ --> SG["Future eligible Unit: internal suggestion only"]
    SG --> RV["Review through Match Requested Unit; final revalidation"]
    RV --> M
    NX --> SUB(["Submit once: result + requirements + Interests +<br/>status audit + next action saved together"])
    SUB --> L{"Per-Interest row actions"}
    L -- "Prepare WhatsApp" --> PRE["Draft: not sent"]
    PRE -- "Agent confirms sent" --> OS["Offer Sent"]
    PRE -- "Cancel draft" --> L
    OS -- "Offer Decision: select" --> OA["Offer Accepted"]
    OS -- "Change Requirements" --> SUP["Superseded + new Interests"]
    OS -- "Reject" --> REJ["Rejected (Lead not lost)"]
    OA --> NEG["Negotiating / Showing / Owner Meeting (Resale) /<br/>Developer Meeting (Primary)"]
    NEG --> CL["Begin Closing: Unit Reserved"]
    CL -- "Contract Signed: reference + signed date<br/>(attachment optional, private)" --> WON["Closed Won: Unit Sold or Rented"]
    CL -- "back to negotiation / withdrawal" --> NEG
```

### 5.4 Which actions are offered

**Lead-level actions:**

| Lead situation | Actions offered |
|---|---|
| Not yet qualified as Interested | Call: Initial Qualification |
| Interested | Add Interest (Requirements Discovery), Call (General Follow-up), Meeting (Explore Meeting) |
| Interested, with Matched Interests that have no open action | plus **Send Offer** (one WhatsApp message for the selected Units) |
| Owner Lead not yet qualified | Call: Initial Qualification |
| Interested Owner Lead | Add Property (full Unit intake), Call (General Follow-up), Meeting (Explore Meeting) |
| Owned Unit | Agent Pricing, Price Decision, Listing Documents or Availability Verification according to its listing state |

**Interest-level actions (on each Workboard row):**

| Interest state | Actions offered |
|---|---|
| Requested | Match Requested Unit for supported property requests, including verified International Real Estate; Follow-up Call, Explore Meeting |
| Matched | Discuss Call, Explore Meeting |
| Offer Sent / Offer Viewed | Offer Decision, Offer Follow-up Call |
| Offer Accepted, Negotiating, Shown - Considering, Shown - Interested | Negotiation Follow-up, Showing |
| Offer Accepted, Negotiating, Shown - Interested, Closing (with a Unit) | Begin Closing, or Record Contract Signing when already in Closing |
| Any of the above with a Unit | Owner Meeting (Resale Unit with an Owner), Developer Meeting (Primary Unit with a Developer), Explore Meeting |

A row has no actions when its Unit is Sold or Rented, or Reserved by another Buyer.

There are exactly three meeting types: **Explore Meeting** (any category), **Owner Meeting** (Resale) and **Developer Meeting** (Primary). A **Showing** is a site visit. When a Showing or an Owner Meeting is planned, the system also records it on the Unit (`scheduled_showings`) and creates an Event on the Owner's Lead, so the Owner side sees the appointment.

### 5.5 When a Next Action is required
- Not after a **Rescheduled** outcome, and not after a batch **Send Offer**. Each offered Unit then gets its own row menu.
- After an initial qualification call: when the call was not answered, or when the Buyer was qualified as Interested.
- Otherwise: whenever an Interest in the action's scope is still active, or, for Lead-level actions, while the Lead is Interested.

## 6. Interest lifecycle

Each Interest has its own state, history and lock. Agents never edit `workflow_status` directly; every change comes from an action result.

```mermaid
%% Lead Interest lifecycle. Source of truth: ALLOWED_TRANSITIONS in interest_workflow.py.
%% Every arrow must be caused by an action result; nobody edits workflow_status by hand.
stateDiagram-v2
    direction LR
    [*] --> Requested: no inventory match\n(request / brokerage / international)
    [*] --> Matched: inventory Unit selected

    Requested --> Matched
    Requested --> Fulfilled: Match Requested Unit + Finish this request\n(replacement rows start Matched)
    Requested --> Superseded
    Requested --> Cancelled

    Matched --> OfferSent: Confirm WhatsApp sent
    Matched --> Superseded
    Matched --> Cancelled

    OfferSent --> OfferViewed: follow-up reports viewed
    OfferSent --> OfferAccepted: Offer Decision select
    OfferSent --> Rejected
    OfferSent --> Superseded: Change Requirements

    OfferViewed --> OfferAccepted
    OfferViewed --> Rejected
    OfferViewed --> Superseded

    OfferAccepted --> Negotiating
    OfferAccepted --> ShowingScheduled: plan Showing
    OfferAccepted --> Closing: Begin Closing
    OfferAccepted --> Rejected
    OfferAccepted --> Superseded

    Negotiating --> ShowingScheduled
    Negotiating --> Closing: Begin Closing
    Negotiating --> Rejected
    Negotiating --> Superseded

    ShowingScheduled --> ShownInterested: showing result Interested
    ShowingScheduled --> ShownConsidering: Considering / No Feedback
    ShowingScheduled --> Negotiating: restore after No Show / Cancelled
    ShowingScheduled --> Rejected

    ShownConsidering --> Negotiating
    ShownConsidering --> ShowingScheduled
    ShownConsidering --> ShownInterested
    ShownConsidering --> Rejected

    ShownInterested --> Negotiating
    ShownInterested --> ShowingScheduled
    ShownInterested --> Closing: Begin Closing
    ShownInterested --> Rejected

    Closing --> ClosedWon: Contract Signed\n(reference + signed date)
    Closing --> Negotiating: abandon before signature
    Closing --> Rejected

    ClosedWon --> [*]
    Rejected --> [*]
    Superseded --> [*]
    Fulfilled --> [*]
    Cancelled --> [*]

    state "Offer Sent" as OfferSent
    state "Offer Viewed" as OfferViewed
    state "Offer Accepted" as OfferAccepted
    state "Showing Scheduled" as ShowingScheduled
    state "Shown - Interested" as ShownInterested
    state "Shown - Considering" as ShownConsidering
    state "Closed Won" as ClosedWon
```

Important behaviours:

- **Rejecting an offer does not lose the Lead.** The row becomes Rejected and the Lead status falls back to the next active stage.
- **Change Requirements** after an offer marks the old row **Superseded** and creates new Interests from the new requirement, linked through `replaced_interest` and `replacement_interest`.
- **Match Requested Unit** creates/reuses **Matched** inventory rows. The source becomes **Fulfilled** only when the agent chooses **Finish this request** (`fulfill_request: 1`); **Keep searching** leaves it Requested.
- **Deleting** an Interest requires a request (a ToDo for managers) and a manager decision. The row stays untouched until it is approved.
- Every change writes a `Lead Interest Transition` record. The Lead page graph compares the actual transitions with an ideal stage timeline.

## 7. Lead status rollup

Lead status is calculated, never typed. Buyer rollup uses **New, Fresh Lead, Requested, Matched, Offer Sent, Negotiating, Closing and Closed Won**. Owner rollup additionally uses **Pricing, Documents Pending and Listed**, derived from owned Units. Qualification, Unit availability, Owner listing state and commercial readiness are separate facts.

```mermaid
%% First matching condition wins. The workboard separately counts signed deals.
flowchart TD
 A[Read standalone Buyer Interests] --> B{Active Closing?}
 B -->|Yes| C[Closing]
 B -->|No| D{Accepted, negotiating or showing?}
 D -->|Yes| E[Negotiating]
 D -->|No| F{Sent or viewed?}
 F -->|Yes| G[Offer Sent]
 F -->|No| H{Matched?}
 H -->|Yes| I[Matched: offer pending]
 H -->|No| J{Requested?}
 J -->|Yes| K[Requested]
 J -->|No| L{No active work and verified signed deal?}
 L -->|Yes| M[Closed Won]
 L -->|No| N[Origin: New or Fresh Lead]
```

A Property Setter makes `status` read-only, and the CRM Lead `validate` hook (`guard_crm_lead_workflow`) rejects manual changes. Qualification can be changed only by a manager through **Requalify**, which requires a reason.

## 8. Owners and Units

An Owner Lead has its own guided acquisition/listing workflow. It deliberately does **not** use Buyer `Lead Interest` transitions: a Buyer’s commercial progression remains authoritative per Interest, while the Owner’s progression is authoritative per owned Unit. Both sides create immutable `Lead Action Execution` activity, but Owner Unit actions use `scope_type = Unit`, never an Interest scope.

```mermaid
flowchart TD
    N([New / Fresh Owner Lead]) --> C[Call — Initial Qualification]
    C --> Q{Contact result}
    Q -->|No Answer| NA[Increment current and lifetime no-answer counters\nplan next call] --> C
    Q -->|Answered| I{Interested to list?}
    I -->|Not Interested| NI([No commercial action\nmanager may requalify])
    I -->|Interested| L[Owner Lead actions\nAdd Property / Follow-up Call / Explore Meeting]
    L --> AP[Full sectioned Add Property intake\nOwner and Resale source fixed; price optional]
    AP --> PM{Pricing method}
    PM -->|Owner Price with applicable figure| DP[Unit: Documents Pending\nnext: Listing Documents]
    PM -->|Owner Price without figure| CP[Pricing Requested\nPrice Decision: Collect Owner Price]
    CP -->|Owner Set Price| DP
    CP -->|Re-price| PR
    CP -->|Declined| WD
    PM -->|Agent Pricing| PR[Unit: Pricing Requested\nnext: Agent Pricing]
    PR --> PP[Unit: Price Proposed\npricing basis + proposed price]
    PP --> PD{Owner decision}
    PD -->|Accept / set price| DP
    PD -->|Re-price| PR
    PD -->|Decline| WD([Unit: Withdrawn])
    DP --> G{Private proof + Owner ID +\nagreement + applicable price pass gate?}
    G -->|No| DP
    G -->|Yes| LI[Unit: Listed\ncommercial readiness still checked]
    LI --> V[Auto-plan Unit Availability Verification\nEvent at listed date + 3 months]
    V --> DUE[Scheduler: Verification Due]
    DUE --> AV{Agent records Owner result}
    AV -->|Still Available and current evidence valid| LI
    AV -->|Review Documents| DP
    AV -->|Temporarily unavailable| OM[Unit: Off Market\nfuture verification action]
    AV -->|Re-price| PR
    AV -->|Withdrawn / sold elsewhere| WD
    OM -->|Owner confirms available| LI

    B[Buyer Owner Meeting / Showing] -.projects Event and Unit row.-> L
    BUY[Buyer Interest: Negotiating / Closing / Signed] -.refreshes Owner rollup only.-> LI
    LI --> CR["Internal commercial readiness: structure, price, evidence and availability"]
    CR -.-> PK["Private listing documents are separate; website opt-in adds checks, no public feed"]
```

### 8.1 Owner Lead actions and rollup

- An Owner Lead begins with **Initial Qualification Call**. Answered calls require `Interested` or `Not Interested`; the existing no-answer streak, lifetime total and latest-call facts are shared with Buyer Leads. The flags are now visible to Owner agents.
- Once Interested, the Lead panel offers **Add Property**, General Follow-up and Explore Meeting. Add Property opens the same full, tabbed/sectioned Unit intake layout used by the Unit form; it is not a compact subset of fields.
- A full Add Property submission creates a Resale Unit owned by the current Owner, a completed audit action, and exactly one successor: Collect Owner Price when Owner figures are missing, Agent Pricing for the agent path, or Documents Collection for priced Owner Price. Owner/source are server-fixed; ordinary updates cannot change or clear assigned ownership.
- Unit actions are **Agent Pricing**, **Price Decision**, **Listing Documents** and **Availability Verification**. There is at most one open required Owner action per Lead or Unit, protected by Lead/Unit row locks.
- `reconcile_owner_lead_rollup()` derives Owner Lead status in this order: Closing, Negotiating, Listed, Documents Pending, Pricing, Closed Won, then the original New/Fresh status. Buyer Interest status never derives an Owner’s pricing/listing stage.
- Buyer **Owner Meetings** and **Showings** still create an Event projection on the Owner Lead and a Unit showing row. Buyer Closing / signed contract changes the Unit availability and refreshes the Owner rollup; it does not substitute an Owner listing action.

Owner Add Property requires an Interested Owner and uses one atomic action path whether opened directly or from the current Add Property action. A different open Lead action must be completed first. Retrying the same client request does not duplicate intake or its successor.

### 8.2 Listing gate and evidence

A Unit cannot become **Listed** until the guided Documents action verifies all applicable facts:

1. sale price and/or monthly/daily rent for the selected Listing Purpose;
2. an accepted, privately uploaded Ownership Contract or Title Deed/Registration row;
3. an accepted, privately uploaded Owner National ID / Passport row;
4. Listing Agreement type, signed date and a privately uploaded signed agreement; and
5. every uploaded owner document or agreement file is private.

The Owner may choose **Owner Price** or **Agent Pricing**; either path permits an optional initial figure. Missing Owner Price routes to Pricing Requested with Price Decision — Collect Owner Price (Owner Set Price / Re-price / Declined). Applicable figures are required before Documents Pending. An indicative figure does not bypass the Agent Pricing proposal/Owner-decision cycle. Agent Pricing records comparable/recommendation basis and a proposed sale/rent price; the Owner accepts, sets a price, asks for re-pricing, or declines. The financial formula remains the canonical Unit formula; agent proposal fields are not the live Unit price until the Owner decides.

Repeated ordinary Unit saves must preserve unchanged Owner evidence without authorizing evidence edits. Frappe v16 stamps child `modified`/`modified_by` even when proof content is untouched. `_owner_evidence_snapshot` compares persisted valid child values, retaining names/order/parent/proof/custom columns and ignoring only those two timestamps. The mutation guard also normalizes a persisted zero versus `None` on four blank commission/proposal projections after insert; nonzero changes remain protected. Actual proof, agreement or approval changes still require the Owner workflow. Website checks separately require live private legal-file bytes; provider failure never counts as approval.

### 8.3 Buyer visibility, counters and views

- The stricter `inventory_readiness.py` commercial gate is used by Smart Match, manual selection and final binding; `LeadInterest.validate` is a backstop. It checks saved/Available structure, active type and geography, positive area, applicable confirmed counts and usable transaction price. Owned Units also need live lifecycle, private Unit-bound proof/ID/agreement and valid dates. Primary and historical inventory pass the same gate. The legacy blank Owner lifecycle helper does not provide clearance.
- A due verification gets a **14-day resolution grace** for matching; beyond it, the Unit is not newly matched until an agent records the Owner outcome. The scheduler never marks it available automatically.
- `active_buyer_interest_count` and `total_buyer_interest_count` are distinct-Buyer projections refreshed after Interest insert, update, transition and physical deletion. The Unit form shows both.
- Unit DocType change and view tracking are enabled. Because the portal reads through `frappe.client.get` (which does not create a View Log), `RealEstateForm.vue` calls `log_unit_view()` once per opened Unit. The Unit form displays the View Log count with active and total Buyer counts.

### 8.4 Commercial readiness and private packet

`inventory_readiness.get_inventory_readiness(unit, deal_type)` returns `ready`/`missing` for internal commercial use, `side_readiness` when no transaction is supplied, and separate `packet_ready`/`packet_missing` for a private dossier. Buy needs a positive supplied Total Selling Price; Rent needs compatible Resale purpose and positive rent. General readiness checks all sides of stored purpose; transaction-specific checks use that side. With independent pricing enabled, a dual listing can pass Buy or Rent matching on one approved/priced side even if general readiness fails. Website opt-in checks both advertised sides. Owner approval alone is not structural readiness, and Save is neither approval nor readiness.

The published listing policy supplies document rules to packet checks, preview, website validation and list badges through `document_checklist`. These are the portable defaults, not hard-coded requirements that override manager settings:

| Condition at the time of the check | Default required private evidence |
|---|---|
| Every Unit except confirmed empty land | Unit-specific Layout (`unit_layout`), not a Compound plan |
| Outstanding installments or positive Remaining | Payment Sheet (`payment_sheet`) |
| Ready to Move under the handover policy | Unit Pictures (`unit_photo`) |
| Awaiting handover | Building Design (`building_design`, PDF or supported image) |

By default, empty land waives only Layout among the documents. A pending parcel with a balance still needs Building Design and Payment Sheet. Confirmed mode uses actual manager-confirmed handover, not the forecast passing into the current month. Calendar mode is a manager opt-in. A missing/invalid delivery date blocks commercial readiness. Packet quality separately requires None/Outstanding and an Outstanding declaration for positive Remaining; Unknown alone does not require a sheet or prove settlement. These declaration gaps do not become website-document requirements. Missing marketing files never block otherwise eligible internal matching.

New or changed files must be private, distinct, valid-content evidence for the exact Unit/field. No legal-file alias, public/remote URL, cross-Unit/key file or generic Compound plan qualifies. Current-user staged uploads are claimed under locks in the authorized Unit transaction. Unchanged saved unavailable references may survive workflow saves, but missing/corrupt content never counts as readiness. Private Owner proof/ID/agreement approval remains separate. The current UI shows commercial status and the shared Listing Documents section, rather than a second raw packet form.

### 8.4.1 Website rules, opt-in and repeat checks

`listing_policy.default.json` defines four stable built-in keys. Managers can edit their labels, triggers, severity and exclusions, and add safe custom keys (at most 50 document rules). `always`, `outstanding`, `rtm`, `pending` and `never` are the only triggers; `required` blocks eligibility and `warning` does not. Exclusions use confirmed empty land and exact readable Unit Type names. Keep built-ins and disable with `never`. Custom keys cannot masquerade as legal documents, structural fields or executable code.

Derived delivery statuses map to `rtm_statuses` and `pending_statuses`. Default rtm is Ready to Move; pending is Off Plan, Due this month, Overdue and Legacy Ready (Unconfirmed). If a status is in both groups, `precedence: rtm` suppresses pending, `pending` suppresses rtm, and `both` retains both. Always/outstanding requirements still accumulate. Default precedence is rtm. Use the active handover mode and site date, never Availability, a contract date or a stale stored label.

The shared `ListingDocuments.vue` appears in new Unit, Owner Add Property and saved Unit edits. Uploading stages a private File without early Unit writes; final save claims it. `list_on_website` defaults to 0. Internal drafts can save with the switch off and missing website documents, subject to ordinary validation of supplied evidence. A new opt-in must pass current commercial checks, all required documents and applicable Owner approval. For Owner Units, website readiness also requires available bytes for verified proof/ID and agreement, plus both approved sides of a dual listing. An unnamed preview reports `commercial_review_on_save`; it is not approval.

`validate_website_listing` runs after pricing and Owner-approval invalidation on Desk, portal, import and API saves. Invalid new opt-in raises a helpful error. An existing opt-in that becomes invalid is turned off with `website_unlisted_reason`, so a sale, withdrawal or genuine pricing correction is not blocked. `recheck_listed` runs daily and after committed File changes, listing-policy changes or handover-mode changes. It locks current opted-in rows in name order, checks pages of 100 with request-local master/child/File prefetch and enqueues continuations after commit. Repair writes only the pause flag/reason; it never reprices historical records or re-enables opt-in.

Built-ins bind to their exact parent Unit field. Custom rows in `Real Estate Website Document` bind File metadata to the parent Unit with `attached_to_field = website_documents.<document_key>`, never the child row. Reject duplicate URLs/File identities, moved child identifiers and another actor's staged uploads. Removed custom rules can retain unchanged saved bindings, but cannot introduce new/unconfigured evidence. File-provider outages fail readiness closed. Read APIs return labels and blocker codes, not evidence URLs, legal files, prices or Owner contact data. No public catalogue, feed, connector or download/export endpoint is implemented; a future connector must recheck live eligibility and opt-in rather than trust the indexed flag.

### 8.5 Quarterly verification and recovery

`run_daily_listing_verification()` scans owned, available Listed/Verification Due/Off Market Units. On the due date it moves Listed → Verification Due, creates/reconciles **one** Unit-scoped Availability Verification Call and Event, and writes an Owner Lead comment. Seven days overdue creates one manager-attention comment; it never silently changes availability. Outcomes are Still Available (renews three months only after current price/legal evidence passes), Review Documents (Documents Pending with Listing Documents successor), Temporarily Unavailable (future check required), Re-price, Withdrawn, or Sold Elsewhere. Review Documents lets agents rebind/renew older legal evidence; Still Available cannot bypass missing/expired proof or agreement. Only managers may reactivate Withdrawn Units. A manager who returns a Rented Unit to market must obtain a fresh Owner availability confirmation before matching resumes.

## 9. Closing and Unit status

```mermaid
%% Real Estate Unit.status as changed by the contract-closing services
%% (begin_interest_closing / finalize_interest_contract / abandon_interest_closing,
%% release_rented_unit). Agents cannot set Reserved/Sold/Rented by hand.
stateDiagram-v2
    direction LR
    [*] --> Available: Unit created\n(Owner Add Property or import)
    Available --> Reserved: Begin Closing on ONE buyer Interest\n(lock Unit, then Interest; closing_interest set)
    Reserved --> Available: closing abandoned before signature
    Reserved --> Sold: Contract Signed, Deal Type Buy\n(sold_interest set)
    Reserved --> Rented: Contract Signed, Deal Type Rent
    Rented --> Available: manager "Return to Market"\n(lease ended)
    Sold --> [*]

    note right of Reserved
        Competing buyers cannot begin closing
        on a Reserved / Sold / Rented Unit.
        Their Interests stay visible (no auto-delete).
    end note
```

1. **Begin Closing** is allowed from Offer Accepted, Negotiating or Shown - Interested, and only if the Unit is Available. The service locks the **Unit first and then the Interest**, which prevents two Buyers from reserving the same Unit at once. The Unit becomes **Reserved** and stores `closing_interest`.
2. **Contract Signed** requires a contract reference and a signed date. The contract file is optional and is stored as a **private** attachment. The Interest becomes **Closed Won**, the Unit becomes **Sold** (Buy) or **Rented** (Rent), and `sold_interest` is stored. Repeating the same submission is harmless; a different reference for an already-signed row is rejected.
3. **Abandon** before signature returns the Unit to Available and moves the Interest to Negotiating (or to Rejected if the Buyer withdrew).
4. **Return to Market** (managers only) moves a Rented Unit back to Available when the lease ends.

Agents cannot set Reserved, Sold or Rented by hand on the Unit form.

## 10. Smart Match

```mermaid
%% Shared policy: preference_policy.py, inventory_readiness.py, api.py and reverse_matching.py.
flowchart TD
    IN["Exact scoped Interest snapshot or guided draft overrides"] --> V["Normalize linked type/place alternatives; validate relations and access"]
    V --> H["Hard gates: commercial readiness, deal/origin, allowed alternatives, beds and Required Nanny"]
    H --> GEO["Domestic scope Resale / Primary / Both; Rent is Resale only<br/>International Real Estate needs exact verified Country"]
    GEO --> S["Score applicable dimensions once<br/>Destination 30, Budget 30, Unit Type 22, Compound 16<br/>Developer 12, Delivery 12, Finishing 10"]
    S --> FIN["Unknown down-payment/installment financing: each entered budget weight 12, no credit<br/>Different currency cannot earn price credit; monthly rent cannot use daily rate"]
    FIN --> BAND["Budget band: within 1.0, up to 10 percent over 0.75<br/>up to 20 percent over 0.45, otherwise zero"]
    BAND --> LV["Excellent 85+, Good 65+, Possible 40+, Alternative<br/>Unscored when no scored criteria; return reasons and gaps"]
    LV --> FW["Forward picker: rank within hard constraints<br/>Finishing/delivery remain score gaps unless strict mode"]
    LV --> RV["Reverse: Interested Buyer, open active Requested property row<br/>Numeric score 65+ and actual reasons; unique persistent pair"]
    RV --> REVIEW["Agent reviews suggestion; no automatic status, counters, messages or offers"]
    FW --> SELECT["Select Units through the existing guided action"]
    REVIEW --> SELECT
    SELECT --> BIND["Final atomic binding rechecks locks, access, request, choices and live readiness"]
    BIND --> OUT["Create Matched Interests; fulfill source only with explicit Finish this request"]
    PK["Private packet and website opt-in are separate; neither affects ranking"] -.-> H
```

Smart Match ranks commercially ready inventory within explicit allowed alternatives, rather than relaxing those choices. Finishing and delivery may produce score gaps unless strict search is requested. Type/place rows are OR within each list and AND across lists. Minimum beds, Required Nanny, deal/origin and International Country are hard constraints; a Compound includes Phases but a Phase excludes siblings. Each dimension scores once. Both scope is domestic; Rent is Resale only. Unknown financing and mismatched currencies earn no affordability credit. The [Smart Match guide](SMART_MATCH.md) maintains weights, bands, APIs and examples.

Forward preview, manual selection and reverse suggestions share `preference_policy.py` and commercial readiness. Reverse matching evaluates open active Requested property Interests for Interested Buyers after Unit changes commit. Numeric Good-or-better scores (65) with actual reasons produce one persistent pair per request/Unit. Bounded keyset jobs and durable cursors avoid picker caps. Five-minute repair covers lost jobs, direct writes, File/date changes and stale pairs. Install/migrate initializes indexes/boundary without historical match backfill; untouched old inventory is silently baselined.

Suggestions have both-side and related Owner permission checks and live re-evaluation on read. They do not change Interests, status, Buyer counters, Events, reservations or offers. Portal review opens the existing scoped Match Requested Unit action. Final atomic submit rechecks under lock before fulfilling the request and creating Matched replacements. Manual search/unmet-request routes remain available.

Source fulfillment is optional: Keep searching creates/reuses matched inventory rows while leaving the request open. Finish this request records Fulfilled and replacement links. Neither choice sends an offer or reserves inventory.

## 11. Compounds, Phases and the master data

- A **Phase** is a Compound record with `record_type = Phase` and a `parent_compound`. It inherits Developer and Destination from its parent, and those fields are read-only on a Phase.
- Every Unit stores `master_compound`, the top-level Compound. A Compound filter therefore also finds Units placed in its Phases, and scoring credits Phase Units for their parent Compound.
- Only Compounds (not Phases) can be chosen as a parent, and a Phase cannot have Phases of its own.
- **Unit Category → Unit Type**: each Unit Type belongs to a category. The Unit form and Smart Match both narrow Unit Types by the selected category. Sixteen categories with their types are seeded once on first install (`unit_taxonomy.py`). A category the user deletes is not re-created by later migrations.
- The portal has list and form pages for all seven masters (Units, Compounds, Developers, Destinations, Unit Types, Unit Categories, Amenities). A Compound form shows its Phases.

## 12. Sale and Rent

- **Inventory Type** says where a Unit comes from: Primary, Resale or International. The old "Rental" inventory type was removed, and existing Rental Units were migrated to Resale + For Rent.
- **Listing Purpose** says what the Unit is offered for: For Sale, For Rent, or For Sale or Rent. Rent is allowed only for Resale Units.
- Both pricing paths allow saving without amounts. Sale and Rent have independent approval and price gates by default. Shared legal evidence is required. A daily-only rate cannot prove monthly affordability. Owner intent only prefills the property selection.
- A Buyer Interest has a required **Deal Type**: Buy or Rent. Smart Match shows only Units listed for that purpose. Rent Interests are matched on the **monthly rent budget** instead of the total price, and rent searches cover Resale only.
- The WhatsApp offer message shows monthly or daily rent for Rent Interests.
- Signing a Rent contract sets the Unit to **Rented**. A manager returns it to the market when the lease ends.

## 13. Phone and WhatsApp numbers

Multi-country numbers require a country code, and the call and WhatsApp buttons depend on it. The design is therefore:

- `mobile_no` (CRM core) and `whatsapp_number` (custom) are real **Phone** fields. Frappe validates every Phone field on save with the Python `phonenumbers` library, which is declared in `pyproject.toml`.
- Desk stores phone values as `+CC-NUMBER`, for example `+20-1070009839`. The portal originally had no Phone control. The fork adds `PhoneInput.vue`, which shows a country selector with flags, validates with `libphonenumber-js`, and stores the same `+CC-NUMBER` format as Desk. No data migration was needed.
- The duplicate `phone` field was retired. The install code removes old Property Setters (`reqd`, `hidden`, `unique`, `length`) on these fields, drops a legacy unique index, and restores the column length. A `length=11` setter had once truncated numbers.
- On the Lead page sidebar, one button opens the Lead's WhatsApp chat and one starts a phone call. Both work on Android and iPhone.

## 14. Permissions

| Capability | Who |
|---|---|
| Use the Buyer action cycle | Sales users with access to the Lead |
| Change Lead status by hand | Nobody (it is calculated) |
| Change qualification (Requalify) | Sales Manager, System Manager |
| Approve or reject deleting an Interest | Sales Manager, System Manager |
| Return a Rented Unit to the market | Sales Manager, System Manager |
| Import real-estate masters | Roles with import permission on the DocType (System Manager by default) |
| See the private contract file | Users permitted on the Lead attachment |

Workflow writes on one Lead are serialised with a database row lock (`SELECT ... FOR UPDATE`), so two agents cannot corrupt the same Lead's state at the same moment.

### Frappe v16 Sales User `DocType None`

An action-context read passed a row from `get_all('*')` directly to `frappe.has_permission(..., doc=row)`. That dictionary lacks Document doctype/meta and linked-child metadata. Frappe v16's non-Administrator User Permission branch needs those attributes; Administrator short-circuits it, so Administrator-only verification missed the failure. This is a backend permission-object bug, separate from a malformed create payload with `doctype: null`.

`api._visible_interests` hydrates each trusted database snapshot using `frappe.get_doc(dict(row, doctype="Lead Interest"))` before checking read permission. It then bulk-loads readable linked Units and Owners and shares that visible set across action facts, allowed actions, eligible rows and workboard projections. No browser metadata, `ignore_permissions` or permission broadening is involved. Prevention requires a Sales User with real linked User Permissions, inaccessible Interest/Unit/Owner cases and consistent row visibility across all projections. Pure test doubles do not replace that v16 role check.

## 15. Backend code tour

| File | Responsibility |
|---|---|
| `hooks.py` | Install/migrate setup, matching boundary/index initialization, five-minute suggestion repair, hourly Lead age, daily delivery/Owner/website rechecks, Lead/Unit/Interest/File events and suggestion permissions. |
| `api.py` | The whitelisted API: action definitions, plan/start/complete/cancel, atomic bundle, Smart Match, unit selection, Owner unit creation, offers, deletion approval, smart events, progress graph data, guards. |
| `interest_workflow.py` | `ALLOWED_TRANSITIONS`, transition service with audit, locks, closing services, Lead status rollup, legacy-mirror promotion and backfill. |
| `requirement_policy.py` | Pure rules: currency amounts with presence flags, delivery date, search scope, deal type, listing purposes per deal, requirement snapshot. |
| `party_roles.py` | `BUYER_ROLE`, `OWNER_ROLE`, `normalize_party_role`, `is_owner_role`; maps legacy Seller to Owner. |
| `lead_role_migration.py` | Repairs historical roles, saved views and routes; enforces the single role field. |
| `workflow_context.py` | Request-local context managers that allow Interest creation and protected mutations only inside the workflow. |
| `unit_financials.py` | Rounded Net/Gross Over, actual selling price and maintenance calculations; preserves unknown price. |
| `preference_policy.py` | Linked alternative normalization/relations, hard candidate constraints and shared score profile. |
| `inventory_readiness.py`, `owner_evidence.py` | Commercial versus private-packet checks and safe private File association. |
| `form_policy.py`, `listing_policy.py`, `listing_policy.default.json` | Safe runtime presentation catalog, shared revision publication/restore and portable website-document trigger policy. |
| `website_listing.py`, `listing_evidence.py`, `readiness_batch.py` | Authenticated listing readiness, save-time opt-in validation, bounded pause repair and exact private Unit/key evidence binding with request-local prefetch. |
| `reverse_matching.py` | After-commit suggestions, durable keyset repair, live permission checks and candidate APIs. |
| `unit_taxonomy.py`, `master_data.py` | Default categories and types, idempotent seeding. |
| `migration_policy.py` | Pure decisions used by patches. |
| `install.py` | Custom fields, statuses, Property Setters, Desk client scripts, portal layouts, standard views and quick filters. |
| `doctype/real_estate_unit/real_estate_unit.py` | Unit validation: owner role, listing purpose and prices, financial projection, SKU, master compound, category sync, delivery status, closing-status guard. |
| `doctype/real_estate_project/real_estate_project.py` | Compound/Phase hierarchy, inherited Developer and Destination, projection sync to Units. |
| `doctype/lead_interest/lead_interest.py` | Interest validation: creation guard, deal type, rent budget, category and unit consistency, Owner-owned Resale Units. |

## 16. Frontend code tour

All paths are under `crm-Real-State/frontend/src`.

| File | Responsibility |
|---|---|
| `pages/Lead.vue` | Lead page: tabs (Data, Properties, Event, Comments, Activity), Buyer and Owner variants, Add Property, flags and actions card, WhatsApp and call buttons, requirement edit dialogs. |
| `components/LeadUnifiedActionDialog.vue` | The single popup for every Buyer action: sequential fields, requirements, Smart Match, meeting and closing results, Next Action, one final submit. |
| `components/Modals/UnitSelectionDialog.vue` | Smart Match picker: dependent filters, scores, reasons and gaps, multi-select. |
| `components/LeadInterestWorkboard.vue` | One row per Interest, with its state and legal row actions. |
| `components/LeadActionWeb.vue`, `LeadSmartEvents.vue`, `LeadProgressGraph.vue`, `LeadInterestGroups.vue` | Current action card, prioritised events, ideal-versus-actual progress graph, grouped Interests. |
| `pages/RealEstateList.vue`, `pages/RealEstateForm.vue` | Generic list and form pages for the seven masters, with dependent link filters, the Phases panel and Return to Market. |
| `utils/realEstate.js` | `REAL_ESTATE_ENTITIES` (routes, columns, summary fields), dependent filter rules, Data Import map. |
| `utils/interestWorkflow.js`, `utils/buyerCriteria.js` | Requirement snapshot/payload builders, linked alternatives, choice summaries and suggestion action. |
| `components/BuyerRequirementCriteria.vue`, `Modals/BuyerRequirementEditDialog.vue`, `BuyerUnitSuggestions.vue` | Shared criteria discovery/edit/picker and scoped suggestion review. |
| `utils/unitIntake.js`, `components/UnitIntakeLayout.vue`, `utils/unitFinancialPreview.js` | Shared progressive Unit/Owner stages, allowlist/context locks, layout transforms, current Compound/Owner dependencies and estimate-only price preview. |
| `components/Controls/PropertyChoice.vue`, `components/PropertyField/`, `components/FieldLayout/` | Runtime choice widgets, permission-aware per-layout master loading, metadata/read-only locks and arbitrary nonnegative integer counts. |
| `components/ListingDocuments.vue`, `ListingDocumentUpload.vue`, `utils/websiteListing.js` | Shared private staged uploads, reactive/stale-safe listing preview, opt-in feedback and batched list readiness badges. |
| `components/Settings/PresentationPolicyEditor.vue`, `ListingPolicyEditor.vue` | Catalog-approved presentation and listing-document controls inside the existing manager publication flow. |
| `utils/popupSubmission.js`, `components/Modals/GlobalModals.vue` | Fresh parent drafts, forced target doctype, one-flight save/close guards, unconfirmed-insert handling and isolated post-save callbacks. |
| `utils/leadRole.js` | Buyer and Owner routes, legacy Seller compatibility. |
| `components/Controls/PhoneInput.vue` | Country code and number control in Desk format. |
| `components/frappe-ui/Autocomplete.vue` | Link dropdown. Its buttons are `type="button"` so they never submit the action form. |
| `router.js`, `components/Layouts/AppSidebar.vue`, `components/Mobile/MobileSidebar.vue` | Routes and sidebar entries for Buyers, Owners and the masters. |

Portal routes: `/crm/leads` (all Leads), `/crm/buyers` and `/crm/owners` (role lists; the old `/crm/sellers` links redirect to Owners), `/crm/leads/:leadId` (Lead page), and `/crm/real-estate-units`, `/crm/real-estate-projects` (also `/crm/compounds/:id`), `/crm/property-developers`, `/crm/real-estate-destinations`, `/crm/real-estate-unit-types`, `/crm/real-estate-unit-categories` and `/crm/real-estate-amenities`, each with `/:recordId` form pages.

## 17. API reference

Unless a module prefix is shown, methods are in `real_estate_crm_customs.api` and are called with `frappe.call` or `/api/method/real_estate_crm_customs.api.<name>`.

**Action cycle (current):**

| Method | Purpose |
|---|---|
| `get_lead_action_context(lead)` | Current action, allowed actions and policy for the Lead page. |
| `submit_lead_action_bundle(lead, bundle, client_request_id)` | One complete action form in one transaction. `bundle` has `action` (or `action_name`), `result`, optional `interest`, and `client_request_id`. Replay returns the saved same-Lead successor; `interest.fulfill_request` explicitly finishes a matched request. |
| `plan_lead_action(...)`, `start_lead_action(...)`, `complete_lead_action(...)`, `cancel_lead_action(...)` | Lower-level steps that the bundle uses. |
| `requalify_lead(lead, qualification, reason)` | Manager-only qualification change. |
| `record_whatsapp_subject(lead, subject)` | Records the subject and returns the WhatsApp link. |
| `record_call_outcome(lead, outcome, schedule_next_call)` | Records the contact result and updates the no-answer counters. |
| `record_interest_determination(...)` | Records Interested or Not Interested with its payload. |

**Interests and matching:**

| Method | Purpose |
|---|---|
| `get_lead_interest_workboard(lead)`, `get_interest_workflow_context(lead)` | Interests with their states and row actions. |
| `get_smart_matched_units(...)` | Ranked Units with score, level, reasons and gaps. |
| `get_available_units_for_selection(...)` | Filtered inventory list. |
| `get_property_match_filter_options(interest_category, inventory_search_scope, deal_type)` | Filter options (categories, types, finishing) that exist in inventory. |
| `get_requirement_compounds(destination, developer)` | Compounds consistent with the selected Destination and Developer. |
| `get_requirement_choice_options(destinations=None, developers=None, unit_categories=None)` | Active readable categories, destinations, types and branch-local developers/projects for runtime card choices; not counts from hidden inventory. |
| `reverse_matching.get_suggestions(lead, interest=None)`, `count_suggestions(...)`, `dismiss_suggestion(suggestion)` | Live authorized candidate review; no Interest/offer write. |
| `inventory_readiness.get_inventory_readiness(unit, deal_type=None)` | Commercial readiness and separate private packet reason codes; no private file URLs. |
| `update_interest_record(lead, row_name, interest_data)` | Edits a Requested Interest's requirement. |
| `add_outsource_interest(...)`, `add_interest_request(...)`, `link_interested_units(...)` | Specialised Interest creation used inside the workflow. |
| `request_interest_deletion(...)`, `review_interest_deletion(...)` | Deletion request and manager decision. |
| `rollback_offer_rejection(lead)` | Returns the Lead to its previous stage after all offers were rejected. |

**Owners, Units and views:**

| Method | Purpose |
|---|---|
| `create_resale_unit(owner_lead, ...)` | Owner Add Property, for sale, rent or both. |
| `assign_property_unit_to_owner(lead, unit)` | Link an existing Unit to an Owner. The old `assign_property_unit_to_seller` name still works for cached clients. |
| `release_rented_unit(unit, note)` | Manager-only Return to Market; requires new Owner confirmation before matching. |
| `owner_workflow.get_owner_workflow_context(lead)` | Owner Lead actions, call facts, owned Unit cards and allowed next actions. |
| `owner_workflow.create_owner_unit(lead, unit_data, pricing_method)` | Full sectioned Owner intake with audit row and successor action. |
| `owner_workflow.submit_owner_action(...)` | Atomic Owner result with request-key replay and optimistic action version; meetings require Completed or Cancelled. Cancelled creates no successor. |
| `owner_workflow.reschedule_owner_action(lead, action_name, scheduled_start, reason=None, client_request_id=None, expected_modified=None)` | Current open action and future time required; same successful key returns the saved replacement and Event without duplication. |
| `owner_workflow.get_unit_insights(unit)`, `log_unit_view(unit)` | Live View Log, active Buyer and all linked-Buyer counters. |
| `owner_workflow.reactivate_owner_unit(unit, reason)` | Manager-only recovery of a Withdrawn Owner listing. |
| `get_lead_linked_units(lead)` | Units for the Properties tab. |
| `get_lead_smart_events(lead)`, `get_lead_upcoming_events(lead)` | Events ordered by urgency and importance. |
| `get_lead_progress(lead)` | Ideal and actual timeline for the graph. |
| `get_real_estate_doctype_permissions(doctype)` | Permissions for the portal master pages. |

**Retired** (they only raise "Use the current scoped workflow action form"): `schedule_next_action`, `log_meeting_result`, `send_offer_to_lead`, `mark_lead_negotiating`, `mark_unit_interest_lost`.

**Configuration and private website eligibility:**

| Method | Purpose and boundaries |
|---|---|
| `form_policy.get_configuration()`, `get_form_schema(...)` | Manager catalog/configuration versus authorized runtime schema; schema includes market and safe presentation fields. Only managers can resolve `preview_rules`. |
| `form_policy.save_configuration(rules, expected_revision, market=None, listing_policy=None)`, `restore_configuration(expected_revision)` | POST, manager-only, revision-locked publication/restore for all three policies. Omitted optional policies preserve current values. |
| `website_listing.get_listing_policy()` | Authorized Unit read/create access; policy, revision, site date, handover mode and delivery labels. |
| `website_listing.preview_listing(values)` | Allowlisted overlay; saved names require Unit/Owner read access. Returns documents, missing labels, warnings, blocker codes, ready, listed and revision. No writes or upload claims. |
| `website_listing.list_readiness(names)` | At most 100 names, Unit/Owner permission-aware omission; per-name missing/warnings/blockers/ready/listed. No private URLs or inventory export. |

### Replay and shared popup submission

Buyer bundle retries keep the same request key and return the saved successor linked to the same Lead. They never rebuild a follow-up from a retried draft. International requests preserve subtype/Country; the legacy `Lead Interested Unit.inventory_search_scope` Select accepts International for safe dual-write while remaining non-authoritative. Non-property International subtypes do not search inventory. A legacy Brokerage Request needs its main budget supplied through unlocked edit before domestic inventory promotion. Matching rechecks the saved criteria and finishes the request only with explicit `fulfill_request`.

Owner meeting results reject missing/arbitrary values and Rescheduled; reschedule uses its dedicated future-time API. Cancelled closes the action/Event as cancelled with no successor. Owner reschedule checks current Lead/Unit action, action version and scope under locks. A successful same-key retry returns the existing replacement before stale-version/time checks; a different key cannot replay a terminal action.

`CreateDocumentModal`, `DoctypeModal` create mode and `LeadModal` reseed fresh parent drafts on open. After hooks, `newDocumentPayload` strips parent name/ownership/timestamps/`docstatus`/parentage and local flags, then forces the explicit validated doctype. Business fields such as Lead status, child metadata and prompt `__newname` survive. Update mode is determined by `docname`, not a cached draft name. Close/Escape/outside-click and repeated save are blocked during submission; global modal lifetime/callback state survives a pending insert. Errors retain the draft. A successful save followed by callback/navigation failure stays saved, not retryable. Plain `frappe.client.insert` is not idempotent: lost reply, timeout or ambiguous server failure marks it unconfirmed and blocks blind resubmit until the record is checked. Call-log Lead creation separately locks the call and reuses its readable linked Lead, preventing duplicate Leads across retries/tabs.

## 18. Installation, migration and patches

```mermaid
%% Deployment order on Frappe Cloud and what "bench migrate" runs, in order.
sequenceDiagram
    autonumber
    actor Dev as Developer
    participant GH as GitHub
    participant FC as Frappe Cloud bench
    participant Site as Site DB
    participant UI as Browser

    Dev->>GH: push custom app (crm-Real-State-Customs, main)
    Dev->>GH: push CRM fork (crm-Real-State, develop)
    Dev->>FC: deploy custom app FIRST
    FC->>Site: migrate: [pre_model_sync] patches
    FC->>Site: sync DocType JSON (schema changes)
    FC->>Site: [post_model_sync] patches
    FC->>Site: fixtures (Custom Field on CRM Lead, User)
    FC->>Site: after_migrate -> sync_real_estate_crm_defaults()
    Note over Site: statuses, property setters, client scripts,<br/>layouts, views, validated choice/identity backfill<br/>matching boundary and indexes - no historical suggestions
    Dev->>FC: deploy CRM fork build SECOND (frontend assets)
    UI->>UI: hard refresh (Ctrl+Shift+R) / clear service worker
    Dev->>UI: Record actual checks and site acceptance in RELEASE_VALIDATION.md
```

**What runs after every migrate** (`sync_real_estate_crm_defaults`): module definition, default Unit Types, Lead custom fields, User agent fields, all used Buyer/Owner Lead statuses, phone-field cleanup, the read-only status Property Setter, Desk client scripts, portal layouts, standard views and quick filters, standalone-Interest backfill, a safe re-run of closing/requirements logic, and idempotent Owner Unit counters/Lead rollups. On first install it also seeds Unit Categories once.

**Rules for writing patches** (each one learned from a real failure):

1. `patches.txt` must have both `[pre_model_sync]` and `[post_model_sync]` headers.
2. A patch runs once per site. To change behaviour, add a new patch; do not edit an old one.
3. Patches must be **additive and idempotent**: no dropped columns and no deleted user data. Running twice must be harmless.
4. Fixtures sync **after** post-model patches. A patch that reads a fixture field (for example `party_type`) must check that the column exists.
5. A type change that needs data conversion (Int → Date) must run in `pre_model_sync`, before the column is altered.
6. Do not call `frappe.db.commit()` in migrate code; Frappe owns the transaction.
7. Repair historical data one record at a time inside savepoints. Log records that cannot be repaired, and continue.
8. Use the ORM or portable SQL. MariaDB-only syntax such as `UPDATE ... JOIN` is not allowed.
9. Bump `modified` in any edited DocType JSON, or Frappe may skip the re-sync.
10. Every DocType, including child tables, needs a same-name Python controller. `link_filters` must be four-value rows.

**Current patches:**

| Patch | Section | What it does |
|---|---|---|
| `v0_0_1.setup_crm_lead_customizations` | pre | Compatibility marker; real setup is in `after_migrate`. |
| `v16_0.convert_developer_founded_year_to_date` | pre | Converts founded years such as 2005 into 2005-01-01 before the column type changes. |
| `v16_0.unify_real_estate_fields` | post | Canonical Destination, Unit Type and Developer fields; Unit projections. |
| `v16_0.remove_legacy_lead_role_fields` | post | Removes `custom_type` and `lead_type` metadata after copying values. |
| `v16_0.repair_historical_lead_roles` | post | Repairs wrong historical roles using evidence such as owned Units. |
| `v16_0.repair_legacy_lead_view_filters` / `repair_legacy_lead_view_schema` | post | Rewrites saved views that used removed role fields. |
| `v16_0.closing_requirements_and_meetings` | post | Closing fields, budget presence flags, meeting purpose migration. |
| `v16_0.compound_phases_and_unit_categories` | post | Compound record types, Unit master compound backfill, one-time category seeding. |
| `v16_0.rename_seller_to_owner_and_rentals` | post | Seller → Owner values, saved views and routes; Rental → Resale + For Rent; listing purpose backfill. |
| `v16_0.owner_unit_listing_workflow` | post | Initializes safe Owner Unit listing states, reconciles Buyer counters and Owner Lead rollups. |
| `v16_0.unit_intake_financial_readiness` | post | Seeds intake type flags once; backfills valid scoped identities without repricing, fake evidence/room confirmation or changing issued SKUs. |
| `v16_0.buyer_preference_choices` | post | Backfills verified scalar choice rows, retains unresolved history and avoids hooks, rollups or match jobs. |

## 19. Importing data

The seven masters can be imported from the portal (list page → Import) or from Desk Data Import. Workflow and audit records cannot be imported, by design; they must be created by the workflow.

For Compounds, Phases and Amenities from an external spreadsheet, use the tools in [`tools/compound_import/`](../tools/compound_import/IMPORT_GUIDE.md). `build_import_workbooks.py` converts a source sheet into five Frappe-ready files. `verify_import_workbooks.py` checks them with the same header and row-grouping rules as the Frappe v16 importer. Import the files in this order: **Destinations, Developers, Amenities, Compounds, Phases**. A Phase needs its parent Compound to exist first.

Import tips:

- Link values must match existing record names exactly (case, spaces, punctuation).
- Child-table rows such as Amenities go in extra rows under their parent, with the parent columns left empty.
- Developer Name is the only required Developer column.
- A Compound needs Developer and Destination. A Phase takes them from its parent.

## 20. Testing

**Backend.** The tests are pure Python. They load modules with fake `frappe` objects, so no bench is needed.

```bash
cd crm-Real-State-Customs
PYTHONPATH=tests python3 -m unittest discover -s tests -p 'test_*.py'
```

| Test module | Covers |
|---|---|
| `test_schema_contract.py` | DocType flags (import, tracking), required fields, options, master lists, patch registry format, controllers, link filters |
| `test_migration_policy.py` | Patch rules (sections, no commits, no deletes, idempotency) |
| `test_action_contracts.py`, `test_approved_api_behavior.py` | Action definitions, bundle behaviour, next-action rules |
| `test_closing_services.py` | Closing, signing, replay, Sold vs Rented |
| `test_budget_presence.py`, `test_unit_financials.py` | Money rules |
| `test_party_roles.py`, `test_owner_rename_and_rentals.py` | Roles, Owner rename, Sale/Rent rules and migration |
| `test_compound_phases_and_categories.py`, `test_developer_founded_in.py` | Compounds, Phases, taxonomy, Developer rules |
| `test_owner_listing_workflow.py` | Owner Unit pricing/listing eligibility, private legal evidence, scheduler registration and Buyer visibility gate |
| `test_unit_intake_readiness.py`, `test_december_layouts.py`, `test_land_intake.py` | Optional-price intake, owner/source guards, standalone identity, commercial versus private-packet policy and installed layouts |
| `test_buyer_preference_choices.py`, `test_reverse_matching.py` | Linked alternatives/clears, shared candidate scoring, safe migration, durable reverse jobs and suggestion access/lifecycle |
| `test_control_panel_extension.py`, `test_listing_policy.py`, `test_listing_evidence.py`, `test_website_legal_evidence.py` | Presentation catalog, shared revision/restore, trigger precedence, exact private evidence binding, Owner byte availability and website pause/recheck behavior |
| `test_buyer_action_recovery.py`, `test_owner_popup_submission.py` | Saved successor replay, explicit Owner meeting results, cancellation and one-replacement reschedule guards |

Also validate every JSON file with `orjson`, the strict parser Frappe uses (see `AGENTS.md`).

**Frontend.**

```bash
cd crm-Real-State/frontend
yarn install --frozen-lockfile
yarn test:run       # Vitest
npx eslint <changed files>
yarn build
```

Actual December commands, counts, failures and completed checks are recorded in [release validation](RELEASE_VALIDATION.md). The commands above describe how to verify, not successful execution. Pure tests do not replace live v16 migration, File/role, worker and scheduler acceptance.

For the current extension, include frontend `propertyChoice`, `propertyField`, `propertyFieldLayoutVue`, `unitIntakeDependencies`, `unitFinancialPreview`, `listingDocumentsVue`, `websiteListing`, `controlPanelExtension` and `ownerPopupSubmission` suites. The shared-popup acceptance file/config covers fresh drafts, script hooks, child metadata, double-submit, pending close/unmount, callback failures and ambiguous insert replies. These are test targets, not results from this documentation update. Repeat real v16 Sales User/User Permission checks, File-provider loss, policy overlap/restore, new/internal/Owner/saved Unit paths and already-opted-in sale/withdrawal saves on an authorized disposable site.

## 21. Deployment

1. Merge and push the custom app to `main`, then deploy it on Frappe Cloud. Wait until the migrate finishes without errors.
2. Merge and push the CRM fork to `develop`, then deploy it so the portal assets are rebuilt.
3. Ask users to hard refresh (Ctrl+Shift+R) or clear the site's service worker, because the portal is a cached single-page app.
4. Run the acceptance checklist of the release.

A fresh site and an upgraded site follow the same code path. Never fix production by hand-editing the database; put the fix in a patch or in `after_migrate` so every site gets it.

## 22. Troubleshooting

| Symptom | Likely cause | What to do |
|---|---|---|
| "Internal Server Error" in the portal | A Python exception on the server | Open the Network tab, select the failed request, and read `exc` / `exception`. Or open Frappe Cloud → Site → Error Logs. Fix the code path, not the data. |
| "Please select a country code for field ..." | A Phone field value has no `+CC` | Use the country selector. The value must look like `+20-1070009839`. |
| "... will get truncated, max characters allowed is 11" | An old `length` Property Setter on a phone field | Migrate the latest app; the install code removes it and restores the column. |
| "You are not permitted to access this resource. Login to access" | The method is not whitelisted, **or** the request ran as Guest (expired session or missing cookie) | Log out and in again first. Check the session user in the request. |
| Sales User action context raises `DocType None`; Administrator succeeds | Raw `get_all` rows were passed to v16 permission checks without Document metadata | Use `_visible_interests` hydration from trusted database snapshots; test linked User Permissions and inaccessible Unit/Owner scopes, never bypass permissions. |
| Create popup posts a missing/null doctype or an old parent name | Cached draft/defaults or before-create hooks overwrote parent identity | Fresh draft on open; sanitize parent only and force the explicit target after hooks. Keep child metadata and `__newname`. |
| Lost insert reply or a post-save callback failure tempts another create | Plain insert is non-idempotent; saved and follow-up state were conflated | Check for the saved record first. An unconfirmed insert blocks blind retry; successful save stays saved even if navigation/callback fails. |
| Website badge/opt-in is paused after a sale, File loss or policy edit | Live commercial/evidence requirements no longer pass | Read current blockers and `website_unlisted_reason`; repair evidence/workflow and opt in explicitly. Never make files public or re-enable via SQL. |
| A list shows nothing for one user only | That user's saved view still filters on an old field | Migrate (saved views are repaired automatically) or reset that user's view. |
| Buyers and Owners lists show the same people | Old role values or a cached view filter | Migrate, then hard refresh. Roles come only from `party_type`. |
| Fresh v16 install fails on Email Template reference_doctype | v16 already owns this core field | Portal crm/install.py adds only missing Email Template fields; do not create a duplicate custom field. |
| Owner action raises TimestampMismatch after a Unit save | Nested Owner rollup updated the Lead before the outer action save | Keep the shared action path and nested timestamp synchronization; record real v16 regression results in release validation. |
| Migrate fails in "patches" | `patches.txt` format or a failing patch | Check both section headers and the patch traceback. |
| Migrate fails while syncing DocTypes | Invalid JSON, missing controller, bad `link_filters`, or a column type change that needs data conversion | Validate with orjson, add the controller, use four-value filters, add a pre-model patch. |
| Migrate fails in `after_migrate` | A historical record contradicts a new rule | Repair per record with a savepoint, log it and continue. Do not loosen the rule. |
| A field in the action form cannot be typed until Next Action is chosen | A button inside the form is missing `type="button"` | Make sure every non-submit button sets `type="button"`. |
| Changes do not appear after deploy | Browser cache or the service worker | Hard refresh. Check that the frontend deploy ran after the backend. |

How to diagnose an unknown error: identify the lifecycle phase that fails (patch discovery, DocType sync, fixtures, after_migrate, or a web request). Read the full traceback. List every input that reaches the failing check. Reproduce the failure in a pure test. Then fix the cause and keep the test.

## 23. Change history

| Date | Backend commit | Change |
|---|---|---|
| 2026-09-05 → 09-10 | `25a6a7e` … `9ee2a8f` | Enforced action workflow, qualification and smart timeline, context-aware action cycle, filtered unit search, explainable Smart Match, WhatsApp offers, Events for planned actions |
| 2026-09-15 | `4568f36` | Atomic single-submit action form |
| 2026-09-16 | `fdca485` | Standalone `Lead Interest` workflow per requirement or Unit |
| 2026-09-19 → 09-20 | `a0329b5` … `a5f2b15` | Canonical fields and Unit financials; v16 hardening (patch sections, child controllers, link filters, migration safety) |
| 2026-09-24 | `fcc07fd` … `905a147` | Real-estate form pages, single Party Role, historical role and saved-view repair |
| 2026-10-20 | `36f816e` | Signed-contract closing, currency budgets, required Destination, mixed Resale/Primary matching, dependent filters, meeting policy, workflow-only Interest creation |
| 2026-10-27 | `a5072b2` | Import enabled on masters; change tracking on Units and Compounds; view tracking on Units |
| 2026-10-27 | `fdd235f`, `85308aa` | Developer JSON repair, Founded In as an optional date, only Developer Name required |
| 2026-10-28 | `bd83408` | Compound Phases, Unit Categories, import-ready Compound masters |
| 2026-10-28 | `fcc458c` | Seller renamed to Owner; Sale/Rent model; Unit Category in Smart Match |
| 2026-10-29 | `669ddfb` | Independent Owner Lead/Unit lifecycle, private listing evidence gate, quarterly verification, Buyer counters and portal view logging |

Frontend highlights: `b925868c` (Link dropdown buttons no longer submit the action form), `1810fd3c` (Owner role, Unit Category Smart Match filter, Buy/Rent requirements), and `6474cf88` (Owner panel, full intake, private evidence uploads and Unit insights).

## 24. Implementation status

The working tree implements the [December contract](proposals/2026-12-buyer-unit-intake/README.md): shared linked Buyer alternatives, exact International geography, Unit-only Fast Selling, Buyer-only Investor, standalone type policy, locked Owner/source intake, optional price on either path, Collect Owner Price and updated Gross/Net/maintenance projections. The current extension adds progressive runtime widgets, shared listing-document policy, private website opt-in/readiness and pause repair, plus v16 permission-object and replay/popup safeguards. Commercial readiness applies to all origins independently of marketing evidence. Forward/reverse suggestions use the guided action for final selection and explicit request completion. No public website connector, feed or attachment-export endpoint is included.

The [October Owner design](proposals/owner_unit_workflow/seller_unit_workflow_design.md) retains the original rationale, with changed rules superseded inline. Use the [acceptance checklist](proposals/2026-12-buyer-unit-intake/acceptance.md) and [release validation](RELEASE_VALIDATION.md) for actual verification and deployment. Live Frappe migration, worker/scheduler, File association and role-based browser cases remain separate release gates.
