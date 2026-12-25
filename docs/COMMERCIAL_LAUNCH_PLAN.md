# TEKRON NEXUS — Commercial Model and Manus-Parity Build Plan

Status: internal proposal; not a live offer and not a claim that production launch is complete.
Owner: Tekron Robotics LLC. Keep this repository private and Tekron-controlled.

## Product promise

Tekron Nexus is intended to be a cloud-based work agent for businesses: users assign outcomes, Nexus plans work, coordinates specialist agents, uses approved browser/app integrations, produces files and evidence, and reports what was completed. It must never claim an external action succeeded without a verifiable result.

## Proposed customer plans (USD)

These are launch hypotheses to test, not published prices or commitments.

| Plan | Proposed price | Intended customer | Initial limits |
|---|---:|---|---|
| Free Trial | $0 for 7 days | Evaluation | 5 tasks total; no unattended recurring jobs; no external sends or purchases |
| Solo | $19/month | Individual operator | 100 task credits/month; 1 active task; research, drafts, file deliverables |
| Pro | $49/month | Small business | 400 task credits/month; 5 concurrent tasks; approved browser workflows; scheduled jobs |
| Business | $149/month | Small team | 1,500 task credits/month; 15 concurrent tasks; shared workspace, roles, audit history |
| Enterprise | Quote | Larger organizations | Contracted capacity, SSO, retention controls, support and deployment options |

A task credit must be defined by measured provider/runtime cost before launch. Do not promise unlimited AI or browser use. Show an estimate before expensive jobs, enforce hard monthly limits, and stop rather than incur unapproved overages. Unused credits and rollover rules must be explicit at checkout. Prices should be validated with customer interviews and operating-cost tests before publication.

### Competitive reference

Third-party reports of Manus pricing in late 2026 commonly describe an entry paid tier around $20/month, a higher individual tier around $40/month, and a team entry around $20/seat/month. These are reference points only; vendor prices change and should be rechecked before any public comparison. Nexus should compete on transparent limits, evidence-backed completion, business workflows, data control, and clear approval gates—not on unsupported claims of feature parity.

## What is already in the repository

- Private FastAPI dashboard/API and SQLite opportunity pipeline.
- TED discovery plus SAM.gov adapter (SAM requires the owner's API key).
- Opportunity/contact scoring and provenance fields.
- Draft-only outreach workflow.
- Durable task lifecycle: idempotency, event history, approval holds, pause/resume/cancel, leases, retries and stale-lease recovery.
- Provider-neutral text worker using an OpenAI-compatible endpoint.
- Markdown artifact creation, SHA-256 integrity metadata, and authenticated artifact download.
- Docker Compose package for API + worker sharing a persistent volume.
- GitHub Actions discovery schedule and CI.

## Manus-like capability gaps — do not represent these as complete

1. **Browser/computer operator:** controlled browser sessions, page interaction, downloads/uploads, screenshots, resumable sessions, domain allowlists and audit evidence.
2. **Tool registry:** typed tools with permission scopes, timeouts, retries, idempotency, rate limits and per-customer authorization.
3. **Multi-agent orchestration:** planner, researcher, browser operator, analyst, writer and verifier; shared task state; bounded delegation; conflict handling; final verifier.
4. **Long-running cloud runtime:** persistent worker processes, durable database, artifact storage, monitoring, backups and recovery. GitHub Actions scheduled jobs are not a continuously running agent host.
5. **Customer SaaS:** account registration, tenant isolation, roles, secure sessions, usage metering, subscription billing, cancellation, invoices and support.
6. **Trust and safety:** human approval for external messages, purchases, contracts, financial actions and irreversible changes; evidence required for completion; secrets management and audit logs.

## Required release gates

- [ ] Deploy API and workers to a genuinely persistent host with HTTPS and backups. No host is provisioned by this repository.
- [ ] Keep the API private until security review and customer authentication/tenant isolation are complete.
- [ ] Add a tool permission model and browser sandbox; default external actions to approval-required.
- [ ] Add a persistent job scheduler and monitored worker pool.
- [ ] Add customer workspaces, tenant-scoped storage and tests proving isolation.
- [ ] Add usage ledger, cost ceilings, plan enforcement and billing webhooks.
- [ ] Run end-to-end tests against authorized test accounts; record evidence and failure recovery.
- [ ] Publish terms, privacy, retention, refund, acceptable-use and support policies.
- [ ] Conduct a limited private beta before public launch.

## Zero-upfront operating rule

Do not provision a paid cloud service, buy credits, attach a payment method, purchase a domain, or enable billable APIs without explicit owner approval. Free model endpoints and free hosting tiers can change, impose quotas, sleep, or stop; they cannot be advertised as guaranteed 24/7 infrastructure. A laptop-free 24/7 service requires a continuously available host and persistent storage.

## Revenue model

Revenue comes from recurring customer subscriptions, with optional additional task-credit packs only after cost metering is reliable. Do not sell customer data, share Tekron's private opportunity pipeline, or grant ownership/equity in Tekron IP. Customer workspaces must be isolated from Tekron's internal business pipeline and from one another.

## Definition of done for the first commercial beta

A new customer can sign up, select a plan, submit a task, approve controlled actions, watch progress, download a deliverable with an evidence trail, see usage/cost, and cancel. A worker can continue without the owner's laptop, recover from a restart, and never silently exceed the customer's plan or perform a prohibited external action.
