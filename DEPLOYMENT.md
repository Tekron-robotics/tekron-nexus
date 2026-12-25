# TEKRON NEXUS deployment checklist

## Current state
The GitHub-hosted discovery worker is live and refreshes the TED snapshot every six hours. The FastAPI dashboard/API is packaged in this repository but is not yet deployed to a public host. Gmail is accessible in the signed-in Google session; the Gmail draft bridge source is included, but it is not deployed/authorized yet.

## Container deployment requirements
Build with the repository Dockerfile. Configure:
- `NEXUS_API_TOKEN` — a randomly generated secret of at least 32 characters. Keep it only in the host secret manager; never commit it. All `/api/*` routes fail closed without it and require `Authorization: Bearer <token>`. The dashboard asks for the token and keeps it in the current browser tab's session storage.
- `NEXUS_IMPORT_SNAPSHOT=1`
- `NEXUS_DB=/data/nexus.db`
- `NEXUS_GMAIL_WEBAPP_URL` after deploying the Apps Script bridge
- `NEXUS_GMAIL_WEBHOOK_TOKEN` as a secret, never a committed file

Mount a persistent writable volume at `/data`. Without a persistent volume, contacts, outreach drafts, and status changes can be lost when the host restarts or replaces the container. Do not deploy with a public unauthenticated API.

## Launch blockers
Before opening the dashboard beyond a private test:
1. Configure a strong `NEXUS_API_TOKEN` in the host secret manager. This is single-owner bearer-token protection, not customer login or multi-tenant authorization.
2. Implement per-customer accounts, tenant isolation, role-based permissions, and billing before any commercial multi-user launch.
3. Select a host with a persistent volume/database and HTTPS.
4. Deploy the container and verify `/health` and authenticated API access.
5. Deploy and authorize the Gmail draft-only Apps Script bridge; set its URL and shared secret in the host's secret manager.
6. Run a live smoke test that creates one test opportunity and one Gmail draft addressed to the owner's own address. Do not send it.
7. Configure backups, audit logging, and rate limits.

## Zero-upfront constraint
Do not select a paid plan, attach a payment method, or enable a billable service without the owner's explicit approval. GitHub Actions continues to run the scheduled public-source collector without requiring a continuously running laptop.


## Task engine status (2026-12-25)
The task engine supports task submission/list/detail, approval hold/release, pause/resume, cancellation, event history, worker lease/heartbeat, stale-lease recovery, bounded retries, artifact metadata, and evidence-required completion primitives. A general-purpose worker/agent runtime is not yet deployed. The task API is protected by the single-owner bearer token when configured; the approval name field is not an identity check. Do not expose these endpoints publicly to customers until per-user authentication, authorization, tenant isolation, rate limiting, and audit controls are implemented.

## Single-host API + worker deployment

The repository now includes `docker-compose.yml` with two services:
- `api`: FastAPI dashboard and API.
- `worker`: independent text-only task worker.

Both containers mount the same named persistent volume at `/data`, use `/data/nexus.db`, and share `/data/artifacts` for generated Markdown deliverables. This is required for the API to see worker task results and for artifact downloads to survive container restarts. The API port is bound to `127.0.0.1:8000` only; do not change it to a public bind without an HTTPS reverse proxy and firewall.

### Operator setup

1. Install Docker Engine and the Docker Compose plugin on a cloud host or local test machine.
2. Copy `.env.example` to `.env`.
3. Generate a private owner token with `python -c "import secrets; print(secrets.token_urlsafe(48))"` and put it in `NEXUS_API_TOKEN`.
4. Add a real OpenAI-compatible provider key to `NEXUS_LLM_API_KEY` or `OPENROUTER_API_KEY` (the template leaves both blank). The default model is `openrouter/free`; free model availability and quotas are not guaranteed. The worker will not start until a key is configured.
5. Run `docker compose up -d --build`.
6. Check `docker compose ps`, `docker compose logs --tail=100 api worker`, and `curl http://127.0.0.1:8000/health`.
7. Open the dashboard through a private tunnel or an HTTPS reverse proxy, then enter the owner token. Do not expose port 8000 directly to the internet.
8. Back up the named `nexus_data` volume and test restore before relying on it.

This Compose stack is a deployment package, not proof that a cloud host has been provisioned. It does not provide customer accounts, multi-tenant isolation, billing, browser/computer-use tools, or production monitoring. A cloud host may cost money; do not provision a paid plan or enter payment details without explicit owner approval.

## Task deliverables

The text worker saves each generated output as a Markdown file under `NEXUS_ARTIFACTS_DIR`, records its SHA-256 digest and metadata in SQLite, and includes the artifact record in the task result. Authenticated task detail returns artifact metadata; `GET /api/tasks/{task_id}/artifacts/{artifact_id}` downloads the file. Artifacts are marked `verified: false`: the digest proves file integrity, not that the generated content is factually correct. Tasks can be paused to revoke a running worker lease and resumed back into the queue; stale leases are reclaimed by the next worker. The Docker Compose stack mounts this directory on the same persistent volume as the task database.

## Agent adapter contract

Task execution uses the `TaskAgent` protocol in `app/agents/contracts.py`. The current production adapter is `OpenAICompatibleTextAgent`; `DeterministicMockAgent` provides an offline implementation for CI and contract tests. This makes provider adapters replaceable without changing task persistence. The mock is test-only and does not browse or perform external actions.

## Read-only procurement research agent

The task console now offers a `procurement_research` agent mode. It queries the official TED Search API and SAM.gov opportunities API, then writes a source-linked Markdown report as a task artifact. TED search is anonymous; SAM.gov requires the optional `SAM_API_KEY`. This mode does not need an LLM provider key. It does not submit bids, contact buyers, or change external systems, and its leads remain unverified until checked against the official notice.

## Read-only public-web research agent

The task console includes a `web_research` mode backed by Playwright Chromium. The Docker image installs Chromium during build. The agent can search public pages and read text, but it is deliberately not a computer-use agent: JavaScript is disabled, only GET/HEAD requests are allowed, downloads are disabled, URLs with embedded credentials and non-standard ports are rejected, and every browser request is checked against DNS results to block private/internal IP ranges. These checks are defense-in-depth, not a substitute for a hardened egress firewall on a public cloud deployment.

The browser agent does not log in, click controls, submit forms, send messages, purchase, or alter external systems. Pages and search results are unverified; review source pages before relying on them. It can run without a model-provider key, but it requires the Docker image's Chromium installation. Only the explicit search query or supplied URLs are sent to public websites; the task context field is not forwarded by this agent. DNS checks are defense-in-depth and should be backed by host-level egress restrictions in a production deployment.

## Coordinated deep research mode

The task console's `deep_research` mode runs the read-only browser researcher first, then passes its source report to the OpenAI-compatible text adapter for synthesis. It requires a model-provider key. The worker appends the original browser report and source URLs to the final Markdown artifact so the synthesis can be compared with its inputs. This is a two-agent workflow, not a fully autonomous computer-use system; synthesized claims remain unverified.

## Customer workspaces (API-key tenant isolation)

The owner can create isolated customer workspaces through the owner-token-protected `POST /api/admin/tenants` endpoint:

```json
{"name": "Customer name"}
```

The response includes a new random `api_token` exactly once. Give that token securely to the customer; it is not returned by the tenant-list endpoint and only its SHA-256 hash is stored in the owner registry. Customer API keys resolve to separate SQLite files under `NEXUS_TENANT_DB_DIR`. The worker scans the owner database and active tenant databases, so customer tasks run in their own workspace. The owner can list tenants, rotate a tenant token with `POST /api/admin/tenants/{tenant_id}/rotate-token`, and revoke a tenant token with `DELETE /api/admin/tenants/{tenant_id}`. Rotation invalidates the old key immediately and returns the new key once. Revocation blocks new API requests and stops the worker from claiming new tasks for that workspace; it does not delete stored customer data.

This is API-key-based workspace isolation, not a finished identity system. It does not yet provide email/password login, team invitations, password recovery, customer self-service signup, subscription billing, plan enforcement, or a customer support console. Keep customer onboarding manual and do not sell public subscriptions until those pieces and production security controls are complete.

## Optional public HTTPS reverse proxy

The Compose file includes a Caddy service under the `public` profile. For a public deployment:

1. Provision a persistent cloud host and point a domain's DNS A/AAAA records to it.
2. Copy `.env.example` to `.env` and set `NEXUS_DOMAIN` to the real domain.
3. Keep the owner token random and private; set any provider keys needed by the task modes you intend to offer.
4. Allow inbound TCP 80/443 and UDP 443 at the host firewall.
5. Run `docker compose --profile public up -d --build`.
6. Verify Caddy obtained a certificate and that the dashboard/API work over HTTPS. Do not expose port 8000 directly.

Caddy obtains and renews HTTPS certificates automatically. The default Compose profile remains private/local and does not start Caddy. A domain and persistent cloud host are still required; this repository does not provision either and does not activate a paid service.

## Container hardening

The API and worker images run as the unprivileged `nexus` user (UID 10001). Their root filesystem is read-only at runtime, `/tmp` and the browser cache are temporary filesystems, and Docker applies `no-new-privileges`. Persistent writes are limited to the shared `/data` volume. Chromium is installed into a shared read-only browser path during image build.

## Optional Stripe subscriptions

Stripe checkout and webhook code is present but **disabled until the owner configures the required secrets**. No Stripe account or payment method has been created by this repository.

1. Create and verify Tekron's Stripe account directly with Stripe.
2. In `.env`, set `STRIPE_SECRET_KEY` (start with a test-mode key) and `NEXUS_PUBLIC_URL` to the public HTTPS dashboard URL.
3. Add a Stripe webhook endpoint at `https://YOUR_DOMAIN/webhooks/stripe` and subscribe to `checkout.session.completed`, `customer.subscription.created`, `customer.subscription.updated`, `customer.subscription.deleted`, `invoice.paid`, and `invoice.payment_failed`.
4. Put the webhook signing secret in `STRIPE_WEBHOOK_SECRET`.
5. Test checkout, successful payment, failed payment, cancellation, and billing-portal access in Stripe test mode before enabling live keys.

The current draft monthly plans are Starter $29 (100 tasks), Pro $99 (500 tasks), and Business $299 (2,000 tasks). New owner-created workspaces start on a manual Pilot allowance of 25 tasks per month. The API enforces the monthly task limit and blocks task submission while a paid subscription is pending, past due, unpaid, or canceled. Other read-only workspace access remains available so the customer can reach billing controls.

Stripe Checkout uses recurring monthly USD price data created from the plan catalog. The Stripe customer portal must be enabled in the Stripe Dashboard for customers to manage or cancel subscriptions. Billing keys are never stored in Git. Do not enable live keys until the owner has tested the webhook and refund/support process.

The worker scans the owner database and active customer databases concurrently, with a bounded default of three workspaces at once. Set `NEXUS_WORKER_MAX_CONCURRENT_WORKSPACES` between 1 and 10 based on host memory and browser workload. Each workspace uses its own database and task leases.
