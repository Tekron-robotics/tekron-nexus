from app.sources import normalize_sam, normalize_ted


def test_ted_normalization_preserves_source_and_unverified_status():
    item = normalize_ted({
        "publication-number": "123456-2026",
        "title": {"eng": "Autonomous infrastructure inspection"},
        "buyer-name": "Example Authority",
        "estimated-value": {"amount": "1250000", "currency": "EUR"},
        "deadline-date": "2027-02-01",
    })
    assert item["source"] == "TED"
    assert item["title"] == "Autonomous infrastructure inspection"
    assert item["estimated_value"] == 1250000
    assert item["currency"] == "EUR"
    assert item["verification"] == "unverified"
    assert "123456-2026" in item["source_url"]


def test_sam_normalization_uses_official_notice_reference():
    item = normalize_sam({
        "title": "Robotics maintenance services",
        "noticeId": "abc123",
        "fullParentPathName": "Example Department",
        "responseDeadLine": "2027-01-15",
    })
    assert item["source"] == "SAM.gov"
    assert item["buyer"] == "Example Department"
    assert item["source_url"] == "https://sam.gov/opp/abc123/view"
    assert item["verification"] == "unverified"



def test_ted_normalization_unwraps_currency_code_list():
    item = normalize_ted({
        "publication-number": "654321-2026",
        "notice-title": "Industrial robotics equipment",
        "total-value": "420000",
        "total-value-cur": ["DKK"],
    })
    assert item["currency"] == "DKK"
    assert item["estimated_value"] == 420000
