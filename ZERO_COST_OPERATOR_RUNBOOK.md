# TEKRON NEXUS — Zero-upfront operator runbook

**Purpose:** run the existing NEXUS stack continuously without TinyFish and without depending on the owner's laptop. This guide deliberately uses the existing Docker Compose deployment and existing task queue; it does not claim that a free cloud VM exists.

## The honest 24/7 rule

A process can run 24/7 only while a real computer or server is powered on, connected to the internet, and has persistent storage. A free scheduler is not a permanent server.

The zero-upfront choices are:

1. **Tekron-controlled spare computer or existing server:** install Docker Engine/Compose and keep it powered on. Use automatic restart and a UPS if available. This is the best zero-hosting-fee option; electricity, internet, hardware, and maintenance are still real costs.
2. **Trusted volunteer/operator-hosted full instance:** provide this runbook and the repository to a trusted operator who agrees to host a complete NEXUS instance. That instance has its own database, artifacts, API token, and secrets. It is a separate installation, not a remote worker attached to Tekron's central queue.
3. **GitHub Actions:** retain it for scheduled discovery and CI, not for a permanent API or worker daemon. Scheduled workflows are best-effort and may be delayed. Private-repository hosted runner minutes are quota-limited.

Do not rely on Fly.io, Render, Railway, or another advertised free trial/credit allowance as a guaranteed $0 always-on host. Credits, card requirements, and overage rules can change. Do not enter a payment method or select a paid plan under Tekron's zero-upfront rule.

## What works without a paid AI/model account

The existing worker supports:
- `procurement_research`: public TED notices without a model key; SAM.gov additionally needs a SAM API key.
- `web_research`: read-only public page search/extraction with the bundled Playwright Chromium; no model key required.
- `text` and `deep_research`: require a working OpenAI-compatible model API key. The default `openrouter/free` route is not guaranteed to be available, unlimited, or permanently free.

The API and worker can therefore stay running with the model key blank, and the no-model procurement/web-research modes remain usable. Do not advertise unlimited AI generation as free.

### Free.ai as an optional model provider

Free.ai publishes an OpenAI-compatible API at `https://api.free.ai/v1`. The provider advertises a free pool of 30,000 tokens per day and a free-plan API cap of 1,000 requests per month. NEXUS now accepts `FREE_AI_API_KEY`; when it is the only provider key set, the worker defaults to `auto-coding` at that endpoint. Explicit `NEXUS_LLM_BASE_URL` and `NEXUS_LLM_MODEL` settings override those defaults.

Free.ai's free pool is useful for limited text-agent work, not a permanent 24/7 compute host. It does not remove the need for a persistent NEXUS server. Capacity may be unavailable, the daily pool and monthly request cap can be exhausted, and the provider documents 503/402/429 failure conditions. Do not configure paid models, token packs, or upgrades under Tekron's zero-upfront rule.

**Confidentiality caution:** Free.ai's privacy policy says prompts are processed by its servers, and that when its own servers are overloaded or unavailable, a chat request may be routed to an external AI provider. Do not send Tekron's unreleased CAD, patent-sensitive designs, credentials, customer records, or other confidential information through this provider. Restrict initial use to public-source research and non-confidential drafts.

## Single-host install

Requirements: a supported Linux computer/server, Docker Engine, Docker Compose plugin, outbound internet access, and persistent disk space. Docker Desktop can be used for a local Windows test, but the host must remain awake for continuous service.

1. Clone the private repository on the host and enter its directory:
   ```bash
   git clone https://github.com/Tekron-robotics/tekron-nexus.git
   cd tekron-nexus
   ```
2. Create the environment file and a unique owner token:
   ```bash
   cp .env.example .env
   python3 -c "import secrets; print(secrets.token_urlsafe(48))"
   ```
   Put the generated value in `NEXUS_API_TOKEN` in `.env`. Keep the file private. Leave model keys blank to use only the no-model modes. Add `SAM_API_KEY` only if Tekron has one.
3. Validate configuration and start:
   ```bash
   docker compose config --quiet
   docker compose up -d --build
   docker compose ps
   docker compose logs --tail=100 api worker
   curl http://127.0.0.1:8000/health
   ```
4. Confirm the API health check passes and both `api` and `worker` stay healthy. Submit a small `web_research` or `procurement_research` task through the authenticated dashboard/API and confirm its Markdown artifact can be downloaded.
5. Keep port 8000 bound to localhost. For remote owner access, use a properly configured HTTPS reverse proxy or private VPN. Do not expose port 8000 directly to the public internet.
6. Enable Docker to start at boot and ensure the host does not sleep. The Compose services already use `restart: unless-stopped`.

## Operator handoff / additional host

A trusted operator can host a **separate full NEXUS installation** using the steps above. Before handoff:
- Give repository access only to a person authorized to see this private source.
- The operator generates and retains their own `NEXUS_API_TOKEN`; do not send Tekron's owner token.
- The operator must use their own persistent volume and must not share or copy Tekron's `.env`, database, customer tokens, provider keys, or artifact volume.
- Record who controls the host, backups, logs, and shutdown process.
- Treat the operator as having administrator-level access to everything stored on that instance.

**Important architecture boundary:** the current worker reads the SQLite database and artifact directory mounted beside the API. It is not a secure remote worker protocol. Do not point an independently hosted worker at the central Tekron database over a network share, and do not give outside operators database access. Multiple independently hosted operators do not currently pool compute into one shared task queue. A central distributed-worker feature needs a separate authenticated HTTPS claim/heartbeat/result API, per-worker credentials, revocation, rate limits, artifact upload, and tenant-safe authorization before it can be enabled.

## Delegated Google Apps Script workers

The Apps Script procurement collector now uses a durable checkpoint and one category per execution, rather than attempting all eight TED searches inside one six-minute run. The six-hour trigger starts a batch; one-minute worker triggers resume the next category. The project-wide Apps Script lock prevents two accounts from processing the same slice simultaneously.

To add two, three, or four trusted operators:
1. Share the Apps Script project and its private `TEKRON NEXUS Data` spreadsheet with each operator as Editor.
2. Each operator runs `installNexusWorker` once from the Apps Script editor under their own Google account and approves the requested scopes.
3. Each account owns its own one-minute trigger and contributes execution capacity. Triggers execute as their creator; they do not require the Tekron owner's laptop to be on.
4. Operators can run `uninstallNexusWorker` to remove only their own worker trigger. Shared checkpoints remain intact.
5. Do not give operators the owner's credentials, provider API keys, Docker `.env`, private customer data, or unreleased engineering files.

This is cooperative scheduled execution, not a continuously running remote shell or a shared Docker worker queue. Apps Script triggers are best-effort and subject to per-account quotas and six-minute per-execution limits. One category is processed per invocation to keep each slice short; a later trigger resumes if an invocation stops.

## Backups and updates

- Back up the Docker volume `nexus_data` and test restoration before production use. Keep encrypted off-host backups under Tekron control.
- Never back up `.env` to a public repository or send it to an operator.
- Update only after reviewing the change: `git pull --ff-only`, then `docker compose up -d --build`.
- Inspect `docker compose ps` and logs after every update.
- Do not run multiple copies against one SQLite database over network storage.

## Commercial and security status

The repository currently has owner/customer API-token workspaces, but no finished email/password identity, team roles, customer self-service signup, subscription checkout, payment webhooks, production monitoring, or support console. Its browser agent is read-only; it does not log into sites, click controls, submit forms, send messages, make purchases, or change external accounts.

Keep NEXUS private and pilot-only. Do not publish subscription prices, accept payment for NEXUS access, or promise Manus-equivalent computer use until those features are implemented, security-reviewed, deployed, and end-to-end tested. Existing Payhip mini-games sales are separate and do not grant NEXUS access.

## Current official limits to remember

- GitHub Actions is useful for CI and periodic jobs, not as a continuous server. Private repository hosted-runner usage is subject to plan quotas; public-repository free runner terms are different.
- GitHub-hosted jobs have execution limits, and scheduled jobs can be delayed. A self-hosted GitHub runner still requires an always-on computer/server supplied by the operator.
- No provider free-tier allowance should be treated as a permanent uptime guarantee. Re-check the provider's official terms before any deployment decision.
