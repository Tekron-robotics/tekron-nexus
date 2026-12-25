# PayPal subscription billing

## What is implemented

NEXUS uses PayPal Subscriptions as the no-monthly-gateway-fee route. PayPal transaction fees still apply. The integration:
- creates a PayPal product and monthly plans (Starter $29 / 100 tasks, Pro $99 / 500 tasks, Business $299 / 2,000 tasks);
- creates a pending signup and redirects the customer to PayPal approval;
- verifies the subscription status directly with PayPal before issuing a tenant token;
- provisions an isolated SQLite workspace after PayPal reports the subscription as ACTIVE;
- verifies every webhook with PayPal's signature-verification API and deduplicates event IDs;
- suspends workspace access on cancellation, suspension, expiration, refund, or reversal;
- records payment events and subscription status.

The amounts and quotas originate from the internal pricing proposal and are configured in code as a launch draft. Tekron should confirm the prices before publishing the billing URL.

## Required environment

Set these secrets on the persistent HTTPS host (never commit them):
- `NEXUS_PAYPAL_MODE=sandbox` for testing, then `live` after approval.
- `NEXUS_PAYPAL_CLIENT_ID`
- `NEXUS_PAYPAL_CLIENT_SECRET`
- `NEXUS_PUBLIC_URL=https://your-real-domain`
- `NEXUS_PAYPAL_WEBHOOK_ID` (or use the owner setup route to register a webhook and save the returned ID).

The app needs outbound HTTPS access to PayPal and a publicly reachable HTTPS webhook endpoint at `/billing/webhook`.

## Activation

1. Configure sandbox credentials and HTTPS URL.
2. Start NEXUS; startup initializes the billing tables.
3. Open `/billing`, complete a sandbox subscription, and confirm the workspace token is returned.
4. Confirm the tenant appears in the owner dashboard and can access its isolated workspace.
5. Verify cancellation/suspension webhooks revoke tenant access.
6. Only after sandbox verification, switch to live credentials and mode and confirm Tekron's PayPal Business account is approved for subscriptions.

## Important launch limits

- The first successful return-page activation issues the customer's API token. If the customer loses it, reopening the same activation link rotates and displays a replacement token.
- Customer identity is the verified PayPal subscription plus the email/business name supplied at checkout; this is not a full email/password account system.
- Refunds must be initiated in PayPal. Verified refund/reversal webhooks deactivate access.
- A public persistent HTTPS deployment is required. Localhost and GitHub Actions alone cannot receive PayPal webhooks.
- No payment is claimed until a real live transaction settles.
