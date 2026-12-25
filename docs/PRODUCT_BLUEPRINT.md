# TEKRON NEXUS — Product Blueprint and Engineering Roadmap

**Product owner:** Tekron Robotics LLC  
**Product direction:** An original, cloud-operated autonomous work platform targeting feature parity with the publicly documented Manus AI experience.  
**Repository:** `Tekron-robotics/tekron-nexus`  
**Operating constraint:** Free/open-source first. No paid plan, card attachment, billable API, or vendor commitment without explicit owner approval.

## 1. Product outcome

A customer gives NEXUS an outcome in plain language. NEXUS creates a plan, delegates bounded subtasks to specialist agents, uses approved tools, stores durable progress, verifies the result, and returns deliverables with evidence. Work must survive browser closure, laptop shutdown, worker restarts, and transient provider failures.

NEXUS must be an independently implemented product. It may reproduce publicly observable functionality and workflows, but must not copy Manus source code, proprietary prompts, private APIs, trademarks, or protected assets.

## 2. Existing foundation — preserve it

The current private repository already contains:
- FastAPI application and browser dashboard.
- SQLite opportunity, contact, and outreach pipeline.
- TED and SAM.gov procurement adapters (SAM.gov requires an owner-supplied API key).
- Opportunity scoring, duplicate protection, and source-verification status.
- Gmail draft-only bridge (not yet deployed/authorized).
- GitHub Actions discovery workflow scheduled every six hours.

The current discovery workflow is not a continuously hosted application. The dashboard/API is not yet deployed as a production service. The current app has no production authentication, multi-tenant authorization, durable autonomous task queue, general agent execution runtime, or subscription billing. Do not describe those capabilities as live until implemented and tested.

## 3. Target platform architecture

### A. Customer workspace
- Secure accounts, organization workspaces, projects, task history, files, usage, billing, and audit trail.
- Task composer with clear objective, optional files, constraints, and approval boundaries.
- Live progress, pause/resume/cancel, retry, and downloadable deliverables.
- Accessible responsive interface with Tekron branding.

### B. Orchestration control plane
- Durable task state machine: queued → planning → running → waiting_for_approval / verifying → completed / failed / cancelled.
- Persistent queue and worker leases; idempotency keys; bounded retries; heartbeat and stale-task recovery.
- Planner creates a typed execution plan with dependencies, budgets, deadlines, and permitted tools.
- Scheduler supports recurring tasks and wake-on-event jobs.
- Every task records inputs, outputs, tool calls, timestamps, cost/usage estimates, and verification evidence.

### C. Specialist agent runtime
- Research agent: search, read, compare, cite, and summarize.
- Browser agent: navigate and interact with permitted sites using a cloud browser worker.
- Coding agent: create/edit code in isolated workspaces, run tests, inspect failures, and produce patches.
- Data agent: parse files, clean data, build tables and analyses.
- Document agent: produce reports, spreadsheets, presentations, and PDFs.
- Business agent: CRM, opportunity research, lead qualification, and draft communications.
- Agents communicate through structured task/result contracts; no agent may claim success without a verifiable artifact or evidence record.

### D. Tool and connector layer
- Provider-neutral interfaces for web search, browser automation, code execution, files, email, calendars, and business systems.
- Use free/open-source or existing authorized integrations first.
- Credentials belong in encrypted deployment secrets or a supported vault, never in Git, task logs, prompts, or generated artifacts.
- Connector permissions are scoped per workspace and task.

### E. Persistence and reliability
- Keep SQLite for local development and current MVP compatibility.
- Use PostgreSQL for production multi-user concurrency when a host is selected.
- Store files in an object-storage interface with local development adapter.
- Backups, restore tests, retention rules, migrations, and audit logging are launch requirements.
- Separate web/API process, scheduler, and worker processes. A laptop must not be required for scheduled or accepted background work.

### F. Commercial layer
- Free trial / limited starter allowance, Professional, Business, and Enterprise plans.
- Usage metering by task and resource class; hard spending limits; customer-visible quotas; no unlimited expensive execution.
- Subscription checkout, invoices, cancellation, taxes, and entitlements only after payment-provider integration and owner approval.
- Proposed price points are hypotheses, not live offers. Final pricing follows measured inference, browser, storage, and support costs.
- Custom agent deployments and enterprise licensing are additional revenue streams.

## 4. Safety and approval boundaries

NEXUS may autonomously research, draft, code, test, organize, and prepare work. Require explicit human approval before:
- Sending external messages or publishing public content.
- Spending money, purchasing services, or changing paid subscriptions.
- Signing or accepting contracts, submitting bids, or making legal/financial commitments.
- Deleting customer data or making irreversible account changes.
- Accessing sensitive systems outside the task's authorized scope.

Default to draft-only for outreach. Keep a full audit trail. Enforce tenant isolation, least privilege, rate limits, prompt-injection defenses, untrusted-content boundaries, and secret redaction.

## 5. Build sequence and acceptance gates

### Phase 0 — Baseline and safeguards
- Preserve existing procurement pipeline and tests.
- Establish architecture, threat model, data classification, and deployment decision record.
- Add security checks to CI and document current limitations.

**Gate:** Existing tests and discovery workflow remain green; no secrets or customer data are exposed.

### Phase 1 — Durable autonomous task engine
- Add task/project/run schema, task state machine, worker lease/heartbeat, retries, cancellation, and event log.
- Add task APIs and dashboard views.
- Add deterministic mock agent for end-to-end tests before connecting external models.
- Verify restart recovery, duplicate submission handling, and failure recovery.

**Gate:** A task survives API/worker restart and reaches a verified terminal state with an artifact and event history.

### Phase 2 — Agent/tool framework
- Add typed agent interface, planner, tool registry, permission scopes, structured handoffs, and evidence-based completion.
- Add research, file, and coding agents with deterministic tests.
- Add isolated code execution with strict resource and filesystem limits.

**Gate:** Multi-step task completes with traceable tool calls, tests, and evidence; untrusted web content cannot override system policy.

### Phase 3 — Cloud browser and 24/7 operations
- Add browser worker isolated from the web/API process.
- Add durable scheduler, queues, monitoring, alerts, health checks, backups, and restore procedures.
- Deploy API and workers to a persistent cloud host only after provider, data residency, cost, and secrets are reviewed.

**Gate:** laptop can be shut down; queued/scheduled tasks continue; restart and restore drills pass.

### Phase 4 — Customer-ready workspace
- Authentication, MFA option, organization/role permissions, tenant isolation, file handling, usage dashboard, and support diagnostics.
- Accessibility, responsive UI, onboarding, terms/privacy, abuse controls, and export/delete workflows.

**Gate:** security review and multi-tenant isolation tests pass.

### Phase 5 — Billing and launch
- Metered usage, plan entitlements, checkout, invoices, webhook verification, refunds/cancellation, and revenue reporting.
- Load, reliability, security, privacy, and payment-failure testing.
- Launch only after costs per task are measured and support operations are ready.

**Gate:** a test customer can subscribe, use quota-limited features, receive correct invoices, cancel, and have entitlements updated reliably.

## 6. Engineering principles

1. Preserve the existing product and data; extend rather than replace.
2. No fake completion states. A task is complete only with a validated result.
3. No paid services or card requirements without explicit approval.
4. Prefer open standards and provider-neutral adapters to avoid lock-in.
5. Make every autonomous action observable, auditable, permission-scoped, and recoverable.
6. Optimize for useful completed outcomes, not agent count or flashy demos.
7. Do not advertise Manus parity until each capability has passed its acceptance tests.

## 7. Current verified status (2026-12-25)

- Private GitHub repository is accessible and writable by the connected GitHub integration.
- Scheduled procurement discovery workflow completed successfully on 2026-12-25.
- Repository README and deployment checklist explicitly state that the FastAPI service is not production-deployed and authentication, persistent production database, backups, and live-source validation remain blockers.
- This document is a build specification, not a claim that the target architecture has already been implemented.
