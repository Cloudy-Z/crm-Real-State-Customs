# Enhanced pre-release: Buyer, Owner and Unit workflows

**Paired branches:** `enhanced-pre-release` in [the custom app](https://github.com/Cloudy-Z/crm-Real-State-Customs/tree/enhanced-pre-release) and [the portal](https://github.com/Cloudy-Z/crm-Real-State/tree/enhanced-pre-release). This is a test release, not a production deployment. Use this guide for the current behavior if older examples differ. See [validation results](RELEASE_VALIDATION.md) and [editable workflow](diagrams/enhanced_buyer_owner.mmd).

## Before you test

Back up a test copy of the site with its private files. Install or migrate the custom app first, then build the CRM fork on the same bench. Refresh the portal. Do not combine a cached old offer dialog with this backend: a dispatch now needs a separate confirmation. The app installs the fields, status metadata, Desk controls and migration. No manual SQL or site-only patches are needed. Ensure the site has a currency before testing price comparisons.

**Upgrade review:** old signed contracts, offers and historical dates are not approval evidence for new transactions. Check owned Units that have missing evidence review, incomplete pricing or legacy Ready labels. Reopen their documents and verify them honestly. Unverified Units may stop appearing in matching. Existing restricted searches are not automatically broadened. Review their criteria and amend them intentionally. No public website, tenant-in-place sale or external WhatsApp delivery receipt is enabled.

## Buyer: one search, independent opportunities

1. Log qualification. No Answer keeps the retry path. A wrong or disconnected number calls for contact correction rather than forcing another call to the same number. An answered call resets the consecutive count, not the lifetime history.
2. Choose Buy or Rent. **Domestic Buy searches Primary and Resale together by default.** International stays separate. Set physical and location preferences, applicable budgets and the latest delivery month. A blank legacy Lead budget must not produce a zero ceiling; an explicit zero on a versioned Interest still counts.
3. Select several properties, or save a request if none fit. A saved request is locked while matching. To change its hard constraints, cancel or complete the open action and edit the request first. Confirm **Finish request** only when the search should actually end. Automatic suggestions remain candidates, not links or offers.
4. A Buyer can have an active Buy and a separate active Rent opportunity for the same property. Repeating an active selection for the same transaction must not duplicate it. The actual Unit determines Owner or Developer Meeting. Explore Meeting stays general. Rejecting one option preserves all others.
5. Prepare the WhatsApp message, open the chat and send it there. Return to CRM to confirm sending. A draft stays in progress; cancellation creates no sent count. Confirmation records the agent and time, not delivery or viewing. A repeated confirmation must not create a second communication.
6. Closing rechecks the exact Unit and transaction under lock. The reference and full **signed contract date** are mandatory, with an optional private upload. Cancellation restores the relevant prior work and releases the reservation. Signed contracts count separately from the most advanced active stage.

**Active Buyer priority:** Closing → Negotiating → Offer Sent → Matched → Requested. Only without live work does supported contract evidence yield Closed Won. Otherwise return to the stored New/Fresh origin. The [status diagram](diagrams/lead_status_rollup.mmd) shows this precedence. A cancellation is processed before mandatory creation checks. Buyer and Owner calendar projections follow the linked action; ambiguous legacy events are not guessed from similar subjects.

## Owner: one property, two possible transactions

Owner intent prefills **Available for** on guided intake. Activate Sale, Rent or both independently on an Owner-listed Resale Unit. The canonical `listing_purpose` still stores `For Sale`, `For Rent` or `For Sale or Rent`. The Owner and Resale source stay locked. Save an unpriced property first if necessary. Use Owner Price or Agent Pricing, then the guided decision and evidence steps.

| Example | Expected behavior under the default policy |
|---|---|
| Sale approved; rent missing | After shared verification, Buy can match. Rent stays pending. |
| Both prices approved; ID merely Received | Neither side is cleared. Verify the proper private files and agreement. |
| Rent approved; sale terms changed | Recheck sale terms without using the rent approval as sale approval. |
| Daily quote only | No invented monthly quote or implicit multiplication by 30. |
| First transaction reserved | No incompatible second reservation; suspend outdated Owner work and reconcile on release. |
| Lease ends | Manager returns the Unit; the Owner must reconfirm availability. Routine quarterly grace does not override this hold. |

An Owner with one signed sale and another active listing still has active work. Priority is Closing, Negotiating, Listed, Documents Pending, Pricing, then a recorded win or origin. Off Market is not Listed. Automatic availability checking remains quarterly. Receiving proof is not verification: check the receipt dates, ownership proof, ID and signed agreement, then confirm verification under the configured role.

## Delivery and handover

Enter `YYYY-MM` in imports and choose month/year in agent controls. June 2028 includes all June delivery days even where old records retain different days. July fails an Exact June deadline. Expected delivery and the Buyer deadline are not signature dates. The separate manager handover checkbox records the confirming user and defaults the audit date to today. Without confirmation, a forecast can become Due this month or Overdue. Prior automatic Ready labels are identified as **Legacy Ready (Unconfirmed)**. They are not automatic handover evidence. The private marketing packet needs Building Design until readiness and Unit Pictures afterwards; layout and outstanding payment rules are independent.

## Control Panel and implementation map

Use **Settings → Customization → Real Estate Control Panel → Market and listing rules**. Review before activating. Form and market policy share a revision and one previous snapshot. Stale writes fail; restore affects the entire shared configuration. The default policy is `buy_scope: Both`, `resale_rent: true`, `independent_pricing: true`, `handover_mode: Confirmed`, `evidence_review: Agent`. A manager may change the new purchase default, disable new rentals, require both approvals, opt into Calendar readiness, or restrict evidence review to managers. No setting bypasses permissions, contract proof or the physical reservation.

| Authority | Entry points |
|---|---|
| Policy publication | `form_policy.py`, `market_policy.py`, `Real Estate CRM Settings`, portal `RealEstateControlPanel.vue` |
| Criteria and matching | `api.py` requirement application, profile, selection and Smart Match; `requirement_policy.py`, `interest_form_policy.py`, `preference_policy.py`, `reverse_matching.py`; portal `BuyerRequirementCriteria.vue`, `UnitSelectionDialog.vue` |
| Actions and calendar | `submit_lead_action_bundle`, `complete_lead_action`, `confirm_lead_offer_sent`, `Lead Action Execution`, `LeadUnifiedActionDialog.vue`, `Lead.vue` |
| Availability and approval | `interest_workflow.py`, `owner_workflow.py`, `inventory_readiness.py`, Unit controller, portal `OwnerListingWorkflow.vue`, `unitIntake.js` and `Field.vue` |
| Expected delivery | `delivery_policy.py`, `patches/v16_0/delivery_months_and_handover.py`, derived indexed month fields, `Controls/MonthPicker.vue`, `utils/deliveryMonth.js` |

## Release checklist

- [ ] Fresh v16 install and repeated upgrade: preserve non-default settings, actual source, full historic dates, private attachments and signed contracts.
- [ ] Run a mixed-source purchase and two different transactions on one Resale Unit. Confirm filtering agrees between Smart, Exact, automatic candidates and final save.
- [ ] Save a partial dual listing, verify its packet separately and check eligibility in both directions. Try an invalid future signature, unrelated price and Received-only proof.
- [ ] Prepare and cancel an offer, then confirm once and retry. Reschedule and cancel a showing; check both calendars and the exact Unit row.
- [ ] Race two agents for one reservation. Check the losing submission is rejected, an old verification cannot override it and abandonment resumes appropriate tasks.
- [ ] Sign a rental, return it to market, verify the hold and reconfirm. Exercise revoked evidence and non-manager permissions.
- [ ] Check December → January, same-month deadlines, legacy Ready, missing date and manager handover. Test mobile month input, import/export and Desk after a hard refresh.
