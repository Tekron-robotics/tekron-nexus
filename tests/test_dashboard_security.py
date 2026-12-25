


def test_dashboard_escapes_all_user_controlled_opportunity_fields(client):
    html = client.get("/").text
    assert "esc(o.title)" in html
    assert "esc(o.buyer||'—')" in html
    assert "esc(o.currency)" in html
    assert "esc(o.status)" in html
    assert "esc(o.verification)" in html
