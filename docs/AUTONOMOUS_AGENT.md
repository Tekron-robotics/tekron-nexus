# TEKRON NEXUS — AUTONOMOUS AGENT (MANUS-CLASS) INSTALLATION
**Installed:** 2026-12-26 | **Owner:** Tekron Robotics LLC | **100% independent implementation**

## What was installed
| Component | File | What it does |
|---|---|---|
| Autonomous runtime | `app/agents/autonomous.py` | Plan → act → observe → verify loop with bounded sandboxed tools: `plan`, `read_file`, `write_file`, `run_python` (isolated subprocess, timeout, secrets stripped), `web_search` (read-only browser with private-IP/SSRF guard), `verify` (SHA-256 evidence). Optional adaptive LLM planner (`NEXUS_AUTONOMOUS_LLM=1`). |
| Worker integration | `app/worker.py` | Routes `payload.agent` = `autonomous` / `manus_class` / `general_agent` to `AutonomousAgent`; preserves lease heartbeat and artifact registration. |
| Public console | `docs/nexus-agent.html` | Manus-style task console: Lili reference verification against `confirmed_payments.json` (fail-closed), task composer, agent mode selector, live step log, artifact download links, approval status. |
| Tests | `tests/test_autonomous.py` | Tool loop, verification, external-action approval gate, path-traversal block, Python sandbox. All 4 checks passed via direct harness (pytest dependency not installed on this PC). |

## How to run the full backend on this computer
```powershell
cd C:\Users\sprub\tekron-nexus
python -m pip install -r requirements.txt
uvicorn app.main:app --host 127.0.0.1 --port 8000
# in a second terminal:
python -m app.worker
```
Then open `https://tekron-robotics.github.io/tekron-nexus/nexus-agent.html`, verify a bank-confirmed Lili reference, keep API endpoint `http://127.0.0.1:8000`, and submit a task with mode **Autonomous**.

**Important status:** the GitHub Pages console and fail-closed Lili portal are **live**. The FastAPI backend is **installed and code-tested but not hosted as a production service** (no `requirements.txt` packages installed on this PC, no deployed server). Do not describe backend task execution as live until `uvicorn` + worker are running and a task completes.

## Commercial positioning (honest, "no limits" without breaking the law)
- **Unlimited work on Tekron's own infrastructure:** no per-seat subscriptions, no task caps imposed by a third-party vendor, no marketplaces taking a cut, no equity dilution — 100% Tekron-owned.
- **Safety boundaries are product features, not "limits":** human approval for email/publishing/account creation/payments; manual bank reconciliation for Lili fulfillment; fail-closed access; sandboxed execution; no credentials in logs or artifacts.
- Payments: Lili business account only. **The older `https://lili.co/pay/bryan-spruce-tekron` URL returned HTTP 404 and was removed on 2026-12-26.** Bryan must generate a real invoice payment link in Lili Invoicing (`https://pay.lili.co/...`) and paste it into `docs/index.html` and `docs/nexus-agent.html`. Entering a reference ID never authorizes access by itself.

## Related: Tekron AI Agent installation
The matching OpenCode-style runtime is installed in `C:\Users\sprub\Documents\tekron-agent\tekron\autonomous.py` and wired into `tekron\workers.py` as task kinds `autonomous` and `nexus_status`, so the two running `agent.py` workers can execute multi-step tool tasks and publish verified artifacts into `workspace/autonomous_runs/`.
