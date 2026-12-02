"""L6: one user's data must not show through shared tables or defaults."""
from app.config import Settings


def test_ai_categorization_is_off_unless_enabled(monkeypatch):
    monkeypatch.delenv("ENABLE_AI_CATEGORIZATION", raising=False)
    assert Settings(_env_file=None).enable_ai_categorization is False
    monkeypatch.setenv("ENABLE_AI_CATEGORIZATION", "true")
    assert Settings(_env_file=None).enable_ai_categorization is True


def _zillow_result():
    return {"current_value": 500000, "zillow_id": "zpid-42", "zillow_url": "https://example.com/42"}


def test_two_users_can_track_the_same_home(db, make_user, client_as, monkeypatch):
    from app.models import Property
    from app.services.zillow_service import zillow_service

    async def fake_search(*args, **kwargs):
        return _zillow_result()

    monkeypatch.setattr(zillow_service, "search_property", fake_search)
    first, second = make_user(), make_user()
    body = {"address": "1 Main St", "city": "Springfield", "state": "IL", "zip_code": "62701"}

    for user in (first, second):
        response = client_as(user).post("/properties/", json=body)
        assert response.status_code == 200, response.text
        assert response.json()["zillow_id"] == "zpid-42"
        assert float(response.json()["current_value"]) == 500000

    assert db.query(Property).filter(Property.zillow_id == "zpid-42").count() == 2


def test_property_is_still_saved_when_zillow_fails(db, make_user, client_as, monkeypatch):
    from app.services.zillow_service import zillow_service

    async def broken_search(*args, **kwargs):
        raise RuntimeError("upstream timeout with api key abc")

    monkeypatch.setattr(zillow_service, "search_property", broken_search)
    response = client_as(make_user()).post("/properties/", json={"address": "2 Main St"})
    assert response.status_code == 200, response.text
    assert response.json()["address"] == "2 Main St"
    assert "abc" not in response.text
