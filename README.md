# TEKRON NEXUS

**Find the Opportunity. Make the Connection. Close the Deal.**

Private Tekron global deal-intelligence workspace. This first MVP provides a persistent SQLite pipeline, opportunity scoring, contact records, outreach drafts, and a browser dashboard.

## Run locally

```bash
python -m venv .venv
# Windows: .venv\\Scripts\\activate
# macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000. API docs: http://127.0.0.1:8000/docs. Health: /health.

## Current capabilities

- Create, search, score, and track opportunities.
- Track buyer/contact details against an opportunity.
- Prepare email outreach drafts; this version does not send them.
- Persist data in SQLite (set NEXUS_DB to change the database path).
- Distinguish `verified` from `unverified` source records.

## Safety and data integrity

An opportunity is not a buyer commitment; an estimated procurement value is not Tekron revenue. Do not mark a source verified until the original source and material details have been checked. Contact data should be collected from lawful public/business sources. Outreach remains draft-only until sender identity, consent/compliance rules, and rate limits are configured. No contracts, signatures, purchases, or transfers are performed by this MVP.

## Roadmap

1. Add public procurement-source connectors (TED and SAM.gov) with provenance and deduplication.
2. Add background ingestion jobs and persistent scheduling.
3. Add organization/contact research with source citations.
4. Add configurable email-provider integration and approval gates.
5. Add cloud deployment with managed PostgreSQL and worker processes.

No paid API key is required for the current MVP. Live procurement connectors and cloud hosting are not yet configured.
