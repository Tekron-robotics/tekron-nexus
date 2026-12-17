"""Public procurement source adapters for TEKRON NEXUS.

TED Search API is public and does not require a key.
SAM.gov Get Opportunities API requires a user API key (SAM_API_KEY).
"""
import os
from datetime import date, timedelta
from typing import Any
import httpx

TED_SEARCH_URL = "https://api.ted.europa.eu/v3/notices/search"
SAM_SEARCH_URL = "https://api.sam.gov/opportunities/v2/search"


def _first(obj: dict, *keys):
    for key in keys:
        value = obj.get(key)
        if value not in (None, ""):
            return value
    return None


def _nested(obj: dict, *path):
    cur: Any = obj
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    return cur


def normalize_ted(record: dict) -> dict:
    """Map a TED result to the NEXUS opportunity schema without inventing facts."""
    notice_id = _first(record, "publication-number", "publicationNumber", "notice-number", "noticeNumber", "id")
    title = _first(record, "title", "notice-title", "noticeTitle")
    if isinstance(title, dict):
        title = _first(title, "eng", "en", "value") or next(iter(title.values()), None)
    buyer = _first(record, "buyer-name", "buyerName", "contracting-authority-name", "contractingAuthorityName")
    if isinstance(buyer, dict):
        buyer = _first(buyer, "eng", "en") or next(iter(buyer.values()), None)
        if isinstance(buyer, list):
            buyer = buyer[0] if buyer else None
    value = _first(record, "estimated-value", "estimatedValue", "total-value", "totalValue")
    currency = _first(record, "estimated-value-currency", "total-value-cur", "currency", "estimatedValueCurrency") or "EUR"
    if isinstance(currency, (list, tuple)):
        currency = currency[0] if currency else "EUR"
    if isinstance(currency, dict):
        currency = _first(currency, "code", "value", "currency") or "EUR"
    if isinstance(value, dict):
        currency = _first(value, "currency") or currency
        value = _first(value, "amount", "value")
    links = record.get("links") if isinstance(record.get("links"), dict) else {}
    html_links = links.get("html") if isinstance(links.get("html"), dict) else {}
    link = _first(record, "url", "notice-url", "noticeUrl") or _first(html_links, "ENG", "eng")
    if not link and notice_id:
        link = f"https://ted.europa.eu/en/notice/-/detail/{notice_id}"
    deadline = _first(record, "deadline-date", "deadlineDate", "submission-deadline", "submissionDeadline", "deadline-receipt-request")
    if isinstance(deadline, list):
        deadline = deadline[0] if deadline else None
    region = _first(record, "place-of-performance", "placeOfPerformance", "country", "buyer-country")
    if isinstance(region, list):
        region = region[0] if region else None
    if isinstance(region, dict):
        region = _first(region, "country-name", "countryName", "name", "description")
    description = _first(record, "description", "short-description", "shortDescription")
    return {
        "title": str(title or f"TED procurement notice {notice_id or 'without title'}")[:300],
        "buyer": str(buyer)[:300] if buyer else None,
        "source": "TED",
        "source_url": link,
        "region": str(region)[:200] if region else "European Union / see notice",
        "category": "Public procurement",
        "estimated_value": float(value) if value not in (None, "") and str(value).replace(".", "", 1).isdigit() else None,
        "currency": str(currency)[:8],
        "deadline": str(deadline)[:40] if deadline else None,
        "description": str(description)[:4000] if description else f"TED publication reference: {notice_id}" if notice_id else "Imported from TED Search API.",
        "verification": "unverified",
    }


def normalize_sam(record: dict) -> dict:
    title = _first(record, "title", "solicitationTitle") or "SAM.gov opportunity"
    buyer = _first(record, "fullParentPathName", "department", "subtier", "office")
    value = _first(record, "estimatedTotalValue", "award", "estimatedValue")
    if isinstance(value, dict):
        value = _first(value, "amount", "value")
    link = _first(record, "uiLink", "additionalInfoLink")
    notice_id = _first(record, "noticeId", "solicitationNumber")
    if not link and notice_id:
        link = f"https://sam.gov/opp/{notice_id}/view"
    pop = _nested(record, "placeOfPerformance", "country", "name") or _nested(record, "data", "placeOfPerformance", "country", "name")
    deadline = _first(record, "responseDeadLine", "responseDeadline")
    description = _first(record, "description", "synopsis")
    return {
        "title": str(title)[:300],
        "buyer": str(buyer)[:300] if buyer else None,
        "source": "SAM.gov",
        "source_url": link,
        "region": str(pop or "United States / see notice")[:200],
        "category": "Federal procurement",
        "estimated_value": float(value) if value not in (None, "") and str(value).replace(".", "", 1).isdigit() else None,
        "currency": "USD",
        "deadline": str(deadline)[:40] if deadline else None,
        "description": str(description)[:4000] if description else f"SAM.gov notice reference: {notice_id}" if notice_id else "Imported from SAM.gov Get Opportunities API.",
        "verification": "unverified",
    }


async def search_ted(query: str, limit: int = 50) -> list[dict]:
    """Search published TED notices. Search API is anonymous per official docs."""
    # TED requires an expert-search expression and a non-empty fields projection.
    # Treat ordinary dashboard terms as full-text search; preserve explicit DSL.
    expert_query = query if any(op in query for op in ("=", "~", " IN ", " AND ", " OR ", " NOT ")) else f'FT~"{query.replace(chr(34), "")}"'
    # Keep the live deal feed focused on recent notices rather than historic awards.
    recent_floor = (date.today() - timedelta(days=180)).strftime("%Y%m%d")
    if "publication-date" not in expert_query:
        expert_query = f"({expert_query}) AND publication-date >= {recent_floor}"
    body = {
        "query": expert_query,
        "fields": [
            "publication-number", "notice-title", "buyer-name", "buyer-country",
            "publication-date", "deadline-receipt-request", "notice-type",
            "total-value", "total-value-cur"
        ],
        "limit": min(max(limit, 1), 100),
        "page": 1,
        "scope": "ALL",
    }
    async with httpx.AsyncClient(timeout=35, follow_redirects=True) as client:
        response = await client.post(TED_SEARCH_URL, json=body, headers={"Accept": "application/json"})
        response.raise_for_status()
        payload = response.json()
    records = payload if isinstance(payload, list) else (
        payload.get("notices") or payload.get("results") or payload.get("data") or payload.get("documents") or []
    )
    if isinstance(records, dict):
        records = records.get("results") or records.get("items") or []
    return [normalize_ted(r) for r in records if isinstance(r, dict)]


async def search_sam(keyword: str, limit: int = 50) -> list[dict]:
    """Search current SAM.gov notices. Requires SAM_API_KEY from the environment."""
    api_key = os.getenv("SAM_API_KEY")
    if not api_key:
        raise RuntimeError("SAM_API_KEY is not configured. Create a free public API key in SAM.gov Account Details and set it as a secret.")
    today = date.today()
    params = {
        "api_key": api_key,
        "postedFrom": (today - timedelta(days=30)).strftime("%m/%d/%Y"),
        "postedTo": today.strftime("%m/%d/%Y"),
        "limit": min(max(limit, 1), 1000),
        "offset": 0,
        "ptype": "o,k,p",
    }
    if keyword:
        params["title"] = keyword
    async with httpx.AsyncClient(timeout=35, follow_redirects=True) as client:
        response = await client.get(SAM_SEARCH_URL, params=params, headers={"Accept": "application/json"})
        response.raise_for_status()
        payload = response.json()
    records = payload.get("opportunitiesData") or payload.get("opportunities") or payload.get("data") or []
    return [normalize_sam(r) for r in records if isinstance(r, dict)]
