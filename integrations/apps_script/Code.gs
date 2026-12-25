const APP_TITLE = "TEKRON NEXUS";
const DB_PROPERTY = "NEXUS_SPREADSHEET_ID";
const HEADERS = {
  Opportunities: ["id","title","buyer","source","source_url","region","category","estimated_value","currency","deadline","deadline_status","description","status","verification","score","created_at","updated_at"],
  ReviewQueue: ["id","title","buyer","source","source_url","region","category","estimated_value","currency","deadline","deadline_status","description","status","verification","score","created_at","updated_at"],
  Contacts: ["id","opportunity_id","name","organization","title","email","source_url","verified","notes","created_at"],
  Outreach: ["id","opportunity_id","contact_id","recipient","subject","body","status","gmail_draft_id","created_at"]
};

function doGet() {
  ensureDatabase_();
  ensureNexusTrigger_();
  return HtmlService.createHtmlOutputFromFile("Index")
    .setTitle(APP_TITLE)
    .addMetaTag("viewport", "width=device-width, initial-scale=1");
}

const NEXUS_BATCH_STATE = "NEXUS_BATCH_STATE";
const NEXUS_BATCH_LAST_RESULT = "NEXUS_BATCH_LAST_RESULT";
const NEXUS_SEARCH_QUERIES = [
  "robotics", "automation", "construction", "energy",
  "logistics", "healthcare", "utilities", "public safety"
];

/** Owner starter: a six-hour discovery cycle plus a one-minute worker. */
function ensureNexusTrigger_() {
  const triggers = ScriptApp.getProjectTriggers();
  if (!triggers.some(t => t.getHandlerFunction() === "batchSearch" && t.getEventType() === ScriptApp.EventType.CLOCK)) {
    ScriptApp.newTrigger("batchSearch").timeBased().everyHours(6).create();
  }
  if (!triggers.some(t => t.getHandlerFunction() === "resumeBatchSearch" && t.getEventType() === ScriptApp.EventType.CLOCK)) {
    ScriptApp.newTrigger("resumeBatchSearch").timeBased().everyMinutes(1).create();
  }
}

/** Each authorized operator can add their own account-owned worker trigger. */
function installNexusWorker() {
  ensureDatabase_();
  const exists = ScriptApp.getProjectTriggers().some(t =>
    t.getHandlerFunction() === "resumeBatchSearch" && t.getEventType() === ScriptApp.EventType.CLOCK
  );
  if (!exists) ScriptApp.newTrigger("resumeBatchSearch").timeBased().everyMinutes(1).create();
  return {ok:true, worker:"resumeBatchSearch", cadence:"every minute",
    account:Session.getEffectiveUser().getEmail() || "authorized operator account",
    note:"This account contributes execution capacity. Shared script locking and checkpoints prevent overlapping slices."};
}

/** Remove only this account's worker; shared progress and other workers remain intact. */
function uninstallNexusWorker() {
  let removed = 0;
  ScriptApp.getProjectTriggers().forEach(t => {
    if (t.getHandlerFunction() === "resumeBatchSearch") { ScriptApp.deleteTrigger(t); removed++; }
  });
  return {ok:true, removed:removed, sharedBatchPreserved:true};
}

function ensureDatabase_() {
  const props = PropertiesService.getScriptProperties();
  let id = props.getProperty(DB_PROPERTY);
  let ss;
  if (id) {
    try { ss = SpreadsheetApp.openById(id); } catch (e) { ss = null; }
  }
  if (!ss) {
    ss = SpreadsheetApp.create("TEKRON NEXUS Data");
    props.setProperty(DB_PROPERTY, ss.getId());
  }
  Object.keys(HEADERS).forEach(name => {
    let sh = ss.getSheetByName(name);
    if (!sh) sh = ss.insertSheet(name);
    if (sh.getLastRow() === 0) {
      sh.getRange(1,1,1,HEADERS[name].length).setValues([HEADERS[name]]);
      sh.setFrozenRows(1);
    } else {
      // Add newly introduced columns without overwriting any existing sheet data.
      const current = sh.getRange(1,1,1,sh.getLastColumn()).getValues()[0].map(String);
      const missing = HEADERS[name].filter(header => !current.includes(header));
      if (missing.length) {
        sh.getRange(1,current.length+1,1,missing.length).setValues([missing]);
      }
    }
  });
  const first = ss.getSheetByName("Sheet1");
  if (first && first.getLastRow() === 0 && ss.getSheets().length > 3) ss.deleteSheet(first);
  return ss;
}

function rows_(name) {
  const sh = ensureDatabase_().getSheetByName(name);
  const values = sh.getDataRange().getValues();
  if (values.length < 2) return [];
  const headers = values[0].map(String);
  return values.slice(1).filter(r => r.some(v => v !== "")).map(r => {
    const o = {};
    headers.forEach((h,i) => o[h] = r[i] instanceof Date ? r[i].toISOString() : r[i]);
    return o;
  });
}

function append_(name, obj) {
  const sh = ensureDatabase_().getSheetByName(name);
  const headers = sh.getRange(1,1,1,sh.getLastColumn()).getValues()[0].map(String);
  sh.appendRow(headers.map(h => obj[h] === undefined ? "" : obj[h]));
}

function score_(o) {
  let n = 0;
  const v = Number(o.estimated_value || 0);
  if (v) n += v >= 1000000 ? 25 : v >= 100000 ? 18 : v >= 10000 ? 10 : 4;
  if (o.deadline) n += 10;
  if (o.buyer) n += 10;
  if (o.source_url) n += 10;
  if (o.description) n += 10;
  if (o.verification === "verified") n += 20;
  if (o.category) n += 5;
  return Math.min(n,100);
}

function getDashboardData() {
  const opportunities = rows_("Opportunities");
  const contacts = rows_("Contacts");
  const outreach = rows_("Outreach");
  const review = rows_("ReviewQueue");
  return {
    opportunities: opportunities.sort((a,b) => Number(b.score||0)-Number(a.score||0)),
    review: review.sort((a,b) => Number(b.score||0)-Number(a.score||0)),
    contacts, outreach: outreach.reverse(),
    stats: {
      opportunities: opportunities.length,
      verified: opportunities.filter(x => x.verification === "verified").length,
      qualified: opportunities.filter(x => ["qualified","outreach_ready","in_discussion","proposal_sent"].includes(x.status)).length,
      drafts: outreach.filter(x => x.status === "gmail_draft_created").length,
      needsReview: review.length
    }
  };
}

function searchTed(query) {
  query = String(query || "").trim();
  // Legacy six-hour trigger calls searchTed with no argument. Hand that run to
  // the checkpointed batch flow, and drain remaining slices inside this run if
  // no one-minute worker trigger has been authorized yet. Never throw here.
  if (query.length < 2) {
    const started = batchSearch();
    if (started && (started.status === "already_running" || started.status === "busy")) {
      return {ok:true, status:started.status, note:"Batch already in progress."};
    }
    let hasWorker = false;
    try {
      hasWorker = ScriptApp.getProjectTriggers().some(t =>
        t.getHandlerFunction() === "resumeBatchSearch" && t.getEventType() === ScriptApp.EventType.CLOCK);
    } catch (error) {
      hasWorker = false;
    }
    if (hasWorker) return {ok:true, status:"handed_to_worker", batch:started};
    const deadline = Date.now() + 4 * 60 * 1000;
    let step = started;
    while (Date.now() < deadline && step && step.status === "running") {
      step = resumeBatchSearch();
    }
    return {ok:true, status:"batch_finished", last_step:step, batch:getBatchStatus()};
  }
  if (query.length > 100) throw new Error("Enter a search phrase between 2 and 100 characters.");
  const since = new Date(Date.now() - 180*24*60*60*1000);
  const ymd = Utilities.formatDate(since, "UTC", "yyyyMMdd");
  const safe = query.replace(/"/g,"");
  const body = {
    query: 'FT~"' + safe + '" AND publication-date >= ' + ymd,
    fields: ["publication-number","notice-title","buyer-name","buyer-country","publication-date","deadline-receipt-request","notice-type","total-value","total-value-cur"],
    limit: 40, page: 1, scope: "ALL"
  };
  const response = UrlFetchApp.fetch("https://api.ted.europa.eu/v3/notices/search", {
    method: "post", contentType: "application/json", payload: JSON.stringify(body),
    muteHttpExceptions: true
  });
  if (response.getResponseCode() < 200 || response.getResponseCode() >= 300) {
    throw new Error("TED search returned HTTP " + response.getResponseCode() + ".");
  }
  const data = JSON.parse(response.getContentText());
  const records = data.results || data.notices || [];
  const existing = new Set(rows_("Opportunities").concat(rows_("ReviewQueue")).map(x => String(x.source_url || "")));
  let added = 0, duplicates = 0, expiredFiltered = 0;
  records.forEach(r => {
    let title = r["notice-title"] || r.title || "TED procurement notice";
    if (title && typeof title === "object") title = title.eng || title.en || Object.values(title)[0] || "TED procurement notice";
    let buyer = r["buyer-name"] || r.buyerName || "";
    if (buyer && typeof buyer === "object") buyer = buyer.eng || buyer.en || Object.values(buyer)[0] || "";
    let num = r["publication-number"] || r.publicationNumber || r.id || "";
    let links = r.links && r.links.html ? r.links.html : {};
    let url = r.url || links.ENG || links.eng || (num ? "https://ted.europa.eu/en/notice/-/detail/" + num : "");
    if (url && existing.has(String(url))) { duplicates++; return; }
    let value = r["total-value"] || r["estimated-value"] || null;
    if (value && typeof value === "object") value = value.amount || value.value || "";
    let currency = r["total-value-cur"] || r.currency || "EUR";
    if (Array.isArray(currency)) currency = currency[0] || "EUR";
    if (typeof currency === "object") currency = currency.code || currency.value || "EUR";
    let deadline = r["deadline-receipt-request"] || r["deadline-date"] || "";
    if (Array.isArray(deadline)) deadline = deadline[0] || "";
    const deadlineTime = deadline ? Date.parse(String(deadline)) : NaN;
    if (Number.isFinite(deadlineTime) && deadlineTime < Date.now()) {
      expiredFiltered++;
      return;
    }
    const deadlineStatus = !deadline
      ? "not_provided_check_original_notice"
      : Number.isFinite(deadlineTime)
        ? "future_deadline_check_original_notice"
        : "unparseable_check_original_notice";
    let item = {
      id: Utilities.getUuid(), title: String(title).slice(0,300), buyer: String(buyer).slice(0,300),
      source: "TED", source_url: String(url), region: String(r["buyer-country"] || "See original notice"),
      category: "Public procurement", estimated_value: Number(value) || "",
      currency: String(currency).slice(0,8), deadline: String(deadline),
      description: "TED notice " + num + ". Check original notice for eligibility, deadline and full details.",
      deadline_status: deadlineStatus,
      status: "discovered", verification: "unverified", score: 0,
      created_at: new Date().toISOString(), updated_at: new Date().toISOString()
    };
    item.score = score_(item);
    append_(deadlineStatus === "future_deadline_check_original_notice" ? "Opportunities" : "ReviewQueue", item);
    if (url) existing.add(String(url));
    added++;
  });
  return {returned: records.length, imported: added, duplicates: duplicates, expired_filtered: expiredFiltered, source: "TED", note: "Only notices with future deadlines enter the active pipeline; notices without readable future deadlines go to Review Queue. All notices remain unverified until the original notice is checked."};
}


/**
 * Scheduled discovery entry point. Searches several commercial categories
 * and isolates failures so one bad query does not stop the remaining searches.
 */
function batchSearch() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return {ok:false,status:"busy"};
  try {
    const props = PropertiesService.getScriptProperties();
    const current = JSON.parse(props.getProperty(NEXUS_BATCH_STATE) || "{}");
    if (current.status === "running") return {ok:true,status:"already_running"};
    props.setProperty(NEXUS_BATCH_STATE, JSON.stringify({
      status:"running", index:0, started_at:new Date().toISOString(),
      completed_at:"", results:[], worker_handoffs:0
    }));
  } finally { lock.releaseLock(); }
  return resumeBatchSearch();
}

/**
 * One search per execution: safely below the six-minute Apps Script ceiling.
 * The next one-minute worker trigger—possibly owned by another operator—
 * resumes from the shared script-property checkpoint.
 */
function resumeBatchSearch() {
  const lock = LockService.getScriptLock();
  if (!lock.tryLock(1000)) return {ok:false,status:"busy"};
  try {
    const props = PropertiesService.getScriptProperties();
    const state = JSON.parse(props.getProperty(NEXUS_BATCH_STATE) || "{}");
    if (state.status !== "running") return {ok:true,status:"idle"};
    const index = Number(state.index || 0);
    if (index >= NEXUS_SEARCH_QUERIES.length) {
      state.status = "completed";
      state.completed_at = new Date().toISOString();
      props.setProperty(NEXUS_BATCH_STATE,JSON.stringify(state));
      props.setProperty(NEXUS_BATCH_LAST_RESULT,JSON.stringify(state));
      return {ok:true,status:"completed",results:state.results || []};
    }
    const query = NEXUS_SEARCH_QUERIES[index];
    let result;
    try { result = {query:query,ok:true,result:searchTed(query)}; }
    catch (error) { result = {query:query,ok:false,error:String(error && error.message || error)}; }
    state.results = (state.results || []).concat([result]);
    state.index = index + 1;
    state.worker_handoffs = Number(state.worker_handoffs || 0) + 1;
    if (state.index >= NEXUS_SEARCH_QUERIES.length) {
      state.status = "completed";
      state.completed_at = new Date().toISOString();
      props.setProperty(NEXUS_BATCH_LAST_RESULT,JSON.stringify(state));
    }
    props.setProperty(NEXUS_BATCH_STATE,JSON.stringify(state));
    return {ok:true,status:state.status,processed:query,completed:state.index,
      total:NEXUS_SEARCH_QUERIES.length,next_query:NEXUS_SEARCH_QUERIES[state.index] || "",
      worker_handoffs:state.worker_handoffs};
  } finally { lock.releaseLock(); }
}

/** Safe status view for dashboard and delegated operators. */
function getBatchStatus() {
  const state = JSON.parse(PropertiesService.getScriptProperties().getProperty(NEXUS_BATCH_STATE) || "{}");
  const index = Number(state.index || 0);
  return {status:state.status || "idle",completed:index,total:NEXUS_SEARCH_QUERIES.length,
    next_query:NEXUS_SEARCH_QUERIES[index] || "",started_at:state.started_at || "",
    completed_at:state.completed_at || "",worker_handoffs:Number(state.worker_handoffs || 0),
    results:state.results || []};
}

/**
 * Replaces only this project's NEXUS discovery trigger with the working
 * batch entry point. Safe to run again: it will not create duplicates.
 */
function installNexusTrigger() {
  ScriptApp.getProjectTriggers().forEach(trigger => {
    const handler = trigger.getHandlerFunction();
    if (handler === "searchTed" || handler === "batchSearch") {
      ScriptApp.deleteTrigger(trigger);
    }
  });
  ScriptApp.newTrigger("batchSearch").timeBased().everyHours(6).create();
  return {ok: true, handler: "batchSearch", schedule: "every 6 hours"};
}

function addContact(input) {
  const oppId = String(input.opportunity_id || "");
  if (!rows_("Opportunities").some(x => String(x.id) === oppId)) throw new Error("Choose an existing opportunity.");
  const email = String(input.email || "").trim();
  if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) throw new Error("Enter a valid business email address.");
  const item = {
    id: Utilities.getUuid(), opportunity_id: oppId, name: String(input.name||""),
    organization: String(input.organization||""), title: String(input.title||""),
    email, source_url: String(input.source_url||""), verified: false,
    notes: String(input.notes||""), created_at: new Date().toISOString()
  };
  append_("Contacts", item);
  return {ok:true,id:item.id};
}

function updateOpportunityStatus(id, status) {
  const allowed = ["discovered","researching","qualified","outreach_ready","in_discussion","proposal_sent","won","lost","on_hold"];
  if (!allowed.includes(status)) throw new Error("Invalid pipeline status.");
  const sh = ensureDatabase_().getSheetByName("Opportunities");
  const data = sh.getDataRange().getValues();
  const headers = data[0].map(String);
  const idCol = headers.indexOf("id");
  const statusCol = headers.indexOf("status") + 1;
  const updatedCol = headers.indexOf("updated_at") + 1;
  for (let i=1;i<data.length;i++) {
    if (String(data[i][idCol]) === String(id)) {
      sh.getRange(i+1,statusCol).setValue(status);
      sh.getRange(i+1,updatedCol).setValue(new Date().toISOString());
      return {ok:true};
    }
  }
  throw new Error("Opportunity not found.");
}

function createGmailDraft(input) {
  const oppId = String(input.opportunity_id || "");
  const contactId = String(input.contact_id || "");
  const contact = rows_("Contacts").find(x => String(x.id) === contactId && String(x.opportunity_id) === oppId);
  if (!contact || !contact.email) throw new Error("Select a contact with a saved email address.");
  const subject = String(input.subject || "").trim();
  const body = String(input.body || "").trim();
  if (!subject || !body) throw new Error("Subject and message are required.");
  if (subject.length > 250 || body.length > 20000) throw new Error("Message is too long.");
  const draft = GmailApp.createDraft(contact.email, subject, body);
  const item = {
    id: Utilities.getUuid(), opportunity_id: oppId, contact_id: contactId,
    recipient: contact.email, subject, body, status: "gmail_draft_created",
    gmail_draft_id: draft.getId(), created_at: new Date().toISOString()
  };
  append_("Outreach", item);
  return {ok:true, status:"gmail_draft_created", recipient:contact.email, sent:false};
}
