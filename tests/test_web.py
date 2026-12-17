"""The interface: pages open, forms save data and explain mistakes."""

import pytest
from fastapi.testclient import TestClient

SALE = {
    "product_id": "2",
    "marketplace_code": "wb",
    "sold_on": "2026-12-08",
    "quantity": "1",
    "unit_price": "1 250,50",
    "commission": "125",
    "logistics": "",
    "advertising": "0",
}


@pytest.mark.parametrize(
    "address",
    [
        "/",
        "/?date_from=2025-01-01&date_to=2025-01-31",
        "/sales?date_from=&date_to=&product_id=1&marketplace_code=ozon",
        "/sales/1",
        "/sales/new",
        "/receipts",
        "/receipts/new",
        "/stock?date_to=2026-12-05",
        "/imports",
        "/explain/profit",
        "/explain/cost?product_id=1",
        "/explain/expenses",
        "/explain/stock",
        "/api/health",
    ],
)
def test_page_opens(client: TestClient, address: str) -> None:
    """Every page answers, also for a period without sales."""
    assert client.get(address).status_code == 200


def test_overview_answers_the_questions_of_the_owner(client: TestClient) -> None:
    """The main figures are on the first page."""
    page = client.get("/").text.replace("\u00a0", " ")

    for amount in ("1 610 ₽", "6 900 ₽", "4 000 ₽", "1 290 ₽", "2 800 ₽", "23,3 %"):
        assert amount in page


def test_added_sale_changes_the_figures(client: TestClient) -> None:
    """1 250.50 of revenue − 600 of cost − 125 of commission = 525.50 of profit."""
    response = client.post("/sales", data=SALE)

    assert (response.status_code, response.headers["location"]) == (303, "/sales?added=4")
    assert client.get("/api/summary").json()["profit"] == 1_610_00 + 525_50


def test_added_receipt_of_a_new_product_gets_into_stock(client: TestClient) -> None:
    """A new product is created together with its first receipt."""
    data = {
        "product_id": "new",
        "product_name": "Товар В",
        "received_on": "2026-12-02",
        "quantity": "10",
        "unit_cost": "50",
    }

    response = client.post("/receipts", data=data, headers={"HX-Request": "true"})

    assert response.headers["hx-redirect"] == "/receipts?added=4"
    assert client.get("/api/summary").json()["stock_value"] == 2_800_00 + 500_00


@pytest.mark.parametrize(
    ("field", "value", "message"),
    [
        ("quantity", "0", "Укажите целое число"),
        ("quantity", "4", "Не хватает товара"),
        ("unit_price", "дорого", "Укажите сумму"),
        ("unit_price", "NaN", "Укажите сумму"),
        ("unit_price", "1.005", "не больше двух знаков"),
        ("sold_on", "", "Укажите дату"),
        ("sold_on", "2126-12-08", "Дата ещё не наступила"),
        ("product_id", "99", "Выберите товар"),
    ],
)
def test_mistake_in_a_sale_is_explained(client: TestClient, field: str, value: str, message: str) -> None:
    """Nothing is saved, and the typed values stay in the form."""
    response = client.post("/sales", data=SALE | {field: value})

    assert response.status_code == 422
    assert message in response.text
    assert client.get("/api/summary").json()["profit"] == 1_610_00


def test_demo_data_is_loaded_once(client: TestClient) -> None:
    """A restart must not add the same data again."""
    with client:  # starts the application once more on the same database
        assert client.get("/api/summary").json()["revenue"] == 6_900_00
