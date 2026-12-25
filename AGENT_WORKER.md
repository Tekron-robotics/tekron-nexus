# TEKRON NEXUS agent worker

The worker supports two task modes behind the shared `TaskAgent` contract.

## Task modes

- `text`: OpenAI-compatible text generation. Requires `NEXUS_LLM_API_KEY`, `FREE_AI_API_KEY`, or `OPENROUTER_API_KEY`.
- `procurement_research`: read-only search of the official TED Search API and SAM.gov opportunities API. TED works without a key; SAM.gov requires `SAM_API_KEY`.
- `web_research`: read-only public-web search and page extraction using an isolated Playwright Chromium browser. It can run without a model-provider key.
- `deep_research`: coordinates a read-only browser researcher, a text synthesis agent, and a separate evidence-review agent. It requires a model-provider key and makes two model calls; it appends the original source report and review to the artifact. The review is not independent fact verification.

Submit tasks through the authenticated `POST /api/tasks` endpoint. Example payload for a procurement research task:

```json
{
  "title": "Research robotics procurement",
  "objective": "Find recent public procurement notices for robotics inspection",
  "payload": {
    "agent": "procurement_research",
    "query": "robotics inspection",
    "limit": 25
  }
}
```

Use `GET /api/tasks/{task_id}` to read status, events, and artifact metadata. Generated Markdown deliverables are stored in `NEXUS_ARTIFACTS_DIR`; download them through the authenticated task-artifact endpoint. For web research, provide `payload.query` or `payload.urls`; private task context is not sent to public search engines.

## Runtime configuration

- `NEXUS_DB=/data/nexus.db` — must be the same persistent SQLite database used by the API.
- `NEXUS_ARTIFACTS_DIR=/data/artifacts` — must be shared by API and worker.
- `FREE_AI_API_KEY` — optional Free.ai key; if set alone, defaults to `https://api.free.ai/v1` and `auto-coding`. Free.ai advertises 30,000 tokens/day and 1,000 API requests/month on its free tier; availability and capacity are provider-controlled, not guaranteed.
- `NEXUS_LLM_API_KEY` or `OPENROUTER_API_KEY` — alternative OpenAI-compatible provider credentials, required only for `text` tasks.
- `NEXUS_LLM_BASE_URL` and `NEXUS_LLM_MODEL` — optional overrides. With only `FREE_AI_API_KEY`, defaults are Free.ai's OpenAI-compatible endpoint and `auto-coding`; otherwise the existing OpenRouter defaults remain.
- `SAM_API_KEY` — optional; enables the SAM.gov source.
- Browser research uses the bundled Chromium install in Docker; it accepts only public HTTP/HTTPS destinations, GET/HEAD requests, and standard ports. JavaScript is disabled, and local/private network addresses are blocked.
- `NEXUS_WORKER_POLL_SECONDS=10` (default).
- `NEXUS_WORKER_HEARTBEAT_SECONDS=30` (default; lease renewals are bounded to 5–60 seconds).

Start with `python -m app.worker` in a separate process/container from the API. The repository's Docker Compose stack starts both services with the same persistent volume.

## Honest scope

This is not yet a Manus replacement. Procurement research is limited to official TED and SAM.gov APIs. Web research can search public pages and read page text, but it cannot click controls, log into websites, fill forms, send email, make purchases, sign contracts, or change external accounts. The browser is read-only, JavaScript-disabled, and network-restricted. The text mode has no external tools. Model-generated content and procurement leads are not independently fact-checked; procurement records remain marked unverified until a human checks the official notice.

The API requires a strong `NEXUS_API_TOKEN` for owner administration. The owner can issue separate customer API tokens; each customer token is isolated to its own SQLite workspace, and the worker scans active tenant databases. This is API-key-based isolation, not email/password identity, team roles, customer self-service, or subscription billing. Do not expose it as a public commercial SaaS until those pieces, rate limits, and production monitoring are implemented. A persistent cloud host is still required for operation while the owner's laptop is off. No paid hosting or billing service is enabled.

### Public-web task example

```json
{
  "title": "Research public robotics inspection market",
  "objective": "Find public sources about robotics inspection systems",
  "payload": {
    "agent": "web_research",
    "query": "public robotics inspection systems market",
    "max_pages": 5
  }
}
```

To read specific pages instead of searching, supply `"urls": ["https://example.org/page"]` in the payload. Only public HTTP/HTTPS pages on standard ports are allowed.

### Deep research mode

Choose `deep_research` when a task needs both public source gathering and a synthesized report. The browser agent reads up to five public pages, the synthesis agent analyzes only the retrieved source report, and a third agent reviews the draft against the same source record for unsupported claims, invalid citations, contradictions, and missing caveats. The artifact contains the synthesis, review, and original source record. This adds a second model call and may consume additional provider quota. Retrieved page text is treated as untrusted data. The review is a model-assisted quality check, not independent fact-checking.


## Google Gemini provider (free-tier option)

Set `GEMINI_API_KEY` from Google AI Studio. With that key and no explicit
`NEXUS_LLM_BASE_URL` or `NEXUS_LLM_MODEL`, the worker uses Google's
OpenAI-compatible endpoint `https://generativelanguage.googleapis.com/v1beta/openai`
and model `gemini-3.8-flash`. The provider can be overridden with the
existing `NEXUS_LLM_BASE_URL`, `NEXUS_LLM_MODEL`, and
`NEXUS_LLM_API_KEY` settings. Never commit the key to Git. Gemini free-tier
availability and request limits are controlled by Google and may vary by model
and project; do not enable Cloud Billing for this zero-cost deployment.
