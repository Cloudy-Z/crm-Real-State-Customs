# December Buyer and Unit release: validation and rollout

## Enhanced pre-release · 31 December 2026

[Agent walkthrough, diagnosis and staging checklist](PROGRESSIVE_FORMS_AND_LISTING.md) · [Editable workflow](diagrams/request_and_website.mmd) · [Portal handoff](https://github.com/Cloudy-Z/crm-Real-State/blob/enhanced-pre-release/docs/real-estate-december-intake.md)

Tested the paired changes based on backend `e4fc840` and portal `796440a` on isolated Frappe **16.65.0** sites. No production deployment, customer calls, external messaging or public listing feed. The browser tests used synthetic records. Database test scripts rolled their own fixtures back.

| Check | Observed result |
|---|---|
| Original New Request failure | Reproduced `DocType None not found` under a Sales User when rebuilding action context. Administrator bypassed the failing permission path. Hydrating trusted Interest rows as Documents fixed the failure without relaxing permission checks. |
| Backend and metadata | 425 Python tests passed. Python compilation and fatal checks passed on the custom app. Strict parsing covered 27 JSON inputs; all 25 DocTypes had complete field-order membership without duplicate positions. |
| Installation and upgrade | Bench dependency validation, clean installation and repeated migrations passed on fresh and upgraded test sites. The tested backend application files and compiled portal source matched the release working trees. |
| Real dispatcher and ORM, per site | 12 [request scenarios](../tools/check_request_cycle.py), 64 [website/private evidence checks](../tools/check_website_listing.py), 19 mixed-purchase checks and 22 rental checks passed on **each** site. Coverage included corrections, immediate and scheduled follow-ups, replay, International mirroring, private File binding and Owner evidence. |
| Call Log and recovery | Six native `test_create_lead_from_call_log*` cases passed per site, including outgoing customer selection and existing links. Additional rollback checks covered a serialized call identifier and explicit manager repair of an invalid saved policy. Omission did not silently activate replacement defaults. |
| Portal | 373 regular tests in 31 files, 55 shared popup tests and 2 manager tests passed. Changed-file ESLint reported no errors and three existing multiple-component warnings. The dedicated popup tests include an asynchronous hook veto, pending dismissal, one insert, failed navigation and post-save association failure. |
| Final compiled browser run, Sales User | Chromium desktop (1430 px) and phone viewport (390 × 844) each sent one Buyer action POST. Readback confirmed one open Requested Interest with no Unit and one successor per Lead. Do Now produced a Due call without an Event; Answered worked on the first click and Wrong Number removed the old Next Action. Schedule for Later produced a Planned call and a linked Event at the selected time without opening an immediate dialog. |
| Property intake | The phone Owner and desktop Primary flows each blocked an incomplete opt-in before posting. Turning it off allowed an unpriced save. Readback found one linked Owner Resale Unit and the new Primary Unit, both opted out. A separate saved-Unit run checked private Layout and Building Design uploads, reactive Payment Sheet visibility as installments changed, persisted opt-in after reload and list readiness badges. |

**Build and limits.** The production asset build in a bench-shaped workspace succeeded. Workbox reported a `brace_expansion_1.expand` glob warning; offline precaching is not certified. The isolated portal also logged a 403 on the optional upstream telemetry `is_enabled` call, separate from the successful save requests. The generated Call Log type block retains pre-existing standalone Ruff annotation diagnostics. Physical iOS/Android dialer handoff, real storage and queue configuration, production data and simultaneous agents require separate staging acceptance.

**Staging order.** Back up staging. On an existing site, migrate the paired custom backend first, then rebuild and load the paired portal. Check the scheduler and long workers, hard-refresh the browser and test with a normal Sales User as well as a manager. Do not reset Lead data or run the fixture scripts on a live site.

## Enhanced pre-release · 30 December 2026

[Paired branch guide, migration precautions and manual checklist](ENHANCED_PRE_RELEASE.md). The tested trees are based on backend `8bb4e08` and portal `31d92ef`. No production connection or deployment.

| Check | Observed result |
|---|---|
| Custom app | 333 Python tests passed. All 25 JSON files passed strict parsing; DocType field order checked. |
| Portal | 266 Vitest tests passed in 21 files. Two further mounted tests passed with actual Frappe UI controls. Changed-file lint: no errors, three multiple-component warnings. |
| Frappe 16.65.0 | Installed CRM and the custom app on a new disposable site. Ran two migrations on that site and two on a previously installed test site. Both passed. |
| Database-backed scenarios | Each site passed 19 mixed-purchase and 22 dual-rental assertions, including manager activation/restore, private verification, mixed Exact matching without a ceiling, separation of draft from confirmed dispatch, closing, cancellation, signed contracts, lease release and re-entry hold. Test transactions rolled back. No real message sent. |
| Build | Production portal output built inside a bench-shaped workspace after the standalone checkout lacked the existing socket configuration import. Workbox still warns that `brace_expansion_1.expand` is not a function. Do not assume offline precaching works. |

The tested application and portal source directories matched the branch working trees byte-for-byte. Real-device, concurrent-agent and production-data acceptance remain separate checks.

The December changes passed a clean install and repeated migrations on disposable Frappe **16.65.0** sites. They have not been deployed to the live Frappe Cloud site. No public property website, listing publication endpoint, automatic offer or customer message was added.

## 29 December 2026: manager-configured forms

The [Control Panel](CRM_CONTROL_PANEL.md) follows backend `9b4211b` and portal `1deb274`. The tests below are for this change, not the earlier physical intake release. QA used Frappe 16.65.0, MariaDB 11.8.10 and a separate CRM portal build in a bench-shaped workspace.

| Check | Observed result |
| --- | --- |
| Server and schema | 287 Python tests passed. Compilation and 26 strict JSON reads passed, including the historical layout fixture. Real schema validation covered 25 installed custom DocTypes, including the settings Single, with no missing links or layout errors. |
| Portal | 253 tests across 19 files passed, plus two isolated mounted tests using actual Frappe UI controls and mocked transport (`yarn test:run --config tests/realEstateControlPanel.vitest.config.js`). ESLint: no errors and three existing multiple-component warnings in `LeadUnifiedActionDialog.vue`. Production assets and CRM entry built. Existing Workbox glob warning remains; offline operation is not certified. |
| Installation and persistence | Installed CRM and the custom app on a new site and migrated an existing one repeatedly. A published Arabic field label, revision, custom property section, reordered fields and changed standard list label/sort survived two consecutive migrations. Restored the disposable baseline afterward. |
| Live ORM and permissions on both disposable sites | 26 configuration, role and physical intake checks per site included preview, Sales Manager activation, Sales User restrictions, stale revision rejection, restore, change tracking, hidden values, unpriced intake and Owner exceptions. Eight additional Buyer/API checks per site exercised real Frappe POST dispatch, Required and Hidden criteria, saved historical constraints, Smart Match and rejected GET writes. A category-wide preview with a type exception resolved Optional without returning unselected types. |
| Regression checks | 19 land, evidence and Owner scenarios passed on each site. The upgraded site also passed 7 ORM, 17 guided Owner and 40 forward/reverse matching and permission checks. Four editable Mermaid sources rendered. |

**Before enabling on a live site:** migrate the backend first, deploy the portal second and reload cached assets. Run the [manager and agent acceptance checklist](proposals/2026-12-buyer-unit-intake/acceptance.md) on your actual layouts and devices. Mounted component tests and ORM tests are not an end-to-end browser session on Frappe Cloud. This release does not change matching weights, price formulas or commercial approval gates.

## 29 December 2026: earlier physical intake release

This revision changes Unit and Add Property intake, not the Buyer criteria sequence. It implements the [impact review and document rules](proposals/2026-12-buyer-unit-intake/README.md) on top of backend `134448f` and portal `cf31c63`. The checks below used disposable sites, not production records.

| Check | Result |
|---|---|
| Backend | 261 tests passed, including the exported Desk scripts, land policy, migration, evidence scope and matching signature. Python compilation and strict `orjson` parsing of 23 app DocType definitions passed. |
| Portal | 207 tests passed across 17 files. Mounted Vue tests cover property columns, mobile stacking classes, type changes, private uploads, Owner locks, Fast Selling and read-only forms. ESLint passed on changed sources and tests. Production build passed (2,664 modules and generated CRM entry). Workbox still reported its existing brace-expansion glob warning and one precache entry; offline behavior is not certified. |
| Frappe 16.65.0 | Installed CRM and the custom app on an empty site and migrated twice. Existing December sites also migrated. A manager override of the land flag survived a subsequent migration. The schema audit checked 24 DocTypes including CRM Lead, with no missing Link or layout references. |
| New real-site checks | The same 19 checks passed on fresh and upgraded installations. They covered the actual Quick Entry and Data Fields output, standalone masters, saved empty land, ordinary land, rejected false declarations, Owner intake and price follow-up. Private PDF and PNG Files were bound to the Unit and field. Advancing the site-date function without saving switched the missing reason from design to photo. Outstanding installments required a sheet. |
| Repeated workflow checks | 7 Unit ORM checks, 17 guided Owner checks and 40 forward/reverse matching and permission checks passed again. Fixtures were disposable and rolled back. |
| Documentation | All four changed Mermaid files rendered. The editable [decision flow](proposals/2026-12-buyer-unit-intake/unit_matching.mmd) keeps commercial matching separate from the private document check. |

**A defect caught only on the real site:** Frappe v16 used the first Select option when no finishing was provided. This recorded Core & Shell on a confirmed empty parcel and masked missing answers elsewhere. The app now supplies an empty first option. The same insert test confirms blank finishing on empty land and a validation failure on new unconfirmed land. No stored finishing was rewritten.

Staging still needs a browser check with your roles, local translations, storage provider, saved views and actual mobile screens. Check custom land masters and re-evaluate future-delivery packets for Building Design. Do not assume old parcels are empty. A packet can change on delivery day, so a future website integration should request live readiness rather than cache an earlier approval. No live Cloud release or publishing endpoint is part of this change.

## What was verified on 10 December 2026

| Check | Result | What the check establishes |
|---|---|---|
| Backend suite | 232 tests passed | Buyer alternatives, budgets, Owner actions, scoped private attachments, pricing, readiness, permission rules, matching, layouts and historical contracts. These tests use Frappe doubles, not a database. |
| Portal suite | 182 tests passed in 14 files | Criteria order, linked alternatives, unsaved multi-select, suggestion review, Unit intake, action serialization and existing portal controls. |
| Portal ESLint and build | 0 errors, 3 existing component warnings; production build passed, 2,664 modules transformed | Final assets and `crm.html` built with Yarn in a bench-shaped checkout. The lockfile now includes the existing phone library dependency; no wholesale dependency update. |
| Schema and install | Both apps installed on a second empty site with no manual field creation, SQL or temporary source patch. Two migrations passed. | Python 3.14.10, Frappe 16.65.0, MariaDB 11.8.10, Redis 7.0.15. A separate real-site metadata check covered 24 DocTypes plus Link/layout references, with no errors. |
| Unit ORM | 7 checks passed | Real insert/save behavior, standalone identity, unpriced draft, stored financial figures, duplicate identity and immutable Owner. |
| Owner action cycle | 17 real-site checks passed | Fresh and already-planned Add Property, idempotent retry, actual Frappe Event, missing-price collection, positive Gross sale calculation, Rent intent/monthly price, private File binding and approval. Ownership evidence, ID and agreement used separate valid PDFs. |
| Forward and reverse matching | 40 real-site checks passed | Matching methods were called through Frappe's request handler with disposable records. Internal worker functions were exercised directly. Results agreed on score/reasons; inaccessible, unpriced and stale Units were excluded. Repeat processing produced one pair, with no new Interest, action or Buyer counter. Checked Administrator, Sales User, restricted User and Guest contexts. All test fixtures were rolled back. |
| Portal route and assets | Login and authenticated `/crm` returned HTTP 200 | The page contained the Vue app mount and its two compiled entry scripts existed. Unauthenticated `/crm` returned 403. This was a route smoke test, not a browser click-through of every form. |
| Source and docs | Python compile, Frappe's `orjson` parser and `git diff --check` passed | Eleven changed Mermaid sources rendered. The diagrams remain editable in Git. |

The production build reports an existing Workbox/`brace-expansion` warning and only one precache entry. The online portal builds; offline/PWA caching was not certified. The disposable site did not reproduce production worker concurrency, storage-provider behavior or a full upgrade against a copy of your live data.

## Why the 10 December real-site tests mattered

- On a clean v16 install, `Email Template.reference_doctype` already exists in core. The CRM installer used to create it whenever `enabled` was missing, causing a duplicate-field failure. [`crm/install.py`](https://github.com/Cloudy-Z/crm-Real-State/blob/develop/crm/install.py) now checks both fields individually. No core field or site data is deleted.
- Creating a Unit refreshed counters and saved a second copy of the same Owner Lead before the guided action finished. Frappe then rejected the outer save as stale. The [Owner service](../real_estate_crm_customs/owner_workflow.py) now refreshes counters without rolling up the Lead until the action completes. Both the standalone intake button and a planned Add Property action use the same transaction.
- The old rent validator assigned values as if a Frappe Document were a Python dictionary. A positive monthly rent failed only on a real save. The [Unit controller](../real_estate_crm_customs/real_estate_crm_customs/doctype/real_estate_unit/real_estate_unit.py) now uses `Document.set`. The old Resale-only restriction on the sale input `paid` was also removed; renting itself remains Resale-only.
- Forward matching passed a projected database row without a DocType into a permission check. Administrator bypassed it; a Sales User saw `DocType None not found`. The [forward inventory selector](../real_estate_crm_customs/api.py) now checks the actual Unit document. The same Sales User returned the expected Unit, and a user restricted from that Unit still could not see it.

## Rollout and first checks on your site

1. Back up the site. On a staging copy, update the custom app (`main`) and CRM fork (`develop`) to the corresponding December revisions. Migrate with the backend changes before serving the new portal assets. On a **new** site, install the `crm` dependency before `real_estate_crm_customs`. No manual SQL or clearing Lead records is required.
2. Rebuild CRM assets, restart the normal workers and scheduler, and hard-refresh `/crm`. Check that the `long` queue runs and the five-minute matching repair task is enabled. Confirm the site's currency for budget comparisons.
3. As a **sales agent**, qualify an Owner, add an unpriced Unit, and verify **Collect Owner Price** appears. Set Gross Over and paid maintenance; compare the saved total with the [pricing example](proposals/2026-12-buyer-unit-intake/README.md). Check the Owner, legal evidence, verification dates and **Ready for inventory**. Missing marketing assets alone should only leave the private sales packet incomplete.
4. As a Buyer agent, create a Requested Interest with two alternatives. Add a commercially ready Unit matching only one branch. Verify exactly one internal suggestion and no offer. Review it from the guided action, then remove availability or access before submitting and verify that the stale selection is rejected. Repeat as an agent with restricted Unit permissions.
5. Review representative **older** Units and unresolved migration logs before relying on inventory counts. Closed deals, old prices, old SKUs and earlier evidence were not rewritten or approved by migration. Use the Owner workflow to renew or rebind older legal evidence. Confirm financial inputs and room counts for older active inventory rather than assuming a zero or an old gross total is a verified quote.

Use the [full acceptance checklist](proposals/2026-12-buyer-unit-intake/acceptance.md) for staging sign-off. The [Smart Match guide](SMART_MATCH.md) links the exact services, UI components and tests used by the feature.
