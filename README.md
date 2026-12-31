# CRM Real Estate Customs

**Manager setup:** [Configure popup fields by Unit Type](docs/CRM_CONTROL_PANEL.md) for Unit, Owner Add Property, Buyer Interest and Smart Match. Includes runtime presentation widgets, website-document rules, inheritance and rollback. See [progressive forms and listing](docs/PROGRESSIVE_FORMS_AND_LISTING.md) and the [editable request/website flow](docs/diagrams/request_and_website.mmd) for the current working-tree contract.

A Frappe custom app that turns **Frappe CRM** into a CRM for a real-estate brokerage and for developer (primary) sales. It runs on **Frappe Framework v16** and **Frappe Cloud**, alongside the CRM fork [`Cloudy-Z/crm-Real-State`](https://github.com/Cloudy-Z/crm-Real-State) (branch `develop`), which provides the `/crm` portal UI.

This app owns the data model, business rules, workflow engine, Smart Match, migrations, Desk scripts and portal layouts. The CRM fork owns the Vue screens.

## Documentation

| Document | For |
|---|---|
| [docs/TECHNICAL_GUIDE.md](docs/TECHNICAL_GUIDE.md) | Full technical guide for people: architecture, data model, Buyer workflow, Interest lifecycle, closing, Smart Match, Compounds and Phases, Sale/Rent, APIs, migrations, testing, deployment, troubleshooting. |
| [AGENTS.md](AGENTS.md) | Rulebook and knowledge base for AI coding agents: invariants, file map, how to make changes safely, verification commands, incident lessons. |
| [docs/diagrams/](docs/diagrams/) | Editable Mermaid sources for every diagram. |
| [docs/proposals/owner_unit_workflow/](docs/proposals/owner_unit_workflow/seller_unit_workflow_design.md) | Implemented Owner Lead/Unit listing workflow contract and editable Mermaid diagrams. |
| [December Buyer and Unit contract](docs/proposals/2026-12-buyer-unit-intake/README.md) | Implemented working-tree rules: linked alternatives, three-column adaptive Unit forms, optional prices and separate inventory and website-document checks. Includes editable Mermaid and an [acceptance checklist](docs/proposals/2026-12-buyer-unit-intake/acceptance.md). |
| [Smart Match](docs/SMART_MATCH.md) | Forward matching, reverse suggestions and guided review. |
| [Progressive forms and listing](docs/PROGRESSIVE_FORMS_AND_LISTING.md) | Current runtime widgets, shared Listing Documents, website opt-in, privacy and repeat checks; [editable request/website flow](docs/diagrams/request_and_website.mmd). |
| [Release validation](docs/RELEASE_VALIDATION.md) | Actual December commands/results, site acceptance and deployment status. |
| [tools/compound_import/](tools/compound_import/IMPORT_GUIDE.md) | Converter and verifier for importing Destinations, Developers, Amenities, Compounds and Phases from a spreadsheet. |
| [IMPLEMENTATION_NOTES.md](IMPLEMENTATION_NOTES.md) | Early implementation notes (historical; the technical guide is current). |

## What it adds

- **Buyer and Owner Leads.** `party_type` on CRM Lead is the only role field.
- **Guided Buyer action cycle.** Call or WhatsApp first, then qualification, requirements, Smart Match, offers, meetings, showings and closing. Buyer actions use one popup and atomic submit; Next Action is required only when the workflow needs a successor.
- **Independent Interests.** Each requirement or offered Unit is its own `Lead Interest`, with its own status, history and lock. The Lead status is a read-only summary of its Interests.
- **Signed-contract closing.** Closing reserves the Unit. Contract Signed (reference and signed date required, private file optional) marks the Interest Closed Won and the Unit Sold or Rented.
- **Inventory masters.** Units, Compounds (with Phases), Developers, Destinations, Unit Categories, Unit Types and Amenities, each with portal list and form pages and import support.
- **Smart Match and internal suggestions.** Linked type/place alternatives, explicit beds/Nanny, domestic scope and verified International Real Estate country share forward/reverse policy. Suggestions require agent review; they never send offers automatically.
- **Sale and Rent.** Units are listed For Sale, For Rent or both. Buyer Interests are Buy or Rent.
- **Guided Owner listing workflow.** Initial qualification, full Unit intake, Owner-vs-agent pricing, private ownership/ID/agreement evidence, Listed gate and a three-month availability verification.
- **December intake.** Unit-only Fast Selling, Buyer-only Investor, locked Owner/source intake, standalone-eligible types and optional price on either path. Missing Owner Price uses Collect Owner Price.
- **Progressive forms.** Classification → location → property details → pricing and documents, with manager-configured cards, pills, segmented choices and searchable grids. The server retains identity, validation and workflow authority.
- **Commercial and website readiness.** Internal matching does not require marketing documents. The shared Listing Documents checklist uses published rules: by default Layout except confirmed empty land, Payment Sheet when outstanding, Unit Pictures after confirmed handover, and Building Design while handover is pending. Calendar handover is a manager opt-in.
- **Website eligibility only.** List on Website defaults off. Opt-in requires current commercial/Owner approval and required documents; invalid existing opt-ins are paused on save or repeat checks. Files remain private. No public website connector, catalogue, feed or attachment-export API is included.
- **Owner listing insights.** A Unit tracks changes/views and shows distinct active and total linked-Buyer counts in the portal.

## Requirements

- Frappe Framework v16 (package metadata allows `>=15,<17`; v16 is the release target; current verification is recorded separately).
- Frappe CRM fork `Cloudy-Z/crm-Real-State`, installed **before** this app.
- Python 3.10 or later, and the Python dependency `phonenumbers` (declared in `pyproject.toml`).

## Install

```bash
bench get-app https://github.com/Cloudy-Z/crm-Real-State.git --branch develop
bench get-app https://github.com/Cloudy-Z/crm-Real-State-Customs.git --branch main
bench --site your-site install-app crm
bench --site your-site install-app real_estate_crm_customs
bench --site your-site migrate
bench build --app crm
bench --site your-site clear-cache
```

All setup (custom fields, statuses, property setters, client scripts, layouts, views, default master data) runs automatically in `after_install` and `after_migrate`. Do not run setup functions by hand, and do not fix data with manual SQL. Every fix belongs in a patch or in the migrate hooks, so fresh and upgraded sites behave the same.

## Deploy on Frappe Cloud

1. Deploy this app first and wait for the migrate to finish.
2. Deploy the CRM fork second, so the portal assets are rebuilt.
3. Hard refresh the browser (Ctrl+Shift+R) or clear the service worker.

## Test

```bash
# backend (pure Python, no bench needed)
PYTHONPATH=tests python3 -m unittest discover -s tests -p 'test_*.py'

# frontend (in the CRM fork)
cd frontend && yarn install --frozen-lockfile && yarn test:run && yarn build
```
