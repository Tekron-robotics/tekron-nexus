# TEKRON NEXUS — Commercial Model (Draft)

**Status: internal proposal only. Not a live offer.**

## What customers pay for

TEKRON NEXUS is intended to sell time-saving research and task execution to businesses that need to find opportunities, understand buyers, research markets, and turn findings into usable reports.

Current product value:
- Opportunity and buyer pipeline.
- Official TED and SAM.gov procurement research.
- Read-only public-web research.
- Coordinated browser research plus AI synthesis.
- Downloadable Markdown deliverables with integrity hashes.
- Separate customer workspaces.

NEXUS does not currently submit bids, contact buyers, send email, purchase goods, sign agreements, or change external accounts. Those actions must not be advertised as available.

## Proposed subscription pricing

| Plan | Draft price | Intended customer | Draft usage allowance |
|---|---:|---|---:|
| Starter | $29/month | Solo operator or small business | 100 tasks/month |
| Pro | $99/month | Active research and procurement team | 500 tasks/month |
| Business | $299/month | High-volume business workspace | 2,000 tasks/month |
| Enterprise | Custom | Larger organization or private deployment | Contracted |

These prices and quotas are starting hypotheses, not market-validated prices. The application now enforces monthly task quotas for the pilot and paid plans, but Stripe remains disabled until the owner configures its secret key, webhook secret, and public HTTPS URL. Do not publish this table or accept payments until a real Stripe account is configured, live webhook events are tested, and customer identity and support processes are implemented.

## Revenue model

1. Monthly recurring subscriptions.
2. Later: paid task-volume add-ons when metering and overage controls exist.
3. Later: enterprise onboarding, private deployment, and custom integrations once supported and scoped.

Stripe Checkout, the customer billing portal, signed webhook handling, and subscription status updates are implemented behind environment configuration. No Stripe account, secret key, webhook secret, payment method, or live product has been configured.

## Launch blockers before charging customers

- Customer identity beyond shared API tokens: login, account recovery, roles, and secure team access.
- A real Stripe account, live/test keys, configured webhook endpoint, billing portal configuration, and end-to-end test transactions.
- Customer identity beyond API tokens, cancellation workflows, invoice/support policies, and refund handling.
- Enforced monthly task limits and usage reporting.
- A persistent cloud host, real domain, HTTPS, backups, monitoring, and incident response.
- Published terms, privacy notice, retention policy, support contact, and acceptable-use rules.
- Live source compatibility checks and clear limits for AI-generated findings.

## Revenue integrity

Do not promise that every research result is accurate, that procurement opportunities are awards, or that estimated contract values are Tekron revenue. Every lead remains unverified until checked against the original source. No sales or recurring revenue is claimed until a customer has actually paid and the payment has settled.
