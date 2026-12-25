# TEKRON NEXUS Google Apps Script deployment

This is the zero-hosting-cost cloud deployment path for the single-owner NEXUS workspace. It uses the owner's Google account, a private Google Sheet as persistent storage, TED's public search API, and Gmail drafts.

1. Open https://script.google.com/home/projects/1IW_eLDVEUKT95fRnsZtxWqfz5_NNW7226JdOBgNfy9_Gda_7Jud5su0M/edit
2. Replace Code.gs with this folder's Code.gs.
3. Add an HTML file named Index and paste Index.html.
4. Save. Run `doGet` once from the editor and approve the Google Sheets, external request, Gmail draft, and trigger permissions requested by the script. The first owner visit also installs a six-hour `batchSearch` trigger automatically; it does not require a separate scheduler or paid host.
5. Deploy → New deployment → Web app:
   - Execute as: Me
   - Who has access: Only myself
6. Open the deployed web app URL. On first run it creates a private Google Sheet named TEKRON NEXUS Data. The spreadsheet stores opportunities, contacts, and outreach history.
7. Search TED for current procurement notices. The unattended trigger refreshes eight categories every six hours. Explicitly expired deadlines are filtered; notices with missing deadlines are flagged for manual checking. Add contacts only from legitimate public business sources. Create Gmail drafts for human review.

SAM.gov is intentionally excluded/on hold. This deployment creates Gmail drafts only; it never sends mail. No payment or paid Google Cloud hosting is required for this Apps Script approach, but Apps Script quotas and Google account storage limits apply. Consumer Apps Script executions are limited to six minutes each, and triggers are best-effort scheduled jobs—not a continuously running web server or a guaranteed 24/7 SLA. The six-hour trigger is intended for unattended procurement refreshes.
