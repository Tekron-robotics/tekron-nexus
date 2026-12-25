import asyncio
import json

from scripts import harvest


def test_collect_filters_expired_deadlines_and_marks_unknown_deadlines(tmp_path, monkeypatch):
    output = tmp_path / "opportunities.json"
    monkeypatch.setattr(harvest, "OUT", output)
    monkeypatch.setattr(harvest, "QUERIES", ["robotics"])

    async def fake_ted(query, limit):
        return [
            {
                "title": "Expired notice",
                "source": "TED",
                "source_url": "https://example.test/expired",
                "deadline": "2020-01-01T12:00:00Z",
                "verification": "unverified",
            },
            {
                "title": "Open notice",
                "source": "TED",
                "source_url": "https://example.test/open",
                "deadline": "2099-01-01T12:00:00Z",
                "verification": "unverified",
            },
            {
                "title": "No deadline notice",
                "source": "TED",
                "source_url": "https://example.test/unknown",
                "deadline": None,
                "verification": "unverified",
            },
        ]

    monkeypatch.setattr(harvest, "search_ted", fake_ted)
    asyncio.run(harvest.collect())

    payload = json.loads(output.read_text(encoding="utf-8"))
    urls = {item["source_url"] for item in payload["opportunities"]}
    assert urls == {"https://example.test/open"}
    assert payload["expired_deadlines_filtered"] == 1
    assert payload["missing_deadline_records"] == 1
    assert payload["needs_review_count"] == 1
    unknown = next(item for item in payload["needs_review"] if item["source_url"].endswith("/unknown"))
    assert unknown["deadline_status"] == "not_provided_check_original_notice"
