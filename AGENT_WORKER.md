# TEKRON NEXUS agent worker

The worker supports two task modes behind the shared `TaskAgent` contract.

## Task modes

- `text`: OpenAI-compatible text generation. Requires `NEXUS_LLM_API_KEY` or `OPENROUTER_API_KEY`.
- `procurement_research`: read-only search of the official TED Search API and SAM.gov opportunities API. TED works without a key; SAM.gov requires `SAM_API_KEY`. It can run without a model-provider key.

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

Use `GET /api/tasks/{task_id}` to read status, events, and artifact metadata. Generated Markdown deliverables are stored in `NEXUS_ARTIFACTS_DIR`; download them through the authenticated task-artifact endpoint.

## Runtime configuration

- `NEXUS_DB=/data/nexus.db` — must be the same persistent SQLite database used by the API.
- `NEXUS_ARTIFACTS_DIR=/data/artifacts` — must be shared by API and worker.
- `NEXUS_LLM_API_KEY` or `OPENROUTER_API_KEY` — required only for `text` tasks.
- `NEXUS_LLM_BASE_URL=https://openrouter.ai/api/v1` (default).
- `NEXUS_LLM_MODEL=openrouter/free` (default; free model availability and quotas are not guaranteed).
- `SAM_API_KEY` — optional; enables the SAM.gov source.
- `NEXUS_WORKER_POLL_SECONDS=10` (default).

Start with `python -m app.worker` in a separate process/container from the API. The repository's Docker Compose stack starts both services with the same persistent volume.

## Honest scope

This is not yet a Manus replacement. Procurement research is limited to official TED and SAM.gov APIs; it is not a general-purpose browser and cannot fill forms, log into websites, send email, make purchases, sign contracts, or change external accounts. The text mode has no external tools. Model-generated content and procurement leads are not independently fact-checked; procurement records remain marked unverified until a human checks the official notice.

The API requires a strong `NEXUS_API_TOKEN` for `/api/*`, but that is single-owner protection, not customer accounts or tenant isolation. Do not expose it as a commercial multi-user SaaS until per-user identity, tenant separation, roles, rate limits, billing, and production monitoring are implemented. A persistent cloud host is still required for operation while the owner's laptop is off. No paid hosting or billing service is enabled.
