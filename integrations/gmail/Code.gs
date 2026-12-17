/**
 * TEKRON NEXUS Gmail draft bridge.
 *
 * Deploy as a Web App:
 *   Execute as: Me
 *   Who has access: Anyone
 * Then set Script Property NEXUS_WEBHOOK_TOKEN to the same long random value
 * configured in the Nexus server environment.
 *
 * This bridge creates drafts only. It deliberately has no sendEmail/send method.
 */
function doPost(e) {
  try {
    const input = JSON.parse((e && e.postData && e.postData.contents) || "{}");
    const expected = PropertiesService.getScriptProperties().getProperty("NEXUS_WEBHOOK_TOKEN");
    if (!expected || !input.token || !constantTimeEqual_(String(input.token), String(expected))) {
      return json_({ ok: false, error: "Unauthorized" });
    }
    if (input.action !== "create_draft") {
      return json_({ ok: false, error: "Unsupported action" });
    }
    const to = String(input.to || "").trim();
    const subject = String(input.subject || "").trim();
    const body = String(input.body || "");
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(to)) {
      return json_({ ok: false, error: "A valid recipient email is required" });
    }
    if (!subject || !body || subject.length > 250 || body.length > 20000) {
      return json_({ ok: false, error: "Subject/body missing or too long" });
    }
    const draft = GmailApp.createDraft(to, subject, body);
    return json_({ ok: true, draftId: draft.getId(), sent: false });
  } catch (err) {
    return json_({ ok: false, error: String(err && err.message || err) });
  }
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value))
    .setMimeType(ContentService.MimeType.JSON);
}

function constantTimeEqual_(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
