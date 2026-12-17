"""Scheduled, source-attributed public opportunity collector for TEKRON NEXUS.

Runs without a laptop. TED is anonymous; SAM.gov is added when SAM_API_KEY is
configured in GitHub Actions secrets. Results are snapshots, never treated as
verified bids or buyer commitments.
"""
import asyncio
import json
import os
from datetime import datetime, timezone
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

    deduped = {}
    for item in gathered:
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
        "verification_policy": "All imported opportunities remain unverified until checked against the original notice.",
        "opportunities": list(deduped.values()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Collected {len(gathered)} source rows; saved {len(deduped)} unique opportunities to {OUT}")
    for name, stat in source_stats.items():
        print(f"{name}: {stat}")


if __name__ == "__main__":
    asyncio.run(collect())
