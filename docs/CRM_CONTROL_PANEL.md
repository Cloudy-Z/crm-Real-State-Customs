# Configure popup fields by Unit Type

> **Enhanced pre-release:** See the [paired-branch guide and acceptance checklist](ENHANCED_PRE_RELEASE.md) for current workflows and upgrade precautions. Earlier release notes are historical.

## Market and listing rules

Expand this panel in the manager editor. It shares the layout revision, review, discard and restore commands. It does not change existing signed contracts. Open forms again after publishing.

| Key | Default | Options and effect |
|---|---|---|
| `buy_scope` | `Both` | New domestic purchases: Primary and Resale together, or a manager default of Primary or Resale. Not a compulsory agent choice. |
| `resale_rent` | `true` | Disable new rental matching and new rental listings without rewriting leases. |
| `independent_pricing` | `true` | Allow one approved side of a dual listing when shared evidence is verified. False requires both. |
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

Use **Reset** for one field, or **Clear overrides** for the selected scope, context and source. **Copy to another type** replaces the destination’s explicit overrides only for that context and source. Other settings on that type stay in place. Preview shows the server-resolved rules, not a simulated document with every conditional dependency applied.

Changes stay in an in-memory draft until activation. Do not rely on a draft surviving a browser refresh. If another manager publishes first, review their revision before reapplying yours. **Restore previous** rolls back the last published configuration for the entire site, not just the selected type. Review the full change set first. This does not undo edits to any Unit or Interest. Reopen an already-open popup after a change. The server checks current rules, even if an older popup is still open.

## Boundaries and edge cases

- Unit Type flags still govern land, room applicability and standalone geography. Developer and Compound modes only apply when the type can exist outside a compound. A linked Compound supplies canonical geography. Hiding a field never deletes a stored link. The app blocks deletion or renaming of a master targeted by active rules. Remove those overrides first. Restore rechecks that all targets still exist.
- Physical area and number-of-floors requirements need positive values. Floor can be zero. Required zero bedrooms or bathrooms need confirmed room counts. Checkboxes for amenities are not mandatory truth claims. Only explicit confirmation on a land type grants the empty-land exceptions. Keep Location, Unit Type, contract Unit Number, delivery and applicable finishing intact. Assignment, pricing calculations, evidence, availability and closing protections cannot be disabled in this editor.
- Buyer Unit Category, Inventory Type, Unit Type and Destination keep their positions. The configurable criteria are Developer, Compound, Finishing Status, Delivery Date, No. of Beds and Nanny. Requiring Nanny means the buyer requires one, not merely that the agent answered the question. Required Developer or Compound applies to each location alternative.
- With several Buyer types, a field is hidden only if every selected alternative hides it. It is required only if every alternative requires it. Disagreement makes it optional. Only common label and order overrides survive. A broad category considers its active, readable child types when combining rules, but remains one saved category choice. For “three bedrooms in an apartment OR land with no bedroom condition,” use **two requirements**. One request still has one shared minimum and the matcher will apply that minimum to every candidate.
- Previously saved information stays stored. Do not mistake a hidden historical filter for a deleted constraint. Review the saved requirement before broadening a search. Visibility is not a substitute for Frappe read permissions. These settings do not add database fields, change matching weights, rewrite approval rules, alter private document gates, or publish property listings.

## Implementation and deployment

The [editable flow](diagrams/popup_policy.mmd) connects the [resolver and manager APIs](../real_estate_crm_customs/form_policy.py), [Buyer save guard](../real_estate_crm_customs/interest_form_policy.py), [Unit controller](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py) and [Desk and installation defaults](../real_estate_crm_customs/install.py). In the CRM fork, start with `components/Settings/RealEstateControlPanel.vue`, `utils/realEstateControlPanel.js`, `utils/unitIntake.js`, `utils/buyerCriteria.js` and `components/BuyerRequirementCriteria.vue` under `frontend/src`.

`real_estate_crm_customs.form_policy.get_form_schema` takes `context`, `unit_types`, `unit_categories` and `inventory_type`. It returns `revision`, effective `fields` and readable active `type_settings`. Supply explicit type names and only genuinely broad categories for Interest. A trusted controller calls `resolve` using actual stored or validated inputs. Never accept a client-supplied policy, Owner authorization flag, or validation exemption. A new consumer should reuse the existing Vue helper and controller policy rather than maintain a second set of type names.

`get_configuration` supplies the safe catalog and published rules. Manager-only `preview_rules` resolves a draft without saving. `save_configuration` and `restore_configuration` require POST and the expected revision. The app locks the current revision, checks the catalog and target references, saves the previous snapshot and clears the document cache. The non-importable **Real Estate CRM Settings** Single uses Frappe change tracking. It contains `revision`, `form_rules`, `previous_rules`, `market_rules` and `previous_market_rules`. No configuration means the original layouts and domain protections. Do not paste scripts into settings or use SQL to set the fields.

Deploy and migrate the custom app first, then deploy the CRM fork and refresh portal assets. The first installation needs both releases. Later rule changes need no build or migration. Check the [acceptance cases](proposals/2026-12-buyer-unit-intake/acceptance.md) and [validation record](RELEASE_VALIDATION.md) before rollout.
