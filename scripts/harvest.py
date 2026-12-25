"""Scheduled, source-attributed public opportunity collector for TEKRON NEXUS.

Runs without a laptop. TED is anonymous; SAM.gov is added when SAM_API_KEY is
configured in GitHub Actions secrets. Results are snapshots, never treated as
verified bids or buyer commitments.
"""
import asyncio
import json
import os
from datetime import date, datetime, timezone
from pathlib import Path

from app.sources import search_sam, search_ted

QUERIES = [
    "robotics",
    "automation",
    "construction",
    "energy",
    "logistics",
    "healthcare",
    "utilities",
    "public safety",
]
OUT = Path(os.getenv("NEXUS_SNAPSHOT", "data/opportunities.json"))


async def collect():
    gathered = []
    source_stats = {}
    for query in QUERIES:
        try:
            records = await search_ted(query, limit=40)
            gathered.extend(records)
            source_stats[f"TED:{query}"] = {"status": "ok", "records": len(records)}
        except Exception as exc:
            source_stats[f"TED:{query}"] = {
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}"[:300],
            }
        if os.getenv("SAM_API_KEY"):
            try:
                records = await search_sam(query, limit=40)
                gathered.extend(records)
                source_stats[f"SAM.gov:{query}"] = {"status": "ok", "records": len(records)}
            except Exception as exc:
                source_stats[f"SAM.gov:{query}"] = {
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}"[:300],
                }

    # Drop notices with an explicitly expired submission deadline. Keep records
    # with no deadline, but label them as needing manual eligibility verification.
    today = datetime.now(timezone.utc).date()
    eligible_window = []
    expired_filtered = 0
    no_deadline = 0
    for item in gathered:
        raw_deadline = str(item.get("deadline") or "").strip()
        if not raw_deadline:
            item["deadline_status"] = "not_provided_check_original_notice"
            no_deadline += 1
            eligible_window.append(item)
            continue
        try:
            parsed = datetime.fromisoformat(raw_deadline.replace("Z", "+00:00"))
            deadline_date = parsed.date()
        except ValueError:
            try:
                deadline_date = date.fromisoformat(raw_deadline[:10])
            except ValueError:
                item["deadline_status"] = "unparseable_check_original_notice"
                eligible_window.append(item)
                continue
        if deadline_date < today:
            expired_filtered += 1
            continue
        item["deadline_status"] = "future_deadline_check_original_notice"
        eligible_window.append(item)

    deduped = {}
    for item in eligible_window:
        url = item.get("source_url")
        key = url or "|".join([
            str(item.get("source", "")),
            str(item.get("title", "")).strip().lower(),
            str(item.get("buyer", "")).strip().lower(),
        ])
        if key not in deduped:
            deduped[key] = item

    payload = {
        "product": "TEKRON NEXUS",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "queries": QUERIES,
        "source_stats": source_stats,
        "count": len(deduped),
        "expired_deadlines_filtered": expired_filtered,
        "missing_deadline_records": no_deadline,
        "verification_policy": "All imported opportunities remain unverified until checked against the original notice; missing deadlines require manual eligibility checks.",
        "opportunities": list(deduped.values()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Collected {len(gathered)} source rows; saved {len(deduped)} unique opportunities to {OUT}")
    for name, stat in source_stats.items():
        print(f"{name}: {stat}")


if __name__ == "__main__":
    asyncio.run(collect())
