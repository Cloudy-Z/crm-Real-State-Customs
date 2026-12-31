# Configure popup fields by Unit Type

> **Enhanced pre-release:** See the [paired-branch guide and acceptance checklist](ENHANCED_PRE_RELEASE.md) for current workflows and upgrade precautions. Earlier release notes are historical.

The current working tree extends this editor with presentation widgets and **Website listing documents**. See [progressive forms and listing](PROGRESSIVE_FORMS_AND_LISTING.md) and the [editable request/website flow](diagrams/request_and_website.mmd). These controls prepare private website eligibility; no public connector or feed is included.

## Market and listing rules

Expand this panel in the manager editor. It shares the layout revision, review, discard and restore commands. It does not change existing signed contracts. Open forms again after publishing.

| Key | Default | Options and effect |
|---|---|---|
| `buy_scope` | `Both` | New domestic purchases: Primary and Resale together, or a manager default of Primary or Resale. Not a compulsory agent choice. |
| `resale_rent` | `true` | Disable new rental matching and new rental listings without rewriting leases. |
| `independent_pricing` | `true` | Internal matching can use one approved side of a dual listing when shared evidence is verified. False requires both. Website eligibility always checks both advertised sides. |
| `handover_mode` | `Confirmed` | Manager-confirmed actual handover. Calendar opts into automatic readiness by month. |
| `evidence_review` | `Agent` | Agent or Manager. Manager restricts verification to managers. |

`get_configuration` and `get_form_schema` return `market`. `market_policy.get_market_rules` exposes the same small settings object to authorized users. `save_configuration` accepts `market` with `rules` and `expected_revision`; omitting `market` preserves the current policy. The Single stores `market_rules` and `previous_market_rules`.

A Sales Manager, System Manager or Administrator can change the questions agents see without editing code. Open **CRM → Settings → Customization → Real Estate Control Panel**. To start with a specific type, open a saved **Unit Type → Configure popup fields**. An ordinary Sales User can use the resulting forms but cannot edit or preview configuration.

## Try it with Residential Land

1. Choose **Unit Type**, select **Residential Land**, and choose the **Unit** form. Leave the inventory source general unless the rule should apply only to Primary, Resale or International inventory.
2. Find **Land Area**. Set it to **Required**, change its label to **Plot size**, and optionally choose column 2 and order 5. The normal first field in a column has order 10. A lower number comes first.
3. Preview the effective rules. Switch to **Owner** for the same type. Owner Add Property inherits that rule. To let an Owner begin a listing before the area is known, set the Owner mode to **Optional**. Leave its label and order blank to inherit them.
4. Select the **Interest** context and hide **No. of Beds** and **Nanny** for this type. Buyer Interest and the Smart Match filter share this context. A physical bed count and a buyer’s minimum are different facts, so Unit rules never automatically become Buyer requirements.
5. Choose **Review & activate**, check the changes and confirm. Open a new Unit and an Owner Add Property popup as an agent. The first now needs a positive plot size. The second allows a missing value, but the Unit still needs a positive area for commercial readiness. Open a Buyer action with only Residential Land to check the two omitted filters.

No intermediate save is needed in the agent popup. Classification reveals location, then the relevant property details. Pricing may stay blank. In a Buyer action, fill criteria before selecting the Next Action. Search is allowed before every final requirement is satisfied. The workflow checks required answers on final submission.

## Which rule wins?

| Control | Effect |
| --- | --- |
| Scope | Global defaults first, then a Unit Category, then an individual Unit Type. A type rule can change a single attribute without copying the rest. |
| Inventory source | At each scope, the general rule applies first, then the matching source. Rent uses Resale. A broad Buyer search for Both uses the general source. |
| Form context | For each scope and source, Owner inherits Unit and then applies its own overrides. Owner intake always uses Resale. Interest is independent and shared with Smart Match. |
| Mode | Inherit uses the less-specific rule or the existing form. Optional removes an added requirement. Required checks a value. Hidden removes the input. Read Only locks supported physical fields. Only server-approved modes appear. |
| Order, column and label | Blank label, zero order and zero column inherit. Order is 1–999 within the section or column, with default ranks 10 apart. Only the main physical fields can move between columns 1–3. Labels are plain text up to 60 characters. A label changes the popup, not the stored field name. |
| Choice style, grid and badges | Supported fields accept `widget` (`cards`, `pills`, `segmented`, `search`), `grid_columns` (1–4) and `badge` (`show`, `hide`). Blank style/badge and grid 0 inherit. Destination always stays a card grid; search filters its cards. Use only options returned in the catalog. |

Use **Reset** for one field, or **Clear overrides** for the selected scope, context and source. **Copy to another type** replaces the destination’s explicit overrides only for that context and source. Other settings on that type stay in place. Preview shows the server-resolved rules, not a simulated document with every conditional dependency applied.

Changes stay in an in-memory draft until activation. Do not rely on a draft surviving a browser refresh. If another manager publishes first, review their revision before reapplying yours. **Restore previous** rolls back the last published configuration for the entire site, not just the selected type. Review the full change set first. This does not undo edits to any Unit or Interest. Reopen an already-open popup after a change. The server checks current rules, even if an older popup is still open.

## Boundaries and edge cases

- Unit Type flags still govern land, room applicability and standalone geography. Developer and Compound modes only apply when the type can exist outside a compound. A linked Compound supplies canonical geography. Hiding a field never deletes a stored link. The app blocks deletion or renaming of a master targeted by active rules. Remove those overrides first. Restore rechecks that all targets still exist.
- Physical area and number-of-floors requirements need positive values. Floor can be zero. Required zero bedrooms or bathrooms need confirmed room counts. Checkboxes for amenities are not mandatory truth claims. Only explicit confirmation on a land type grants the empty-land exceptions. Keep Location, Unit Type, contract Unit Number, delivery and applicable finishing intact. Assignment, pricing calculations, evidence, availability and closing protections cannot be disabled in this editor.
- Buyer Buy/Rent, Unit Category, Inventory Type, Unit Type and Destination retain their identity, labels and positions; the catalog permits presentation-only changes. Unit/Owner Available for and Pricing Method also accept presentation only. Developer, Compound, Finishing Status, Delivery Month, No. of Beds and Nanny retain their supported requirement controls. Requiring Nanny means the buyer requires one. Required Developer or Compound applies to each location alternative.
- With several Buyer types, a field is hidden only if every selected alternative hides it. It is required only if every alternative requires it. Disagreement makes it optional. Label, order and presentation overrides survive only when all branches agree on that attribute. A broad category considers its active, readable child types when combining rules, but remains one saved category choice. For “three bedrooms in an apartment OR land with no bedroom condition,” use **two requirements**. One request still has one shared minimum and the matcher will apply that minimum to every candidate.
- Previously saved information stays stored. Do not mistake a hidden historical filter for a deleted constraint. Review the saved requirement before broadening a search. Visibility is not a substitute for Frappe read permissions. Form/presentation overrides do not add database fields, change matching weights, rewrite approvals or weaken File privacy. The separate website-document policy changes checklist requirements, never legal/ownership gates or public access.

## Progressive runtime forms

Unit and Owner Add Property use Classification → Location → Property details → Pricing & documents. The relevant details appear without intermediate writes. Compound/Owner lookups preserve entered values, discard stale responses and expose retry controls. Saving waits for current dependencies and a valid layout/type schema. Prices can remain unset. The live price preview is an estimate; the server calculates persisted totals.

`PropertyChoice` and the shared `PropertyField` renderer use the published presentation attributes on actual runtime fields, not just in manager preview. Link choices come from permission-aware active masters. Saved unavailable values remain legible rather than being erased. Bedroom/bathroom shortcuts are not a ceiling: the integer input permits any nonnegative safe integer, including zero. Existing metadata, read-only rules and server validation still apply. Native Desk keeps its metadata-driven layout.

Buyer criteria use the same presentation policy in discovery, requirement edit and Smart Match. Searching can precede a complete final requirement. Match Requested Unit locks the saved snapshot; changing its hard conditions requires an unlocked edit first. International Real Estate requires subtype and Country before property matching. Stocks/Charity remain non-property requests. Legacy domestic Brokerage Requests need their main budget set before inventory promotion.

## Website listing documents and precedence

Expand **Website listing documents**. Map derived delivery statuses to ready-to-move (`rtm_statuses`) and pending (`pending_statuses`) groups. Choose `precedence: rtm`, `pending` or `both` when a status belongs to both groups. The winner affects only `rtm`/`pending` document triggers; `always` and `outstanding` still accumulate. With `both`, both groups' documents apply.

The portable defaults live in `listing_policy.default.json`:

| Document key | Default trigger | Default exclusion |
|---|---|---|
| `unit_layout` | `always` | Confirmed empty land |
| `payment_sheet` | `outstanding` | None |
| `unit_photo` | `rtm` | None |
| `building_design` | `pending` | None |

All four are required by default. Ready to Move maps to `rtm`; Off Plan, Due this month, Overdue and Legacy Ready (Unconfirmed) map to pending. Default precedence is `rtm`. Confirmed mode requires actual manager-confirmed handover. Calendar mode uses delivery month; a contract date or stale stored label never supplies handover evidence. Positive Remaining or an Outstanding declaration triggers the sheet; Unknown alone does not.

Managers can change labels, triggers (`always`, `outstanding`, `rtm`, `pending`, `never`), severity (`required`, `warning`), empty-land exclusions and readable Unit Type exclusions. Warning gaps do not block eligibility. Keep all four built-in keys; disable one with `never`. Custom keys are stable lowercase slugs, not DocFields, legal-document identifiers or executable expressions. There can be at most 50 document rules. Changing labels never changes attachment identity. Active Type exclusions block master rename/delete; restore revalidates references.

The shared **Listing Documents** section appears on new Unit, Owner intake and saved Unit edits. Uploads are private and staged; the final authorized transaction binds them to the Unit. Keep **List on Website** off to save internally without required website documents. Turning it on requires current commercial facts, applicable Owner approval/legal evidence and all required documents. A dual Sale/Rent opt-in checks both sides even when internal matching uses independent approvals.

An already opted-in Unit that becomes invalid is paused instead of blocking a sale, withdrawal or genuine price correction. The server sets `list_on_website = 0` and `website_unlisted_reason`. Daily bounded rechecks and after-commit File/policy/handover-mode checks repeat the live evaluation. Repair never opts in again; an agent must do that explicitly. Neither the flag nor a complete checklist exposes files or publishes a feed.

### Repair an unreadable policy

Empty settings on a new installation use the shipped defaults. A **nonempty but invalid** policy is different: website eligibility is blocked. The manager editor flags `listing_policy_invalid` and presents defaults for review, not as a silently activated replacement. Recreate any local requirements, then choose **Review & activate** and confirm the repair. Even approving the unchanged defaults creates a new revision and queues a recheck. Opening the editor, discarding a draft or omitting the policy from an API save does not repair it. Reopen the Unit and explicitly opt in after resolving any remaining gaps. No SQL or rebuild is needed.

## Authenticated website-readiness APIs

Methods below are in `real_estate_crm_customs.website_listing`. They do not claim uploads or mutate Units.

| Method | Input and result |
|---|---|
| `get_listing_policy()` | Authorized Unit read/create access; returns policy, `policy_invalid`, revision, handover mode, site date and delivery labels. |
| `preview_listing(values)` | Allowlisted draft document/physical fields. A saved `name` requires Unit and related Owner read access. Returns documents, missing labels, warnings, blocker codes, ready, listed and revision. An unnamed preview reports commercial review on save. |
| `list_readiness(names)` | At most 100 names per call, with Unit read access. Inaccessible/missing Units and Units with inaccessible Owners are omitted. Returns per-name missing, warnings, blockers, ready and listed. |

`listed` means current eligibility plus opt-in. These responses contain no evidence URLs, legal documents, Owner contact data or public inventory export. Supplied private URLs are accepted only as bounded preview input; standard File access remains permission-controlled.

## Implementation and deployment

The [editable flow](diagrams/popup_policy.mmd) connects the [resolver and manager APIs](../real_estate_crm_customs/form_policy.py), [Buyer save guard](../real_estate_crm_customs/interest_form_policy.py), [Unit controller](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py) and [Desk and installation defaults](../real_estate_crm_customs/install.py). In the CRM fork, start with `components/Settings/RealEstateControlPanel.vue`, `utils/realEstateControlPanel.js`, `utils/unitIntake.js`, `utils/buyerCriteria.js` and `components/BuyerRequirementCriteria.vue` under `frontend/src`.

`real_estate_crm_customs.form_policy.get_form_schema` takes `context`, `unit_types`, `unit_categories` and `inventory_type`. It returns `revision`, effective `fields` and readable active `type_settings`. Supply explicit type names and only genuinely broad categories for Interest. A trusted controller calls `resolve` using actual stored or validated inputs. Never accept a client-supplied policy, Owner authorization flag, or validation exemption. A new consumer should reuse the existing Vue helper and controller policy rather than maintain a second set of type names.

`get_configuration` supplies the safe catalog, published `rules`, `market` and `listing_policy`. A manager can pass `preview_rules` to `get_form_schema` to resolve a draft without saving. `save_configuration(rules, expected_revision, market=None, listing_policy=None)` and `restore_configuration(expected_revision)` require POST. Omitting either optional policy preserves it. The app locks the revision, validates catalogs/references, stores all previous snapshots and clears the document cache. Restore covers the whole form/market/listing configuration, not one scope.

The non-importable, change-tracked **Real Estate CRM Settings** Single contains `revision`, `form_rules`, `previous_rules`, `market_rules`, `previous_market_rules`, `listing_policy` and `previous_listing_policy`. Absent form rules preserve baseline layouts; absent listing policy uses portable JSON defaults. A listing-policy or handover-mode change schedules a recheck after commit. Do not paste scripts into settings or use SQL to set fields.

Deploy and migrate the custom app first, then deploy the CRM fork and refresh portal assets. The first installation needs both releases. Later rule changes need no build or migration. Check the [acceptance cases](proposals/2026-12-buyer-unit-intake/acceptance.md) and [validation record](RELEASE_VALIDATION.md) before rollout.
