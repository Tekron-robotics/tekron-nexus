# TEKRON NEXUS Google Apps Script deployment

This is the zero-hosting-cost cloud deployment path for the single-owner NEXUS workspace. It uses the owner's Google account, a private Google Sheet as persistent storage, TED's public search API, and Gmail drafts.

1. Open https://script.google.com/home/projects/1IW_eLDVEUKT95fRnsZtxWqfz5_NNW7226JdOBgNfy9_Gda_7Jud5su0M/edit
2. Replace Code.gs with this folder's Code.gs.
3. Add an HTML file named Index and paste Index.html.
4. Save. Run `doGet` once from the editor and approve the Google Sheets, external request, Gmail draft, and trigger permissions requested by the script. The first owner visit installs a six-hour batch starter and a one-minute checkpoint worker automatically; it does not require a separate scheduler or paid host.
5. Deploy → New deployment → Web app:
   - Execute as: Me
   - Who has access: Only myself
6. Open the deployed web app URL. On first run it creates a private Google Sheet named TEKRON NEXUS Data. The spreadsheet stores opportunities, contacts, and outreach history.
7. Search TED for current procurement notices. The six-hour starter launches an eight-category batch. Each one-minute worker execution processes one category and saves a shared checkpoint, so the batch is handed from execution to execution instead of trying to finish all categories inside one six-minute Apps Script run. Explicitly expired deadlines are filtered; notices with missing deadlines are held in Review Queue. Add contacts only from legitimate public business sources. Create Gmail drafts for human review.

## Add trusted operators as additional workers

1. Share the Apps Script project with each trusted operator as **Editor** and share the `TEKRON NEXUS Data` spreadsheet with that same Google account as **Editor**. Do not share owner passwords, API tokens, `.env` files, or confidential product files.
2. Each operator opens the Apps Script project under their own Google account, selects `installNexusWorker`, and runs it once. They approve the Google Sheets, external request, and trigger permissions using their own account.
3. Each account now has its own one-minute `resumeBatchSearch` time trigger. All operators use the same project checkpoint and spreadsheet; a project-wide script lock ensures only one worker processes a category at a time. The next available operator resumes the next category automatically.
4. To remove an operator's worker, that operator runs `uninstallNexusWorker` under their own account. This removes only their trigger and does not erase shared progress.
5. The six-hour trigger starts a new batch only after the previous batch has finished. If an execution is interrupted, the saved index lets the next worker resume. Apps Script triggers run as the account that created them; every operator must retain the required project and spreadsheet access.

SAM.gov is intentionally excluded/on hold. This deployment creates Gmail drafts only; it never sends mail. No payment or paid Google Cloud hosting is required for this Apps Script approach, but Apps Script quotas and Google account storage limits apply. Consumer Apps Script executions are limited to six minutes each, and triggers are best-effort scheduled jobs—not a continuously running web server or a guaranteed 24/7 SLA. The checkpoint design processes one category per execution and hands off at the next trigger; multiple trusted operator accounts can contribute separate trigger capacity.
