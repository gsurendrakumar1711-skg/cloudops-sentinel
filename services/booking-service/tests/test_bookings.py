from fastapi.testclient import TestClient

VALID_BOOKING = {
    "passenger_name": "Ada Lovelace",
    "flight_number": "AI101",
    "origin": "DEL",
    "destination": "LHR",
    "booking_status": "confirmed",
}


def test_create_booking(client: TestClient) -> None:
    response = client.post("/api/bookings", json=VALID_BOOKING)

    assert response.status_code == 201
    body = response.json()
    assert body["id"] == 1
    assert body["passenger_name"] == "Ada Lovelace"
    assert body["flight_number"] == "AI101"
    assert body["origin"] == "DEL"
    assert body["destination"] == "LHR"
    assert body["booking_status"] == "confirmed"
    assert body["created_at"]


def test_list_bookings(client: TestClient) -> None:
    create_response = client.post("/api/bookings", json=VALID_BOOKING)
    assert create_response.status_code == 201

    response = client.get("/api/bookings")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["passenger_name"] == "Ada Lovelace"


def test_invalid_booking_request(client: TestClient) -> None:
    invalid_booking = {**VALID_BOOKING, "origin": "DEL", "destination": "DEL"}

    response = client.post("/api/bookings", json=invalid_booking)

    assert response.status_code == 422
    assert response.json()["detail"]

