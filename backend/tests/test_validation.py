from fastapi.testclient import TestClient

from app.main import app
from app.services.airports import RouteValidationError, validate_pk_route

client = TestClient(app)


def test_domestic_pair_accepted():
    result = validate_pk_route("KHI", "LHE")
    assert result["ok"] is True
    assert result["origin"]["iso_country"] == "PK"
    assert result["destination"]["iata_code"] == "LHE"


def test_international_rejected_with_zero_credits():
    try:
        validate_pk_route("LHE", "DXB")
        assert False, "expected rejection"
    except RouteValidationError as exc:
        assert exc.code == "DOMESTIC_ONLY"
        assert exc.details["credits_spent"] == 0


def test_unknown_code_rejected():
    try:
        validate_pk_route("KHI", "ZZZ")
        assert False, "expected rejection"
    except RouteValidationError as exc:
        assert exc.code == "UNKNOWN_AIRPORT"
        assert exc.details["credits_spent"] == 0


def test_search_endpoint_rejects_international_before_provider():
    response = client.post("/api/searches", json={"origin": "LHE", "destination": "DXB"})
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert detail["code"] == "DOMESTIC_ONLY"
    assert "credits_spent" not in detail  # credit counts are not public


def test_faisalabad_is_lyp_not_fsd():
    airports = client.get("/api/airports").json()["airports"]
    codes = {row["iata_code"] for row in airports}
    assert "LYP" in codes
    assert "FSD" not in codes
    assert len(codes) == 23
