from app.main import score_opportunity


def test_high_value_opportunity_scores_higher():
    high = score_opportunity({"estimated_value": 2_000_000, "deadline": "2027-01-20", "buyer": "Public buyer", "source_url": "https://example.gov/tender/1", "description": "Robotics procurement", "verification": "verified", "category": "procurement"})
    low = score_opportunity({"estimated_value": 100, "verification": "unverified"})
    assert high > low
    assert high <= 100


def test_unverified_lead_does_not_get_verification_points():
    verified = score_opportunity({"verification": "verified"})
    unverified = score_opportunity({"verification": "unverified"})
    assert verified - unverified == 20
