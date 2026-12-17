# Gmail draft bridge setup

TEKRON NEXUS uses Gmail only to create drafts. It does not send messages.

1. Open https://script.google.com/home/start while signed in as the Tekron sender.
2. Create a new Apps Script project named **TEKRON NEXUS Gmail Bridge**.
3. Replace the starter code with `Code.gs` from this folder and save.
4. In **Project Settings → Script Properties**, add:
   - Property: `NEXUS_WEBHOOK_TOKEN`
   - Value: a newly generated long random secret (at least 32 characters).
5. Select **Deploy → New deployment → Web app**:
   - Execute as: **Me**
   - Who has access: **Anyone**
6. Deploy and complete Google's authorization for Gmail draft creation. Copy the Web app URL ending in `/exec`.
7. Configure the Nexus hosting environment with:
   - `NEXUS_GMAIL_WEBAPP_URL` = the Web app URL
   - `NEXUS_GMAIL_WEBHOOK_TOKEN` = the exact same secret from Script Properties
8. Restart/redeploy Nexus. A saved outreach item with a linked contact email can then be sent to Gmail as a draft using `POST /api/outreach/{id}/gmail-draft`.

Security:
- Never put the secret in Git or a browser.
- Do not share the web app URL plus token.
- Revoke the deployment and rotate the secret if it is exposed.
- Draft creation requires a linked contact with an email address. This bridge never sends, replies, forwards, or reads inbox messages.
