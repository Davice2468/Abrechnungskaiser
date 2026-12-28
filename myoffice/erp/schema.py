from __future__ import annotations

import sqlite3
from . import database_client as _melidb

import json
import secrets
from datetime import datetime, timezone

from werkzeug.security import generate_password_hash

SCHEMA_VERSION = 51
DEFAULT_ADMIN_USERNAME = "admin"
DEFAULT_ADMIN_DISPLAY_NAME = "Administrator"
DEFAULT_DOCUMENT_FOOTER_TEMPLATE = "{KONTAKTANGABEN}\n{BANKDATEN}\n{FIRMENANGABEN}"
LEGACY_DOCUMENT_FOOTER_TEMPLATE = "Bank · IBAN · BIC · USt-ID · Handelsregister · Geschäftsführung"

SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'user',
    active INTEGER NOT NULL DEFAULT 1,
    password_hash TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    document_contact_name TEXT NOT NULL DEFAULT '',
    document_contact_email TEXT NOT NULL DEFAULT '',
    document_contact_phone TEXT NOT NULL DEFAULT '',
    erp_email TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS roles (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL DEFAULT '',
    permissions_json TEXT NOT NULL DEFAULT '[]',
    protected INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS api_sessions (
    id TEXT PRIMARY KEY,
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    central_version TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS units (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    symbol TEXT NOT NULL,
    name_en TEXT NOT NULL DEFAULT '',
    symbol_en TEXT NOT NULL DEFAULT '',
    category TEXT NOT NULL DEFAULT 'Sonstige',
    active INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT UNIQUE,
    name TEXT NOT NULL,
    legal_form TEXT NOT NULL DEFAULT '',
    customer_number TEXT NOT NULL DEFAULT '',
    supplier_number TEXT NOT NULL DEFAULT '',
    vat_id TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    is_customer INTEGER NOT NULL DEFAULT 1,
    is_supplier INTEGER NOT NULL DEFAULT 0,
    discount_percent REAL NOT NULL DEFAULT 0,
    cash_discount_percent REAL NOT NULL DEFAULT 0,
    cash_discount_days INTEGER NOT NULL DEFAULT 0,
    payment_days INTEGER NOT NULL DEFAULT 14,
    payment_text TEXT NOT NULL DEFAULT '',
    skonto_text TEXT NOT NULL DEFAULT '',
    delivery_terms TEXT NOT NULL DEFAULT '',
    payment_text_en TEXT NOT NULL DEFAULT '',
    skonto_text_en TEXT NOT NULL DEFAULT '',
    delivery_terms_en TEXT NOT NULL DEFAULT '',
    document_language TEXT NOT NULL DEFAULT 'de',
    currency TEXT NOT NULL DEFAULT 'EUR',
    price_group TEXT NOT NULL DEFAULT 'Standardpreise',
    document_preset_id INTEGER,
    document_preset_name TEXT NOT NULL DEFAULT '',
    invoice_preset_name TEXT NOT NULL DEFAULT '',
    delivery_preset_name TEXT NOT NULL DEFAULT '',
    credit_preset_name TEXT NOT NULL DEFAULT '',
    order_confirmation_preset_name TEXT NOT NULL DEFAULT '',
    billing_address_id INTEGER,
    delivery_address_id INTEGER,
    delivery_same_as_billing INTEGER NOT NULL DEFAULT 1,
    notes TEXT NOT NULL DEFAULT '',
    invoice_emails TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'active',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS company_addresses (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    address_type TEXT NOT NULL DEFAULT 'Rechnung',
    label TEXT NOT NULL DEFAULT '',
    company_name TEXT NOT NULL DEFAULT '',
    street TEXT NOT NULL DEFAULT '',
    postal_code TEXT NOT NULL DEFAULT '',
    city TEXT NOT NULL DEFAULT '',
    country TEXT NOT NULL DEFAULT 'Deutschland',
    is_default INTEGER NOT NULL DEFAULT 0,
    is_buyer INTEGER NOT NULL DEFAULT 0,
    is_billing INTEGER NOT NULL DEFAULT 0,
    is_delivery INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS company_contacts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company_id INTEGER NOT NULL,
    name TEXT NOT NULL,
    function TEXT NOT NULL DEFAULT '',
    email TEXT NOT NULL DEFAULT '',
    phone TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS products (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    ean_gtin TEXT NOT NULL DEFAULT '',
    unit_code TEXT NOT NULL DEFAULT 'pcs',
    stock REAL NOT NULL DEFAULT 0,
    reserved REAL NOT NULL DEFAULT 0,
    min_stock REAL NOT NULL DEFAULT 0,
    sales_price REAL NOT NULL DEFAULT 0,
    purchase_price REAL NOT NULL DEFAULT 0,
    purchase_price_qty REAL NOT NULL DEFAULT 1,
    tax_rate REAL NOT NULL DEFAULT 19,
    status TEXT NOT NULL DEFAULT 'active',
    notes TEXT NOT NULL DEFAULT '',
    notes_en TEXT NOT NULL DEFAULT '',
    is_service INTEGER NOT NULL DEFAULT 0,
    article_series_id INTEGER,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS product_companies (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    company_id INTEGER NOT NULL,
    relationship TEXT NOT NULL DEFAULT 'Kunde',
    external_article_number TEXT NOT NULL DEFAULT '',
    sale_price REAL,
    purchase_price REAL,
    active INTEGER NOT NULL DEFAULT 1,
    UNIQUE(product_id, company_id, relationship),
    FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE,
    FOREIGN KEY(company_id) REFERENCES companies(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS bom_items (
    parent_product_id INTEGER NOT NULL,
    component_product_id INTEGER NOT NULL,
    quantity REAL NOT NULL DEFAULT 1,
    PRIMARY KEY(parent_product_id, component_product_id),
    FOREIGN KEY(parent_product_id) REFERENCES products(id) ON DELETE CASCADE,
    FOREIGN KEY(component_product_id) REFERENCES products(id) ON DELETE RESTRICT,
    CHECK(parent_product_id <> component_product_id)
);

CREATE TABLE IF NOT EXISTS stock_movements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    movement_type TEXT NOT NULL,
    quantity REAL NOT NULL,
    balance_after REAL NOT NULL,
    unit_cost REAL,
    total_cost REAL,
    reference TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    actor TEXT NOT NULL DEFAULT '',
    purchase_order_id INTEGER,
    purchase_receipt_id INTEGER,
    FOREIGN KEY(product_id) REFERENCES products(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS deliveries (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    company_id INTEGER,
    status TEXT NOT NULL DEFAULT 'In Bearbeitung',
    created_at TEXT NOT NULL,
    customer_reference TEXT NOT NULL DEFAULT '',
    delivery_address TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(company_id) REFERENCES companies(id)
);
CREATE TABLE IF NOT EXISTS delivery_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    delivery_id INTEGER NOT NULL,
    product_id INTEGER,
    description TEXT NOT NULL DEFAULT '',
    quantity REAL NOT NULL DEFAULT 1,
    unit TEXT NOT NULL DEFAULT 'Stk.',
    reserved_quantity REAL NOT NULL DEFAULT 0,
    delivered_quantity REAL NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(delivery_id) REFERENCES deliveries(id) ON DELETE CASCADE,
    FOREIGN KEY(product_id) REFERENCES products(id)
);

CREATE TABLE IF NOT EXISTS documents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    type TEXT NOT NULL,
    number TEXT NOT NULL UNIQUE,
    company_id INTEGER,
    recipient_address_id INTEGER,
    billing_address_id INTEGER,
    delivery_address_id INTEGER,
    delivery_id INTEGER,
    order_id INTEGER,
    status TEXT NOT NULL DEFAULT 'draft',
    issue_date TEXT,
    due_date TEXT,
    net_total REAL NOT NULL DEFAULT 0,
    tax_total REAL NOT NULL DEFAULT 0,
    gross_total REAL NOT NULL DEFAULT 0,
    paid_total REAL NOT NULL DEFAULT 0,
    recipient_snapshot_json TEXT NOT NULL DEFAULT '',
    delivery_address_snapshot_json TEXT NOT NULL DEFAULT '',
    sender_snapshot_json TEXT NOT NULL DEFAULT '',
    reminder_base_amount REAL NOT NULL DEFAULT 0,
    reminder_fee REAL NOT NULL DEFAULT 0,
    archived INTEGER NOT NULL DEFAULT 0,
    archived_at TEXT,
    reminder_level INTEGER NOT NULL DEFAULT 0,
    source_document_id INTEGER,
    discount_percent REAL NOT NULL DEFAULT 0,
    cash_discount_percent REAL NOT NULL DEFAULT 0,
    cash_discount_days INTEGER NOT NULL DEFAULT 0,
    intro_text TEXT NOT NULL DEFAULT '',
    payment_text TEXT NOT NULL DEFAULT '',
    skonto_text TEXT NOT NULL DEFAULT '',
    additional_info TEXT NOT NULL DEFAULT '',
    footer_text TEXT NOT NULL DEFAULT '',
    language TEXT NOT NULL DEFAULT 'de',
    is_proforma INTEGER NOT NULL DEFAULT 0,
    recipient_vat_id TEXT NOT NULL DEFAULT '',
    internal_note TEXT NOT NULL DEFAULT '',
    stock_posted INTEGER NOT NULL DEFAULT 0,
    stock_shortfall_posted INTEGER NOT NULL DEFAULT 0,
    conditions_override INTEGER NOT NULL DEFAULT 0,
    show_user_contact INTEGER NOT NULL DEFAULT 1,
    show_customer_number INTEGER NOT NULL DEFAULT 1,
    show_billing_address INTEGER NOT NULL DEFAULT 1,
    show_delivery_address INTEGER NOT NULL DEFAULT 1,
    show_buyer_address INTEGER NOT NULL DEFAULT 1,
    billing_address_text TEXT NOT NULL DEFAULT '',
    delivery_address_text TEXT NOT NULL DEFAULT '',
    buyer_address_text TEXT NOT NULL DEFAULT '',
    billing_address_text_enabled INTEGER NOT NULL DEFAULT 0,
    delivery_address_text_enabled INTEGER NOT NULL DEFAULT 0,
    buyer_address_text_enabled INTEGER NOT NULL DEFAULT 0,
    document_contact_snapshot_json TEXT NOT NULL DEFAULT '',
    buyer_address_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(company_id) REFERENCES companies(id),
    FOREIGN KEY(recipient_address_id) REFERENCES company_addresses(id),
    FOREIGN KEY(billing_address_id) REFERENCES company_addresses(id),
    FOREIGN KEY(delivery_address_id) REFERENCES company_addresses(id),
    FOREIGN KEY(buyer_address_id) REFERENCES company_addresses(id),
    FOREIGN KEY(delivery_id) REFERENCES deliveries(id),
    FOREIGN KEY(order_id) REFERENCES orders(id),
    FOREIGN KEY(source_document_id) REFERENCES documents(id)
);
CREATE TABLE IF NOT EXISTS document_source_links (
    document_id INTEGER NOT NULL,
    source_document_id INTEGER NOT NULL,
    link_type TEXT NOT NULL DEFAULT 'invoice_source',
    PRIMARY KEY(document_id, source_document_id, link_type),
    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
    FOREIGN KEY(source_document_id) REFERENCES documents(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS document_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    product_id INTEGER,
    article_number TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    quantity REAL NOT NULL DEFAULT 1,
    unit TEXT NOT NULL DEFAULT 'Stk.',
    unit_price REAL NOT NULL DEFAULT 0,
    tax_rate REAL NOT NULL DEFAULT 19,
    source_order_item_id INTEGER,
    is_discount INTEGER NOT NULL DEFAULT 0,
    use_theoretical_stock INTEGER NOT NULL DEFAULT 0,
    position INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
    FOREIGN KEY(product_id) REFERENCES products(id),
    FOREIGN KEY(source_order_item_id) REFERENCES order_items(id)
);

CREATE TABLE IF NOT EXISTS orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    company_id INTEGER NOT NULL,
    order_type TEXT NOT NULL DEFAULT 'Auftrag',
    status TEXT NOT NULL DEFAULT 'Offen',
    order_date TEXT NOT NULL,
    valid_from TEXT,
    valid_until TEXT,
    customer_reference TEXT NOT NULL DEFAULT '',
    company_contact_id INTEGER,
    document_contact_user_id INTEGER,
    external_key TEXT NOT NULL DEFAULT '',
    billing_address_id INTEGER,
    delivery_address_id INTEGER,
    notes TEXT NOT NULL DEFAULT '',
    eternal_archived INTEGER NOT NULL DEFAULT 0,
    eternal_archived_at TEXT,
    already_executed INTEGER NOT NULL DEFAULT 0,
    contract_id INTEGER,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(company_id) REFERENCES companies(id),
    FOREIGN KEY(billing_address_id) REFERENCES company_addresses(id),
    FOREIGN KEY(delivery_address_id) REFERENCES company_addresses(id),
    FOREIGN KEY(contract_id) REFERENCES orders(id)
);
CREATE TABLE IF NOT EXISTS order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id INTEGER NOT NULL,
    product_id INTEGER,
    article_number TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    quantity REAL NOT NULL DEFAULT 1,
    delivered_quantity REAL NOT NULL DEFAULT 0,
    unit TEXT NOT NULL DEFAULT 'Stk.',
    unit_price REAL NOT NULL DEFAULT 0,
    tax_rate REAL NOT NULL DEFAULT 19,
    position INTEGER NOT NULL DEFAULT 0,
    min_order_quantity REAL,
    over_delivery_tolerance REAL,
    item_type TEXT NOT NULL DEFAULT 'Produkt',
    external_key TEXT NOT NULL DEFAULT '',
    contract_item_id INTEGER,
    FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE,
    FOREIGN KEY(product_id) REFERENCES products(id),
    FOREIGN KEY(contract_item_id) REFERENCES order_items(id)
);
CREATE INDEX IF NOT EXISTS idx_orders_company ON orders(company_id, order_date);
CREATE INDEX IF NOT EXISTS idx_order_items_order ON order_items(order_id, position);

CREATE TABLE IF NOT EXISTS purchase_orders (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    number TEXT NOT NULL UNIQUE,
    supplier_id INTEGER NOT NULL,
    supplier_contact_id INTEGER,
    order_id INTEGER,
    status TEXT NOT NULL DEFAULT 'Offen',
    order_date TEXT NOT NULL,
    expected_date TEXT,
    tax_exempt INTEGER NOT NULL DEFAULT 0,
    language TEXT NOT NULL DEFAULT 'de',
    payment_text TEXT NOT NULL DEFAULT '',
    delivery_terms TEXT NOT NULL DEFAULT '',
    conditions_override INTEGER NOT NULL DEFAULT 0,
    notes TEXT NOT NULL DEFAULT '',
    received_at TEXT,
    final_delivery INTEGER NOT NULL DEFAULT 0,
    cancelled_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(supplier_id) REFERENCES companies(id),
    FOREIGN KEY(order_id) REFERENCES orders(id)
);
CREATE TABLE IF NOT EXISTS purchase_order_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_order_id INTEGER NOT NULL,
    product_id INTEGER,
    article_number TEXT NOT NULL DEFAULT '',
    description TEXT NOT NULL DEFAULT '',
    quantity REAL NOT NULL DEFAULT 1,
    received_quantity REAL NOT NULL DEFAULT 0,
    unit TEXT NOT NULL DEFAULT 'Stk.',
    unit_price REAL NOT NULL DEFAULT 0,
    tax_rate REAL NOT NULL DEFAULT 19,
    price_basis REAL NOT NULL DEFAULT 1,
    position INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders(id) ON DELETE CASCADE,
    FOREIGN KEY(product_id) REFERENCES products(id)
);
CREATE INDEX IF NOT EXISTS idx_purchase_orders_supplier ON purchase_orders(supplier_id, order_date);
CREATE INDEX IF NOT EXISTS idx_purchase_order_items_po ON purchase_order_items(purchase_order_id, position);

CREATE TABLE IF NOT EXISTS purchase_receipts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    purchase_order_id INTEGER NOT NULL,
    supplier_delivery_note_number TEXT NOT NULL DEFAULT '',
    received_at TEXT NOT NULL,
    final_delivery INTEGER NOT NULL DEFAULT 0,
    actor TEXT NOT NULL DEFAULT '',
    correction_of_receipt_id INTEGER,
    correction_reason TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS purchase_receipt_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    receipt_id INTEGER NOT NULL,
    purchase_order_item_id INTEGER NOT NULL,
    quantity REAL NOT NULL,
    FOREIGN KEY(receipt_id) REFERENCES purchase_receipts(id) ON DELETE CASCADE,
    FOREIGN KEY(purchase_order_item_id) REFERENCES purchase_order_items(id)
);
CREATE INDEX IF NOT EXISTS idx_purchase_receipts_order ON purchase_receipts(purchase_order_id, received_at);
CREATE INDEX IF NOT EXISTS idx_purchase_receipt_items_receipt ON purchase_receipt_items(receipt_id);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    paid_at TEXT NOT NULL,
    amount REAL NOT NULL,
    discount_amount REAL NOT NULL DEFAULT 0,
    settlement_amount REAL NOT NULL DEFAULT 0,
    payment_method TEXT NOT NULL DEFAULT 'Banküberweisung',
    entry_type TEXT NOT NULL DEFAULT 'Zahlung',
    reference TEXT NOT NULL DEFAULT '',
    note TEXT NOT NULL DEFAULT '',
    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS document_outputs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    document_id INTEGER NOT NULL,
    output_type TEXT NOT NULL,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    sha256 TEXT NOT NULL,
    content BLOB NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE(document_id, output_type),
    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
);
CREATE TABLE IF NOT EXISTS tax_rates (id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,rate REAL NOT NULL DEFAULT 0,is_default INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1,protected INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS document_presets (id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL UNIQUE,applies_to TEXT NOT NULL DEFAULT 'Alle Belege',default_tax_rate REAL,payment_days INTEGER NOT NULL DEFAULT 14,cash_discount_percent REAL NOT NULL DEFAULT 0,cash_discount_days INTEGER NOT NULL DEFAULT 0,intro_text TEXT NOT NULL DEFAULT '',payment_text TEXT NOT NULL DEFAULT '',skonto_text TEXT NOT NULL DEFAULT '',footer_text TEXT NOT NULL DEFAULT '',intro_text_en TEXT NOT NULL DEFAULT '',payment_text_en TEXT NOT NULL DEFAULT '',skonto_text_en TEXT NOT NULL DEFAULT '',footer_text_en TEXT NOT NULL DEFAULT '',is_default INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS article_number_series (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE,
    pattern TEXT NOT NULL DEFAULT 'ART-{NUMBER:05}',
    start_number INTEGER NOT NULL DEFAULT 1,
    next_number INTEGER NOT NULL DEFAULT 1,
    reset_mode TEXT NOT NULL DEFAULT 'nie',
    last_year INTEGER NOT NULL DEFAULT 0,
    last_month INTEGER NOT NULL DEFAULT 0,
    active INTEGER NOT NULL DEFAULT 1,
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS number_sequences (doc_type TEXT PRIMARY KEY,pattern TEXT NOT NULL,start_number INTEGER NOT NULL DEFAULT 1,next_number INTEGER NOT NULL DEFAULT 1,reset_mode TEXT NOT NULL DEFAULT 'jährlich',last_year INTEGER NOT NULL DEFAULT 0,last_month INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS reminder_presets (level INTEGER PRIMARY KEY,name TEXT NOT NULL,fee REAL NOT NULL DEFAULT 0,text TEXT NOT NULL DEFAULT '',text_en TEXT NOT NULL DEFAULT '',active INTEGER NOT NULL DEFAULT 1);
CREATE TABLE IF NOT EXISTS payment_terms (id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL UNIQUE,payment_days INTEGER NOT NULL DEFAULT 14,cash_discount_percent REAL NOT NULL DEFAULT 0,cash_discount_days INTEGER NOT NULL DEFAULT 0,is_default INTEGER NOT NULL DEFAULT 0,active INTEGER NOT NULL DEFAULT 1);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS app_assets (
    key TEXT PRIMARY KEY,
    filename TEXT NOT NULL DEFAULT '',
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    content BLOB NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    entity_type TEXT NOT NULL,
    entity_id INTEGER NOT NULL,
    filename TEXT NOT NULL,
    mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
    content BLOB NOT NULL,
    created_at TEXT NOT NULL,
    username TEXT NOT NULL DEFAULT 'admin'
);
CREATE INDEX IF NOT EXISTS idx_attachments_entity ON attachments(entity_type, entity_id);
CREATE TABLE IF NOT EXISTS contract_ab_transfers (
    document_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL,
    contract_id INTEGER NOT NULL,
    original_json TEXT NOT NULL,
    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT,
    entity_id TEXT,
    details TEXT
);
"""

DEFAULT_UNITS = [
    ("pcs", "Stück", "Stk.", "Allgemein"),
    ("pair", "Paar", "Paar", "Allgemein"),
    ("set", "Satz", "Satz", "Allgemein"),
    ("unit", "Einheit", "Einheit", "Allgemein"),
    ("service", "Leistung", "Leistung", "Allgemein"),
    ("hour_service", "Arbeitsstunde", "Std.", "Zeit"),
    ("pack", "Packung", "Pack", "Verpackung"),
    ("box", "Karton", "Karton", "Verpackung"),
    ("crate", "Kiste", "Kiste", "Verpackung"),
    ("pallet", "Palette", "Palette", "Verpackung"),
    ("roll", "Rolle", "Rolle", "Verpackung"),
    ("bag", "Beutel", "Beutel", "Verpackung"),
    ("bundle", "Bund", "Bund", "Verpackung"),
    ("bottle", "Flasche", "Fl.", "Verpackung"),
    ("can", "Dose", "Dose", "Verpackung"),
    ("tube", "Tube", "Tube", "Verpackung"),
    ("kg", "Kilogramm", "kg", "Masse"),
    ("g", "Gramm", "g", "Masse"),
    ("mg", "Milligramm", "mg", "Masse"),
    ("t", "Tonne", "t", "Masse"),
    ("l", "Liter", "l", "Volumen"),
    ("ml", "Milliliter", "ml", "Volumen"),
    ("m3", "Kubikmeter", "m³", "Volumen"),
    ("m", "Meter", "m", "Länge"),
    ("cm", "Zentimeter", "cm", "Länge"),
    ("mm", "Millimeter", "mm", "Länge"),
    ("km", "Kilometer", "km", "Länge"),
    ("m2", "Quadratmeter", "m²", "Fläche"),
    ("cm2", "Quadratzentimeter", "cm²", "Fläche"),
    ("ha", "Hektar", "ha", "Fläche"),
    ("h", "Stunde", "h", "Zeit"),
    ("min", "Minute", "min", "Zeit"),
    ("day", "Tag", "Tag", "Zeit"),
    ("month", "Monat", "Monat", "Zeit"),
]

DEFAULT_UNIT_CATEGORIES = {code: category for code, _name, _symbol, category in DEFAULT_UNITS}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _columns(con: sqlite3.Connection, table: str) -> set[str]:
    return {row[1] for row in con.execute(f"PRAGMA table_info({table})")}


def _add_column(con: sqlite3.Connection, table: str, definition: str) -> bool:
    """Spalte hinzufuegen, falls sie fehlt. True, wenn sie neu angelegt wurde."""
    name = definition.split()[0]
    if name not in _columns(con, table):
        con.execute(f"ALTER TABLE {table} ADD COLUMN {definition}")
        return True
    return False


def _migrate_units_table(con: sqlite3.Connection) -> None:
    _add_column(con, "units", "category TEXT NOT NULL DEFAULT 'Sonstige'")
    _add_column(con, "units", "active INTEGER NOT NULL DEFAULT 1")
    for code, category in DEFAULT_UNIT_CATEGORIES.items():
        con.execute(
            """UPDATE units
               SET category = ?
               WHERE code = ?
                 AND (category IS NULL OR TRIM(category) = '' OR category = 'Sonstige')""",
            (category, code),
        )


def _migrate_tax_rates_table(con: sqlite3.Connection) -> None:
    _add_column(con, "tax_rates", "protected INTEGER NOT NULL DEFAULT 0")
    for name, rate in (("Regelsteuersatz", 19), ("Ermäßigter Satz", 7), ("Steuerfrei", 0)):
        con.execute(
            """UPDATE tax_rates
               SET protected = 1
               WHERE name = ? AND ABS(rate - ?) < 0.0001""",
            (name, float(rate)),
        )

def _migrate_users_table(con: sqlite3.Connection) -> None:
    _add_column(con, "users", "erp_email TEXT NOT NULL DEFAULT ''")
    _add_column(con, "users", "password_hash TEXT NOT NULL DEFAULT ''")
    _add_column(con, "users", "document_contact_name TEXT NOT NULL DEFAULT ''")
    _add_column(con, "users", "document_contact_email TEXT NOT NULL DEFAULT ''")
    _add_column(con, "users", "document_contact_phone TEXT NOT NULL DEFAULT ''")
    _add_column(con, "users", "email TEXT NOT NULL DEFAULT ''")
    _add_column(con, "users", "phone TEXT NOT NULL DEFAULT ''")


def _migrate_company_addresses_table(con: sqlite3.Connection) -> None:
    """Abweichende Firmennamen je Adresse (z. B. Tochterfirma eines Kunden)."""
    _add_column(con, "company_addresses", "company_name TEXT NOT NULL DEFAULT ''")
    _add_column(con, "company_addresses", "is_buyer INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "company_addresses", "is_billing INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "company_addresses", "is_delivery INTEGER NOT NULL DEFAULT 0")
    con.execute("""
        UPDATE company_addresses
        SET is_billing = CASE WHEN LOWER(COALESCE(address_type,'')) LIKE 'rechnung%' OR LOWER(COALESCE(address_type,'')) IN ('rechnung','billing') THEN 1 ELSE is_billing END,
            is_delivery = CASE WHEN LOWER(COALESCE(address_type,'')) LIKE 'liefer%' OR LOWER(COALESCE(address_type,'')) LIKE 'versand%' OR LOWER(COALESCE(address_type,'')) IN ('delivery','shipping') THEN 1 ELSE is_delivery END,
            is_buyer = CASE WHEN LOWER(COALESCE(address_type,'')) LIKE 'auftraggeber%' OR LOWER(COALESCE(address_type,'')) IN ('auftraggeber','buyer') THEN 1 ELSE is_buyer END
    """)
    con.execute("UPDATE company_addresses SET is_buyer=1,is_billing=1,is_delivery=1 WHERE is_default=1 AND is_buyer=0 AND is_billing=0 AND is_delivery=0")
    con.execute("UPDATE company_addresses SET is_billing=1 WHERE id IN (SELECT billing_address_id FROM companies WHERE billing_address_id IS NOT NULL)")
    con.execute("UPDATE company_addresses SET is_delivery=1 WHERE id IN (SELECT delivery_address_id FROM companies WHERE delivery_address_id IS NOT NULL)")
    con.execute("""
        UPDATE company_addresses
        SET is_buyer=1,is_billing=1,is_delivery=1
        WHERE company_id IN (SELECT company_id FROM company_addresses GROUP BY company_id HAVING COUNT(*)=1)
    """)
    con.execute("""
        UPDATE company_addresses
        SET is_buyer=1
        WHERE id IN (
            SELECT COALESCE(c.billing_address_id,c.delivery_address_id,
                   (SELECT a.id FROM company_addresses a WHERE a.company_id=c.id ORDER BY a.is_default DESC,a.id LIMIT 1))
            FROM companies c
            WHERE NOT EXISTS (SELECT 1 FROM company_addresses b WHERE b.company_id=c.id AND b.is_buyer=1)
        )
    """)
    con.execute("UPDATE company_addresses SET is_buyer=1,is_billing=1,is_delivery=1 WHERE is_buyer=0 AND is_billing=0 AND is_delivery=0")


def _migrate_documents_table(con: sqlite3.Connection) -> None:
    """Kundenreferenz, Ansprechpartner, Anzeigeoptionen und optionale Auftraggeberadresse je Beleg."""
    _add_column(con, "documents", "customer_reference TEXT NOT NULL DEFAULT ''")
    _add_column(con, "documents", "company_contact_id INTEGER")
    _add_column(con, "documents", "updated_at TEXT NOT NULL DEFAULT ''")
    # Die Kundennummer im Infoblock des Belegs ist abwaehlbar.
    _add_column(con, "documents", "show_customer_number INTEGER NOT NULL DEFAULT 1")
    # Optionale zweite Adresse auf dem Beleg (z. B. Auftraggeberadresse beim Lieferschein),
    # die zusätzlich zur Hauptadresse im Brieffenster angezeigt werden kann.
    _add_column(con, "documents", "buyer_address_id INTEGER")
    if _add_column(con, "documents", "show_buyer_address INTEGER NOT NULL DEFAULT 1"):
        # Nur beim ersten Anlegen der Spalte: alte Belege ohne Auftraggeber-
        # adresse nicht ungewollt aktivieren. Danach gilt der Speicherstand.
        con.execute("UPDATE documents SET show_buyer_address=0 WHERE buyer_address_id IS NULL")
    # Adressdropdown-Sortierung: Adressen eines Unternehmens werden im Belegeditor
    # nach typischem Verwendungszweck sortiert, damit die passende Adresse oben steht.
    # Freitext je Adressstyp: die Textspalten selbst und die Checkbox, die das
    # Freitextfeld im Editor einschaltet (sonst ist es komplett ausgeblendet).
    _add_column(con, "documents", "billing_address_text TEXT NOT NULL DEFAULT ''")
    _add_column(con, "documents", "delivery_address_text TEXT NOT NULL DEFAULT ''")
    _add_column(con, "documents", "buyer_address_text TEXT NOT NULL DEFAULT ''")
    _add_column(con, "documents", "billing_address_text_enabled INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "documents", "delivery_address_text_enabled INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "documents", "buyer_address_text_enabled INTEGER NOT NULL DEFAULT 0")
    # Bereits hinterlegte Freitexte bleiben nach dem Umbau sichtbar.
    con.execute("UPDATE documents SET billing_address_text_enabled=1 WHERE billing_address_text<>''")
    con.execute("UPDATE documents SET delivery_address_text_enabled=1 WHERE delivery_address_text<>''")
    con.execute("UPDATE documents SET buyer_address_text_enabled=1 WHERE buyer_address_text<>''")


def _migrate_soft_delete_tables(con: sqlite3.Connection) -> None:
    """Soft delete for master data (v22).

    Companies and products are never removed outright once referenced by
    archived records. Deleting moves them to a recycle bin (deleted=1); a
    final purge is only possible while no active documents remain.
    """
    for table in ("companies", "products"):
        _add_column(con, table, "deleted INTEGER NOT NULL DEFAULT 0")
        _add_column(con, table, "deleted_at TEXT")
        _add_column(con, table, "deleted_by TEXT")


def _migrate_document_languages(con: sqlite3.Connection) -> None:
    """Englische Belegvarianten bleiben fest mit ihrem deutschen Preset verknuepft."""
    for definition in ("name_en TEXT NOT NULL DEFAULT ''", "symbol_en TEXT NOT NULL DEFAULT ''"):
        _add_column(con, "units", definition)
    for definition in (
        "document_language TEXT NOT NULL DEFAULT 'de'",
        "payment_text_en TEXT NOT NULL DEFAULT ''",
        "skonto_text_en TEXT NOT NULL DEFAULT ''",
        "delivery_terms_en TEXT NOT NULL DEFAULT ''",
    ):
        _add_column(con, "companies", definition)
    _add_column(con, "products", "notes_en TEXT NOT NULL DEFAULT ''")
    _add_column(con, "documents", "language TEXT NOT NULL DEFAULT 'de'")
    _add_column(con, "purchase_orders", "language TEXT NOT NULL DEFAULT 'de'")
    for definition in (
        "intro_text_en TEXT NOT NULL DEFAULT ''",
        "payment_text_en TEXT NOT NULL DEFAULT ''",
        "skonto_text_en TEXT NOT NULL DEFAULT ''",
        "footer_text_en TEXT NOT NULL DEFAULT ''",
    ):
        _add_column(con, "document_presets", definition)
    _add_column(con, "reminder_presets", "text_en TEXT NOT NULL DEFAULT ''")


def _migrate_invoice_export_fields(con: sqlite3.Connection) -> None:
    """Proforma-Kennzeichen und belegbezogene Empfänger-USt-ID (v40)."""
    _add_column(con, "documents", "is_proforma INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "documents", "recipient_vat_id TEXT NOT NULL DEFAULT ''")

    unit_translations = {
        "pcs": ("Piece", "pc."), "pair": ("Pair", "pair"), "set": ("Set", "set"),
        "unit": ("Unit", "unit"), "service": ("Service", "service"),
        "hour_service": ("Working hour", "hr"), "pack": ("Pack", "pack"),
        "box": ("Box", "box"), "crate": ("Crate", "crate"), "pallet": ("Pallet", "pallet"),
        "roll": ("Roll", "roll"), "bag": ("Bag", "bag"), "bundle": ("Bundle", "bundle"),
        "bottle": ("Bottle", "btl."), "can": ("Can", "can"), "tube": ("Tube", "tube"),
        "kg": ("Kilogram", "kg"), "g": ("Gram", "g"), "mg": ("Milligram", "mg"),
        "t": ("Tonne", "t"), "l": ("Litre", "l"), "ml": ("Millilitre", "ml"),
        "m3": ("Cubic metre", "m³"), "m": ("Metre", "m"), "cm": ("Centimetre", "cm"),
        "mm": ("Millimetre", "mm"), "km": ("Kilometre", "km"),
        "m2": ("Square metre", "m²"), "cm2": ("Square centimetre", "cm²"),
        "ha": ("Hectare", "ha"), "h": ("Hour", "h"), "min": ("Minute", "min"),
        "day": ("Day", "day"), "month": ("Month", "month"),
    }
    for code, (name_en, symbol_en) in unit_translations.items():
        con.execute("UPDATE units SET name_en=CASE WHEN TRIM(name_en)='' THEN ? ELSE name_en END,symbol_en=CASE WHEN TRIM(symbol_en)='' THEN ? ELSE symbol_en END WHERE code=?", (name_en, symbol_en, code))

    con.execute("UPDATE companies SET payment_text_en='{ZAHLUNGSZIEL} days via Orbian. ({FAELLIG})' WHERE name LIKE 'Siemens Energy%' AND TRIM(payment_text_en)='' AND TRIM(payment_text)<>''")
    con.execute("UPDATE companies SET delivery_terms_en='free delivery' WHERE name LIKE 'BENDER GmbH%' AND TRIM(delivery_terms_en)='' AND TRIM(delivery_terms)<>''")


def _migrate_companies_table(con: sqlite3.Connection) -> None:
    for definition in (
        "legal_form TEXT NOT NULL DEFAULT ''",
        "customer_number TEXT NOT NULL DEFAULT ''",
        "supplier_number TEXT NOT NULL DEFAULT ''",
        "vat_id TEXT NOT NULL DEFAULT ''",
        "city TEXT NOT NULL DEFAULT ''",
        "payment_text TEXT NOT NULL DEFAULT ''",
        "skonto_text TEXT NOT NULL DEFAULT ''",
        "delivery_terms TEXT NOT NULL DEFAULT ''",
        "currency TEXT NOT NULL DEFAULT 'EUR'",
        "price_group TEXT NOT NULL DEFAULT 'Standardpreise'",
        "document_preset_name TEXT NOT NULL DEFAULT ''",
        "invoice_preset_name TEXT NOT NULL DEFAULT ''",
        "delivery_preset_name TEXT NOT NULL DEFAULT ''",
        "credit_preset_name TEXT NOT NULL DEFAULT ''",
        "order_confirmation_preset_name TEXT NOT NULL DEFAULT ''",
        "billing_address_id INTEGER",
        "delivery_address_id INTEGER",
        "delivery_same_as_billing INTEGER NOT NULL DEFAULT 1",
        "notes TEXT NOT NULL DEFAULT ''",
        "invoice_emails TEXT NOT NULL DEFAULT ''",
        "updated_at TEXT NOT NULL DEFAULT ''",
    ):
        _add_column(con, "companies", definition)
    _add_column(con, "companies", "tax_exempt INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "documents", "tax_exempt INTEGER NOT NULL DEFAULT 0")
    # Preserve the legacy number as the customer/supplier number for old databases.
    con.execute("""
        UPDATE companies
        SET customer_number = CASE WHEN customer_number = '' AND is_customer = 1 THEN COALESCE(number, '') ELSE customer_number END,
            supplier_number = CASE WHEN supplier_number = '' AND is_supplier = 1 AND is_customer = 0 THEN COALESCE(number, '') ELSE supplier_number END,
            updated_at = CASE WHEN updated_at = '' THEN created_at ELSE updated_at END
    """)
    # Resolve separate invoice and delivery addresses for legacy company records.
    con.execute("""
        UPDATE companies
        SET billing_address_id = COALESCE(
                billing_address_id,
                (SELECT a.id FROM company_addresses a WHERE a.company_id=companies.id AND LOWER(a.address_type) LIKE 'rechnung%' ORDER BY a.is_default DESC,a.id LIMIT 1),
                (SELECT a.id FROM company_addresses a WHERE a.company_id=companies.id ORDER BY a.is_default DESC,a.id LIMIT 1)
            )
    """)
    con.execute("""
        UPDATE companies
        SET delivery_address_id = COALESCE(
                delivery_address_id,
                (SELECT a.id FROM company_addresses a WHERE a.company_id=companies.id AND (LOWER(a.address_type) LIKE 'liefer%' OR LOWER(a.address_type) LIKE 'versand%') ORDER BY a.is_default DESC,a.id LIMIT 1),
                billing_address_id
            )
    """)
    con.execute("""
        UPDATE companies
        SET delivery_same_as_billing = CASE
            WHEN delivery_address_id IS NULL OR delivery_address_id=billing_address_id THEN 1 ELSE 0 END
    """)



def _migrate_orders_table(con: sqlite3.Connection) -> None:
    _add_column(con, "orders", "eternal_archived INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "orders", "eternal_archived_at TEXT")
    # "Bereits ausgefuehrt": Auftrag/Vorvertrag wurde vor dem Anlegen erfuellt.
    _add_column(con, "orders", "already_executed INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "orders", "contract_id INTEGER")
    _add_column(con, "orders", "company_contact_id INTEGER")
    _add_column(con, "orders", "document_contact_user_id INTEGER")
    # Freiwillige Rahmenvertragsvorgaben: NULL bedeutet nicht festgelegt.
    for field in (
        "rv_payment_days INTEGER", "rv_cash_discount_percent REAL",
        "rv_cash_discount_days INTEGER", "rv_payment_text TEXT NOT NULL DEFAULT ''",
        "rv_skonto_text TEXT NOT NULL DEFAULT ''", "rv_delivery_terms TEXT NOT NULL DEFAULT ''",
        "rv_delivery_date TEXT",
    ):
        _add_column(con, "orders", field)
    # Vorab erstellte Belege (ausserhalb der Software) reservieren Nummern
    # im jeweiligen Nummernkreis: Startnummer + Anzahl, naechste Nummer ist
    # Startnummer + Anzahl.
    con.execute("""
        CREATE TABLE IF NOT EXISTS order_pre_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            order_id INTEGER NOT NULL,
            doc_type TEXT NOT NULL,
            start_number INTEGER NOT NULL DEFAULT 1,
            document_count INTEGER NOT NULL DEFAULT 1,
            created_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(order_id) REFERENCES orders(id) ON DELETE CASCADE
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_order_pre_documents_type ON order_pre_documents(doc_type)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_order_pre_documents_order ON order_pre_documents(order_id)")
    # Rahmenvertragspositionen: Mindestabnahme und Liefer-Toleranzband (NULL = nicht gesetzt).
    _add_column(con, "order_items", "min_order_quantity REAL")
    _add_column(con, "order_items", "over_delivery_tolerance REAL")
    _add_column(con, "order_items", "contract_item_id INTEGER")
    con.execute("CREATE INDEX IF NOT EXISTS idx_orders_contract ON orders(contract_id)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_order_items_contract ON order_items(contract_item_id)")


def _migrate_import_order_tables(con: sqlite3.Connection) -> None:
    """Importierbare Auftraege: externe Schluessel und Positionsart.

    - ``orders.external_key`` und ``order_items.external_key`` schuetzen vor
      Doppelimporten: derselbe Schluessel aktualisiert statt zu duplizieren.
    - ``order_items.item_type`` unterscheidet Produktposition, freie Position
      und reine Textposition (ohne Menge).
    """
    _add_column(con, "orders", "external_key TEXT NOT NULL DEFAULT ''")
    _add_column(con, "order_items", "external_key TEXT NOT NULL DEFAULT ''")
    _add_column(con, "order_items", "item_type TEXT NOT NULL DEFAULT 'Produkt'")
    con.execute(
        "CREATE UNIQUE INDEX IF NOT EXISTS idx_orders_external_key ON orders(external_key) WHERE external_key<>''"
    )
    con.execute(
        "CREATE INDEX IF NOT EXISTS idx_order_items_external_key ON order_items(order_id,external_key)"
    )


def _migrate_purchase_order_items_table(con: sqlite3.Connection) -> None:
    """Persist the quoted price bundle while keeping unit_price per unit."""
    _add_column(con, "purchase_order_items", "price_basis REAL NOT NULL DEFAULT 1")
    _add_column(con, "purchase_order_items", "tax_rate REAL NOT NULL DEFAULT 19")


def _migrate_purchase_orders_table(con: sqlite3.Connection) -> None:
    """Remove obsolete supplier reference fields without deleting orders."""
    _add_column(con, "purchase_orders", "payment_text TEXT NOT NULL DEFAULT ''")
    _add_column(con, "purchase_orders", "skonto_text TEXT NOT NULL DEFAULT ''")
    _add_column(con, "purchase_orders", "delivery_terms TEXT NOT NULL DEFAULT ''")
    _add_column(con, "purchase_orders", "language TEXT NOT NULL DEFAULT 'de'")
    _add_column(con, "purchase_orders", "conditions_override INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "purchase_orders", "supplier_contact_id INTEGER")
    _add_column(con, "purchase_orders", "tax_exempt INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "purchase_orders", "final_delivery INTEGER NOT NULL DEFAULT 0")
    for field in ("payment_days INTEGER", "cash_discount_percent REAL", "cash_discount_days INTEGER"):
        _add_column(con, "purchase_orders", field)
    cols = _columns(con, "purchase_orders")
    obsolete = {"supplier_reference", "supplier_order_number"} & cols
    if not obsolete:
        return
    con.execute("PRAGMA foreign_keys=OFF")
    con.execute("""
        CREATE TABLE IF NOT EXISTS purchase_orders_new (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            number TEXT NOT NULL UNIQUE,
            supplier_id INTEGER NOT NULL,
            supplier_contact_id INTEGER,
            order_id INTEGER,
            status TEXT NOT NULL DEFAULT 'Offen',
            order_date TEXT NOT NULL,
            expected_date TEXT,
            tax_exempt INTEGER NOT NULL DEFAULT 0,
            language TEXT NOT NULL DEFAULT 'de',
            payment_days INTEGER,
            cash_discount_percent REAL,
            cash_discount_days INTEGER,
            payment_text TEXT NOT NULL DEFAULT '',
            skonto_text TEXT NOT NULL DEFAULT '',
            delivery_terms TEXT NOT NULL DEFAULT '',
            conditions_override INTEGER NOT NULL DEFAULT 0,
            notes TEXT NOT NULL DEFAULT '',
            received_at TEXT,
            final_delivery INTEGER NOT NULL DEFAULT 0,
            cancelled_at TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(supplier_id) REFERENCES companies(id),
            FOREIGN KEY(order_id) REFERENCES orders(id)
        )
    """)
    con.execute("""
        INSERT INTO purchase_orders_new(id,number,supplier_id,supplier_contact_id,order_id,status,order_date,expected_date,tax_exempt,language,payment_days,cash_discount_percent,cash_discount_days,payment_text,skonto_text,delivery_terms,conditions_override,notes,received_at,final_delivery,cancelled_at,created_at,updated_at)
        SELECT id,number,supplier_id,supplier_contact_id,order_id,status,order_date,expected_date,tax_exempt,language,payment_days,cash_discount_percent,cash_discount_days,payment_text,skonto_text,delivery_terms,conditions_override,notes,received_at,final_delivery,cancelled_at,created_at,updated_at
        FROM purchase_orders
    """)
    con.execute("DROP TABLE purchase_orders")
    con.execute("ALTER TABLE purchase_orders_new RENAME TO purchase_orders")
    con.execute("CREATE INDEX IF NOT EXISTS idx_purchase_orders_supplier ON purchase_orders(supplier_id, order_date)")
    con.execute("PRAGMA foreign_keys=ON")


def _migrate_purchase_receipts(con: sqlite3.Connection) -> None:
    """Wareneingangshistorie mit Lieferanten-Lieferschein und Endlieferung."""
    con.execute("""
        CREATE TABLE IF NOT EXISTS purchase_receipts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            purchase_order_id INTEGER NOT NULL,
            supplier_delivery_note_number TEXT NOT NULL DEFAULT '',
            received_at TEXT NOT NULL,
            final_delivery INTEGER NOT NULL DEFAULT 0,
            actor TEXT NOT NULL DEFAULT '',
            correction_of_receipt_id INTEGER,
            correction_reason TEXT NOT NULL DEFAULT '',
            FOREIGN KEY(purchase_order_id) REFERENCES purchase_orders(id) ON DELETE CASCADE
        )
    """)
    con.execute("""
        CREATE TABLE IF NOT EXISTS purchase_receipt_items (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            receipt_id INTEGER NOT NULL,
            purchase_order_item_id INTEGER NOT NULL,
            quantity REAL NOT NULL,
            FOREIGN KEY(receipt_id) REFERENCES purchase_receipts(id) ON DELETE CASCADE,
            FOREIGN KEY(purchase_order_item_id) REFERENCES purchase_order_items(id)
        )
    """)
    con.execute("CREATE INDEX IF NOT EXISTS idx_purchase_receipts_order ON purchase_receipts(purchase_order_id,received_at)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_purchase_receipt_items_receipt ON purchase_receipt_items(receipt_id)")
    _add_column(con, "purchase_receipts", "correction_of_receipt_id INTEGER")
    _add_column(con, "purchase_receipts", "correction_reason TEXT NOT NULL DEFAULT ''")
    _add_column(con, "stock_movements", "purchase_order_id INTEGER")
    _add_column(con, "stock_movements", "purchase_receipt_id INTEGER")
    con.execute("CREATE INDEX IF NOT EXISTS idx_stock_movements_purchase ON stock_movements(purchase_order_id,purchase_receipt_id)")


def _migrate_document_print_status(con: sqlite3.Connection) -> None:
    """Allow internal purchase and receipt documents without losing print history."""
    existing = con.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='document_print_status'"
    ).fetchone()
    if existing and "purchase_receipt" in str(existing[0] or ""):
        return
    if existing:
        con.execute("ALTER TABLE document_print_status RENAME TO document_print_status_legacy")
    con.execute("""CREATE TABLE IF NOT EXISTS document_print_status (
        kind TEXT NOT NULL CHECK(kind IN ('document','purchase','purchase_receipt')),
        record_id INTEGER NOT NULL,
        printed_at TEXT NOT NULL,
        printed_by TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(kind,record_id)
    )""")
    if existing:
        con.execute("INSERT INTO document_print_status SELECT * FROM document_print_status_legacy")
        con.execute("DROP TABLE document_print_status_legacy")


def _migrate_products_table(con: sqlite3.Connection) -> None:
    for definition in (
        "description TEXT NOT NULL DEFAULT ''",
        "ean_gtin TEXT NOT NULL DEFAULT ''",
        "purchase_price REAL NOT NULL DEFAULT 0",
        # Preisbuendelung fuer Eingabe und Anzeige: der Preis gilt fuer diese
        # Menge (z.B.520 je1000 kg). purchase_price bleibt der Preis je Einheit.
        "purchase_price_qty REAL NOT NULL DEFAULT 1",
        "notes TEXT NOT NULL DEFAULT ''",
        # Dienstleistung: kein Bestand, keine Lagerbuchung. Der Bestand eines
        # Produkts bleibt unberuehrt; nur die Buchlogik ueberspringt es.
        # Bestehende Artikel bleiben durch den Standardwert 0 normale Ware.
        "is_service INTEGER NOT NULL DEFAULT 0",
    ):
        _add_column(con, "products", definition)


def _migrate_article_sequence_label(con: sqlite3.Connection) -> None:
    """Der allgemeine Artikelnummernkreis heisst jetzt "Artikel Allgemein".

    Die Artikel-Nummernkreise (Tabelle article_number_series) sind davon
    getrennt und werden im Assistenten als eigene Liste gefuehrt.
    """
    con.execute("UPDATE number_sequences SET doc_type='Artikel Allgemein' WHERE doc_type='Artikel'")


def _migrate_article_number_series_table(con: sqlite3.Connection) -> None:
    """Beliebig viele Nummernkreise fuer Artikel.

    Jeder Kreis hat einen Namen, ein Muster und einen eigenen Zaehler. Artikel
    werden einem Kreis zugeordnet; die Nummern laufen je Kreis unabhaengig
    voneinander weiter (z. B. Material 1 -> Y5001, Material 2 -> X3001).
    """
    con.execute("""
        CREATE TABLE IF NOT EXISTS article_number_series (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL UNIQUE,
            pattern TEXT NOT NULL DEFAULT 'ART-{NUMBER:05}',
            start_number INTEGER NOT NULL DEFAULT 1,
            next_number INTEGER NOT NULL DEFAULT 1,
            reset_mode TEXT NOT NULL DEFAULT 'nie',
            last_year INTEGER NOT NULL DEFAULT 0,
            last_month INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 1,
            is_default INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT ''
        )
    """)
    _add_column(con, "products", "article_series_id INTEGER")
    con.execute("CREATE INDEX IF NOT EXISTS idx_products_article_series ON products(article_series_id)")


def _migrate_number_sequences_table(con: sqlite3.Connection) -> None:
    _add_column(con, "number_sequences", "start_number INTEGER NOT NULL DEFAULT 1")
    con.execute("""
        UPDATE number_sequences
        SET start_number = 1
        WHERE start_number IS NULL OR start_number < 1
    """)


def _format_number_pattern(pattern: str, number: int) -> str:
    """Naechste Nummer eines Nummernmusters bauen ({YEAR}/{YEAR2}/{MONTH}/{NUMBER})."""
    import re
    today = datetime.now()
    value = (pattern.replace("{TYPE}", "Bestellung")
                    .replace("{YEAR}", str(today.year))
                    .replace("{YEAR2}", str(today.year)[-2:])
                    .replace("{MONTH}", f"{today.month:02d}"))
    return re.sub(r"\{NUMBER(?::0?(\d+))?\}",
                  lambda m: str(number).zfill(int(m.group(1))) if m.group(1) else str(number),
                  value)


def _migrate_bestellung_number_series(con: sqlite3.Connection) -> None:
    """Interner Nummernkreis fuer Bestellungen - Standardmuster ohne Bindestrich.

    Nur ein unveraendertes Alt-Muster wird umgestellt; ein selbst
    gesetztes Muster bleibt unberuehrt. Bestellungen ohne Nummer werden
    nachgezogen, damit jedes Bestellobjekt eine Bestellnummer traegt.
    """
    today = datetime.now()
    con.execute(
        "INSERT OR IGNORE INTO number_sequences"
        "(doc_type,pattern,start_number,next_number,reset_mode,last_year,last_month,active)"
        " VALUES(?,?,?,?,?,?,?,1)",
        ("Bestellung", "BE{YEAR}{NUMBER:05}", 1, 1, "jährlich", today.year, today.month),
    )
    con.execute(
        "UPDATE number_sequences SET pattern='BE{YEAR}{NUMBER:05}'"
        " WHERE doc_type='Bestellung' AND pattern='BE-{YEAR}-{NUMBER:05}'"
    )
    row = con.execute(
        "SELECT pattern,next_number FROM number_sequences WHERE doc_type='Bestellung'"
    ).fetchone()
    pattern = str(row[0]) if row and row[0] else "BE{YEAR}{NUMBER:05}"
    if "{NUMBER" not in pattern:
        pattern = "BE{YEAR}{NUMBER:05}"
    try:
        counter = max(1, int(row[1] or 1)) if row else 1
    except (TypeError, ValueError):
        counter = 1
    used = {str(value) for (value,) in con.execute(
        "SELECT number FROM purchase_orders WHERE TRIM(COALESCE(number,''))<>''")}
    missing = [int(po_id) for (po_id,) in con.execute(
        "SELECT id FROM purchase_orders WHERE TRIM(COALESCE(number,''))='' ORDER BY id")]
    for po_id in missing:
        candidate = _format_number_pattern(pattern, counter)
        while candidate in used:
            counter += 1
            candidate = _format_number_pattern(pattern, counter)
        con.execute("UPDATE purchase_orders SET number=? WHERE id=?", (candidate, po_id))
        used.add(candidate)
        counter += 1


def _migrate_workflow_tables(con: sqlite3.Connection) -> None:
    for definition in (
        "unit_cost REAL",
        "total_cost REAL",
    ):
        _add_column(con, "stock_movements", definition)
    con.execute("""
        CREATE TABLE IF NOT EXISTS app_assets (
            key TEXT PRIMARY KEY,
            filename TEXT NOT NULL DEFAULT '',
            mime_type TEXT NOT NULL DEFAULT 'application/octet-stream',
            content BLOB NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)
    for definition in (
        "customer_reference TEXT NOT NULL DEFAULT ''",
        "delivery_address TEXT NOT NULL DEFAULT ''",
        "notes TEXT NOT NULL DEFAULT ''",
    ):
        _add_column(con, "deliveries", definition)
    for definition in (
        "recipient_address_id INTEGER",
        "billing_address_id INTEGER",
        "delivery_address_id INTEGER",
        "order_id INTEGER",
        "delivery_address_snapshot_json TEXT NOT NULL DEFAULT ''",
        "stock_posted INTEGER NOT NULL DEFAULT 0",
        "stock_shortfall_posted INTEGER NOT NULL DEFAULT 0",
        "conditions_override INTEGER NOT NULL DEFAULT 0",
        "source_document_id INTEGER",
        "discount_percent REAL NOT NULL DEFAULT 0",
        "cash_discount_percent REAL NOT NULL DEFAULT 0",
        "cash_discount_days INTEGER NOT NULL DEFAULT 0",
        "intro_text TEXT NOT NULL DEFAULT ''",
        "payment_text TEXT NOT NULL DEFAULT ''",
        "skonto_text TEXT NOT NULL DEFAULT ''",
        "additional_info TEXT NOT NULL DEFAULT ''",
        "delivery_terms TEXT NOT NULL DEFAULT ''",
        "footer_text TEXT NOT NULL DEFAULT ''",
        "internal_note TEXT NOT NULL DEFAULT ''",
        "archived_at TEXT",
        "reminder_level INTEGER NOT NULL DEFAULT 0",
        "recipient_snapshot_json TEXT NOT NULL DEFAULT ''",
        "sender_snapshot_json TEXT NOT NULL DEFAULT ''",
        "reminder_base_amount REAL NOT NULL DEFAULT 0",
        "reminder_fee REAL NOT NULL DEFAULT 0",
        "show_user_contact INTEGER NOT NULL DEFAULT 1",
        "show_billing_address INTEGER NOT NULL DEFAULT 1",
        "show_delivery_address INTEGER NOT NULL DEFAULT 1",
        "show_buyer_address INTEGER NOT NULL DEFAULT 1",
        "billing_address_text TEXT NOT NULL DEFAULT ''",
        "delivery_address_text TEXT NOT NULL DEFAULT ''",
        "buyer_address_text TEXT NOT NULL DEFAULT ''",
        "billing_address_text_enabled INTEGER NOT NULL DEFAULT 0",
        "delivery_address_text_enabled INTEGER NOT NULL DEFAULT 0",
        "buyer_address_text_enabled INTEGER NOT NULL DEFAULT 0",
        "document_contact_snapshot_json TEXT NOT NULL DEFAULT ''",
    ):
        _add_column(con, "documents", definition)
    _add_column(con, "document_items", "source_order_item_id INTEGER")
    # Rabattposition: eine Belegposition, die den Betrag mindert statt zu
    # erhoehen. Deshalb ist ihr Preis negativ - bei allen anderen Belegarten
    # bleibt ein negativer Positionspreis ein Fehler.
    _add_column(con, "document_items", "is_discount INTEGER NOT NULL DEFAULT 0")
    # Backfill the explicit address columns without changing existing document semantics.
    con.execute("UPDATE documents SET delivery_address_id=COALESCE(delivery_address_id,recipient_address_id) WHERE type IN ('Lieferschein','Auftragsbestätigung')")
    con.execute("UPDATE documents SET billing_address_id=COALESCE(billing_address_id,recipient_address_id) WHERE type NOT IN ('Lieferschein','Auftragsbestätigung')")

    con.execute("CREATE INDEX IF NOT EXISTS idx_document_items_order_source ON document_items(source_order_item_id)")

    for definition in (
        "discount_amount REAL NOT NULL DEFAULT 0",
        "settlement_amount REAL NOT NULL DEFAULT 0",
        "entry_type TEXT NOT NULL DEFAULT 'Zahlung'",
        "reference TEXT NOT NULL DEFAULT ''",
    ):
        _add_column(con, "payments", definition)
    con.execute("UPDATE payments SET settlement_amount=amount WHERE settlement_amount=0 AND amount<>0")
    con.execute("""
        CREATE TABLE IF NOT EXISTS document_source_links (
            document_id INTEGER NOT NULL,
            source_document_id INTEGER NOT NULL,
            link_type TEXT NOT NULL DEFAULT 'invoice_source',
            PRIMARY KEY(document_id, source_document_id, link_type),
            FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE,
            FOREIGN KEY(source_document_id) REFERENCES documents(id) ON DELETE CASCADE
        )
    """)

def _migrate_stock_archive_table(con: sqlite3.Connection) -> None:
    """Stock archive state per movement (v20).

    Archiving is purely organizational: archived movements disappear from the
    movement list on the stock page but never lose their inventory effect.
    """
    _add_column(con, "stock_movements", "archived INTEGER NOT NULL DEFAULT 0")
    _add_column(con, "stock_movements", "archived_at TEXT")
    _add_column(con, "stock_movements", "eternal_archived INTEGER NOT NULL DEFAULT 0")


def default_roles() -> dict[str, dict]:
    all_permissions = [
        "dashboard.view", "finance.view", "sender.manage", "companies.view", "companies.manage",
        "products.view", "products.manage", "stock.view", "stock.receive", "stock.adjust",
        "purchasing.view", "purchasing.manage", "purchasing.receive",
        "orders.view", "orders.manage", "deliveries.view", "deliveries.manage", "invoices.view", "invoices.manage",
        "payments.manage", "credits.view", "credits.manage", "reminders.view", "reminders.manage",
        "xrechnung.view", "archive.view", "archive.manage", "settings.manage", "users.manage", "audit.view",
    ]
    # Kaufleute verwalten die kaufmännischen ERP-Abläufe, sind aber bewusst
    # keine zweite Administratorrolle. Benutzer-/Rollenverwaltung und globale
    # Systemeinstellungen bleiben Administratoren vorbehalten.
    kaufleute = [
        "dashboard.view", "finance.view", "sender.manage", "companies.view", "companies.manage",
        "products.view", "products.manage", "stock.view", "stock.receive", "stock.adjust",
        "purchasing.view", "purchasing.manage", "purchasing.receive",
        "orders.view", "orders.manage", "deliveries.view", "deliveries.manage",
        "invoices.view", "invoices.manage", "payments.manage", "credits.view", "credits.manage",
        "reminders.view", "reminders.manage", "xrechnung.view", "archive.view", "archive.manage",
        "audit.view",
    ]
    produktion = ["dashboard.view", "products.view", "stock.view", "stock.receive", "purchasing.view", "purchasing.receive", "deliveries.view"]
    return {
        "Administrator": {"description": "Vollzugriff auf alle ERP-Bereiche und Einstellungen.", "permissions": all_permissions, "protected": 1},
        "Kaufleute": {"description": "Kaufmännische Verwaltung von Stammdaten, Vorgängen und Belegen.", "permissions": kaufleute, "protected": 1},
        "Produktion": {"description": "Produkte und Bestände ansehen sowie Wareneingänge buchen.", "permissions": produktion, "protected": 1},
    }


def ensure_default_roles(con: sqlite3.Connection) -> None:
    defaults = default_roles()
    legacy_admin_permissions = set(defaults["Administrator"]["permissions"]) - {"purchasing.view", "purchasing.manage", "purchasing.receive"}
    legacy_kaufleute_permissions = set(defaults["Kaufleute"]["permissions"]) - {"purchasing.view", "purchasing.manage", "purchasing.receive"}
    for name, data in defaults.items():
        con.execute(
            "INSERT OR IGNORE INTO roles(name,description,permissions_json,protected,active) VALUES(?,?,?,?,1)",
            (name, data["description"], json.dumps(data["permissions"], ensure_ascii=False), data["protected"]),
        )
        if data["protected"]:
            con.execute(
                "UPDATE roles SET description=?, protected=1 WHERE name=?",
                (data["description"], name),
            )
        current = con.execute("SELECT permissions_json FROM roles WHERE name=?", (name,)).fetchone()
        try:
            current_permissions = set(json.loads(current[0] or "[]")) if current else set()
        except Exception:
            current_permissions = set()
        if name == "Administrator":
            # Nur die unveränderte bisherige Standardrolle erhält das neue Finanzrecht.
            # Individuell angepasste Administratorrollen bleiben wie bisher unangetastet.
            if current_permissions == legacy_admin_permissions:
                con.execute(
                    "UPDATE roles SET permissions_json=? WHERE name=?",
                    (json.dumps(data["permissions"], ensure_ascii=False), name),
                )
        elif name == "Kaufleute":
            # Alte unveränderte Standardrollen erhalten das neue Finanzrecht automatisch.
            # Individuell angepasste Rollen bleiben unangetastet.
            if current_permissions == legacy_admin_permissions or current_permissions == legacy_kaufleute_permissions:
                con.execute(
                    "UPDATE roles SET permissions_json=? WHERE name=?",
                    (json.dumps(data["permissions"], ensure_ascii=False), name),
                )
    con.execute("UPDATE users SET role='Administrator' WHERE role IN ('admin','Admin')")
    con.execute("UPDATE users SET role='Kaufleute' WHERE role IN ('Kaufleute / Admin','Kaufmann')")


def ensure_default_admin(con: sqlite3.Connection, initial_password: str | None = None) -> None:
    row = con.execute("SELECT id, password_hash FROM users WHERE username = ?", (DEFAULT_ADMIN_USERNAME,)).fetchone()
    password_hash = generate_password_hash(initial_password or secrets.token_urlsafe(18))
    if row is None:
        con.execute(
            """INSERT INTO users(username, display_name, role, active, password_hash, created_at)
               VALUES (?, ?, 'Administrator', 1, ?, ?)""",
            (DEFAULT_ADMIN_USERNAME, DEFAULT_ADMIN_DISPLAY_NAME, password_hash, utc_now()),
        )
    elif not row[1]:
        con.execute(
            "UPDATE users SET password_hash = ?, role = 'Administrator', active = 1 WHERE id = ?",
            (password_hash, row[0]),
        )


def _release_legacy_ab_number(con: sqlite3.Connection, wanted: str, target_id: int | None = None) -> list[dict]:
    """Verschiebt ausschliesslich kollidierende, nicht zugeordnete ABs ins Altarchiv."""
    conflicts = con.execute("SELECT id,type,number,order_id FROM documents WHERE number=?", (wanted,)).fetchall()
    changed = []
    for row in conflicts:
        doc_id, doc_type, old_number, linked_order_id = row
        if target_id is not None and int(doc_id) == int(target_id):
            continue
        if doc_type != "Auftragsbestätigung" or linked_order_id is not None:
            raise ValueError(f"AB-Nummer {wanted} ist bereits dem Beleg {old_number} zugeordnet. Bitte dessen Auftragsverknüpfung prüfen.")
        archived_number = f"ALT-AB-{int(doc_id):06d}"
        if con.execute("SELECT 1 FROM documents WHERE number=? AND id<>?", (archived_number,doc_id)).fetchone():
            raise ValueError(f"Archivnummer {archived_number} bereits belegt.")
        con.execute("UPDATE documents SET number=? WHERE id=?", (archived_number,doc_id))
        changed.append({"id": int(doc_id), "old_number": old_number, "archive_number": archived_number})
    return changed


def _migrate_unlinked_confirmations_to_orders(con: sqlite3.Connection) -> None:
    """Legt fuer historische, unverbundene ABs je einen Einzelauftrag an (v39).

    Alte Importbestaende enthielten Auftragsbestaetigungen, bevor das eigene
    Auftragsobjekt eingefuehrt wurde. Die AB bleibt unveraendert; der neue
    Auftrag uebernimmt Kopf und Positionen und wird anschliessend mit ihr
    verknuepft. Die Migration ist ueber ``external_key`` auch nach einem
    abgebrochenen Lauf wiederholbar.
    """
    marker = "unlinked_confirmations_to_orders_v1"
    if con.execute("SELECT 1 FROM meta WHERE key=?", (marker,)).fetchone():
        return
    rows = con.execute(
        """SELECT id,number,company_id,status,issue_date,customer_reference,
                  billing_address_id,delivery_address_id,recipient_address_id,
                  company_contact_id,document_contact_snapshot_json,internal_note,
                  archived,archived_at,created_at,updated_at
             FROM documents
            WHERE type='Auftragsbestätigung' AND order_id IS NULL
            ORDER BY id"""
    ).fetchall()
    migrated = 0
    for row in rows:
        (document_id, number, company_id, _document_status, issue_date,
         customer_reference, billing_address_id, delivery_address_id,
         recipient_address_id, company_contact_id, contact_snapshot_json,
         internal_note, archived, archived_at, created_at, updated_at) = row
        external_key = f"legacy-ab:{int(document_id)}"
        existing = con.execute("SELECT id FROM orders WHERE external_key=?", (external_key,)).fetchone()
        if existing:
            order_id = int(existing[0])
        else:
            order_number = str(number or f"ALT-AB-{int(document_id):06d}").strip()
            conflict = con.execute("SELECT id FROM orders WHERE number=?", (order_number,)).fetchone()
            if conflict:
                order_number = f"{order_number}-ALT-{int(document_id)}"
            try:
                snapshot = json.loads(contact_snapshot_json or "{}")
            except (TypeError, ValueError, json.JSONDecodeError):
                snapshot = {}
            document_contact_user_id = snapshot.get("user_id")
            order_date = str(issue_date or created_at or utc_now())[:10]
            stamp = str(updated_at or created_at or utc_now())
            order_id = int(con.execute(
                """INSERT INTO orders(
                       number,company_id,order_type,status,order_date,
                       customer_reference,billing_address_id,delivery_address_id,
                       notes,eternal_archived,eternal_archived_at,created_at,updated_at,
                       already_executed,external_key,company_contact_id,document_contact_user_id)
                   VALUES(?,?,'Auftrag','Offen',?,?,?,?,?,?,?,?,?,0,?,?,?)""",
                (order_number, company_id, order_date, str(customer_reference or ""),
                 billing_address_id, delivery_address_id or recipient_address_id,
                 str(internal_note or ""), int(archived or 0), archived_at,
                 str(created_at or stamp), stamp, external_key, company_contact_id,
                 document_contact_user_id),
            ).lastrowid)
            for item in con.execute(
                """SELECT id,product_id,article_number,description,quantity,unit,
                          unit_price,tax_rate,position,is_discount
                     FROM document_items WHERE document_id=? ORDER BY position,id""",
                (document_id,),
            ).fetchall():
                (document_item_id, product_id, article_number, description, quantity,
                 unit, unit_price, tax_rate, position, is_discount) = item
                # Rabatte sind Belegkonditionen und keine lieferbare Auftragsposition.
                if int(is_discount or 0):
                    continue
                order_item_id = int(con.execute(
                    """INSERT INTO order_items(
                           order_id,product_id,article_number,description,quantity,
                           delivered_quantity,unit,unit_price,tax_rate,position,external_key,item_type)
                       VALUES(?,?,?,?,?,0,?,?,?,?,?,'standard')""",
                    (order_id, product_id, str(article_number or ""), str(description or ""),
                     float(quantity or 0), str(unit or ""), float(unit_price or 0),
                     float(tax_rate or 0), int(position or 0),
                     f"legacy-ab-item:{int(document_item_id)}"),
                ).lastrowid)
                con.execute(
                    "UPDATE document_items SET source_order_item_id=? WHERE id=?",
                    (order_item_id, document_item_id),
                )
        con.execute("UPDATE documents SET order_id=? WHERE id=?", (order_id, document_id))
        # Direkte Korrektur-/Folgebelege erhalten dieselbe Auftragszuordnung,
        # sofern sie bislang noch keine eigene Zuordnung besitzen.
        con.execute(
            "UPDATE documents SET order_id=? WHERE source_document_id=? AND order_id IS NULL",
            (order_id, document_id),
        )
        migrated += 1
    con.execute(
        "INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
        (marker, json.dumps({"migrated": migrated, "completed_at": utc_now()}, ensure_ascii=False)),
    )


def _migrate_confirmation_numbers(con: sqlite3.Connection) -> None:
    """Gleicht Einzelauftrags-ABs ab; ursprüngliche Rahmenvertragsnummern bleiben erhalten."""
    import json
    import logging
    rows = con.execute("""SELECT d.id,d.number,d.order_id,o.number,o.order_type
                          FROM documents d JOIN orders o ON o.id=d.order_id
                          WHERE d.type='Auftragsbestätigung'
                          ORDER BY d.order_id,d.id""").fetchall()
    report = {"renumbered": [], "framework_renumbered": [], "archived_collisions": [], "unresolved": []}
    linked_ids = set()
    seen_orders = set()
    for doc_id, old, order_id, wanted, order_type in rows:
        linked_ids.add(doc_id)
        if order_id in seen_orders:
            report["unresolved"].append(f"Mehr als eine AB zu Auftrag {order_id}")
            continue
        seen_orders.add(order_id)
        if str(order_type or '') == 'Rahmenvertrag':
            # A historical framework confirmation can share its AR/RV number
            # with the framework order. Never consume a normal AB number for it.
            continue
        if old == wanted:
            continue
        try:
            # Savepoint haelt alle Aenderungen pro AB bei Problemen zusammen.
            con.execute("SAVEPOINT ab_sync")
            report_changes = _release_legacy_ab_number(con, str(wanted), doc_id)
            con.execute("UPDATE documents SET number=? WHERE id=?", (wanted, doc_id))
            con.execute("RELEASE SAVEPOINT ab_sync")
            report["archived_collisions"].extend(report_changes)
            report["renumbered"].append({"id": doc_id, "old_number": old, "order_number": wanted})
        except (ValueError, sqlite3.IntegrityError) as exc:
            con.execute("ROLLBACK TO SAVEPOINT ab_sync")
            con.execute("RELEASE SAVEPOINT ab_sync")
            report["unresolved"].append(f"AB {doc_id}, Auftrag {order_id}: {exc}")
    report["unlinked_ab_count"] = con.execute("SELECT COUNT(*) FROM documents WHERE type='Auftragsbestätigung' AND order_id IS NULL").fetchone()[0]
    con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES('ab_number_migration_report',?)", (json.dumps(report,ensure_ascii=False),))
    con.execute("DELETE FROM number_sequences WHERE doc_type='Auftragsbestätigung'")
    if report["unresolved"]:
        logging.getLogger(__name__).warning("Nicht aufgeloeste AB-Nummern: %s", report["unresolved"])


def _migrate_confirmation_payment_terms(con):
    """Keep the agreed period; an order confirmation is not a receivable."""
    _add_column(con, "documents", "payment_days INTEGER")
    invalid=con.execute("""SELECT id FROM documents WHERE type='Auftragsbestätigung' AND payment_days IS NULL AND COALESCE(due_date,'')<>''
        AND (julianday(substr(due_date,1,10)) IS NULL OR julianday(substr(issue_date,1,10)) IS NULL
             OR julianday(substr(due_date,1,10))<julianday(substr(issue_date,1,10))) LIMIT 1""").fetchone()
    if invalid: raise ValueError("Ungültiges historisches AB-Zahlungsziel, Beleg-ID " + str(invalid[0]) + "; keine automatische Umstellung.")
    con.execute("""UPDATE documents SET payment_days=MAX(0,CAST(julianday(substr(due_date,1,10))-julianday(substr(issue_date,1,10)) AS INTEGER))
                   WHERE type='Auftragsbestätigung' AND payment_days IS NULL AND due_date IS NOT NULL
                     AND julianday(substr(due_date,1,10)) IS NOT NULL AND julianday(substr(issue_date,1,10)) IS NOT NULL""")
    con.execute("UPDATE documents SET payment_days=0 WHERE type='Auftragsbestätigung' AND payment_days IS NULL AND due_date IS NULL AND rv_override_due_date=1")
    # Detach/reattach must retain the original relative agreement as well.
    if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='contract_ab_transfers'").fetchone():
        for row in con.execute("SELECT t.document_id,t.original_json,d.issue_date FROM contract_ab_transfers t JOIN documents d ON d.id=t.document_id").fetchall():
            try: original=json.loads(row['original_json'] or '{}')
            except (ValueError,TypeError): continue
            if 'due_date' in original:
                value=original.pop('due_date')
                if value:
                    days=con.execute('SELECT CAST(julianday(?)-julianday(?) AS INTEGER)',(str(value)[:10],str(row['issue_date'])[:10])).fetchone()[0]
                    original.setdefault('payment_days',max(0,days) if days is not None else None)
                else: original.setdefault('payment_days',0 if original.get('rv_override_due_date') else None)
                con.execute('UPDATE contract_ab_transfers SET original_json=? WHERE document_id=?',(json.dumps(original,ensure_ascii=False),row['document_id']))
    con.execute("UPDATE documents SET due_date=NULL WHERE type='Auftragsbestätigung' AND due_date IS NOT NULL")


def _migrate_order_addresses(con):
    # Additive only: old orders keep their existing address visibility.
    _add_column(con, "orders", "buyer_address_id INTEGER")
    _add_column(con, "orders", "language TEXT")
    for kind in ('billing', 'delivery', 'buyer'):
        default = 0 if kind == 'buyer' else 1
        _add_column(con, "orders", "show_%s_address INTEGER NOT NULL DEFAULT %d" % (kind, default))
        _add_column(con, "orders", "%s_address_extra TEXT NOT NULL DEFAULT ''" % kind)
        _add_column(con, "orders", "%s_address_text TEXT NOT NULL DEFAULT ''" % kind)


def _migrate_item_tax_snapshot(con):
    # Keep the effective tax rate and the editable rate separate. Unknown
    # historical exempt rates stay NULL; never guess from current master data.
    _add_column(con, "document_items", "tax_rate_before_exemption REAL")


def initialize_database(path: str, database_id: str, display_name: str, *, initial_admin_password: str | None = None) -> None:
    con = _melidb.connect(path)
    try:
        con.executescript(SCHEMA_SQL)
        _migrate_users_table(con)
        _add_column(con, "api_sessions", "central_version TEXT NOT NULL DEFAULT ''")
        _migrate_company_addresses_table(con)
        _migrate_documents_table(con)
        _add_column(con, "document_items", "use_theoretical_stock INTEGER NOT NULL DEFAULT 0")
        _add_column(con, "documents", "skonto_text TEXT NOT NULL DEFAULT ''")
        _add_column(con, "documents", "additional_info TEXT NOT NULL DEFAULT ''")
        for field in (
            "rv_override_due_date INTEGER NOT NULL DEFAULT 0",
            "rv_override_discount INTEGER NOT NULL DEFAULT 0",
            "rv_override_conditions INTEGER NOT NULL DEFAULT 0",
            "rv_override_delivery_date INTEGER NOT NULL DEFAULT 0",
            "rv_delivery_date TEXT",
        ):
            _add_column(con, "documents", field)
        _migrate_confirmation_payment_terms(con)
        _migrate_item_tax_snapshot(con)
        _migrate_units_table(con)
        _migrate_tax_rates_table(con)
        _migrate_companies_table(con)
        _add_column(con, "document_presets", "skonto_text TEXT NOT NULL DEFAULT ''")
        _migrate_orders_table(con)
        _migrate_order_addresses(con)
        for field in (
            "origin_entity_type TEXT NOT NULL DEFAULT ''",
            "origin_entity_id INTEGER",
            "origin_contract_id INTEGER",
        ):
            _add_column(con, "attachments", field)
        con.execute("CREATE INDEX IF NOT EXISTS idx_attachments_origin ON attachments(origin_entity_type,origin_entity_id)")
        _migrate_import_order_tables(con)
        _migrate_products_table(con)
        _migrate_purchase_orders_table(con)
        _migrate_purchase_order_items_table(con)
        _migrate_purchase_receipts(con)
        _migrate_document_languages(con)
        _migrate_invoice_export_fields(con)
        _migrate_document_print_status(con)
        _migrate_article_number_series_table(con)
        _migrate_article_sequence_label(con)
        _migrate_number_sequences_table(con)
        _migrate_bestellung_number_series(con)
        _migrate_stock_archive_table(con)
        _migrate_workflow_tables(con)
        _migrate_soft_delete_tables(con)
        _migrate_unlinked_confirmations_to_orders(con)
        _migrate_confirmation_numbers(con)
        if not con.execute("SELECT value FROM meta WHERE key = 'units_seeded'").fetchone():
            if not con.execute("SELECT 1 FROM units LIMIT 1").fetchone():
                con.executemany("INSERT OR IGNORE INTO units(code, name, symbol, category) VALUES (?, ?, ?, ?)", DEFAULT_UNITS)
            con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES ('units_seeded', '1')")
        now = utc_now()
        values = {
            "schema_version": str(SCHEMA_VERSION),
            "database_id": database_id,
            "display_name": display_name,
            "created_at": now,
        }
        for key, value in values.items():
            if key == "created_at":
                con.execute("INSERT OR IGNORE INTO meta(key, value) VALUES (?, ?)", (key, value))
            else:
                con.execute("INSERT OR REPLACE INTO meta(key, value) VALUES (?, ?)", (key, value))
        ensure_default_roles(con)
        # Universal accounts are assigned through MeliDB; never recreate a local admin.
        if not isinstance(con, _melidb.Connection):
            ensure_default_admin(con, initial_admin_password)
        if not con.execute("SELECT 1 FROM tax_rates LIMIT 1").fetchone():
            con.executemany("INSERT INTO tax_rates(name,rate,is_default,active,protected) VALUES(?,?,?,1,1)",[("Regelsteuersatz",19,1),("Ermäßigter Satz",7,0),("Steuerfrei",0,0)])
        seeded_presets = con.execute("SELECT 1 FROM meta WHERE key='document_presets_seeded'").fetchone()
        if not seeded_presets and not con.execute("SELECT 1 FROM document_presets LIMIT 1").fetchone():
            footer_en = ("[[FOOTER_COLUMNS]]\n[[COLUMN:contact]]\n{KONTAKTANGABEN}"
                         "\n[[COLUMN:payment]]\n{BANKDATEN}\n[[COLUMN:legal]]\n{FIRMENANGABEN}\n[[/FOOTER_COLUMNS]]")
            presets = (
                ("Standardpreset", "Alle Belege", 14, "", "",
                 "Zahlbar innerhalb von {ZAHLUNGSZIEL} Tagen.", "Payable within {ZAHLUNGSZIEL} days."),
                ("Rechnung Standard", "Rechnung", 0,
                 "Sehr geehrte Damen und Herren,\n\nnach Lieferung der bestellten Waren und Dienstleistungen stellen wir Ihnen diese wie folgt in Rechnung.",
                 "Dear Sir or Madam,\n\nfollowing delivery of the ordered goods and services, we invoice you as follows:", "", ""),
                ("Lieferschein Standard", "Lieferschein", 0, "Aus Auftrag {AUFTRAGSNUMMER}", "From order {AUFTRAGSNUMMER}", "", ""),
                ("Gutschrift Standard", "Gutschrift", 0, "", "", "", ""),
                ("Auftragsbestätigung Standard", "Auftragsbestätigung", 0, "Vielen Dank für Ihren Auftrag.", "Thank you for your order.", "", ""),
            )
            con.executemany("""INSERT INTO document_presets
                (name,applies_to,payment_days,intro_text,intro_text_en,payment_text,payment_text_en,
                 footer_text,footer_text_en,is_default,active) VALUES(?,?,?,?,?,?,?,?,?,1,1)""",
                [(*preset, DEFAULT_DOCUMENT_FOOTER_TEMPLATE, footer_en) for preset in presets])
        con.execute("INSERT OR IGNORE INTO meta(key,value) VALUES('document_presets_seeded','1')")
        if not con.execute("SELECT 1 FROM meta WHERE key='builtin_delivery_intro_v1'").fetchone():
            # Replace the old generated text only on the shipped delivery preset.
            con.execute("""UPDATE document_presets
                SET intro_text='Aus Auftrag {AUFTRAGSNUMMER}',
                    intro_text_en=CASE WHEN intro_text_en='Thank you for your order.'
                        THEN 'From order {AUFTRAGSNUMMER}' ELSE intro_text_en END
                WHERE name='Lieferschein Standard' AND applies_to='Lieferschein'
                  AND intro_text='Vielen Dank für Ihren Auftrag.' AND footer_text=?
                  AND payment_text='' AND skonto_text=''""", (DEFAULT_DOCUMENT_FOOTER_TEMPLATE,))
            con.execute("INSERT INTO meta(key,value) VALUES('builtin_delivery_intro_v1','1')")
        for typ, pattern, reset_mode in [
            ("Artikel Allgemein", "ART-{NUMBER:05}", "nie"),
            ("Kundennummer", "KD{NUMBER:05}", "nie"),
            ("Lieferantennummer", "LF{NUMBER:05}", "nie"),
            ("Rechnung", "RE-{YEAR}-{NUMBER:05}", "jährlich"),
            ("Lieferschein", "LS-{YEAR}-{NUMBER:05}", "jährlich"),
            ("Gutschrift", "GS-{YEAR}-{NUMBER:05}", "jährlich"),
            ("Mahnung", "MA-{YEAR}-{NUMBER:05}", "jährlich"),
            ("Auftrag", "AU-{YEAR}-{NUMBER:05}", "jährlich"),
            ("Rahmenvertrag", "RV-{YEAR}-{NUMBER:05}", "jährlich"),
            ("Bestellung", "BE{YEAR}{NUMBER:05}", "jährlich"),
        ]:
            con.execute(
                "INSERT OR IGNORE INTO number_sequences(doc_type,pattern,start_number,next_number,reset_mode,last_year,last_month,active) VALUES(?,?,?,?,?,?,?,1)",
                (typ, pattern, 1, 1, reset_mode, datetime.now().year, datetime.now().month),
            )
        reminder_presets = (
            (1, "Freundliche Erinnerung", 0,
             "Sehr geehrte Damen und Herren, vermutlich wurde unsere Rechnung übersehen. Wir bitten um Prüfung und Ausgleich des offenen Betrags.",
             "This is a friendly reminder that the invoice is now due. Please arrange payment."),
            (2, "Zweite Mahnung", 5,
             "Sehr geehrte Damen und Herren, trotz unserer ersten Erinnerung ist der Rechnungsbetrag weiterhin offen. Wir bitten um kurzfristigen Ausgleich.",
             "Despite our first reminder, the invoice remains unpaid. Please arrange payment promptly."),
            (3, "Letzte Mahnung", 10,
             "Sehr geehrte Damen und Herren, wir fordern Sie letztmalig zum Ausgleich des offenen Betrags auf. Bei weiterem Zahlungsverzug behalten wir uns die Übergabe an ein Inkassounternehmen vor.",
             "Final reminder: Please settle the outstanding amount immediately."),
        )
        con.executemany("INSERT OR IGNORE INTO reminder_presets(level,name,fee,text,text_en,active) VALUES(?,?,?,?,?,1)", reminder_presets)
        if not con.execute("SELECT 1 FROM payment_terms LIMIT 1").fetchone():
            con.executemany("INSERT INTO payment_terms(name,payment_days,cash_discount_percent,cash_discount_days,is_default,active) VALUES(?,?,?,?,?,1)",[("14 Tage netto",14,0,0,1),("30 Tage / 2 %",30,2,10,0),("Vorkasse",0,0,0,0)])
        # Seeds are inserted after the structural migrations. Run the language
        # backfill once more so a brand-new database receives the same linked
        # English variants as an upgraded production database.
        _migrate_document_languages(con)
        con.commit()
    finally:
        con.close()
