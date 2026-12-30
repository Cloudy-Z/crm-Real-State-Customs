# December release acceptance checklist

> **Enhanced pre-release:** See the [paired-branch guide and acceptance checklist](../../ENHANCED_PRE_RELEASE.md) for current workflows and upgrade precautions. Earlier release notes are historical.

Run these cases against the [current December contract](README.md), on a fresh v16 site and an upgraded October-site copy. Record backend/portal SHAs, site version, role, expected result and observed result in [release validation](../../RELEASE_VALIDATION.md). Unchecked cases are required acceptance work, not successful test claims. Use an ordinary agent, a manager and permission-restricted users.

## Control Panel and shared forms

- [ ] As Sales Manager open Settings → Customization → Real Estate Control Panel and the saved Unit Type shortcut. Confirm both open the same editor and the shortcut preselects the type. Check a Sales User cannot preview, publish or restore rules.
- [ ] Preview Required Land Area with a new label and order. Verify other sessions still see the previous configuration until activation. On publish, reopen the popup and attempt a missing, zero and positive area through the portal, Desk and an import.
- [ ] Override only Owner to Optional. Check Resale and Owner stay locked, Availability stays absent and unpriced intake schedules collection. Confirm an ordinary Unit cannot use an Owner override via a request flag.
- [ ] Make Buyer beds Required on Apartment and Hidden on Residential Land. Check mixed types, a broad category, Rent and Both. Verify search works before final submission, hidden drafts are not submitted and saved filters survive an edit. Confirm Next Action does not block earlier fields.
- [ ] Change type rapidly during loading. Simulate a failed lookup, retry, check stale responses, and reopen a historical record with values now hidden. Test mobile widths and a manager-modified layout with a missing column.
- [ ] Review a copy to a second type. Test a stale revision from another manager, restore the prior snapshot and repeat migration twice with a changed list and layout. Check API denial for unknown fields, invalid labels and direct settings writes.

## Buyer criteria and guided actions

- [ ] Investor is Buyer-only; Fast Selling is Unit-only. Neither changes role, status, priority or score. No Seller role or Owner Fast Selling input appears. Check the Owner count with one flagged Unit and one unflagged Unit, then remove read access to the flagged Unit.
- [ ] Enter criteria before Next Action. Picker, chip removal, suggestions and upload buttons never submit the parent form. Final submit remains atomic; retries create no duplicate Interests/Events.
- [ ] Verify Category Buy/Rent, then Unit Category, Inventory Type, Unit Type, Destination, Developer, Compound, Finishing Status, Delivery Date, No. of Beds and Nanny. No duplicate Brokerage section or competing Lead Data criteria. Save an unmet request and read historical Brokerage/Outsource rows.
- [ ] Rent maps to Resale/monthly budget, not purchase budgets. Both excludes International. Unknown financing and different currencies earn no affordability credit.
- [ ] Add/remove multiple type/category and destination/developer/Compound alternatives without losing siblings. A Compound resolves its actual parents. Stale lookup responses cannot restore removed choices; invalid/inaccessible relations fail server checks.
- [ ] Discovery, Requested edit and picker reopen the same choices. Specific child replacement and explicit keep-broad work. Empty arrays clear; omission preserves. Scalar fallback never chooses an arbitrary branch and no Cartesian product forms. Separate requests express type/location pairing restrictions.
- [ ] Parent Compound includes Phases; one Phase excludes siblings. Units outside all explicit choices fail forward/reverse matching and final binding. Each score dimension counts once.
- [ ] Test blank/zero/minimum beds and Any/Required Nanny. Unknown does not meet explicit beds/Nanny. International Real Estate needs exact verified Destination Country; missing/wrong country and other subtypes never match Units.

## Unit identity and intake context

- [ ] Compound/Phase Units use canonical geography. Missing required Compound, conflicting parents, inactive type and Buyer-as-Owner fail through portal, Desk, API and import.
- [ ] Eligible standalone types save with Destination and no Developer/Compound. Verify configured land, gas station and school identities. Removing Compound clears stale projections and requires explicit standalone geography; no dummy master is made.
- [ ] Concurrent creates/imports get distinct SKUs. Standalone uses STND. Duplicate Unit Number in project or standalone Destination fails, while another scope can reuse it. Issued SKUs cannot be edited or renamed after criteria changes.
- [ ] Compare Unit Data Fields, Quick Entry, Desk and Add Property to the [three columns](README.md#physical-unit-and-standalone-identity). Contract number ends the first column. On narrow screens check that no fields are lost.
- [ ] Switch quickly from Apartment to Residential Land and back. Ignore late lookups and hidden draft values. Keep existing linked land and stored SKUs intact. Non-room types must not demand bed or bath confirmation.
- [ ] Save explicitly confirmed land without finishing. Reject attempts to confirm a school or a Unit with building details. Unconfirmed land still needs finishing. Confirm a positive land area before using the Unit in matching.
- [ ] Verify Floor versus Number of Floors, five areas/Area Unit, Baths, Driver, Storage, Parking, Fast Selling and room applicability/confirmation. Unknown counts can save but applicable unconfirmed counts prevent commercial readiness.
- [ ] Owner intake locks current Owner/Resale source and omits Availability; crafted Owner/source/status fails. General form shows workflow-controlled Availability. Desk/API/bulk edit/import cannot change or clear an assigned Owner; first assignment remains validated.
- [ ] Listing Purpose is absent from forms, quick entry, lists, cards, picker/filter menus and affected saved views. Stored rental/dual-purpose values, offers and closing outcomes survive. Later Owner intent changes do not rewrite existing Units.

- [ ] Add Property from its direct entry and from an existing open Add Property action uses the same atomic path, requires Interested Owner qualification and creates one intake/successor. Another open Lead action blocks creation; retries remain idempotent.

## Initial prices and formulas

- [ ] Unpriced Owner Price saves through guided intake, Desk, API and import as Pricing Requested with one Price Decision — Collect Owner Price successor. It is not Agent Pricing/Documents Pending. Retry creates no duplicate action/Event.
- [ ] Collect Owner Price offers Owner Set Price, Re-price and Declined, not Accepted without a proposal. Applicable figures are required for Documents Pending. Re-price switches to Agent Pricing. Repeat sale, rent and dual-purpose cases.
- [ ] Agent Pricing can start with/without an indicative figure but still needs proposal/basis and Owner decision. Proposal alone is not live approval. Priced Owner Price routes directly to Documents Collection.
- [ ] Blank sale inputs remain unknown, not free. Reject malformed, negative and non-finite figures. Test zero, positive monthly/daily rent, sale-only and dual-purpose rules.
- [ ] Paid 1,000,000 + Remaining 2,000,000 + Net Over 200,000 yields Original 3,000,000, tax 25,000, commission 80,000, Gross Over 305,000, Down 1,305,000 and Total Selling Price 3,305,000. Gross input 305,000 reconciles to the same values.
- [ ] Include Paid Maintenance 50,000: Down is 1,355,000 and Total Selling Price 3,355,000. Remaining Maintenance never increases either. Test Gross rounding residuals, old over_is_gross compatibility and too-small Gross Over rejection.
- [ ] Status-only saves/migration preserve totals. Direct output edits fail. Sold/Rented financial history and signed contract evidence remain immutable.

## Approval, commercial readiness and private packet

- [ ] Owner Listed requires applicable prices, private proof/ID and signed private agreement. Missing packet media alone does not block internal listing/readiness. Save and Owner approval alone are not commercial clearance.
- [ ] Readiness requires Available, complete structure/type/geography, positive area/transaction price, confirmed applicable rooms and live Owner gate. Primary/historical Units also pass it. Blank Owner lifecycle, expired agreement/evidence and overdue verification fail new matching/binding.
- [ ] Check ready/missing separately from packet_ready/packet_missing. Unknown installments and missing layout/sheet/photo/design may leave an otherwise complete Unit commercially ready and forward/reverse-matchable.
- [ ] Remove Layout from a standard Unit, unconfirmed land and confirmed empty land. Only the last qualifies without it. A school or station cannot bypass the rule. Check Unknown, None and Outstanding, including positive Remaining without a sheet.
- [ ] Future delivery needs a private Building Design, including on empty land. Cross the delivery date without saving: a design alone must no longer suffice, and a real Unit photo must qualify. Missing dates must not guess a media type. Check private field binding, wrong-Unit and legal-file reuse.
- [ ] Accept only distinct private Unit/field-specific Files with valid content/type. Reject corrupt/mislabeled content, duplicate URL rows, another Unit/field, public/remote URLs, legal aliases and generic Compound plans. Current-user staged uploads are claimed once under lock, including concurrent attempts.
- [ ] Legal proof/ID/agreement remain private and correctly Unit-bound. Readiness returns reasons only. No Guest endpoint, public website/feed, derivatives, publish state/action or raw private URL is introduced.

- [ ] Availability Verification Still Available rejects expired, missing or wrongly bound legal evidence. Review Documents returns the Unit to Documents Pending with one Listing Documents successor; rebind/renew evidence there, then approve and regain readiness. Optional packet files remain separate.

## Reverse suggestions and release operations

- [ ] Create open Interested Buyer request, then eligible inventory from portal, Desk, API and import. After commit one pair appears for a numeric Good-or-better score (65) with scored reasons. Unpriced/unapproved Units wait for commercial readiness; missing packet does not suppress them.
- [ ] Replays/concurrent workers keep one pair. Rollback creates no actionable work. More than a page of requests uses durable cursors; interrupted jobs resume without skipped later requests.
- [ ] Install/migrate initializes indexes/boundary without matching old stock or messaging. Five-minute repair silently baselines untouched history; meaningful changes activate it. Views/counters alone do not activate old Units.
- [ ] Request edits/fulfillment/cancellation/replacement/deletion, qualification changes, Unit changes and expiry invalidate stale pairs. Repair covers lost jobs/direct updates without modified timestamps. Reads recheck eligibility.
- [ ] Exclude incompatible deal/origin/country, unmet hard choices/beds/Nanny, unscored/below-Good pairs, daily-only rent and already-linked Buyer/deal Units. Users without both-side/related-Owner access see no suggestion row, name or count.
- [ ] A suggestion changes no Interest/Lead status, counter, reservation, offer or Event. Review opens scoped Match Requested Unit; final submit rejects stale reservation/edited request before fulfillment. Manual route remains available. Dismissal affects only the suggestion.
- [ ] Fresh v16 CRM install adds only missing Email Template fields and leaves core reference_doctype untouched. Owner price/document actions that trigger nested Lead rollup complete without TimestampMismatch. Record real results centrally rather than inferring them from pure tests.
- [ ] Migrate twice; preserve SKUs, totals, purpose, legacy labels, presence flags, contracts and unrelated views. Log unresolved history without inventing geography, room confirmation, installments, evidence or approval.
- [ ] Run backend policy/schema tests, strict JSON parse, Python compile, portal unit tests, changed-file lint, build and diff checks. Record actual counts/results in release validation. Run real-site migrations, File permissions, workers, jobs and browser cases separately. Backend migrate precedes portal rollout/hard refresh.
