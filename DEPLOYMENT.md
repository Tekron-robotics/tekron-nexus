# TEKRON NEXUS deployment checklist

## Current state
The GitHub-hosted discovery worker is live and refreshes the TED snapshot every six hours. The FastAPI dashboard/API is packaged in this repository but is not yet deployed to a public host. Gmail is accessible in the signed-in Google session; the Gmail draft bridge source is included, but it is not deployed/authorized yet.

## Container deployment requirements
Build with the repository Dockerfile. Configure:
- `NEXUS_IMPORT_SNAPSHOT=1`
- `NEXUS_DB=/data/nexus.db`
- `NEXUS_GMAIL_WEBAPP_URL` after deploying the Apps Script bridge
- `NEXUS_GMAIL_WEBHOOK_TOKEN` as a secret, never a committed file

Mount a persistent writable volume at `/data`. Without a persistent volume, contacts, outreach drafts, and status changes can be lost when the host restarts or replaces the container. Do not deploy with a public unauthenticated API.

## Launch blockers
Before opening the dashboard beyond a private test:
1. Add authentication and authorization for all write and contact endpoints.
2. Select a host with a persistent volume/database and HTTPS.
3. Deploy the container and verify `/health`.
4. Deploy and authorize the Gmail draft-only Apps Script bridge; set its URL and shared secret in the host's secret manager.
5. Run a live smoke test that creates one test opportunity and one Gmail draft addressed to the owner's own address. Do not send it.
6. Configure backups, audit logging, and rate limits.

## Zero-upfront constraint
Do not select a paid plan, attach a payment method, or enable a billable service without the owner's explicit approval. GitHub Actions continues to run the scheduled public-source collector without requiring a continuously running laptop.


## Task engine status (2026-12-25)
The first task-persistence foundation is committed: task submission/list/detail, approval hold/release, cancellation, event history, worker lease/heartbeat, bounded retries, and evidence-required completion primitives. A general-purpose worker/agent runtime is not yet deployed. The task API is not authenticated; the approval name field is not an identity check. Do not expose these endpoints publicly until authentication, authorization, tenant isolation, rate limiting, and audit controls are implemented.
