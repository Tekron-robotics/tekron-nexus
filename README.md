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
- Search TED and SAM.gov together from the dashboard or `POST /api/discovery/search?query=...`; a failed source does not block results from the other source.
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


## Live procurement source connectors

The API now includes two source adapters and a combined discovery endpoint:

- **TED (EU):** public search of published procurement notices. Official documentation says the published-notice Search API is anonymous and uses `POST /v3/notices/search`.
- **SAM.gov (U.S. federal):** current opportunity search. The official public API requires a SAM.gov public API key and mandatory posted-date range parameters.

### Endpoints

- `GET /api/sources` — connector readiness and authentication requirements.
- `POST /api/discovery/search?query=...` — search TED and SAM.gov in parallel, import available results, and report per-source errors without discarding successful results.
- `POST /api/sources/ted/search?query=...` — search TED and import returned notices.
- `POST /api/sources/sam/search?keyword=...` — search SAM.gov and import returned notices.

Imported records are always marked `unverified` until a human or a future source-validation process checks the original notice. Duplicate source URLs are skipped. The SAM.gov adapter requires `SAM_API_KEY` in the server environment; never commit this key to Git.

Official API references:
- TED Search API: https://docs.ted.europa.eu/api/latest/search.html
- SAM.gov Get Opportunities Public API: https://open.gsa.gov/api/get-opportunities-public-api/

### Important current limitation

GitHub Actions CI is passing on the current main branch (Python compile check plus 8 automated tests covering scoring, API workflows, duplicate protection, draft-only outreach, and TED/SAM normalization). Live API response compatibility and live ingestion have not yet been verified. The combined discovery workflow is covered by automated tests, including partial-source failure handling. Do not treat imported results as validated bid opportunities until the original notice, eligibility, deadlines, and buyer details are checked.


## Deployment and launch readiness

This repository is still a development MVP, not a publicly deployed production service. Do not expose it to the public internet yet: authentication, production database migrations/backups, rate limiting, audit logging, and live-source validation must be completed first. GitHub Actions currently validates code only; it does not keep the API running or retain its SQLite database. SAM.gov requires the free `SAM_API_KEY` to be configured as a server-side environment secret. Email outreach remains draft-only.


## Durable task engine (Phase 1 foundation)

The first durable task lifecycle is now implemented:
- `POST /api/tasks` — submit an idempotent task.
- `GET /api/tasks` — list tasks (optional `status` and `limit`).
- `GET /api/tasks/{task_id}` — task plus event history.
- `POST /api/tasks/{task_id}/approve` — release an approval-held task.
- `POST /api/tasks/{task_id}/cancel` — cancel a non-terminal task.

The SQLite task store includes event history, worker leases, heartbeats, bounded retry state, and evidence-required completion primitives in `app/task_engine.py`. The worker/agent execution process is not yet deployed; these APIs currently accept and track tasks but do not by themselves execute general Manus-like assignments.

**Security warning:** the existing MVP API, including these new task endpoints, does not yet enforce user authentication or authorization. Keep it private and do not expose it to the public internet. The `approved_by` field is an audit label, not proof of identity, until authentication and role-based authorization are implemented.

CI now covers the task lifecycle and API approval flow in addition to the existing opportunity pipeline.


## Run the private API and worker together

For a single-host deployment, see [DEPLOYMENT.md](DEPLOYMENT.md) and use the included `docker-compose.yml`. The API and worker share the same persistent database volume. Copy `.env.example` to `.env`, add a strong `NEXUS_API_TOKEN` and a supported model-provider key, then run `docker compose up -d --build`. Keep the API bound to localhost behind an HTTPS reverse proxy. This is an operator deployment package; no cloud host is provisioned by this repository.
