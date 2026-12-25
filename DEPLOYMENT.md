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
The first task-persistence foundation is committed: task submission/list/detail, approval hold/release, cancellation, event history, worker lease/heartbeat, bounded retries, and evidence-required completion primitives. A general-purpose worker/agent runtime is not yet deployed. The task API is protected by the single-owner bearer token when configured; the approval name field is not an identity check. Do not expose these endpoints publicly to customers until per-user authentication, authorization, tenant isolation, rate limiting, and audit controls are implemented.
