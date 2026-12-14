import io

import pytest

from app import compute_totals, create_app, next_number


@pytest.fixture
def app(tmp_path):
    return create_app({"TESTING": True, "DATABASE": str(tmp_path / "inv.sqlite"),
                       "SECRET_KEY": "test"})


@pytest.fixture
def client(app):
    return app.test_client()


def create(client, items=None, vat="14", client_name="Sara Adel"):
    data = {"client_name": client_name, "vat_rate": vat, "issued_on": "2026-03-01",
            "due_on": "2026-03-15", "notes": "Payment by bank transfer"}
    for description, quantity, price in (items or [("Design work", "2", "1500"),
                                                   ("Hosting", "1", "400")]):
        data.setdefault("description", []).append(description)
        data.setdefault("quantity", []).append(quantity)
        data.setdefault("unit_price", []).append(price)
    return client.post("/invoices/new", data=data, follow_redirects=True)


def test_totals_are_subtotal_plus_vat():
    totals = compute_totals(
        [{"quantity": 2, "unit_price_cents": 150000}, {"quantity": 1, "unit_price_cents": 40000}],
        1400,
    )
    assert totals["subtotal_cents"] == 340000
    assert totals["vat_cents"] == 47600
    assert totals["total_cents"] == 387600


def test_numbers_increment_per_year(app):
    with app.app_context():
        from app import get_db
        db = get_db()
        assert next_number(db, "2026-03-01") == "INV-2026-0001"
        db.execute(
            "INSERT INTO invoices (number, issued_on, due_on, client_name, subtotal_cents, "
            "vat_cents, total_cents) VALUES ('INV-2026-0001','2026-03-01','2026-03-01','X',0,0,0)"
        )
        db.commit()
        assert next_number(db, "2026-04-02") == "INV-2026-0002"
        assert next_number(db, "2027-01-02") == "INV-2027-0001"


def test_creating_an_invoice_stores_items_and_totals(client, app):
    create(client)
    with app.app_context():
        from app import get_db
        invoice = get_db().execute("SELECT * FROM invoices").fetchone()
        items = get_db().execute("SELECT * FROM invoice_items").fetchall()
    assert invoice["number"] == "INV-2026-0001"
    assert invoice["subtotal_cents"] == 340000
    assert len(items) == 2


def test_invoice_page_shows_the_lines_and_the_total(client):
    create(client)
    page = client.get("/invoices/1").data
    assert b"Design work" in page
    assert b"EGP 3,876.00" in page or b"3876.00" in page


def test_pdf_is_a_real_pdf(client):
    create(client)
    response = client.get("/invoices/1.pdf")
    assert response.status_code == 200
    assert response.data.startswith(b"%PDF")
    assert len(response.data) > 1500


def test_blank_rows_are_ignored(client, app):
    data = {"client_name": "Omar", "vat_rate": "14", "issued_on": "2026-03-01",
            "due_on": "2026-03-01", "description": ["One thing", "", "  "],
            "quantity": ["1", "", ""], "unit_price": ["100", "", ""]}
    client.post("/invoices/new", data=data, follow_redirects=True)
    with app.app_context():
        from app import get_db
        assert get_db().execute("SELECT COUNT(*) AS n FROM invoice_items").fetchone()["n"] == 1


def test_missing_client_is_refused(client, app):
    data = {"client_name": "", "description": ["Thing"], "quantity": ["1"], "unit_price": ["10"]}
    response = client.post("/invoices/new", data=data, follow_redirects=True)
    assert b"client needs a name" in response.data
    with app.app_context():
        from app import get_db
        assert get_db().execute("SELECT COUNT(*) AS n FROM invoices").fetchone()["n"] == 0


def test_zero_quantity_is_refused(client):
    data = {"client_name": "Sara", "description": ["Thing"], "quantity": ["0"], "unit_price": ["10"]}
    response = client.post("/invoices/new", data=data, follow_redirects=True)
    assert b"must be at least 1" in response.data


def test_marking_paid_updates_the_list(client):
    create(client)
    client.post("/invoices/1/status", data={"status": "paid"})
    assert b"paid" in client.get("/").data
    assert b"Outstanding: <strong>EGP 0.00" in client.get("/").data
