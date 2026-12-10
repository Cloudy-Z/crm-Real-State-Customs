# December acceptance checklist — not run against an implementation

Use this after implementing the [December design](README.md). Run it on a clean v16 site and on a copy of a site upgraded from the October release. Use an ordinary sales agent as well as a manager. Record branch SHAs, site version, user role and observed result for each case. A successful docs check does not count as a product test.

## Buyer and Interest

- [ ] Add Investor to a Buyer. It is filterable, survives refresh and changes neither role nor status. Test Fast Selling on the approved record; do not introduce a Seller role.
- [ ] Start an Interested call. Enter preferences before choosing Next Action. No picker button submits the form. Submit once; a retry does not duplicate the Interest or Event.
- [ ] Select Buy, then Rent. Rent shows monthly rent budget and selects rent-compatible inventory; purchase budgets do not survive as rental criteria. Switch back and verify that foreign-currency or missing facts are not described as affordable.
- [ ] In the requirement block check this order: Unit Category, Inventory Type, Unit Type, Destination, Developer, Compound, Finishing Status, Delivery Date, No. of Beds, Nanny. No duplicate Brokerage Request section. With no suitable Units the agent can still save a request. Historical Brokerage and Outsource rows remain readable.
- [ ] Choose two Unit Categories with different types. Remove one category; only its incompatible types disappear. A stale response from the prior selection must not restore them. A crafted invalid category/type pair fails server validation.
- [ ] Choose two Destinations with different developers and Compounds, including a Developer present in both. Only valid combinations appear. Removing one destination keeps valid choices in the other. Selecting a Compound lifts the correct parents; a Phase cannot accidentally match a sibling Phase.
- [ ] Save a requirement with several valid places and types. Reopen it and Smart Match: the same choices remain, and a Unit earns credit once per criterion, not once per selected option. A Unit outside an explicit allowed location does not become an automatic suggestion.
- [ ] Test minimum bedrooms and required Nanny, then leave each unspecified. Unknown is not zero or false. Non-property International requests require their existing information but never generate Unit suggestions. Test an International real-estate request with correct, different and missing country.

## Unit, Owner and price

- [ ] Save one compound-bound Unit with a Compound or Phase. Its Developer and Destination match the project's values. Omitting the required Compound, supplying conflicting links or trying to select a Buyer as Owner fails in the UI and via the API.
- [ ] Save an approved standalone type in a Destination with neither Developer nor Compound. No dummy master is created. Two simultaneous imports get different SKUs; later changing a link does not rename a Unit. Test same Unit Number across two Destinations and duplicate number within the agreed scope.
- [ ] Verify Floor and Floors separately, all five area fields with their unit of measure, Baths, Driver, Storage and Parking. Availability is visible on the general Unit form but is not a manual substitute for a workflow action.
- [ ] Create an Owner Price Unit without a figure. It saves and produces one price follow-up, not a documents approval. Complete that action and verify that a second save or retry creates no duplicate. Agent Pricing still requires proposal and Owner decision. Repeat for sale only, rent only and dual purpose.
- [ ] From Owner Add Property, the Owner comes from the current Lead and cannot be switched. Try another Owner through Desk, API, bulk edit and Data Import on an already owned Unit: reject reassignment. No hidden Listing Purpose or Status input may override the trusted context.
- [ ] Confirm Listing Purpose is absent from portal and Desk forms, cards, quick entry, columns, filter menus and existing saved views. Historical rent-only and dual-purpose Units keep their values, offers and closing outcomes. Owner intake omits Availability; the general Unit form retains it.
- [ ] Blank price displays as unknown, not free. Test zero, negative amounts, unrelated unpriced edits, sale-only, rent-only and gross-over calculations. A supplied invalid amount is rejected; a historical priced Unit is not repriced by a status-only save.

## Internal listing, website publication and evidence

- [ ] Saving a Unit does not publish it. Owner listing still requires the appropriate price, private ownership proof, private ID and signed private listing agreement. Lack of a website photo alone must not block an otherwise eligible internal Owner listing.
- [ ] Off-plan, confirmed no installments: a floor plan is required; photos and payment sheet are not. With installments outstanding, removing the sheet blocks publication even with a plan. Unknown installment state is not treated as fully paid.
- [ ] Ready today or already ready: require at least one approved photo in addition to the floor plan and any required payment sheet. Test a Unit whose delivery date passes overnight without a form save.
- [ ] A general Compound master plan is not a Unit layout. A broken attachment, an attachment belonging to a different Unit, a private legal file used as a photo, or a filename without an accessible authorized File does not satisfy publication.
- [ ] Verify Guest can see only allowed listing fields and approved public derivatives. No raw payment sheet, Owner personal details/ID, title, contract or private file URL appears in page content or responses. Test an unpublished Unit by opening its previous URL directly.
- [ ] Withdraw, reserve or sell a published Unit; remove a required file; expire the internal listing grace period. Verify each makes the listing unavailable, including cached responses at the website destination. Failed publication must not erase the CRM Unit.

## Automatic suggestions and release checks

- [ ] Create a qualifying Buyer request first, then add a matching Unit from the portal, Desk, API and import. Once eligible, each produces exactly one actionable suggestion per compatible request. A saved but unpriced Unit becomes a candidate after the missing price and approvals are recorded.
- [ ] A repeated job, two workers or a replay after a partial failure still creates one pair. A rolled-back Unit insert produces no suggestion. Import more records than one picker page; confirm later eligible requests are considered.
- [ ] No suggestions for inactive or terminal requirements, a non-interested Buyer, mismatched Buy/Rent or country, reserved Units, expired listings, or Units already linked to that Buyer for the same deal. An agent without access cannot see a row, a badge count or a Buyer name through the Unit.
- [ ] A suggestion alone changes no Interest or Lead status, counters, events or offers. Choosing it in the guided action rechecks access and availability; a Unit reserved by someone else after the suggestion is rejected. Dismissing it does not mark the Buyer Not Interested.
- [ ] Install app-owned metadata and migrate twice. Existing SKUs, single-value criteria, legacy request labels, `*_set` flags, saved view preferences, signed contracts and per-Unit rental purpose survive. Incomplete historical records are reported without blocking migrate.
- [ ] Run backend policy/schema tests, portal unit tests, lint and build. Then run the V16 staging cases above with workers and the daily jobs enabled. Deploy the backend and migrate before rolling out the portal; record actual results in both agent guides and the technical guide.
