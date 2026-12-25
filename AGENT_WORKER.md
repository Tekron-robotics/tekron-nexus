# NEXUS agent worker: first execution slice

This branch adds a provider-neutral, OpenAI-compatible **text task worker**.

## Run

Install the existing requirements, then set environment variables:

- `NEXUS_DB=nexus.db` (must point to the same persistent SQLite database used by the API)
- `NEXUS_LLM_API_KEY` (or `OPENROUTER_API_KEY`)
- `NEXUS_LLM_BASE_URL=https://openrouter.ai/api/v1` (default)
- `NEXUS_LLM_MODEL=openrouter/free` (default; provider availability and free limits are not guaranteed)
- Optional: `NEXUS_WORKER_POLL_SECONDS=10`

Start with `python -m app.worker` in a separate process/container from the API.

Submit tasks through `POST /api/tasks`. The worker claims queued, approved tasks and stores the generated text in the task result. Use `GET /api/tasks/{task_id}` to retrieve it.

## Honest scope

This is a first execution slice, not a Manus replacement. It performs one text-generation call per task. It has no browser, shell, filesystem, email-send, payment, or computer-use tools; it cannot complete tasks requiring those actions. Provider output is not independently fact-checked. The task engine's existing approval gate remains in place.

Do not expose the existing API publicly: authentication and tenant isolation are still launch blockers. The worker and API must share a durable database; separate ephemeral GitHub Actions jobs will not provide that. A persistent host/volume is required for always-on execution. No paid plan or billing service is enabled by this change.
