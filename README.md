# PDF invoices

Create an invoice in a form, get a real PDF: numbered, with line items, VAT and
a total that matches everywhere. No paid service, no template engine, no
external call — the PDF is drawn locally with reportlab.

## What it does

- **Create an invoice**: client name, email, address, issue and due dates, a
  VAT rate, notes and as many line items as you need. Blank item rows are
  ignored; a zero quantity or a non-numeric price is refused with the line it
  belongs to.
- **Automatic numbering**: `INV-2026-0001`, `INV-2026-0002`, and a new
  sequence each year. The number is unique in the database.
- **One place for the money**: `compute_totals` works out the subtotal, VAT and
  total, and those numbers are stored on the invoice, so the web page, the list
  and the PDF cannot disagree.
- **A real PDF** at `/invoices/<id>.pdf`: A4, business header, bill-to block,
  the line-item table, the VAT breakdown and the total. The tests check the
  bytes start with `%PDF`.
- **Status**: unpaid, paid (with the date it was marked) or void, and the list
  shows what is still outstanding.

## What it does not do

- No customers table: the client details are typed per invoice and copied onto
  it, which is honest for a small business and wrong for a billing system.
- No sending. The PDF is served inline; emailing it means calling your mail
  provider's API with the same bytes.
- No recurring invoices, no credit notes, no multi-currency, no payment link.
- No authentication. Put it behind your host's basic auth or a private network
  before it holds real invoices.
- The business name, address and VAT number are sample values in the config.

## Run it

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python app.py            # http://127.0.0.1:5009
```

Create an invoice at `/invoices/new`, then open its PDF link.

## Tests

```bash
PYTHONPATH=. pytest -q
```

9 tests: the totals maths, per-year numbering, items and totals stored, the
invoice page, the PDF bytes, blank rows ignored, a missing client refused, a
zero quantity refused, and marking an invoice paid.

## Layout

```
app/__init__.py        app factory, totals, numbering, routes
app/pdf.py             the reportlab document
app/templates/         list, new-invoice form, invoice page
tests/test_invoices.py
```
