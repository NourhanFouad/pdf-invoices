"""A small invoice app: create an invoice, get a real PDF.

Totals are computed in one place (`compute_totals`) and stored on the invoice,
so the PDF, the web page and the list always agree.
"""

import os
import sqlite3
from datetime import date
from pathlib import Path

from flask import (
    Flask, Response, current_app, flash, g, redirect, render_template, request, url_for,
)

from .pdf import invoice_pdf

SCHEMA = """
CREATE TABLE IF NOT EXISTS invoices (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    issued_on TEXT NOT NULL,
    due_on TEXT NOT NULL,
    client_name TEXT NOT NULL,
    client_email TEXT NOT NULL DEFAULT '',
    client_address TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    vat_rate_bp INTEGER NOT NULL DEFAULT 1400,
    subtotal_cents INTEGER NOT NULL,
    vat_cents INTEGER NOT NULL,
    total_cents INTEGER NOT NULL,
    status TEXT NOT NULL DEFAULT 'unpaid' CHECK (status IN ('unpaid', 'paid', 'void')),
    paid_on TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS invoice_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
    description TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0)
);
"""


def get_db():
    if "db" not in g:
        g.db = sqlite3.connect(current_app.config["DATABASE"])
        g.db.row_factory = sqlite3.Row
        g.db.execute("PRAGMA foreign_keys = ON")
    return g.db


def compute_totals(items, vat_rate_bp):
    """items: [{description, quantity, unit_price_cents}] -> the money fields."""
    subtotal = sum(item["quantity"] * item["unit_price_cents"] for item in items)
    vat = subtotal * vat_rate_bp // 10000
    return {"subtotal_cents": subtotal, "vat_cents": vat, "total_cents": subtotal + vat}


def next_number(db, issued_on):
    year = (issued_on or date.today().isoformat())[:4]
    prefix = f"INV-{year}-"
    row = db.execute(
        "SELECT number FROM invoices WHERE number LIKE ? ORDER BY number DESC LIMIT 1",
        (prefix + "%",),
    ).fetchone()
    if row is None:
        return prefix + "0001"
    last = int(row["number"].rsplit("-", 1)[1])
    return f"{prefix}{last + 1:04d}"


def invoice_with_items(db, invoice_id):
    invoice = db.execute("SELECT * FROM invoices WHERE id = ?", (invoice_id,)).fetchone()
    if invoice is None:
        return None, []
    items = db.execute(
        "SELECT * FROM invoice_items WHERE invoice_id = ? ORDER BY id", (invoice_id,)
    ).fetchall()
    return invoice, items


def parse_items(form):
    """Read the repeated item rows; blank rows are ignored."""
    items = []
    descriptions = form.getlist("description")
    quantities = form.getlist("quantity")
    prices = form.getlist("unit_price")
    for description, quantity, price in zip(descriptions, quantities, prices):
        description = (description or "").strip()
        if not description:
            continue
        try:
            quantity_value = int(str(quantity or "0").strip() or 0)
            price_cents = int(round(float(str(price or "0").replace(",", "").strip() or 0) * 100))
        except ValueError:
            return [], "A quantity or price is not a number."
        if quantity_value <= 0:
            return [], f"Quantity for {description} must be at least 1."
        if price_cents < 0:
            return [], f"Price for {description} cannot be negative."
        items.append(
            {"description": description[:120], "quantity": quantity_value,
             "unit_price_cents": price_cents}
        )
    return items, None


def create_app(test_config=None):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY", "demo-key-not-for-production"),
        DATABASE=os.environ.get("DATABASE", str(Path(app.instance_path) / "invoices.sqlite")),
        BUSINESS_NAME="Nour Studio",
        BUSINESS_DETAILS="12 Sample Street, Cairo\nVAT number 000-000-000",
        DEFAULT_VAT_RATE_BP=1400,
    )
    if test_config:
        app.config.update(test_config)
    os.makedirs(app.instance_path, exist_ok=True)
    with app.app_context():
        get_db().executescript(SCHEMA)
        get_db().commit()

    @app.get("/")
    def index():
        db = get_db()
        rows = db.execute("SELECT * FROM invoices ORDER BY id DESC").fetchall()
        outstanding = db.execute(
            "SELECT COALESCE(SUM(total_cents), 0) AS n FROM invoices WHERE status = 'unpaid'"
        ).fetchone()["n"]
        return render_template("index.html", invoices=rows, outstanding=outstanding)

    @app.route("/invoices/new", methods=("GET", "POST"))
    def new_invoice():
        db = get_db()
        today = date.today().isoformat()
        if request.method == "POST":
            items, error = parse_items(request.form)
            client = request.form.get("client_name", "").strip()
            if error:
                flash(error, "error")
            elif not client:
                flash("The client needs a name.", "error")
            elif not items:
                flash("Add at least one line item.", "error")
            else:
                try:
                    vat_rate = int(request.form.get("vat_rate", app.config["DEFAULT_VAT_RATE_BP"] / 100))
                except ValueError:
                    vat_rate = 14
                vat_rate_bp = max(vat_rate, 0) * 100
                totals = compute_totals(items, vat_rate_bp)
                issued_on = request.form.get("issued_on") or today
                number = next_number(db, issued_on)
                cur = db.execute(
                    "INSERT INTO invoices (number, issued_on, due_on, client_name, client_email, "
                    "client_address, notes, vat_rate_bp, subtotal_cents, vat_cents, total_cents) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (number, issued_on, request.form.get("due_on") or issued_on,
                     client[:120], request.form.get("client_email", "").strip()[:120],
                     request.form.get("client_address", "").strip()[:400],
                     request.form.get("notes", "").strip()[:600], vat_rate_bp,
                     totals["subtotal_cents"], totals["vat_cents"], totals["total_cents"]),
                )
                for item in items:
                    db.execute(
                        "INSERT INTO invoice_items (invoice_id, description, quantity, unit_price_cents) "
                        "VALUES (?, ?, ?, ?)",
                        (cur.lastrowid, item["description"], item["quantity"],
                         item["unit_price_cents"]),
                    )
                db.commit()
                flash(f"Invoice {number} created.", "success")
                return redirect(url_for("show_invoice", invoice_id=cur.lastrowid))
        return render_template(
            "new.html", today=today,
            default_vat=app.config["DEFAULT_VAT_RATE_BP"] / 100,
        )

    @app.get("/invoices/<int:invoice_id>")
    def show_invoice(invoice_id):
        invoice, items = invoice_with_items(get_db(), invoice_id)
        if invoice is None:
            return "Not found", 404
        return render_template("invoice.html", invoice=invoice, items=items,
                               business=app.config)

    @app.get("/invoices/<int:invoice_id>.pdf")
    def invoice_file(invoice_id):
        invoice, items = invoice_with_items(get_db(), invoice_id)
        if invoice is None:
            return "Not found", 404
        payload = invoice_pdf(invoice, items, app.config["BUSINESS_NAME"],
                              app.config["BUSINESS_DETAILS"])
        return Response(
            payload,
            mimetype="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{invoice["number"]}.pdf"'},
        )

    @app.post("/invoices/<int:invoice_id>/status")
    def set_status(invoice_id):
        db = get_db()
        invoice, _ = invoice_with_items(db, invoice_id)
        if invoice is None:
            return "Not found", 404
        status = request.form.get("status", "unpaid")
        if status not in ("unpaid", "paid", "void"):
            flash("Unknown status.", "error")
        else:
            db.execute(
                "UPDATE invoices SET status = ?, paid_on = ? WHERE id = ?",
                (status, date.today().isoformat() if status == "paid" else None, invoice_id),
            )
            db.commit()
            flash(f"Invoice {invoice['number']} marked {status}.", "success")
        return redirect(url_for("show_invoice", invoice_id=invoice_id))

    @app.get("/health")
    def health():
        return {"status": "ok"}

    return app


if __name__ == "__main__":
    create_app().run(host="127.0.0.1", port=5009)
