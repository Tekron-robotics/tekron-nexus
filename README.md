# TEKRON NEXUS

**Find the Opportunity. Research the Market. Prepare the Next Move.**

TEKRON NEXUS is a Tekron-owned deal-intelligence and research workspace. It combines a persistent opportunity pipeline, a durable task queue, specialized research agents, downloadable task deliverables, and owner-managed customer workspaces.

## Run the private stack

1. Install Docker Engine and Docker Compose on a machine with persistent storage.
2. Copy `.env.example` to `.env`.
3. Generate a strong owner token with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and set `NEXUS_API_TOKEN`.
4. If you want text generation or deep research, optionally set `FREE_AI_API_KEY` (Free.ai; limited free daily pool), `NEXUS_LLM_API_KEY`, or `OPENROUTER_API_KEY`. With only `FREE_AI_API_KEY` set, the worker automatically uses Free.ai's OpenAI-compatible endpoint and `auto-coding`. Procurement and read-only browser research can run without a model-provider key.
5. Run:

```bash
docker compose up -d --build
```

6. Open `http://127.0.0.1:8000` and enter the owner token in the dashboard.

The API and worker share a persistent Docker volume containing the SQLite database, tenant databases, and task artifacts. The Docker image installs Chromium for the browser research agent.

For zero-upfront Docker operation and trusted-operator handoff, see [ZERO_COST_OPERATOR_RUNBOOK.md](ZERO_COST_OPERATOR_RUNBOOK.md). For no-hosting-cost unattended procurement refreshes using a six-hour Google Apps Script trigger and private Google Sheet, see [the Apps Script deployment guide](integrations/apps_script/SETUP.md). The Apps Script collector is a scheduled research workflow, not a continuously running API server.

For public HTTPS deployment, set `NEXUS_DOMAIN`, point DNS to a persistent cloud host, open ports 80/443, and run:

```bash
docker compose --profile public up -d --build
```

The optional Caddy profile obtains and renews HTTPS certificates. The repository does not provision a cloud host or domain.

## Current capabilities

### Opportunity and procurement pipeline
- Create, score, search, and track opportunities, buyers, contacts, and outreach drafts.
- Search the official TED Search API and SAM.gov opportunities API.
- Import available source records with provenance and duplicate protection.
- Keep source records marked unverified until a human checks the original notice.

### Agent task console
- Submit tasks, optionally hold them for owner approval, and view their status.
- Pause, resume, cancel, and download completed Markdown deliverables.
- Persist task events, worker leases, retries, heartbeats, and stale-lease recovery.
- Save generated outputs as files with SHA-256 metadata. A digest verifies file integrity, not factual accuracy.

### Available agent modes
- `text`: OpenAI-compatible text generation. Requires a configured model-provider key. Free.ai can be configured with `FREE_AI_API_KEY`; its free API tier is limited and is not an always-on compute service.
- `procurement_research`: read-only TED and SAM.gov notice research. TED works without a key; SAM.gov requires `SAM_API_KEY`.
- `web_research`: read-only public-web search and page extraction through Playwright Chromium. It can run without a model-provider key.
- `deep_research`: coordinates the browser researcher with a text synthesis agent. Requires a model-provider key and preserves the original source report in the artifact.

### Customer workspaces
- The owner can create, list, rotate, and revoke customer API tokens in the dashboard.
- Each active customer token is isolated to its own SQLite workspace.
- The worker scans the owner workspace and active customer workspaces.
- Customer API tokens are stored as hashes and shown only when created or rotated.

## Subscription billing (PayPal)

The repository includes an optional PayPal Subscriptions integration with a public plan page at `/billing`, owner setup at `POST /api/admin/billing/paypal/setup`, signed webhook verification at `/billing/webhook`, and customer workspace provisioning after PayPal confirms an active subscription. See `PAYMENTS_PAYPAL.md`. It is not live until PayPal credentials, a public HTTPS deployment, sandbox verification, and live-account activation are completed. PayPal transaction fees apply; no monthly gateway subscription is required.

## API overview

- `GET /health` — health check.
- `GET /api/sources` — source connector readiness.
- `POST /api/discovery/search?query=...` — search TED and SAM.gov.
- `POST /api/tasks` — create a task.
- `GET /api/tasks` and `GET /api/tasks/{task_id}` — inspect tasks and event history.
- `POST /api/tasks/{task_id}/approve`, `/pause`, `/resume`, `/cancel` — task controls.
- `GET /api/tasks/{task_id}/artifacts/{artifact_id}` — download a task deliverable.
- `POST /api/admin/tenants`, `GET /api/admin/tenants`, `POST /api/admin/tenants/{tenant_id}/rotate-token`, `DELETE /api/admin/tenants/{tenant_id}` — owner-only customer workspace administration.

All `/api/*` routes require a Bearer token. The owner token is configured through `NEXUS_API_TOKEN`; customer tokens are issued by the owner.

## Security and accuracy limits

- Browser research is read-only: JavaScript and downloads are disabled, only GET/HEAD requests are allowed, and private/internal network destinations are blocked as defense-in-depth.
- NEXUS does not currently log into websites, click controls, submit forms, send email, make purchases, sign contracts, or change external accounts.
- Email outreach is draft-only.
- Procurement records and browser sources are unverified leads. Verify eligibility, deadlines, buyer details, and values against the official source.
- Text synthesis is model-assisted and not independently fact-checked.
- Customer workspaces use API-key isolation, not email/password login, team roles, customer self-service signup, or password recovery.
- PayPal subscription checkout, signed webhook verification, subscription status handling, and customer workspace provisioning are implemented in the application. They remain inactive until Tekron configures PayPal Business REST credentials and deploys the app on a public HTTPS host, then completes sandbox and live-account verification. No monthly gateway subscription is required; PayPal transaction fees apply.
- No cloud host, domain, paid service, or payment account is provisioned by this repository.

## Configuration and operations

See [AGENT_WORKER.md](AGENT_WORKER.md) for agent modes and [DEPLOYMENT.md](DEPLOYMENT.md) for Docker, HTTPS, storage, backups, and customer workspace operations.

Keep `.env` private, use HTTPS for public access, restrict host firewall access, and back up the persistent `nexus_data` volume. Never commit provider keys or customer API tokens.

## Verification

GitHub Actions validates Python compilation, automated tests, and Docker Compose configuration. CI does not prove live API compatibility, fact-check model outputs, provision cloud hosting, or keep a service running. The application becomes always-on only after the Compose stack is deployed to a persistent host.
