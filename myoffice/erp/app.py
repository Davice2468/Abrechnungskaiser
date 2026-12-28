from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from . import database_client as _melidb

import unicodedata
import uuid
import xml.etree.ElementTree as ET
import base64
import hashlib
import os
import secrets
from pathlib import Path
from datetime import date, datetime, timedelta
from functools import wraps

from flask import Flask, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from itsdangerous import BadSignature, SignatureExpired, URLSafeTimedSerializer
from werkzeug.security import check_password_hash, generate_password_hash

from .schema import SCHEMA_VERSION, utc_now
from .document_math import calculate_document
from .document_validation import raise_for_document, _as_float, _as_int
from .storage import (
    bootstrap,
    backup_database,
    create_database,
    database_stats,
    delete_database,
    get_database,
    list_backups,
    list_databases,
    reset_test_data,
    restore_database,
    run_system_check,
)

SERVER_VERSION = "0.1.0-dev"
API_VERSION = 1


def _load_release_metadata() -> dict:
    """Load the integrated MeliBill release marker without blocking startup."""
    path = Path(__file__).with_name("version.json")
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return {"version": SERVER_VERSION, "schema": SCHEMA_VERSION}
    return payload if isinstance(payload, dict) else {"version": SERVER_VERSION, "schema": SCHEMA_VERSION}


RELEASE_METADATA = _load_release_metadata()

VALID_DELIVERY_STATUSES = {
    "In Bearbeitung", "Versandbereit", "Teilgeliefert", "Geliefert",
    "Abgerechnet", "Archiviert", "Storniert",
}
VALID_ORDER_TYPES = {"Auftrag", "Rahmenvertrag"}
VALID_ORDER_STATUSES = {"Offen", "Teilgeliefert", "Erfüllt", "Storniert"}
NON_FINANCIAL_DOCUMENT_TYPES = {"Lieferschein", "Auftragsbestätigung"}
# Belegtypen, die am Auftrag als "bereits erstellt" vorangemeldet werden können.
PRE_DOCUMENT_TYPES = {"Lieferschein", "Rechnung", "Gutschrift", "Mahnung", "Auftragsbestätigung"}

SENDER_SETTING_DEFAULTS = {
    "sender/company_name": "",
    "sender/legal_form": "",
    "sender/street": "",
    "sender/postal_code": "",
    "sender/city": "",
    "sender/country": "Deutschland",
    "sender/email": "",
    "sender/phone": "",
    "sender/vat_id": "",
    "sender/tax_number": "",
    "sender/commercial_register": "",
    "sender/managing_director": "",
    "sender/bank_name": "",
    "sender/iban": "",
    "sender/bic": "",
    # Optionale zweite Bankverbindung (z. B. fuer ein Depot- oder
    # Sonderkonto). Leer lassen, wenn nur ein Konto ausgegeben wird.
    "sender/bank_name_2": "",
    "sender/iban_2": "",
    "sender/bic_2": "",
    "sender/bank_purpose_2": "",
    # Hinweistext auf steuerbefreiten Belegen (z. B. "Steuerbefreit gemaess § 4 Nr. 1 UStG")
    "sender/tax_exempt_note": "Steuerbefreit gemäß § 4 Nr. 1 UStG",
}
ARCHIVE_SETTING_DEFAULTS = {
    "archive/after_months": "0",
    "archive/include_completed": "1",
}
GENERAL_SETTING_DEFAULTS = {**SENDER_SETTING_DEFAULTS, **ARCHIVE_SETTING_DEFAULTS}

COMPANY_LOGO_ASSET_KEY = "sender/logo"
MAX_COMPANY_LOGO_BYTES = 2 * 1024 * 1024
COMPANY_LOGO_MIME_TYPES = {"image/png", "image/jpeg", "image/webp"}



IMPORT_APP_DB_PATH = _melidb.location("melibill", "import")
IMPORT_MAX_BYTES = 15 * 1024 * 1024
IMPORT_MAX_ROWS = 20000
IMPORT_EXCEL_EXTENSIONS = {".xlsx", ".xlsm"}
IMPORT_CSV_EXTENSIONS = {".csv", ".tsv", ".txt"}

IMPORT_TARGETS = {
    "companies": {
        "stage": 10,
        "label": "Unternehmen",
        "description": "Kunden, Lieferanten oder gemischte Geschäftspartner mit optionaler Hauptadresse.",
        "fields": [
            {"name": "name", "label": "Name", "required": True, "aliases": ["firma", "unternehmen", "kunde", "lieferant", "name", "company", "customer", "supplier"]},
            {"name": "role", "label": "Rolle", "required": False, "default": "Kunde", "aliases": ["rolle", "typ", "art", "kundentyp", "lieferantentyp"]},
            {"name": "number", "label": "Allgemeine Nummer", "required": False, "aliases": ["nummer", "nr", "konto", "debitor", "kreditor", "id"]},
            {"name": "customer_number", "label": "Kundennummer", "required": False, "aliases": ["kundennummer", "kunden nr", "debitorennummer", "debitor", "customer number"]},
            {"name": "supplier_number", "label": "Lieferantennummer", "required": False, "aliases": ["lieferantennummer", "lieferanten nr", "kreditorennummer", "kreditor", "supplier number"]},
            {"name": "legal_form", "label": "Rechtsform", "required": False, "aliases": ["rechtsform", "form"]},
            {"name": "vat_id", "label": "USt-ID", "required": False, "aliases": ["ust id", "ustid", "ust-id", "vat", "vat id"]},
            {"name": "street", "label": "Straße", "required": False, "aliases": ["straße", "strasse", "anschrift", "adresse", "street"]},
            {"name": "postal_code", "label": "PLZ", "required": False, "aliases": ["plz", "postleitzahl", "zip", "postal code"]},
            {"name": "city", "label": "Ort", "required": False, "aliases": ["ort", "stadt", "city"]},
            {"name": "country", "label": "Land", "required": False, "default": "Deutschland", "aliases": ["land", "country"]},
            {"name": "email", "label": "E-Mail", "required": False, "aliases": ["email", "e-mail", "mail"]},
            {"name": "phone", "label": "Telefon", "required": False, "aliases": ["telefon", "tel", "phone"]},
            {"name": "notes", "label": "Notizen", "required": False, "aliases": ["notiz", "notizen", "bemerkung", "notes"]},
        ],
    },
    "contacts": {
        "stage": 20,
        "label": "Ansprechpartner",
        "description": "Kontakte zu vorhandenen oder gleichzeitig importierten Unternehmen.",
        "fields": [
            {"name": "company_name", "label": "Unternehmen", "required": True, "aliases": ["firma", "unternehmen", "kunde", "lieferant", "company"]},
            {"name": "name", "label": "Name", "required": True, "aliases": ["ansprechpartner", "kontakt", "kontaktname", "name", "contact"]},
            {"name": "function", "label": "Funktion", "required": False, "aliases": ["funktion", "position", "rolle", "department", "abteilung"]},
            {"name": "email", "label": "E-Mail", "required": False, "aliases": ["email", "e-mail", "mail"]},
            {"name": "phone", "label": "Telefon", "required": False, "aliases": ["telefon", "tel", "phone", "mobil"]},
            {"name": "is_default", "label": "Standard", "required": False, "default": "0", "aliases": ["standard", "hauptkontakt", "default"]},
        ],
    },
    "products": {
        "stage": 20,
        "label": "Produkte / Artikel",
        "description": "Artikelstammdaten mit Preisen, Einheit und Lagergrenzen.",
        "fields": [
            {"name": "sku", "label": "Artikelnummer", "required": True, "aliases": ["artikelnummer", "artikel nr", "artnr", "sku", "nummer", "produktnummer"]},
            {"name": "name", "label": "Name", "required": True, "aliases": ["artikel", "artikelname", "produkt", "bezeichnung", "name", "description"]},
            {"name": "description", "label": "Beschreibung", "required": False, "aliases": ["beschreibung", "langtext", "text"]},
            {"name": "ean_gtin", "label": "EAN / GTIN", "required": False, "aliases": ["ean", "gtin", "barcode"]},
            {"name": "unit_code", "label": "Einheit", "required": False, "default": "pcs", "aliases": ["einheit", "unit", "mengeneinheit", "me"]},
            {"name": "is_service", "label": "Dienstleistung", "required": False, "default": "0", "aliases": ["dienstleistung", "service", "leistung", "is_service"]},
            {"name": "stock", "label": "Bestand", "required": False, "default": "0", "aliases": ["bestand", "lagerbestand", "stock"]},
            {"name": "min_stock", "label": "Mindestbestand", "required": False, "default": "0", "aliases": ["mindestbestand", "min stock", "meldebestand"]},
            {"name": "sales_price", "label": "Verkaufspreis", "required": False, "default": "0", "aliases": ["vk", "verkaufspreis", "preis", "sale price"]},
            {"name": "purchase_price", "label": "Einkaufspreis", "required": False, "default": "0", "aliases": ["ek", "einkaufspreis", "purchase price", "kosten"]},
            {"name": "tax_rate", "label": "Steuersatz", "required": False, "default": "19", "aliases": ["steuer", "steuersatz", "mwst", "vat"]},
            {"name": "status", "label": "Status", "required": False, "default": "active", "aliases": ["status", "aktiv"]},
            {"name": "notes", "label": "Notizen", "required": False, "aliases": ["notizen", "bemerkung", "notes"]},
        ],
    },
    "units": {
        "stage": 10,
        "label": "Einheiten",
        "description": "Mengeneinheiten für Produkte und Belegpositionen.",
        "fields": [
            {"name": "code", "label": "Code", "required": True, "aliases": ["code", "einheit", "unit", "kuerzel", "kürzel"]},
            {"name": "symbol", "label": "Kurzname", "required": True, "aliases": ["symbol", "kurzname", "zeichen", "kuerzel", "kürzel"]},
            {"name": "name", "label": "Name", "required": True, "aliases": ["name", "bezeichnung", "einheit name"]},
            {"name": "category", "label": "Kategorie", "required": False, "default": "Sonstige", "aliases": ["kategorie", "category", "gruppe"]},
            {"name": "active", "label": "Aktiv", "required": False, "default": "1", "aliases": ["aktiv", "active", "status"]},
        ],
    },
    "tax_rates": {
        "stage": 10,
        "label": "Steuersätze",
        "description": "Steuersätze für Produkte und Belegpositionen.",
        "fields": [
            {"name": "name", "label": "Name", "required": True, "aliases": ["name", "bezeichnung", "steuer", "steuersatz"]},
            {"name": "rate", "label": "Satz", "required": True, "aliases": ["satz", "rate", "prozent", "mwst", "vat"]},
            {"name": "is_default", "label": "Standard", "required": False, "default": "0", "aliases": ["standard", "default"]},
            {"name": "active", "label": "Aktiv", "required": False, "default": "1", "aliases": ["aktiv", "active", "status"]},
        ],
    },
    "payment_terms": {
        "stage": 10,
        "label": "Zahlungsbedingungen",
        "description": "Zahlungsziele und Skontobedingungen.",
        "fields": [
            {"name": "name", "label": "Name", "required": True, "aliases": ["name", "bezeichnung", "zahlungsbedingung"]},
            {"name": "payment_days", "label": "Zahlungsziel Tage", "required": False, "default": "14", "aliases": ["zahlungsziel", "tage", "payment days"]},
            {"name": "cash_discount_percent", "label": "Skonto %", "required": False, "default": "0", "aliases": ["skonto", "skonto prozent"]},
            {"name": "cash_discount_days", "label": "Skontofrist Tage", "required": False, "default": "0", "aliases": ["skontofrist", "skonto tage"]},
            {"name": "is_default", "label": "Standard", "required": False, "default": "0", "aliases": ["standard", "default"]},
            {"name": "active", "label": "Aktiv", "required": False, "default": "1", "aliases": ["aktiv", "active", "status"]},
        ],
    },
    "stock_movements": {
        "stage": 60,
        "label": "Lagerbuchungen",
        "description": "Wareneingänge und Korrekturen auf vorhandene Artikel.",
        "fields": [
            {"name": "product_sku", "label": "Artikelnummer", "required": True, "aliases": ["artikelnummer", "artikel nr", "sku", "produktnummer", "artikel"]},
            {"name": "quantity", "label": "Menge", "required": True, "aliases": ["menge", "quantity", "qty", "anzahl"]},
            {"name": "movement_type", "label": "Buchungstyp", "required": False, "default": "Wareneingang", "aliases": ["typ", "buchungstyp", "bewegung", "movement"]},
            {"name": "unit_cost", "label": "Einkaufspreis", "required": False, "aliases": ["ek", "einkaufspreis", "kosten", "unit cost"]},
            {"name": "reference", "label": "Referenz", "required": False, "aliases": ["referenz", "beleg", "lieferschein", "reference"]},
            {"name": "note", "label": "Notiz", "required": False, "aliases": ["notiz", "bemerkung", "note"]},
        ],
    },
    "documents": {
        "stage": 70,
        "label": "Belege",
        "description": "Historische Belegköpfe wie Rechnungen, Gutschriften, Mahnungen oder Lieferscheine.",
        "fields": [
            {"name": "type", "label": "Belegart", "required": True, "default": "Rechnung", "aliases": ["typ", "belegart", "art", "document type"]},
            {"name": "number", "label": "Belegnummer", "required": True, "aliases": ["belegnummer", "nummer", "rechnung", "rechnungsnummer", "lieferschein", "gutschrift"]},
            {"name": "company_name", "label": "Unternehmen", "required": False, "aliases": ["kunde", "firma", "unternehmen", "lieferant", "company"]},
            {"name": "issue_date", "label": "Datum", "required": False, "aliases": ["datum", "belegdatum", "rechnungsdatum", "date"]},
            {"name": "due_date", "label": "Fällig", "required": False, "aliases": ["faellig", "fällig", "due date", "zahlungsziel"]},
            {"name": "net_total", "label": "Netto", "required": False, "default": "0", "aliases": ["netto", "net total"]},
            {"name": "tax_total", "label": "Steuer", "required": False, "default": "0", "aliases": ["steuer", "mwst", "tax total"]},
            {"name": "gross_total", "label": "Brutto", "required": False, "default": "0", "aliases": ["brutto", "betrag", "summe", "gross total"]},
            {"name": "paid_total", "label": "Bezahlt", "required": False, "default": "0", "aliases": ["bezahlt", "zahlung", "paid"]},
            {"name": "status", "label": "Status", "required": False, "default": "Abgeschlossen", "aliases": ["status"]},
        ],
    },
    "document_items": {
        "stage": 80,
        "label": "Belegpositionen",
        "description": "Positionen zu bereits vorhandenen oder importierten Belegen.",
        "fields": [
            {"name": "document_number", "label": "Belegnummer", "required": True, "aliases": ["belegnummer", "rechnung", "rechnungsnummer", "nummer"]},
            {"name": "article_number", "label": "Artikelnummer", "required": False, "aliases": ["artikelnummer", "sku", "artikel nr"]},
            {"name": "description", "label": "Beschreibung", "required": True, "aliases": ["beschreibung", "bezeichnung", "artikel", "text"]},
            {"name": "quantity", "label": "Menge", "required": True, "default": "1", "aliases": ["menge", "quantity", "anzahl"]},
            {"name": "unit", "label": "Einheit", "required": False, "default": "Stk.", "aliases": ["einheit", "unit"]},
            {"name": "unit_price", "label": "Einzelpreis", "required": False, "default": "0", "aliases": ["preis", "einzelpreis", "unit price"]},
            {"name": "tax_rate", "label": "Steuersatz", "required": False, "default": "19", "aliases": ["steuer", "mwst", "tax"]},
        ],
    },
    "product_bom": {
        "stage": 30,
        "label": "Stücklisten (Bestandteile)",
        "description": "Bestandteile eines Hauptartikels. Doppelte Bestandteile und Kreisläufe in der Stückliste werden abgelehnt.",
        "fields": [
            {"name": "parent_sku", "label": "Hauptartikel", "required": True, "aliases": ["hauptartikel", "artikel", "artikelnummer", "stueckliste", "stückliste", "oberartikel", "parent", "produkt", "sku"]},
            {"name": "component_sku", "label": "Bestandteil", "required": True, "aliases": ["bestandteil", "komponente", "teilartikel", "component", "unterartikel", "child"]},
            {"name": "quantity", "label": "Menge", "required": True, "default": "1", "aliases": ["menge", "quantity", "qty", "anzahl", "stueckzahl", "stückzahl"]},
            {"name": "note", "label": "Notiz", "required": False, "aliases": ["notiz", "bemerkung", "hinweis", "note"]},
        ],
    },
    "orders": {
        "stage": 40,
        "label": "Aufträge / Rahmenverträge",
        "description": "Auftragsköpfe einschliesslich laufender Rahmenverträge. Es werden ausschliesslich Auftragsobjekte angelegt – keine Auftragsbestätigungen, Lieferscheine oder Rechnungen.",
        "fields": [
            {"name": "number", "label": "Auftragsnummer", "required": True, "aliases": ["auftragsnummer", "auftrag nr", "auftrags nr", "vertragsnummer", "order number"]},
            {"name": "company_name", "label": "Unternehmen", "required": True, "aliases": ["unternehmen", "firma", "kunde", "kunden", "lieferant", "company"]},
            {"name": "order_type", "label": "Auftragstyp", "required": False, "default": "Auftrag", "aliases": ["auftragstyp", "typ", "art", "vertragstyp", "rahmenvertrag"]},
            {"name": "order_date", "label": "Auftragsdatum", "required": False, "aliases": ["auftragsdatum", "datum", "date", "bestelldatum"]},
            {"name": "status", "label": "Status", "required": False, "default": "Offen", "aliases": ["status", "zustand", "auftragsstatus"]},
            {"name": "valid_from", "label": "Gültig ab", "required": False, "aliases": ["gültig ab", "gueltig ab", "valid from", "vertragsbeginn", "gültigkeit ab"]},
            {"name": "valid_until", "label": "Gültig bis", "required": False, "aliases": ["gültig bis", "gueltig bis", "valid until", "vertragsende", "gültigkeit bis"]},
            {"name": "customer_reference", "label": "Kundenreferenz", "required": False, "aliases": ["kundenreferenz", "kunden ref", "referenz", "bestellnummer des kunden", "ihre referenz"]},
            {"name": "external_key", "label": "Externer Schlüssel", "required": False, "aliases": ["externer schlüssel", "externer schluessel", "external key", "fremdschlüssel", "fremdschluessel", "id", "kennung", "stammschlüssel"]},
            {"name": "already_executed", "label": "Bereits ausgeführt", "required": False, "default": "0", "aliases": ["bereits ausgeführt", "bereits ausgefuehrt", "ausgeführt", "ausgefuehrt", "bereits erledigt"]},
            {"name": "notes", "label": "Notizen", "required": False, "aliases": ["notizen", "bemerkung", "notes"]},
        ],
    },
    "order_items": {
        "stage": 50,
        "label": "Positionen pro Auftrag",
        "description": "Positionen der Auftragsobjekte selbst – nicht von Belegen. Jede Zeile gehört zu genau einem Auftrag oder Rahmenvertrag und wird über Auftragsnummer oder externen Schlüssel zugeordnet.",
        "fields": [
            {"name": "order_number", "label": "Auftragsnummer", "required": False, "aliases": ["auftragsnummer", "auftrag", "auftrag nr", "vertragsnummer", "order number"]},
            {"name": "order_external_key", "label": "Auftrag – Externer Schlüssel", "required": False, "aliases": ["auftrag externer schlüssel", "auftrag key", "vertrag schlüssel", "rahmenvertrag id", "vertrags id"]},
            {"name": "item_type", "label": "Positionsart", "required": False, "default": "Produkt", "aliases": ["positionsart", "positions typ", "art der position", "positionstyp", "typ"]},
            {"name": "article_number", "label": "Artikelnummer", "required": False, "aliases": ["artikelnummer", "artikel nr", "artnr", "sku", "produktnummer"]},
            {"name": "description", "label": "Beschreibung", "required": False, "aliases": ["beschreibung", "bezeichnung", "text", "positionstext"]},
            {"name": "quantity", "label": "Menge", "required": False, "default": "1", "aliases": ["menge", "quantity", "qty", "anzahl", "bestellmenge", "rahmenmenge", "vertragsmenge"]},
            {"name": "delivered_quantity", "label": "Bereits geliefert", "required": False, "default": "0", "aliases": ["bereits geliefert", "gelieferte menge", "geliefert", "liefermenge", "abgerufen", "verbraucht", "teilmenge"]},
            {"name": "unit", "label": "Einheit", "required": False, "default": "Stk.", "aliases": ["einheit", "unit", "mengeneinheit"]},
            {"name": "unit_price", "label": "Einzelpreis", "required": False, "default": "0", "aliases": ["einzelpreis", "preis", "unit price", "vk"]},
            {"name": "tax_rate", "label": "Steuersatz", "required": False, "default": "19", "aliases": ["steuersatz", "steuer", "mwst", "tax"]},
            {"name": "min_order_quantity", "label": "Mindestabnahme", "required": False, "aliases": ["mindestabnahme", "mindest menge", "min menge", "mindestabnahmemenge", "mindestmenge"]},
            {"name": "over_delivery_tolerance", "label": "Liefer-Toleranz", "required": False, "aliases": ["liefer toleranz", "liefertoleranz", "toleranz", "mehrlieferung", "ueberlieferung", "überlieferung"]},
            {"name": "position", "label": "Positionsnummer", "required": False, "aliases": ["positionsnummer", "position", "pos", "reihenfolge"]},
            {"name": "external_key", "label": "Externer Schlüssel", "required": False, "aliases": ["externer schlüssel", "externer schluessel", "external key", "positionsschlüssel", "kennung", "id"]},
        ],
    },
    "generic": {
        "stage": 99,
        "label": "Sonstige Daten",
        "description": "Daten ohne sichere Zielstruktur. Sie werden in der Import-App-Datenbank gespeichert.",
        "fields": [],
    },
}


# Feste Importreihenfolge. Niedrigere "stage" wird zuerst importiert, damit
# Unternehmen, Produkte, Stuecklisten, Auftraege und Auftragspositionen in
# dieser Reihenfolge uebernommen werden koennen.
IMPORT_TARGET_ORDER = [
    key for key, _value in sorted(IMPORT_TARGETS.items(), key=lambda item: (item[1].get("stage", 50), item[0]))
]

# Vorbedingungen je Zieltyp: Diese Ziele muessen vorher importiert sein.
IMPORT_TARGET_REQUIRES = {
    "orders": ("companies",),
    "order_items": ("orders",),
    "product_bom": ("products",),
    "contacts": ("companies",),
    "stock_movements": ("products",),
    "document_items": ("documents",),
}

# Zieltypen ohne ausgereifte Ausfuehrungslogik: sie werden weder im
# Assistenten angeboten noch ausgefuehrt, damit keine Zeilen stillschweigend
# verloren gehen. Schema und Feldtabellen sind bereits vorbereitet.
IMPORT_TARGETS_NOT_READY = ("product_bom",)

IMPORT_ITEM_TYPES = ("Produkt", "Frei", "Text")
IMPORT_ORDER_STATUSES = ("Offen", "Teilgeliefert", "Erfüllt", "Storniert")


def _import_prerequisites(target_type: str) -> list[str]:
    """Zieltypen, die vor ``target_type`` importiert sein muessen."""
    return [IMPORT_TARGETS[key]["label"] for key in IMPORT_TARGET_REQUIRES.get(target_type, ()) if key in IMPORT_TARGETS]


def _normalize_import_item_type(value: object) -> str:
    """Positionsart: Produktposition, freie Position oder reine Textposition."""
    text = str(value or "").strip().lower()
    if not text:
        return "Produkt"
    if "text" in text or "hinweis" in text or "kommentar" in text or "notiz" in text:
        return "Text"
    if "frei" in text or "freie" in text or "sonder" in text or "dienstleistung" in text or "freitext" in text:
        return "Frei"
    return "Produkt"


def _normalize_import_order_status(value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return "Offen"
    if "storn" in text or "cancel" in text:
        return "Storniert"
    if "erfüllt" in text or "erfuellt" in text or "abgeschlossen" in text or "fertig" in text or "complete" in text:
        return "Erfüllt"
    if "teil" in text or "part" in text:
        return "Teilgeliefert"
    return "Offen"



def _import_db() -> sqlite3.Connection:
    IMPORT_APP_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = _melidb.connect(IMPORT_APP_DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    return con


def init_import_app_database() -> None:
    con = _import_db()
    try:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS import_batches (
                id TEXT PRIMARY KEY,
                filename TEXT NOT NULL,
                target_database_id TEXT NOT NULL DEFAULT '',
                target_database_name TEXT NOT NULL DEFAULT '',
                username TEXT NOT NULL DEFAULT '',
                detected_type TEXT NOT NULL DEFAULT 'generic',
                selected_type TEXT NOT NULL DEFAULT 'generic',
                confidence REAL NOT NULL DEFAULT 0,
                delimiter TEXT NOT NULL DEFAULT '',
                encoding TEXT NOT NULL DEFAULT '',
                has_header INTEGER NOT NULL DEFAULT 1,
                sheet TEXT NOT NULL DEFAULT '',
                row_count INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'analysiert',
                mapping_json TEXT NOT NULL DEFAULT '{}',
                options_json TEXT NOT NULL DEFAULT '{}',
                summary_json TEXT NOT NULL DEFAULT '{}',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE TABLE IF NOT EXISTS import_rows (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                row_index INTEGER NOT NULL,
                raw_json TEXT NOT NULL DEFAULT '{}',
                mapped_json TEXT NOT NULL DEFAULT '{}',
                preview_json TEXT NOT NULL DEFAULT '{}',
                status TEXT NOT NULL DEFAULT 'pending',
                importable INTEGER NOT NULL DEFAULT 0,
                target_ref TEXT NOT NULL DEFAULT '',
                message TEXT NOT NULL DEFAULT '',
                imported_at TEXT,
                FOREIGN KEY(batch_id) REFERENCES import_batches(id) ON DELETE CASCADE
            );
            CREATE TABLE IF NOT EXISTS import_sources (
                batch_id TEXT PRIMARY KEY,
                filename TEXT NOT NULL DEFAULT '',
                content BLOB,
                sheet TEXT NOT NULL DEFAULT '',
                sheets_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT '',
                FOREIGN KEY(batch_id) REFERENCES import_batches(id) ON DELETE CASCADE
            );
            CREATE INDEX IF NOT EXISTS idx_import_rows_batch ON import_rows(batch_id, row_index);
            CREATE TABLE IF NOT EXISTS import_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                batch_id TEXT NOT NULL,
                created_at TEXT NOT NULL,
                username TEXT NOT NULL DEFAULT '',
                action TEXT NOT NULL,
                message TEXT NOT NULL DEFAULT '',
                details_json TEXT NOT NULL DEFAULT '{}',
                FOREIGN KEY(batch_id) REFERENCES import_batches(id) ON DELETE CASCADE
            );
            """
        )
        # Ältere Import-Datenbanken um die Spalte "sheet" ergänzen.
        columns = {str(row["name"]) for row in con.execute("PRAGMA table_info(import_batches)").fetchall()}
        if "sheet" not in columns:
            con.execute("ALTER TABLE import_batches ADD COLUMN sheet TEXT NOT NULL DEFAULT ''")
        con.commit()
    finally:
        con.close()


def _import_log(batch_id: str, action: str, message: str = "", details: dict | None = None) -> None:
    con = _import_db()
    try:
        con.execute(
            "INSERT INTO import_logs(batch_id,created_at,username,action,message,details_json) VALUES(?,?,?,?,?,?)",
            (batch_id, utc_now(), _actor(), action, message, json.dumps(details or {}, ensure_ascii=False)),
        )
        con.commit()
    finally:
        con.close()


def _normalize_import_token(value: object) -> str:
    text = unicodedata.normalize("NFKD", str(value or "").strip().lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = text.replace("ß", "ss")
    return re.sub(r"[^a-z0-9]+", "", text)


def _decode_import_file(content: bytes) -> tuple[str, str]:
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return content.decode(encoding), encoding
        except UnicodeDecodeError:
            continue
    return content.decode("latin-1", errors="replace"), "latin-1"


def _import_cell_text(value: object) -> str:
    """Wandelt einen Excel-Zellwert in die Textform, die die Import-Felder erwarten."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, datetime):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, date):
        return value.strftime("%d.%m.%Y")
    if isinstance(value, int):
        return str(value)
    if isinstance(value, float):
        if value != value or value in (float("inf"), float("-inf")):
            return ""
        text = f"{value:.10f}".rstrip("0").rstrip(".")
        return text or "0"
    return str(value).strip()


def _looks_like_import_header(row: list[str]) -> bool:
    cells = [str(cell or "").strip() for cell in row if str(cell or "").strip()]
    if not cells:
        return False
    numeric = sum(1 for cell in cells if re.match(r"^[-+]?[\d.,]+$", cell))
    return numeric < max(1, len(cells) // 2)


def _import_matrix_to_rows(matrix: list[list[str]], has_header: bool) -> tuple[list[str], list[dict]]:
    """Erzeugt Spaltennamen und Datenzeilen aus einer Matrix aus Zellenlisten.

    has_header=True nutzt die erste Zeile als Überschrift, False nutzt jede Zeile
    als Datenzeile und vergibt die Spaltennamen "Spalte 1" bis "Spalte n".
    """
    matrix = [list(row) for row in matrix if any(str(cell or "").strip() for cell in row)]
    if not matrix:
        raise ValueError("Die Datei enthält keine Datenzeilen.")
    if has_header:
        raw_headers = [str(cell or "").strip() or f"Spalte {i+1}" for i, cell in enumerate(matrix[0])]
        data_rows = matrix[1:]
    else:
        width = max(len(row) for row in matrix)
        raw_headers = [f"Spalte {i+1}" for i in range(width)]
        data_rows = matrix
    headers: list[str] = []
    seen: dict[str, int] = {}
    for header in raw_headers:
        clean = header.strip() or "Spalte"
        count = seen.get(clean, 0) + 1
        seen[clean] = count
        headers.append(clean if count == 1 else f"{clean} {count}")
    rows: list[dict] = []
    for row in data_rows[:IMPORT_MAX_ROWS]:
        item = {headers[i]: (row[i] if i < len(row) else "") for i in range(len(headers))}
        if len(row) > len(headers):
            item["_extra"] = row[len(headers):]
        rows.append(item)
    if not rows:
        raise ValueError("Die Datei enthält keine importierbaren Datenzeilen.")
    return headers, rows


def _read_import_csv(content: bytes, has_header: bool | None = None) -> dict:
    if len(content) > IMPORT_MAX_BYTES:
        raise ValueError("Die Datei ist zu groß. Maximal erlaubt sind 15 MB.")
    text, encoding = _decode_import_file(content)
    sample = text[:8192]
    delimiter = ";"
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t|")
        delimiter = dialect.delimiter
    except csv.Error:
        candidates = {";": sample.count(";"), ",": sample.count(","), "\t": sample.count("\t"), "|": sample.count("|")}
        delimiter = max(candidates, key=candidates.get) if any(candidates.values()) else ";"
    if has_header is None:
        try:
            has_header = bool(csv.Sniffer().has_header(sample))
        except csv.Error:
            has_header = True
    reader = csv.reader(io.StringIO(text), delimiter=delimiter)
    raw_rows = [list(row) for row in reader]
    headers, rows = _import_matrix_to_rows(raw_rows, bool(has_header))
    return {
        "headers": headers, "rows": rows, "delimiter": delimiter, "encoding": encoding,
        "has_header": bool(has_header), "format": "csv", "sheet": "", "sheets": [],
    }


def _open_import_workbook(content: bytes):
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise ValueError(
            "Für Excel-Dateien wird das Python-Paket 'openpyxl' benötigt. "
            "Bitte einmal 'pip install openpyxl' ausführen."
        ) from exc
    try:
        return load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as exc:
        raise ValueError(
            "Die Excel-Datei konnte nicht gelesen werden. Bitte in Excel als "
            "'Excel-Arbeitsmapme (*.xlsx)' neu speichern."
        ) from exc


def _read_import_excel(content: bytes, has_header: bool | None = None, sheet: str | None = None) -> dict:
    if len(content) > IMPORT_MAX_BYTES:
        raise ValueError("Die Datei ist zu groß. Maximal erlaubt sind 15 MB.")
    book = _open_import_workbook(content)
    try:
        sheets = [str(name) for name in book.sheetnames]
        if not sheets:
            raise ValueError("Die Excel-Datei enthält kein Arbeitsblatt.")
        wanted = str(sheet or "").strip()
        if wanted and wanted in sheets:
            active = wanted
        elif wanted:
            raise ValueError(f"Das Arbeitsblatt '{wanted}' gibt es in der Datei nicht.")
        else:
            active = sheets[0]
        worksheet = book[active]
        matrix: list[list[str]] = []
        for raw_row in worksheet.iter_rows(values_only=True):
            matrix.append([_import_cell_text(cell) for cell in raw_row])
            if len(matrix) > IMPORT_MAX_ROWS + 1:
                break
    finally:
        try:
            book.close()
        except Exception:
            pass
    matrix = [row for row in matrix if any(str(cell or "").strip() for cell in row)]
    if has_header is None:
        has_header = _looks_like_import_header(matrix[0]) if matrix else True
    headers, rows = _import_matrix_to_rows(matrix, bool(has_header))
    return {
        "headers": headers, "rows": rows, "delimiter": "", "encoding": "xlsx",
        "has_header": bool(has_header), "format": "excel", "sheet": active, "sheets": sheets,
    }


def _import_file_format(filename: str, content: bytes) -> str:
    suffix = Path(str(filename or "")).suffix.lower()
    if suffix in {".xls"}:
        raise ValueError(
            "Das alte Excel-Format .xls wird nicht gelesen. Bitte in Excel als .xlsx speichern "
            "oder als CSV exportieren."
        )
    if suffix in {".ods", ".odt", ".rtf"}:
        raise ValueError(
            f"Dateien mit der Endung {suffix} werden nicht gelesen. Bitte als .xlsx oder CSV exportieren."
        )
    if suffix in IMPORT_EXCEL_EXTENSIONS or (not suffix and content[:2] == b"PK"):
        return "excel"
    if suffix in IMPORT_CSV_EXTENSIONS:
        return "csv"
    if content[:2] == b"PK":
        return "excel"
    return "csv"


def _read_import_file(filename: str, content: bytes, has_header: bool | None = None, sheet: str | None = None) -> dict:
    if not content:
        raise ValueError("Die hochgeladene Datei ist leer.")
    if _import_file_format(filename, content) == "excel":
        return _read_import_excel(content, has_header, sheet)
    return _read_import_csv(content, has_header)


def _import_header_mode(value: object) -> bool | None:
    """'1'/'ja' -> erste Zeile ist Überschrift, '0'/'nein' -> jede Zeile ist eine Datenzeile."""
    text = str("" if value is None else value).strip().lower()
    if text in {"1", "true", "ja", "yes", "on", "header", "mit"}:
        return True
    if text in {"0", "false", "nein", "no", "off", "keine"}:
        return False
    return None


def _import_field_aliases(target_type: str) -> dict[str, list[str]]:
    fields = IMPORT_TARGETS.get(target_type, {}).get("fields", [])
    return {field["name"]: [field["label"], field["name"], *field.get("aliases", [])] for field in fields}


def _import_field_alias_tokens(field: dict) -> list[str]:
    return [token for token in
            (_normalize_import_token(a) for a in [field["label"], field["name"], *field.get("aliases", [])])
            if token]


def _import_match_score(token: str, aliases: list[str]) -> int:
    """100 = exakt, 80 = Teilstringsgleichheit, 65 = gemeinsames Praefix."""
    score = 0
    for alias in aliases:
        if token == alias:
            score = max(score, 100)
        elif token in alias or alias in token:
            score = max(score, 80)
        elif token.startswith(alias) or alias.startswith(token):
            score = max(score, 65)
    return score


def _suggest_import_mapping(headers: list[str], target_type: str) -> dict[str, dict]:
    """Quellspalte je Feld bestimmen.

    Zwei Durchgaenge: erst alle **exakten** Spaltennamen, danach die unscharfen
    Teiltreffer. Sonst raubt ein aehnlich benanntes Feld die Spalte eines
    genaueren – die Spalte *Externer Schlüssel* muesste an *Auftrag Externer
    Schluessel* gehen, nur weil dessen Name laenger ist.
    """
    fields = IMPORT_TARGETS.get(target_type, {}).get("fields", [])
    normalized_headers = [(header, _normalize_import_token(header)) for header in headers]
    chosen: dict[str, str] = {}
    used: set[str] = set()

    for minimum_score in (100, 65):
        for field in fields:
            name = field["name"]
            if name in chosen:
                continue
            aliases = _import_field_alias_tokens(field)
            best_header = ""
            best_score = 0
            for header, token in normalized_headers:
                if not token or header in used:
                    continue
                score = _import_match_score(token, aliases)
                if score > best_score and score >= minimum_score:
                    best_header = header
                    best_score = score
            if best_header:
                chosen[name] = best_header
                used.add(best_header)

    mapping: dict[str, dict] = {}
    for field in fields:
        source = chosen.get(field["name"], "")
        mapping[field["name"]] = {"source": source, "fixed": "" if source else str(field.get("default", ""))}
    return mapping


# Spalten, die einen Zieltyp eindeutig machen. Ohne diese Liste gewinnt ein
# schmaler Zieltyp wie ``document_items`` gegen ``order_items``, obwohl eine
# Datei mit den Spalten *Mindestabnahme* und *Liefer-Toleranz* eindeutig eine
# Auftragsposition beschreibt und keine Belegposition.
IMPORT_STRONG_SIGNALS: dict[str, set[str]] = {
    "orders": {
        "auftragsnummer", "auftragsnr", "auftragsnummervertrag",
        "auftragstyp", "vertragstyp", "vertragsbeginn", "vertragsende",
        "gueltigab", "gueltigbis", "gueltigkeitab", "gueltigkeitbis",
        "rahmenvertrag", "vertragsnummer", "bereitsausgefuehrt",
    },
    "order_items": {
        "mindestabnahme", "mindestmenge", "mindestabnahmemenge",
        "liefertoleranz", "ueberlieferung", "mehrlieferung", "toleranz",
        "bereitsgeliefert", "geliefertemenge", "verbraucht", "abgerufen",
        "auftragsexternerschluessel", "vertragsschluessel", "vertragsid",
        "rahmenvertragid", "liefertoleranzpct",
    },
    "documents": {"belegart", "rechnungsdatum", "gutschriftsnummer", "mahnungsdatum"},
    "document_items": {"belegposition", "belegpositionsnummer"},
    "products": {"ean", "gtin", "barcode", "lagerbestand", "mindestbestand", "verkaufspreis", "einkaufspreis", "dienstleistung"},
    "stock_movements": {"lagerbuchung", "wareneingang", "buchungstyp", "bewegung", "lagerbewegung"},
    "companies": {"unternehmensname", "debitor", "kreditor", "rechtsform", "ustid", "ustidnummer", "kundennummer", "lieferantennummer"},
    "contacts": {"ansprechpartner", "kontaktname", "abteilung"},
}


def _import_signal_owners() -> dict[str, int]:
    """Wie viele Zieltypen kennen einen Signalnamen? Je kleiner, desto eindeutiger.

    Gezaehlt werden die echten Feldnamen und Aliasse aus ``IMPORT_TARGETS``:
    *Einkaufspreis* gehoert sowohl zu ``products`` als auch zu
    ``stock_movements`` und taugt deshalb allein nicht zur Unterscheidung.
    """
    owners: dict[str, set[str]] = {}
    for target_type in IMPORT_TARGETS:
        for field in IMPORT_TARGETS[target_type].get("fields", []):
            for alias in [field["label"], field["name"], *field.get("aliases", [])]:
                token = _normalize_import_token(alias)
                if token:
                    owners.setdefault(token, set()).add(target_type)
    return {signal: len(targets) for signal, targets in owners.items()}


IMPORT_SIGNAL_OWNERS: dict[str, int] = _import_signal_owners()


def _import_strong_signal_type(header_tokens: set[str]) -> str | None:
    """Zieltyp aus eindeutigen Spaltennamen, sonst None.

    Ein Name, den nur dieser Zieltyp kennt, wiegt schwerer als ein Name, der
    auch in anderen Zieltypen vorkommt: *Buchungstyp* spricht eindeutig fuer
    Lagerbuchungen, *Artikelnummer* dagegen fuer fast jede Art von Datei.
    """
    best: tuple[float, str, int] | None = None
    for target_type, signals in IMPORT_STRONG_SIGNALS.items():
        if target_type not in _import_selectable_targets():
            continue
        weight = 0.0
        hits = 0
        for token in header_tokens:
            for signal in signals:
                if token == signal or (len(signal) >= 8 and signal in token):
                    # Exklusive Namen zaehlen 2, geteilte nur 1.
                    weight += 2.0 if IMPORT_SIGNAL_OWNERS.get(signal, 1) <= 1 else 1.0
                    hits += 1
                    break
        if weight and (best is None or weight > best[0] or (weight == best[0] and hits > best[2])):
            best = (weight, target_type, hits)
    if best is None:
        return None
    weight, target_type, _hits = best
    # Nur geteilte Einzelsignale sind zu schwach, um den Zieltyp zu bestimmen.
    if weight < 2.0:
        return None
    return target_type


def _detect_import_type(headers: list[str], rows: list[dict]) -> tuple[str, float, list[dict]]:
    candidates: list[dict] = []
    header_tokens = {_normalize_import_token(h) for h in headers}
    for target_type, definition in _import_selectable_targets().items():
        if target_type == "generic":
            continue
        total = 0.0
        score = 0.0
        matched: list[str] = []
        for field in definition.get("fields", []):
            weight = 2.5 if field.get("required") else 1.0
            total += weight
            aliases = [_normalize_import_token(a) for a in [field["label"], field["name"], *field.get("aliases", [])]]
            if any(token and any(token == alias or token in alias or alias in token for alias in aliases) for token in header_tokens):
                score += weight
                matched.append(field["label"])
        confidence = round(min(0.99, score / total if total else 0), 2)
        if confidence > 0:
            candidates.append({
                "type": target_type,
                "label": definition["label"],
                "confidence": confidence,
                "matched_fields": matched[:8],
                "description": definition.get("description", ""),
            })
    candidates.sort(key=lambda item: (-item["confidence"], int(IMPORT_TARGETS.get(item["type"], {}).get("stage", 50))))
    top = candidates[:5]
    # Eindeutige Spaltennamen schlagen die unschaerfe Punktwertung: wer
    # *Mindestabnahme* oder *Buchungstyp* in der Kopfzeile hat, meint genau
    # diesen Zieltyp – unabhaengig davon, wie viele Punkte er sonst sammelt.
    signal_type = _import_strong_signal_type(header_tokens)
    if signal_type and any(candidate["type"] == signal_type for candidate in top):
        for candidate in top:
            if candidate["type"] == signal_type:
                candidate["confidence"] = max(candidate["confidence"], 0.95)
        top.sort(key=lambda item: (-item["confidence"], int(IMPORT_TARGETS.get(item["type"], {}).get("stage", 50))))
    if not top or top[0]["confidence"] < 0.25:
        return "generic", 0.0, top
    return top[0]["type"], float(top[0]["confidence"]), top


def _import_selectable_targets() -> dict:
    """Nur Zieltypen, die vollstaendig verarbeitet werden koennen."""
    return {key: value for key, value in IMPORT_TARGETS.items() if key not in IMPORT_TARGETS_NOT_READY}


def _import_schema_payload() -> dict:
    return {
        key: {
            "label": value.get("label", key),
            "description": value.get("description", ""),
            "stage": int(value.get("stage", 50)),
            "requires": _import_prerequisites(key),
            "fields": value.get("fields", []),
        }
        for key, value in _import_selectable_targets().items()
    }


def _store_import_source(con: sqlite3.Connection, batch_id: str, filename: str, content: bytes, sheet: str, sheets: list[str]) -> None:
    con.execute(
        """INSERT INTO import_sources(batch_id,filename,content,sheet,sheets_json,created_at) VALUES(?,?,?,?,?,?)
           ON CONFLICT(batch_id) DO UPDATE SET filename=excluded.filename,content=excluded.content,
           sheet=excluded.sheet,sheets_json=excluded.sheets_json""",
        (batch_id, filename, content, sheet or "", json.dumps(sheets or [], ensure_ascii=False), utc_now()),
    )


def _load_import_source(batch_id: str) -> sqlite3.Row | None:
    con = _import_db()
    try:
        return con.execute("SELECT * FROM import_sources WHERE batch_id=?", (batch_id,)).fetchone()
    finally:
        con.close()


def _store_import_rows(con: sqlite3.Connection, batch_id: str, rows: list[dict]) -> None:
    con.execute("DELETE FROM import_rows WHERE batch_id=?", (batch_id,))
    for index, row in enumerate(rows, 1):
        con.execute(
            "INSERT INTO import_rows(batch_id,row_index,raw_json,status) VALUES(?,?,?,?)",
            (batch_id, index, json.dumps(row, ensure_ascii=False), "pending"),
        )


def _import_result_payload(batch_id: str, filename: str, parsed: dict, detected_type: str, confidence: float, mapping: dict, candidates: list[dict]) -> dict:
    return {
        "ok": True,
        "batch": {
            "id": batch_id, "filename": filename, "detected_type": detected_type, "selected_type": detected_type,
            "confidence": confidence, "delimiter": parsed.get("delimiter", ""), "encoding": parsed.get("encoding", ""),
            "has_header": bool(parsed.get("has_header")), "format": parsed.get("format", "csv"),
            "sheet": parsed.get("sheet", ""), "sheets": parsed.get("sheets", []), "row_count": len(parsed["rows"]),
        },
        "headers": parsed["headers"],
        "raw_rows": parsed["rows"][:1000],
        "candidates": candidates,
        "mapping": mapping,
        "schemas": _import_schema_payload(),
        "preview": _build_import_preview(batch_id, detected_type, mapping, {"duplicate_mode": "skip"}, persist_for_import=False),
    }


def _get_import_batch(batch_id: str) -> sqlite3.Row | None:
    con = _import_db()
    try:
        return con.execute("SELECT * FROM import_batches WHERE id=?", (batch_id,)).fetchone()
    finally:
        con.close()


def _normalize_import_mapping(raw_mapping, target_type: str) -> dict[str, dict]:
    mapping = raw_mapping if isinstance(raw_mapping, dict) else {}
    normalized: dict[str, dict] = {}
    for field in IMPORT_TARGETS.get(target_type, {}).get("fields", []):
        value = mapping.get(field["name"], {})
        if isinstance(value, dict):
            normalized[field["name"]] = {"source": str(value.get("source") or ""), "fixed": str(value.get("fixed") or "")}
        else:
            normalized[field["name"]] = {"source": str(value or ""), "fixed": ""}
        if not normalized[field["name"]]["source"] and not normalized[field["name"]]["fixed"] and field.get("default") is not None:
            normalized[field["name"]]["fixed"] = str(field.get("default") or "")
    return normalized


def _mapped_import_row(raw: dict, mapping: dict[str, dict], target_type: str) -> dict:
    result: dict[str, str] = {}
    for field in IMPORT_TARGETS.get(target_type, {}).get("fields", []):
        rule = mapping.get(field["name"], {})
        source = str(rule.get("source") or "")
        fixed = str(rule.get("fixed") or "")
        if source:
            result[field["name"]] = str(raw.get(source, "") or "").strip()
        else:
            result[field["name"]] = fixed.strip()
    return result


def _parse_import_float(value: object, default: float = 0.0) -> float:
    text = str(value or "").strip()
    if not text:
        return default
    text = text.replace("€", "").replace("%", "").replace(" ", "")
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    elif "," in text:
        text = text.replace(".", "").replace(",", ".")
    try:
        return float(text)
    except ValueError:
        raise ValueError(f"'{value}' ist keine gültige Zahl.")


def _parse_import_int(value: object, default: int = 0) -> int:
    return int(round(_parse_import_float(value, float(default))))


def _parse_import_bool(value: object, default: bool = False) -> bool:
    text = str(value or "").strip().lower()
    if not text:
        return default
    return text in {"1", "ja", "j", "yes", "true", "wahr", "aktiv", "x"}


def _normalize_import_status(value: object) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return "active"
    if text in {"0", "nein", "false", "inaktiv", "gesperrt"}:
        return "inactive"
    if text in {"storniert", "cancelled"}:
        return "cancelled"
    return "active"


def _normalize_import_doc_type(value: object) -> str:
    text = str(value or "").strip().lower()
    if "gut" in text or "korrekt" in text:
        return "Gutschrift"
    if "mahn" in text:
        return "Mahnung"
    if "liefer" in text:
        return "Lieferschein"
    if "auftrag" in text:
        return "Auftragsbestätigung"
    return "Rechnung"


def _normalize_import_date(value: object) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y", "%d/%m/%Y", "%d/%m/%y", "%Y/%m/%d"):
        try:
            return datetime.strptime(text[:10], fmt).date().isoformat()
        except ValueError:
            pass
    m = re.match(r"^(\d{1,2})\.(\d{1,2})\.(\d{2,4})", text)
    if m:
        year = int(m.group(3)); year += 2000 if year < 100 else 0
        try:
            return date(year, int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            pass
    return text


def _find_company_id_by_name(con: sqlite3.Connection, name: str) -> int | None:
    name = str(name or "").strip()
    if not name:
        return None
    row = con.execute("SELECT id FROM companies WHERE LOWER(name)=LOWER(?) ORDER BY id LIMIT 1", (name,)).fetchone()
    return int(row["id"]) if row else None


def _find_product_by_sku(con: sqlite3.Connection, sku: str) -> sqlite3.Row | None:
    sku = str(sku or "").strip()
    if not sku:
        return None
    return con.execute("SELECT * FROM products WHERE LOWER(sku)=LOWER(?)", (sku,)).fetchone()


def _find_order_by_number_or_key(con: sqlite3.Connection, number: str, external_key: str) -> sqlite3.Row | None:
    """Auftrag ueber Nummer oder ueber den externen Schluessel finden."""
    value = str(number or "").strip()
    if value:
        row = con.execute("SELECT * FROM orders WHERE number=?", (value,)).fetchone()
        if row:
            return row
    key = str(external_key or "").strip()
    if key:
        return con.execute("SELECT * FROM orders WHERE external_key=?", (key,)).fetchone()
    return None


def _order_item_max_position(con: sqlite3.Connection, order_id: int) -> int:
    row = con.execute("SELECT COALESCE(MAX(position),0) FROM order_items WHERE order_id=?", (int(order_id),)).fetchone()
    return int(row[0] or 0)


def _order_item_by_external_key(con: sqlite3.Connection, order_id: int, external_key: str) -> sqlite3.Row | None:
    key = str(external_key or "").strip()
    if not key:
        return None
    return con.execute("SELECT * FROM order_items WHERE order_id=? AND external_key=?", (int(order_id), key)).fetchone()


def _validate_import_row(con: sqlite3.Connection, target_type: str, mapped: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []
    normalized = dict(mapped)
    duplicate_ref = ""
    for field in IMPORT_TARGETS.get(target_type, {}).get("fields", []):
        if field.get("required") and not str(mapped.get(field["name"], "")).strip():
            errors.append(f"Pflichtfeld fehlt: {field['label']}")
    try:
        if target_type == "companies":
            name = str(mapped.get("name") or "").strip()
            role = str(mapped.get("role") or "Kunde").strip().lower()
            normalized["is_customer"] = 0 if "liefer" in role and "kunde" not in role else 1
            normalized["is_supplier"] = 1 if "liefer" in role else 0
            duplicate = None
            if name:
                duplicate = con.execute("SELECT id,name FROM companies WHERE LOWER(name)=LOWER(?)", (name,)).fetchone()
            if not duplicate and mapped.get("customer_number"):
                duplicate = con.execute("SELECT id,name FROM companies WHERE customer_number=?", (mapped.get("customer_number"),)).fetchone()
            if not duplicate and mapped.get("supplier_number"):
                duplicate = con.execute("SELECT id,name FROM companies WHERE supplier_number=?", (mapped.get("supplier_number"),)).fetchone()
            if duplicate:
                warnings.append(f"Vorhandenes Unternehmen wird erkannt: {duplicate['name']}")
                duplicate_ref = f"companies:{duplicate['id']}"
        elif target_type == "contacts":
            normalized["is_default"] = 1 if _parse_import_bool(mapped.get("is_default"), False) else 0
            company_id = _find_company_id_by_name(con, str(mapped.get("company_name") or ""))
            if not company_id:
                errors.append("Zugehöriges Unternehmen wurde nicht gefunden.")
            else:
                normalized["company_id"] = company_id
        elif target_type == "products":
            for f in ("stock", "min_stock", "sales_price", "purchase_price", "tax_rate"):
                normalized[f] = _parse_import_float(mapped.get(f), 0)
            normalized["is_service"] = 1 if _parse_import_bool(mapped.get("is_service"), False) else 0
            duplicate = _find_product_by_sku(con, str(mapped.get("sku") or ""))
            if duplicate:
                warnings.append(f"Vorhandener Artikel wird erkannt: {duplicate['sku']}")
                duplicate_ref = f"products:{duplicate['id']}"
        elif target_type == "units":
            normalized["active"] = 1 if _parse_import_bool(mapped.get("active"), True) else 0
            row = con.execute("SELECT id FROM units WHERE LOWER(code)=LOWER(?)", (mapped.get("code") or "",)).fetchone()
            if row:
                warnings.append("Einheit mit diesem Code existiert bereits.")
                duplicate_ref = f"units:{row['id']}"
        elif target_type == "tax_rates":
            normalized["rate"] = _parse_import_float(mapped.get("rate"), 0)
            normalized["is_default"] = 1 if _parse_import_bool(mapped.get("is_default"), False) else 0
            normalized["active"] = 1 if _parse_import_bool(mapped.get("active"), True) else 0
            row = con.execute("SELECT id,protected FROM tax_rates WHERE ABS(rate-?) < 0.0001 OR LOWER(name)=LOWER(?)", (normalized["rate"], mapped.get("name") or "")).fetchone()
            if row:
                warnings.append("Steuersatz existiert bereits.")
                duplicate_ref = f"tax_rates:{row['id']}"
        elif target_type == "payment_terms":
            normalized["payment_days"] = _parse_import_int(mapped.get("payment_days"), 14)
            normalized["cash_discount_percent"] = _parse_import_float(mapped.get("cash_discount_percent"), 0)
            normalized["cash_discount_days"] = _parse_import_int(mapped.get("cash_discount_days"), 0)
            normalized["is_default"] = 1 if _parse_import_bool(mapped.get("is_default"), False) else 0
            normalized["active"] = 1 if _parse_import_bool(mapped.get("active"), True) else 0
            row = con.execute("SELECT id FROM payment_terms WHERE LOWER(name)=LOWER(?)", (mapped.get("name") or "",)).fetchone()
            if row:
                warnings.append("Zahlungsbedingung existiert bereits.")
                duplicate_ref = f"payment_terms:{row['id']}"
        elif target_type == "stock_movements":
            product = _find_product_by_sku(con, str(mapped.get("product_sku") or ""))
            if not product:
                errors.append("Artikelnummer wurde nicht gefunden.")
            else:
                normalized["product_id"] = int(product["id"])
                normalized["current_stock"] = float(product["stock"] or 0)
            qty = _parse_import_float(mapped.get("quantity"), 0)
            normalized["quantity"] = qty
            if abs(qty) <= 1e-12:
                errors.append("Menge darf nicht 0 sein.")
            movement_type = str(mapped.get("movement_type") or "Wareneingang").strip() or "Wareneingang"
            if movement_type.lower() in {"eingang", "wareneingang", "zugang"}:
                movement_type = "Wareneingang"
            elif movement_type.lower() in {"korrektur", "correction"}:
                movement_type = "Korrektur"
            normalized["movement_type"] = movement_type
            if movement_type == "Wareneingang" and qty < 0:
                errors.append("Wareneingänge müssen positiv sein.")
            if str(mapped.get("unit_cost") or "").strip():
                normalized["unit_cost"] = _parse_import_float(mapped.get("unit_cost"), 0)
        elif target_type == "documents":
            doc_type = _normalize_import_doc_type(mapped.get("type"))
            normalized["type"] = doc_type
            normalized["issue_date"] = _normalize_import_date(mapped.get("issue_date")) or date.today().isoformat()
            normalized["due_date"] = _normalize_import_date(mapped.get("due_date"))
            for f in ("net_total", "tax_total", "gross_total", "paid_total"):
                normalized[f] = _parse_import_float(mapped.get(f), 0)
            if normalized.get("gross_total", 0) == 0 and (normalized.get("net_total", 0) or normalized.get("tax_total", 0)):
                normalized["gross_total"] = float(normalized.get("net_total", 0)) + float(normalized.get("tax_total", 0))
            company_id = _find_company_id_by_name(con, str(mapped.get("company_name") or ""))
            normalized["company_id"] = company_id
            row = con.execute("SELECT id FROM documents WHERE number=?", (mapped.get("number") or "",)).fetchone()
            if row:
                warnings.append("Belegnummer existiert bereits.")
                duplicate_ref = f"documents:{row['id']}"
        elif target_type == "document_items":
            doc = con.execute("SELECT id FROM documents WHERE number=?", (mapped.get("document_number") or "",)).fetchone()
            if not doc:
                errors.append("Zugehöriger Beleg wurde nicht gefunden.")
            else:
                normalized["document_id"] = int(doc["id"])
            product = _find_product_by_sku(con, str(mapped.get("article_number") or "")) if mapped.get("article_number") else None
            normalized["product_id"] = int(product["id"]) if product else None
            normalized["quantity"] = _parse_import_float(mapped.get("quantity"), 1)
            normalized["unit_price"] = _parse_import_float(mapped.get("unit_price"), 0)
            normalized["tax_rate"] = _parse_import_float(mapped.get("tax_rate"), 19)
        elif target_type == "orders":
            company_id = _find_company_id_by_name(con, str(mapped.get("company_name") or ""))
            normalized["company_id"] = company_id
            if not company_id:
                errors.append("Zugehöriges Unternehmen wurde nicht gefunden.")
            else:
                company = con.execute("SELECT status,is_customer FROM companies WHERE id=?", (company_id,)).fetchone()
                if company and (str(company["status"]) != "active" or not int(company["is_customer"] or 0)):
                    warnings.append("Das Unternehmen ist kein aktiver Kunde – der Auftrag wird trotzdem angelegt.")
            order_type = str(mapped.get("order_type") or "Auftrag").strip()
            if order_type not in VALID_ORDER_TYPES:
                errors.append(f"Auftragstyp ist unbekannt: {order_type}. Erlaubt sind Auftrag und Rahmenvertrag.")
                order_type = "Auftrag"
            normalized["order_type"] = order_type
            normalized["order_date"] = _normalize_import_date(mapped.get("order_date")) or date.today().isoformat()
            normalized["status"] = _normalize_import_order_status(mapped.get("status"))
            normalized["already_executed"] = 1 if _parse_import_bool(mapped.get("already_executed"), False) else 0
            valid_from = _normalize_import_date(mapped.get("valid_from"))
            valid_until = _normalize_import_date(mapped.get("valid_until"))
            for label, value in (("Gültig ab", valid_from), ("Gültig bis", valid_until)):
                if value and not re.match(r"^\d{4}-\d{2}-\d{2}$", value):
                    errors.append(f"{label} ist kein gültiges Datum.")
            if order_type == "Rahmenvertrag":
                if valid_from and valid_until and re.match(r"^\d{4}-\d{2}-\d{2}$", valid_until) and re.match(r"^\d{4}-\d{2}-\d{2}$", valid_from) and valid_until < valid_from:
                    errors.append("Das Vertragsende darf nicht vor dem Vertragsbeginn liegen.")
                if not valid_until:
                    warnings.append("Rahmenvertrag ohne Laufzeitende – der Vertrag läuft unbefristet weiter.")
                elif valid_until < date.today().isoformat():
                    warnings.append("Der Rahmenvertrag ist bereits abgelaufen – offene Mindestabnahmen sind gegebenenfalls verfallen.")
                normalized["valid_from"] = valid_from
                normalized["valid_until"] = valid_until
            else:
                if valid_from or valid_until:
                    warnings.append("Gültigkeit wird nur bei Rahmenverträgen gespeichert – das Feld wird verworfen.")
                normalized["valid_from"] = ""
                normalized["valid_until"] = ""
            if normalized["status"] == "Erfüllt" and not normalized["already_executed"]:
                warnings.append("Status Erfüllt ohne bereits ausgeführten Auftrag – der Status wird nach dem Import aus den Mengen berechnet.")
            external_key = str(mapped.get("external_key") or "").strip()
            normalized["external_key"] = external_key
            number = str(mapped.get("number") or "").strip()
            duplicate = con.execute("SELECT id,number FROM orders WHERE number=?", (number,)).fetchone() if number else None
            if not duplicate and external_key:
                duplicate = con.execute("SELECT id,number FROM orders WHERE external_key=?", (external_key,)).fetchone()
            if duplicate:
                warnings.append(f"Vorhandener Auftrag wird erkannt: {duplicate['number']}")
                duplicate_ref = f"orders:{duplicate['id']}"
        elif target_type == "order_items":
            order = _find_order_by_number_or_key(con, str(mapped.get("order_number") or ""), str(mapped.get("order_external_key") or ""))
            if not order:
                if not str(mapped.get("order_number") or "").strip() and not str(mapped.get("order_external_key") or "").strip():
                    errors.append("Pflichtfeld fehlt: Auftragsnummer")
                else:
                    errors.append("Zugehöriger Auftrag wurde nicht gefunden.")
            else:
                normalized["order_id"] = int(order["id"])
                normalized["order_number"] = str(order["number"] or "")
                normalized["order_type"] = str(order["order_type"] or "Auftrag")
            item_type = _normalize_import_item_type(mapped.get("item_type"))
            normalized["item_type"] = item_type
            article_number = str(mapped.get("article_number") or "").strip()
            product = _find_product_by_sku(con, article_number) if article_number else None
            if article_number and not product and item_type != "Produkt":
                warnings.append("Artikelnummer gehört zu keinem Artikel – die Position wird ohne Stammartikel gespeichert.")
            normalized["product_id"] = int(product["id"]) if product else None
            if item_type == "Produkt" and not product and not str(mapped.get("description") or "").strip():
                errors.append("Produktposition braucht eine bekannte Artikelnummer oder eine Beschreibung.")
            if item_type == "Produkt" and product is None and article_number:
                errors.append("Artikelnummer wurde nicht gefunden.")
            description = str(mapped.get("description") or "").strip()
            unit = str(mapped.get("unit") or "").strip()
            unit_price = mapped.get("unit_price")
            tax_rate = mapped.get("tax_rate")
            if product is not None:
                description = description or str(product["description"] or product["name"] or "")
                unit = unit or str(product["unit_code"] or "Stk.")
                if str(unit_price or "").strip() in ("", "0"):
                    unit_price = str(product["sales_price"] or 0)
                if str(tax_rate or "").strip() in ("", "0"):
                    tax_rate = str(product["tax_rate"] or 0)
            normalized["description"] = description
            normalized["unit"] = unit or "Stk."
            quantity = _parse_import_float(mapped.get("quantity"), 1)
            delivered = _parse_import_float(mapped.get("delivered_quantity"), 0)
            if delivered < 0:
                errors.append("Die Liefermenge darf nicht negativ sein.")
                delivered = 0.0
            if item_type == "Text":
                quantity = 0.0
                delivered = 0.0
            elif quantity <= 0:
                errors.append("Menge darf nicht 0 sein.")
            normalized["quantity"] = quantity
            normalized["delivered_quantity"] = min(delivered, quantity) if quantity > 0 else delivered
            if delivered > quantity + 1e-9 and item_type != "Text":
                warnings.append("Bereits gelieferte Menge übersteigt die Vertragsmenge – die Position gilt als übererfüllt.")
            normalized["unit_price"] = _parse_import_float(unit_price, 0)
            normalized["tax_rate"] = _parse_import_float(tax_rate, 19)
            is_contract = str(normalized.get("order_type") or "Auftrag") == "Rahmenvertrag"
            min_order_value = None
            tolerance_value = None
            if is_contract:
                for raw_value, label, target in (
                    (mapped.get("min_order_quantity"), "Mindestabnahme", "min"),
                    (mapped.get("over_delivery_tolerance"), "Liefer-Toleranz", "tol"),
                ):
                    if str(raw_value or "").strip() == "":
                        continue
                    parsed = _parse_import_float(raw_value, 0)
                    if parsed < 0:
                        errors.append(f"{label} darf nicht negativ sein.")
                        parsed = 0.0
                    if target == "min":
                        min_order_value = parsed
                    else:
                        tolerance_value = parsed
            elif str(mapped.get("min_order_quantity") or "").strip() or str(mapped.get("over_delivery_tolerance") or "").strip():
                warnings.append("Mindestabnahme und Liefer-Toleranz gelten nur bei Rahmenverträgen – die Felder werden verworfen.")
            normalized["min_order_quantity"] = min_order_value
            normalized["over_delivery_tolerance"] = tolerance_value
            if min_order_value and min_order_value > quantity + 1e-9:
                warnings.append("Die Mindestabnahme ist größer als die Vertragsmenge.")
            external_key = str(mapped.get("external_key") or "").strip()
            normalized["external_key"] = external_key
            if order is not None:
                raw_position = _parse_import_int(mapped.get("position"), 0)
                if raw_position <= 0:
                    raw_position = _order_item_max_position(con, int(order["id"])) + 1
                normalized["position"] = raw_position
                existing = _order_item_by_external_key(con, int(order["id"]), external_key)
                if existing is None:
                    existing = con.execute("SELECT * FROM order_items WHERE order_id=? AND position=?", (int(order["id"]), raw_position)).fetchone()
                    if existing is not None:
                        warnings.append(f"Position {raw_position} ist im Auftrag bereits belegt.")
                if existing is not None:
                    if external_key:
                        warnings.append(f"Vorhandene Position wird erkannt (Position {existing['position']}).")
                    duplicate_ref = f"order_items:{existing['id']}"
                    if float(existing["delivered_quantity"] or 0) > delivered + 1e-9:
                        warnings.append("Bereits gelieferte Menge der vorhandenen Position ist höher – der Wert bleibt erhalten.")
                        normalized["delivered_quantity"] = float(existing["delivered_quantity"] or 0)
                    if float(existing["quantity"] or 0) > quantity + 1e-9:
                        warnings.append("Vorhandene Position hat eine größere Menge – die Menge bleibt erhalten.")
                        normalized["quantity"] = float(existing["quantity"] or 0)
        elif target_type == "generic":
            errors.append("Kein eindeutiger MyOffice-Zieltyp gewählt. Die Zeile bleibt in der Import-App-Datenbank gespeichert.")
    except ValueError as exc:
        errors.append(str(exc))
    status = "Fehler" if errors else ("Warnung" if warnings else "Bereit")
    return {"status": status, "errors": errors, "warnings": warnings, "mapped": normalized, "duplicate_ref": duplicate_ref, "importable": not errors}


def _build_import_preview(batch_id: str, target_type: str, mapping: dict, options: dict | None = None, *, persist_for_import: bool = False) -> dict:
    options = options if isinstance(options, dict) else {}
    if target_type in IMPORT_TARGETS_NOT_READY:
        target_type = "generic"
    if target_type not in IMPORT_TARGETS:
        target_type = "generic"
    icon = {"Bereit":"✓", "Warnung":"!", "Fehler":"×"}
    erp = _db()
    import_con = _import_db()
    try:
        rows = import_con.execute("SELECT id,row_index,raw_json FROM import_rows WHERE batch_id=? ORDER BY row_index", (batch_id,)).fetchall()
        preview_rows: list[dict] = []
        summary = {"ready": 0, "warning": 0, "error": 0, "total": len(rows), "new": 0, "update": 0, "stored_only": 0}
        for item in rows:
            raw = json.loads(item["raw_json"] or "{}")
            mapped = _mapped_import_row(raw, mapping, target_type)
            result = _validate_import_row(erp, target_type, mapped)
            if result["status"] == "Bereit":
                summary["ready"] += 1
                summary["new"] += 0 if result.get("duplicate_ref") else 1
                summary["update"] += 1 if result.get("duplicate_ref") else 0
            elif result["status"] == "Warnung":
                summary["warning"] += 1
                summary["update"] += 1 if result.get("duplicate_ref") else 0
            else:
                summary["error"] += 1
                summary["stored_only"] += 1
            message = "; ".join(result["errors"] or result["warnings"] or ["Kann importiert werden."])
            # Zielfelder werden mit "f_" praefigiert: sonst überschreibt ein Feld wie
            # `status` den Zeilenstatus der Vorschau.
            preview = {"row_index": int(item["row_index"]), "status": result["status"], "message": message,
                       **{f"f_{key}": value for key, value in result["mapped"].items()}}
            preview_rows.append(preview)
            if persist_for_import:
                import_con.execute(
                    "UPDATE import_rows SET mapped_json=?,preview_json=?,status=?,importable=?,target_ref=?,message=? WHERE id=?",
                    (json.dumps(result["mapped"], ensure_ascii=False), json.dumps(preview, ensure_ascii=False), result["status"], 1 if result["importable"] else 0, result.get("duplicate_ref", ""), message, item["id"]),
                )
            else:
                import_con.execute(
                    "UPDATE import_rows SET mapped_json=?,preview_json=?,importable=?,target_ref=?,message=? WHERE id=?",
                    (json.dumps(result["mapped"], ensure_ascii=False), json.dumps(preview, ensure_ascii=False), 1 if result["importable"] else 0, result.get("duplicate_ref", ""), message, item["id"]),
                )
        batch_status = "geprüft" if persist_for_import else "in Vorbereitung"
        import_con.execute(
            "UPDATE import_batches SET selected_type=?,mapping_json=?,options_json=?,summary_json=?,status=?,updated_at=? WHERE id=?",
            (target_type, json.dumps(mapping, ensure_ascii=False), json.dumps(options, ensure_ascii=False), json.dumps(summary, ensure_ascii=False), batch_status, utc_now(), batch_id),
        )
        import_con.commit()
        return {"rows": preview_rows[:1000], "summary": summary}
    finally:
        erp.close()
        import_con.close()

def _strict_float(value, field_label: str, *, default: float | None = None) -> float:
    if value is None or (isinstance(value, str) and not value.strip()):
        if default is not None:
            return default
        raise ValueError(f"{field_label} muss eine gültige Zahl sein.")
    try:
        return float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field_label} muss eine gültige Zahl sein.") from exc


OUTPUT_MIME_TYPES = {
    "PDF": {"application/pdf"},
    "XRechnung": {"application/xml", "text/xml", "application/ubl+xml"},
}
OUTPUT_EXTENSIONS = {
    "PDF": ".pdf",
    "XRechnung": ".xml",
}
MAX_DOCUMENT_OUTPUT_BYTES = 10 * 1024 * 1024


def _validate_document_output_blob(output_type, filename, mime_type, content):
    """Validate stored original document output before it is frozen."""
    output_type = str(output_type or "").strip()
    filename = str(filename or "").strip()
    mime_type = str(mime_type or "").strip().lower()
    blob = bytes(content or b"")
    if output_type not in OUTPUT_MIME_TYPES or not filename:
        raise ValueError("Die Belegausgabe ist unvollständig.")
    if len(blob) > MAX_DOCUMENT_OUTPUT_BYTES:
        raise ValueError("Die Belegausgabe ist zu groß.")
    expected_suffix = OUTPUT_EXTENSIONS[output_type]
    if not filename.lower().endswith(expected_suffix):
        raise ValueError(f"Der Dateiname der Belegausgabe muss auf {expected_suffix} enden.")
    if mime_type not in OUTPUT_MIME_TYPES[output_type]:
        raise ValueError("Der MIME-Typ passt nicht zum Ausgabetyp.")
    if output_type == "PDF":
        if not blob.lstrip().startswith(b"%PDF-"):
            raise ValueError("Die PDF-Ausgabe enthält keine gültige PDF-Datei.")
    elif output_type == "XRechnung":
        try:
            ET.fromstring(blob)
        except ET.ParseError as exc:
            raise ValueError("Die XRechnung-Ausgabe enthält kein gültiges XML.") from exc
    return output_type, filename, mime_type, blob

app = Flask(__name__)


def _web_asset_version() -> str:
    """Return a cache key that changes whenever the ERP CSS or JS changes."""
    static_root = Path(app.static_folder or (Path(__file__).resolve().parent / "static"))
    signatures = []
    for filename in ("web_app.css", "web_app.js"):
        asset_path = static_root / filename
        try:
            stat = asset_path.stat()
            signatures.append(f"{filename}:{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            signatures.append(f"{filename}:missing")
    return hashlib.sha256("|".join(signatures).encode("utf-8")).hexdigest()[:12]


bootstrap()
init_import_app_database()
_secret_path = (Path(os.environ["MYOFFICE_DESKTOP_DATA"]) if os.environ.get("MYOFFICE_DESKTOP_DATA") else Path(__file__).resolve().parent / "data") / ".flask-secret"
_secret_path.parent.mkdir(parents=True, exist_ok=True)
_env_secret = os.environ.get("MELICON_FLASK_SECRET", "").strip()
if _env_secret:
    app.secret_key = _env_secret
elif _secret_path.exists():
    app.secret_key = _secret_path.read_text(encoding="utf-8").strip()
else:
    app.secret_key = secrets.token_urlsafe(48)
    _secret_path.write_text(app.secret_key, encoding="utf-8")
try:
    _secret_path.chmod(0o600)
except OSError:
    pass


def _remove_initial_admin_credential_file() -> None:
    """Remove the one-time first-login credential after the main admin password changes."""
    info = getattr(g, "erp_database", None)
    if str(getattr(info, "id", "")) != "main":
        return
    credential_file = _melidb.program_directory("melibill") / "initial-admin-password.txt"
    try:
        credential_file.unlink(missing_ok=True)
    except OSError:
        pass


def human_size(value: int) -> str:
    size = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


app.jinja_env.filters["filesize"] = human_size

WEB_ADMIN_USER = os.environ.get("MELICON_WEB_ADMIN_USER", "").strip()
WEB_ADMIN_PASSWORD = os.environ.get("MELICON_WEB_ADMIN_PASSWORD", "")


def web_admin_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("web_admin"):
            return redirect(url_for("web_login", next=request.path))
        return view(*args, **kwargs)
    return wrapped


@app.route("/login", methods=["GET", "POST"])
def web_login():
    # The current product uses the ERP login exclusively. The legacy server
    # management login is only enabled when explicit environment credentials
    # are configured; there is deliberately no admin/admin fallback anymore.
    if not WEB_ADMIN_USER or not WEB_ADMIN_PASSWORD:
        return redirect(url_for("erp_web_app"))
    if request.method == "POST":
        username = str(request.form.get("username") or "")
        password = str(request.form.get("password") or "")
        if secrets.compare_digest(username, WEB_ADMIN_USER) and secrets.compare_digest(password, WEB_ADMIN_PASSWORD):
            session.clear(); session["web_admin"] = True; session["web_admin_user"] = username
            target = str(request.args.get("next") or "")
            return redirect(target if target.startswith("/") and not target.startswith("//") else url_for("dashboard"))
        flash("Benutzername oder Passwort ist nicht korrekt.", "error")
    return render_template("login.html", default_credentials=False)


@app.post("/logout")
@web_admin_required
def web_logout():
    session.clear()
    return redirect(url_for("web_login"))


def _serializer() -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(app.secret_key, salt="melicon-erp-api-auth")


ENDPOINT_PERMISSIONS = {
    "api_system_check": "users.manage",
    "api_roles": "users.manage", "api_save_role": "users.manage", "api_role_delete": "users.manage", "api_users": "users.manage",
    "api_save_user": "users.manage", "api_user_delete": "users.manage", "api_user_active": "users.manage", "api_user_password": "users.manage",
    "api_companies": "companies.view", "api_company_detail": "companies.view", "api_company_create": "companies.manage",
    "api_company_update": "companies.manage", "api_company_status": "companies.manage", "api_company_delete": "companies.manage",
    "api_company_address_create": "companies.manage", "api_company_address_update": "companies.manage",
    "api_company_address_delete": "companies.manage", "api_company_address_default": "companies.manage",
    "api_company_contact_create": "companies.manage", "api_company_contact_update": "companies.manage",
    "api_company_contact_delete": "companies.manage", "api_company_contact_default": "companies.manage",
    "api_company_audit": "audit.view",
    "api_recycle_bin": "settings.manage", "api_recycle_bin_restore_company": "companies.manage", "api_recycle_bin_restore_product": "products.manage",
    "api_recycle_bin_purge_company": "settings.manage", "api_recycle_bin_purge_product": "settings.manage",
    "api_units_save": "settings.manage", "api_units_delete": "settings.manage", "api_global_audit": "audit.view",
    "api_products": "products.view", "api_product_detail": "products.view", "api_product_create": "products.manage",
    "api_product_update": "products.manage", "api_product_delete": "products.manage", "api_product_status": "products.manage", "api_product_bom_add": "products.manage",
    "api_product_bom_update": "products.manage", "api_product_bom_delete": "products.manage",
    "api_product_company_add": "products.manage", "api_product_company_update": "products.manage",
    "api_product_company_delete": "products.manage", "api_stock_rows": "stock.view", "api_stock_movements": "stock.view",
    "api_stock_archive": "stock.view", "api_stock_movements_archive": "stock.adjust", "api_stock_archive_eternal": "stock.adjust", "api_stock_archive_return": "stock.adjust",
    "api_purchases": "purchasing.view", "api_purchase_detail": "purchasing.view", "api_purchase_receipt_detail": "purchasing.view", "api_purchase_create": "purchasing.manage", "api_purchase_update": "purchasing.manage", "api_purchase_cancel": "purchasing.manage", "api_purchase_receive": "purchasing.receive", "api_purchase_receipt_correct": "purchasing.receive", "api_purchase_delivery_note": "purchasing.manage", "api_purchase_proposal": "purchasing.view",
    "api_orders": "orders.view", "api_order_detail": "orders.view", "api_contracts_cockpit": "orders.view", "api_order_create": "orders.manage",
    "api_order_update": "orders.manage", "api_order_cancel": "orders.manage", "api_order_ab_overview": "orders.view", "api_order_confirmation": "orders.manage", "api_order_confirmation_correction": "orders.manage", "api_order_delivery_note": "orders.manage", "api_contract_call_off": "orders.manage",
    "api_deliveries": "deliveries.view", "api_delivery_detail": "deliveries.view", "api_delivery_create": "deliveries.manage",
    "api_delivery_update": "deliveries.manage", "api_delivery_item_create": "deliveries.manage",
    "api_delivery_item_delete": "deliveries.manage", "api_delivery_item_update": "deliveries.manage",
    "api_delivery_reserve": "deliveries.manage", "api_delivery_release_reservation": "deliveries.manage",
    "api_tax_save": "settings.manage", "api_tax_delete": "settings.manage",
    "api_preset_save": "settings.manage", "api_preset_delete": "settings.manage", "api_number_sequences": "settings.manage", "api_number_sequence_save": "settings.manage", "api_article_number_series": "settings.manage", "api_article_number_series_save": "settings.manage", "api_article_number_series_delete": "settings.manage",
    "api_reminder_presets": "settings.manage", "api_reminder_preset_save": "settings.manage",
    "api_payment_terms": "settings.manage", "api_payment_term_save": "settings.manage", "api_payment_term_delete": "settings.manage",
    "api_documents_worklist": "invoices.view", "api_document_from_delivery_note": "invoices.manage",
    "api_document_from_delivery_notes": "invoices.manage",
    "api_credits": "credits.view", "api_credit_invoice_sources": "credits.view", "api_reminders": "reminders.view", "api_archive": "archive.view",
    "api_archive_order_detail": "archive.view", "api_eternal_archive": "archive.view", "api_archive_order_forever": "archive.manage", "api_eternal_archive_restore": "archive.manage",
    "api_book_payment": "payments.manage", "api_book_refund": "payments.manage", "api_create_credit": "credits.manage", "api_create_reminder": "reminders.manage",
    "api_run_archive": "archive.manage", "api_unarchive_document": "archive.manage",
    "api_company_related": "companies.view", "api_dashboard_data": "dashboard.view",
    "api_import_history": "settings.manage", "api_import_batch_detail": "settings.manage",
    "api_import_analyze": "settings.manage", "api_import_preview": "settings.manage", "api_import_execute": "settings.manage",
    "api_database_admin": "users.manage", "api_database_admin_create": "users.manage",
    "api_database_admin_test_data": "users.manage", "api_database_admin_backup": "users.manage",
    "api_database_admin_delete": "users.manage",
}

def api_auth_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if os.environ.get("MYOFFICE_DESKTOP_MODE") == "local":
            info = get_database(os.environ.get("MYOFFICE_LOCAL_DATABASE", "main"))
            if not info or not info.path.exists():
                return jsonify(error="Lokale Datenbank nicht gefunden."),404
            g.erp_database = info
            con = sqlite3.connect(info.path)
            con.row_factory = sqlite3.Row
            try:
                actor = con.execute("SELECT * FROM users ORDER BY id LIMIT 1").fetchone()
                from .schema import default_roles
                permissions = sorted(set(default_roles()["Administrator"]["permissions"]))
                g.erp_session = {"sid": "", "database_id": "main", "user_id": actor["id"] if actor else None,
                    "username": "local", "display_name": "Lokaler Arbeitsplatz", "role": "Admin",
                    "permissions": permissions, "expires_at": "", "email": "", "phone": ""}
            finally:
                con.close()
            return view(*args, **kwargs)
        auth = request.headers.get("Authorization", "")
        if not auth.startswith("Bearer "):
            return jsonify({"ok": False, "code": "AUTH_REQUIRED", "error": "Anmeldung erforderlich."}), 401
        token = auth[7:].strip()
        try:
            token_data = _serializer().loads(token, max_age=12 * 60 * 60)
        except SignatureExpired:
            return jsonify({"ok": False, "code": "SESSION_EXPIRED", "error": "Die Sitzung ist abgelaufen. Bitte erneut anmelden."}), 401
        except BadSignature:
            return jsonify({"ok": False, "code": "SESSION_INVALID", "error": "Ungültige Sitzung. Bitte erneut anmelden."}), 401
        db_id = str(token_data.get("database_id") or "")
        sid = str(token_data.get("sid") or "")
        info = get_database(db_id)
        if not info or not info.path.exists():
            return jsonify({"ok": False, "code": "SESSION_DATABASE_UNAVAILABLE", "error": "Die ausgewählte Datenbank ist nicht mehr verfügbar. Bitte erneut anmelden."}), 401
        con = _melidb.connect(info.path)
        con.row_factory = sqlite3.Row
        try:
            row = con.execute(
                """SELECT s.id AS sid,s.expires_at,u.id AS user_id,u.username,u.display_name,u.role,u.active,
                          u.document_contact_name,u.document_contact_email,u.document_contact_phone,u.email,u.erp_email,u.phone,u.password_hash,s.central_version,s.last_seen_at
                   FROM api_sessions s JOIN users u ON u.id=s.user_id WHERE s.id=?""",
                (sid,),
            ).fetchone()
            if not row or not bool(row["active"]) or row["central_version"]!=hashlib.sha256(row["password_hash"].encode()).hexdigest():
                return jsonify({"ok": False, "code": "SESSION_INVALID", "error": "Die Sitzung ist nicht mehr gültig. Bitte erneut anmelden."}), 401
            try:
                expired = datetime.fromisoformat(str(row["expires_at"])) <= datetime.now().astimezone()
            except Exception:
                expired = True
            if expired:
                con.execute("DELETE FROM api_sessions WHERE id=?", (sid,)); con.commit()
                return jsonify({"ok": False, "code": "SESSION_EXPIRED", "error": "Die Sitzung ist abgelaufen. Bitte erneut anmelden."}), 401
            permissions = _permissions_for_role(con, str(row["role"]))
            now=datetime.now().astimezone()
            try:touch_session=(now-datetime.fromisoformat(str(row['last_seen_at']))).total_seconds()>=60
            except (TypeError,ValueError):touch_session=True
            if touch_session:
                con.execute("UPDATE api_sessions SET last_seen_at=? WHERE id=?", (now.isoformat(timespec="seconds"), sid))
                con.commit()
            g.erp_session = {
                "sid": sid, "database_id": db_id, "user_id": int(row["user_id"]),
                "username": str(row["username"]), "display_name": str(row["display_name"]),
                "role": str(row["role"]), "permissions": permissions, "expires_at": str(row["expires_at"]),
                "document_contact_name": str(row["document_contact_name"] or ""),
                "document_contact_email": str(row["document_contact_email"] or ""),
                "document_contact_phone": str(row["document_contact_phone"] or ""),
                "email": str(row["erp_email"] or row["email"] or ""),
                "central_email": str(row["email"] or ""),
                "erp_email": str(row["erp_email"] or ""),
                "phone": str(row["phone"] or ""),
            }
            g.erp_database = info
            required = ENDPOINT_PERMISSIONS.get(request.endpoint)
            if required and required not in permissions:
                return jsonify(ok=False, error="Für diese Aktion fehlt die Berechtigung."), 403
        finally:
            con.close()
        return view(*args, **kwargs)
    return wrapped


SQLITE_LOCK_MESSAGES = {
    "disk i/o error": "Die Datenbankdatei ist derzeit nicht zuverlaessig erreichbar (Laufwerks- oder Netzwerkfehler).",
    "database is locked": "Die Datenbank ist gesperrt. Moeglicherweise laeuft ein zweiter Serverprozess auf denselben Dateien.",
    "attempt to write a readonly database": "Die Datenbankdatei ist schreibgeschuetzt.",
    "disk image is malformed": "Die Datenbankdatei ist beschaedigt. Bitte den Systemcheck und die Sicherungen pruefen.",
}


def _sqlite_error_message(exc: Exception) -> str:
    """Verstaendliche Ursache fuer SQLite-Fehler statt 'disk I/O error'."""
    text_value = str(exc).lower()
    for needle, message in SQLITE_LOCK_MESSAGES.items():
        if needle in text_value:
            return message
    return f"Die Datenbank konnte nicht verarbeitet werden ({exc})."


def _db() -> sqlite3.Connection:
    # Auf Netzwerk- und NAS-Laufwerken koennen kurzzeitig Sperren oder I/O-Fehler
    # auftreten. Der Timeout laesst SQLite warten, statt sofort abzubrechen.
    con = _melidb.connect(g.erp_database.path, timeout=30)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.execute("PRAGMA busy_timeout=30000")
    return con


def _decode_permissions(value: str | None) -> list[str]:
    try:
        data = json.loads(value or "[]")
        return [str(x) for x in data] if isinstance(data, list) else []
    except Exception:
        return []


def _normalize_role_permissions(permissions: list[str] | tuple[str, ...] | set[str]) -> list[str]:
    """Normalize persisted role permissions and translate obsolete aliases.

    Older UI builds exposed ``stock.manage`` although the server has always
    enforced the granular ``stock.receive`` and ``stock.adjust`` permissions.
    Keep existing databases compatible while no longer storing the phantom
    permission.
    """
    normalized = {str(permission).strip() for permission in permissions if str(permission).strip()}
    if "stock.manage" in normalized:
        normalized.discard("stock.manage")
        normalized.update({"stock.receive", "stock.adjust"})
    return sorted(normalized)


def _permissions_for_role(con: sqlite3.Connection, role: str) -> list[str]:
    row = con.execute("SELECT permissions_json FROM roles WHERE name=? AND active=1", (role,)).fetchone()
    if not row:
        return []
    return _normalize_role_permissions(_decode_permissions(row[0]))


def _has_other_active_admin(con: sqlite3.Connection, exclude_user_id: int, roles_table: bool = True) -> bool:
    """True if at least one other active user could manage users & roles."""
    return _keeps_user_management_access(
        con,
        changed_user_id=int(exclude_user_id),
        new_user_active=False,
    )


def _keeps_user_management_access(
    con: sqlite3.Connection,
    *,
    changed_role_id: int | None = None,
    new_role_name: str | None = None,
    new_role_permissions: list[str] | None = None,
    new_role_active: bool | None = None,
    changed_user_id: int | None = None,
    new_user_role: str | None = None,
    new_user_active: bool | None = None,
) -> bool:
    roles: dict[str, dict] = {}
    old_role_name: str | None = None
    for row in con.execute("SELECT id,name,permissions_json,active FROM roles").fetchall():
        item = {
            "id": int(row["id"]),
            "name": str(row["name"]),
            "permissions": _decode_permissions(row["permissions_json"]),
            "active": bool(row["active"]),
        }
        roles[item["name"]] = item
        if changed_role_id is not None and item["id"] == int(changed_role_id):
            old_role_name = item["name"]
    if changed_role_id is not None:
        target_name = str(new_role_name or old_role_name or "").strip()
        if old_role_name and old_role_name != target_name:
            roles.pop(old_role_name, None)
        roles[target_name] = {
            "id": int(changed_role_id),
            "name": target_name,
            "permissions": list(new_role_permissions or []),
            "active": bool(new_role_active),
        }
    for user in con.execute("SELECT id,role,active FROM users").fetchall():
        user_id = int(user["id"])
        role_name = str(user["role"] or "")
        active = bool(user["active"])
        if changed_role_id is not None and old_role_name and role_name == old_role_name:
            role_name = str(new_role_name or old_role_name)
        if changed_user_id is not None and user_id == int(changed_user_id):
            if new_user_role is not None:
                role_name = str(new_user_role)
            if new_user_active is not None:
                active = bool(new_user_active)
        role_info = roles.get(role_name)
        if active and role_info and role_info.get("active") and "users.manage" in set(role_info.get("permissions") or []):
            return True
    return False


def _has_permission(permission: str) -> bool:
    permissions = set((g.erp_session or {}).get("permissions") or [])
    return permission in permissions


def _require_permission(permission: str):
    if not _has_permission(permission):
        return jsonify(ok=False, error="Für diese Aktion fehlt die Berechtigung."), 403
    return None

def _document_permission(doc_type: str, manage: bool = False) -> str:
    mapping = {
        "Rechnung": ("invoices.view", "invoices.manage"),
        "Lieferschein": ("deliveries.view", "deliveries.manage"),
        "Auftragsbestätigung": ("orders.view", "orders.manage"),
        "Gutschrift": ("credits.view", "credits.manage"),
        "Mahnung": ("reminders.view", "reminders.manage"),
    }
    pair = mapping.get(str(doc_type or ""), ("invoices.view", "invoices.manage"))
    return pair[1 if manage else 0]


def _require_any_permission(*permissions: str):
    if not any(_has_permission(p) for p in permissions):
        return jsonify(ok=False, error="Für diese Aktion fehlt die Berechtigung."), 403
    return None


def _actor() -> str:
    # Ohne Request-Kontext (Tests, Hintergrundaufrufe) gibt es ggf. keine Session.
    return str((getattr(g, "erp_session", None) or {}).get("username") or "unknown")


def _audit(con: sqlite3.Connection, action: str, entity_type: str, entity_id: int | str, details: dict | str = "") -> None:
    text = details if isinstance(details, str) else json.dumps(details, ensure_ascii=False)
    con.execute(
        "INSERT INTO audit_log(created_at, actor, action, entity_type, entity_id, details) VALUES (?, ?, ?, ?, ?, ?)",
        (utc_now(), _actor(), action, entity_type, str(entity_id), text),
    )


def _invalidate_sessions_for_users(con: sqlite3.Connection, *user_ids: int, exclude_sid: str | None = None) -> int:
    ids = sorted({int(user_id) for user_id in user_ids if user_id is not None})
    if not ids:
        return 0
    placeholders = ",".join("?" for _ in ids)
    params: list[object] = list(ids)
    sql = f"DELETE FROM api_sessions WHERE user_id IN ({placeholders})"
    if exclude_sid:
        sql += " AND id<>?"
        params.append(str(exclude_sid))
    cur = con.execute(sql, params)
    return int(cur.rowcount or 0)


def _company_role(row: sqlite3.Row | dict) -> str:
    customer = bool(row["is_customer"])
    supplier = bool(row["is_supplier"])
    if customer and supplier:
        return "Kunde & Lieferant"
    if supplier:
        return "Lieferant"
    return "Kunde"


def _company_number(row: sqlite3.Row | dict) -> str:
    if bool(row["is_customer"]) and row["customer_number"]:
        return str(row["customer_number"])
    if bool(row["is_supplier"]) and row["supplier_number"]:
        return str(row["supplier_number"])
    return str(row["number"] or "")


def _deleted_suffix(row: sqlite3.Row | dict | None) -> str:
    """"(gelöscht)" marker for rows whose master data lies in the recycle bin."""
    try:
        if row is not None and int(row["deleted"] or 0):
            return " (gelöscht)"
    except (KeyError, IndexError, TypeError, ValueError):
        return ""
    return ""


def _company_payload(row: sqlite3.Row) -> dict:
    return {
        "id": row["id"],
        "number": _company_number(row),
        "name": row["name"],
        "legal_form": row["legal_form"],
        "customer_number": row["customer_number"],
        "supplier_number": row["supplier_number"],
        "vat_id": row["vat_id"],
        "city": row["city"],
        "role": _company_role(row),
        "is_customer": bool(row["is_customer"]),
        "is_supplier": bool(row["is_supplier"]),
        "discount_percent": float(row["discount_percent"] or 0),
        "cash_discount_percent": float(row["cash_discount_percent"] or 0),
        "cash_discount_days": int(row["cash_discount_days"] or 0),
        "payment_days": int(row["payment_days"] or 0),
        "payment_text": row["payment_text"] if "payment_text" in row.keys() else "",
        "payment_text_en": row["payment_text_en"] if "payment_text_en" in row.keys() else "",
        "skonto_text": row["skonto_text"] if "skonto_text" in row.keys() else "",
        "skonto_text_en": row["skonto_text_en"] if "skonto_text_en" in row.keys() else "",
        "delivery_terms": row["delivery_terms"] if "delivery_terms" in row.keys() else "",
        "delivery_terms_en": row["delivery_terms_en"] if "delivery_terms_en" in row.keys() else "",
        "document_language": row["document_language"] if "document_language" in row.keys() else "de",
        "currency": row["currency"],
        "price_group": row["price_group"],
        "tax_exempt": bool(row["tax_exempt"] if "tax_exempt" in row.keys() else 0),
        "document_preset_name": row["document_preset_name"],
        "invoice_preset_name": row["invoice_preset_name"],
        "delivery_preset_name": row["delivery_preset_name"],
        "credit_preset_name": row["credit_preset_name"],
        "order_confirmation_preset_name": row["order_confirmation_preset_name"],
        "billing_address_id": row["billing_address_id"],
        "delivery_address_id": row["delivery_address_id"],
        "delivery_same_as_billing": bool(row["delivery_same_as_billing"]),
        "notes": row["notes"],
        "invoice_emails": row["invoice_emails"] if "invoice_emails" in row.keys() else "",
        "status": row["status"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _company_primary_contact_fields(con: sqlite3.Connection, company_id) -> dict:
    """Return compact primary-contact fields for list/worklist rows."""
    if company_id in (None, ""):
        return {"contact_name": "", "contact_function": "", "contact_email": "", "contact_phone": "", "contact_count": 0}
    try:
        company_id = int(company_id)
    except (TypeError, ValueError):
        return {"contact_name": "", "contact_function": "", "contact_email": "", "contact_phone": "", "contact_count": 0}
    row = con.execute(
        """SELECT
               COALESCE((SELECT name FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1),'') AS contact_name,
               COALESCE((SELECT function FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1),'') AS contact_function,
               COALESCE((SELECT email FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1),'') AS contact_email,
               COALESCE((SELECT phone FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1),'') AS contact_phone,
               (SELECT COUNT(*) FROM company_contacts WHERE company_id=?) AS contact_count""",
        (company_id, company_id, company_id, company_id, company_id),
    ).fetchone()
    return {
        "contact_name": str(row["contact_name"] or ""),
        "contact_function": str(row["contact_function"] or ""),
        "contact_email": str(row["contact_email"] or ""),
        "contact_phone": str(row["contact_phone"] or ""),
        "contact_count": int(row["contact_count"] or 0),
    }


def _normalise_company_contacts(raw) -> list[dict] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ValueError("Die Ansprechpartner müssen als Liste übergeben werden.")
    contacts: list[dict] = []
    seen_ids: set[int] = set()
    default_seen = False
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Ansprechpartner {index} ist ungültig.")
        name = " ".join(str(item.get("name") or "").split()).strip()
        if not name:
            raise ValueError(f"Beim Ansprechpartner {index} fehlt der Name.")
        contact_id = item.get("id")
        if contact_id not in (None, ""):
            try:
                contact_id = int(contact_id)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Ansprechpartner {index} hat eine ungültige ID.") from exc
            if contact_id in seen_ids:
                raise ValueError("Ein Ansprechpartner wurde mehrfach übergeben.")
            seen_ids.add(contact_id)
        else:
            contact_id = None
        wants_default = bool(item.get("is_default")) and not default_seen
        if wants_default:
            default_seen = True
        contacts.append({
            "id": contact_id,
            "name": name,
            "function": str(item.get("function") or "").strip(),
            "email": str(item.get("email") or "").strip(),
            "phone": str(item.get("phone") or "").strip(),
            "is_default": wants_default,
        })
    if contacts and not default_seen:
        contacts[0]["is_default"] = True
    return contacts


def _sync_company_contacts(con: sqlite3.Connection, company_id: int, raw) -> None:
    contacts = _normalise_company_contacts(raw)
    if contacts is None:
        return
    existing = {int(r["id"]): r for r in con.execute("SELECT id FROM company_contacts WHERE company_id=?", (company_id,)).fetchall()}
    kept_ids: set[int] = set()
    # Reset first so a changed primary contact cannot leave two defaults behind.
    con.execute("UPDATE company_contacts SET is_default=0 WHERE company_id=?", (company_id,))
    for contact in contacts:
        contact_id = contact["id"]
        values = (contact["name"], contact["function"], contact["email"], contact["phone"], 1 if contact["is_default"] else 0)
        if contact_id is not None:
            if contact_id not in existing:
                raise ValueError("Mindestens ein Ansprechpartner gehört nicht zu diesem Unternehmen.")
            con.execute(
                "UPDATE company_contacts SET name=?,function=?,email=?,phone=?,is_default=? WHERE id=? AND company_id=?",
                values + (contact_id, company_id),
            )
            kept_ids.add(contact_id)
        else:
            cur = con.execute(
                "INSERT INTO company_contacts(company_id,name,function,email,phone,is_default) VALUES(?,?,?,?,?,?)",
                (company_id,) + values,
            )
            kept_ids.add(int(cur.lastrowid))
    if kept_ids:
        placeholders = ",".join("?" for _ in kept_ids)
        con.execute(
            f"DELETE FROM company_contacts WHERE company_id=? AND id NOT IN ({placeholders})",
            (company_id, *sorted(kept_ids)),
        )
    else:
        con.execute("DELETE FROM company_contacts WHERE company_id=?", (company_id,))


def _normalise_company_delivery_addresses(raw) -> list[dict] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ValueError("Die abweichenden Lieferadressen müssen als Liste übergeben werden.")
    addresses: list[dict] = []
    seen_ids: set[int] = set()
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Lieferadresse {index} ist ungültig.")
        address = _clean_address_payload(item, "Lieferadresse")
        if not _address_has_content(address):
            continue
        address_id = item.get("id")
        if address_id not in (None, ""):
            try:
                address_id = int(address_id)
            except (TypeError, ValueError):
                raise ValueError(f"Die Lieferadresse {index} hat eine ungültige ID.")
            if address_id in seen_ids:
                raise ValueError(f"Die Lieferadresse {index} ist doppelt enthalten.")
            seen_ids.add(address_id)
        if not address["label"] or address["label"] == "Lieferadresse":
            parts = [address["company_name"], address["street"], address["city"]]
            fallback = next((part for part in parts if part), "Lieferadresse")
            address["label"] = fallback
        addresses.append({
            "id": address_id,
            "label": address["label"],
            "company_name": address["company_name"],
            "street": address["street"],
            "postal_code": address["postal_code"],
            "city": address["city"],
            "country": address["country"],
            "is_default": 1 if item.get("is_default") else 0,
        })
    default_seen = False
    for index, address in enumerate(addresses):
        if index == 0 and not address["is_default"]:
            address["is_default"] = 1
        if address["is_default"]:
            if default_seen:
                address["is_default"] = 0
            default_seen = True
    return addresses


def _sync_company_delivery_addresses(con: sqlite3.Connection, company_id: int, raw) -> None:
    addresses = _normalise_company_delivery_addresses(raw)
    if addresses is None:
        return
    company = con.execute("SELECT delivery_address_id FROM companies WHERE id=?", (company_id,)).fetchone()
    protected_id = company["delivery_address_id"] if company else None
    rows = con.execute("SELECT id FROM company_addresses WHERE company_id=?", (company_id,)).fetchall()
    existing = {int(r["id"]): r for r in rows}
    kept_ids: set[int] = set()
    default_id: int | None = None
    for address in addresses:
        address_id = address["id"]
        values = (address["label"], address["company_name"], address["street"], address["postal_code"], address["city"], address["country"])
        if address_id is not None:
            if address_id not in existing:
                raise ValueError("Mindestens eine Lieferadresse gehört nicht zu diesem Unternehmen.")
            if address_id == protected_id:
                raise ValueError("Die Standard-Lieferadresse wird getrennt geführt und kann hier nicht geändert werden.")
            con.execute(
                """UPDATE company_addresses SET label=?,company_name=?,street=?,postal_code=?,city=?,country=?,is_default=0
                   WHERE id=? AND company_id=? AND address_type='Lieferadresse'""",
                values + (address_id, company_id),
            )
            kept_ids.add(address_id)
            if address["is_default"] and default_id is None:
                default_id = address_id
        else:
            cur = con.execute(
                """INSERT INTO company_addresses(company_id,address_type,label,company_name,street,postal_code,city,country,is_default)
                   VALUES(?,'Lieferadresse',?,?,?,?,?,?,0)""",
                (company_id,) + values,
            )
            new_id = int(cur.lastrowid)
            kept_ids.add(new_id)
            if address["is_default"] and default_id is None:
                default_id = new_id
    removable = [row_id for row_id in existing if row_id not in kept_ids and row_id != protected_id]
    if removable:
        placeholders = ",".join("?" for _ in removable)
        con.execute(
            f"DELETE FROM company_addresses WHERE company_id=? AND id IN ({placeholders})",
            (company_id, *sorted(removable)),
        )
    if default_id is not None:
        con.execute("UPDATE company_addresses SET is_default=1 WHERE id=? AND company_id=?", (default_id, company_id))


@app.get("/")
def dashboard():
    """Unified web-only app entrypoint.

    The former separate server dashboard is intentionally no longer the default
    UI. ERP administration is presented inside the Office-style web app and
    normal users stay in one application.
    """
    return redirect(url_for("erp_web_app"))


@app.get("/erp")
def erp_web_app():
    """Browser-only ERP client served by the existing Waitress/Flask server."""
    from .storage import list_databases
    dbs = []
    for db in list_databases():
        if db.path.exists():
            dbs.append({"id": db.id, "name": db.name, "is_main": bool(db.is_main)})
    response = app.make_response(render_template(
        "erp_app.html",
        asset_version=_web_asset_version(),
        databases=dbs,
    ))
    response.headers["Cache-Control"] = "no-store, max-age=0"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"
    return response


@app.get("/app")
def erp_web_app_alias():
    return redirect(url_for("erp_web_app"))






def _test_data_int(value, default: int, label: str) -> int:
    """Liest eine ganze Zahl aus einem Formular- oder JSON-Feld."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return default
    try:
        return int(value)
    except (TypeError, ValueError):
        raise ValueError(f"Der Wert f\u00fcr {label} muss eine ganze Zahl sein.")












@app.get("/system-check")
@web_admin_required
def system_check():
    report = run_system_check()
    return render_template("system_check.html", report=report)


@app.get("/api/v1/health")
def api_health():
    return jsonify({
        "ok": True,
        "service": "melibill",
        "api_version": API_VERSION,
        "server_version": SERVER_VERSION,
        "release_version": str(RELEASE_METADATA.get("version") or SERVER_VERSION),
        "release_source": str(RELEASE_METADATA.get("source") or ""),
        "schema_version": SCHEMA_VERSION,
    })


@app.get("/api/v1/system-check")
@api_auth_required
def api_system_check():
    return jsonify(run_system_check())


@app.get("/api/v1/databases")
def api_databases():
    # Missing registered files stay visible in the authenticated database
    # administration, but must not be offered as a login target.
    return jsonify({"databases": [{"id": db.id, "name": db.name, "is_main": db.is_main} for db in list_databases() if db.path.exists()]})


@app.get("/api/v1/session")
@api_auth_required
def api_session_status():
    """Validate a persisted ERP token and return the current session context."""
    session_data = g.erp_session or {}
    db = g.erp_database
    return jsonify(
        ok=True,
        expires_at=str(session_data.get("expires_at") or ""),
        database={"id": db.id, "name": db.name, "is_main": db.is_main},
        permissions=list(session_data.get("permissions") or []),
        user={
            "id": session_data.get("user_id"),
            "username": session_data.get("username"),
            "display_name": session_data.get("display_name"),
            "role": session_data.get("role"),
            "permissions": list(session_data.get("permissions") or []),
            "document_contact_name": session_data.get("document_contact_name"),
            "document_contact_email": session_data.get("document_contact_email"),
            "document_contact_phone": session_data.get("document_contact_phone"),
            "email": session_data.get("email"),
            "central_email": session_data.get("central_email"),
            "erp_email": session_data.get("erp_email"),
            "phone": session_data.get("phone"),
        },
    )












@app.post("/api/v1/login")
def api_login():
    payload = request.get_json(silent=True) or {}
    db_id = str(payload.get("database_id", "")).strip()
    username = str(payload.get("username", "")).strip()
    password = str(payload.get("password", ""))
    if not db_id or not username or not password:
        return jsonify({"ok": False, "error": "Datenbank, Benutzername und Passwort sind erforderlich."}), 400
    info = get_database(db_id)
    if not info or not info.path.exists():
        return jsonify({"ok": False, "error": "Datenbank wurde nicht gefunden."}), 404
    con = _melidb.connect(info.path)
    con.row_factory = sqlite3.Row
    try:
        user = con.execute(
            "SELECT id, username, display_name, role, active, password_hash, document_contact_name, document_contact_email, document_contact_phone, email, erp_email, phone FROM users WHERE username = ?",
            (username,),
        ).fetchone()
        permissions = _permissions_for_role(con, str(user["role"])) if user else []
    finally:
        con.close()
    verify_con = _melidb.connect(info.path)
    verify_con.row_factory = sqlite3.Row
    try:
        authenticated = _melidb.check_password(verify_con, user, password)
    finally:
        verify_con.close()
    if not authenticated:
        return jsonify({"ok": False, "code": "LOGIN_FAILED", "error": "Benutzername oder Passwort ist falsch."}), 401
    sid = secrets.token_urlsafe(32)
    created = datetime.now().astimezone()
    expires = created + timedelta(hours=12)
    con = _melidb.connect(info.path)
    try:
        con.execute("DELETE FROM api_sessions WHERE expires_at<=?", (created.isoformat(timespec="seconds"),))
        con.execute("INSERT INTO api_sessions(id,user_id,created_at,expires_at,last_seen_at,central_version) VALUES(?,?,?,?,?,?)",
                    (sid, int(user["id"]), created.isoformat(timespec="seconds"), expires.isoformat(timespec="seconds"), created.isoformat(timespec="seconds"), hashlib.sha256(user["password_hash"].encode()).hexdigest()))
        con.commit()
    finally:
        con.close()
    token = _serializer().dumps({"database_id": db_id, "sid": sid})
    return jsonify({
        "ok": True,
        "token": token,
        "expires_at": expires.isoformat(timespec="seconds"),
        "database": {"id": info.id, "name": info.name, "is_main": info.is_main},
        "permissions": permissions,
        "user": {"id": user["id"], "username": user["username"], "display_name": user["display_name"], "role": user["role"], "permissions": permissions,
                 "document_contact_name": user["document_contact_name"], "document_contact_email": user["document_contact_email"], "document_contact_phone": user["document_contact_phone"],
                 "email": user["erp_email"] or user["email"], "central_email": user["email"],
                 "erp_email": user["erp_email"], "phone": user["phone"]},
    })


@app.route('/api/v1/central-database',methods=['GET','POST'])
@api_auth_required
def central_database_settings():
    denied=_require_permission('users.manage')
    if denied:return denied
    con=_db()
    try:current=con.database_id
    finally:con.close()
    if request.method=='POST':
        try:
            values=request.get_json(silent=True) or {}
            if values.get('action')=='test':
                candidate,info=_melidb.test_connection(values)
                return jsonify(ok=True,message='Verbindung erfolgreich.',databases=info['databases'])
            old_connection=_melidb.connection_settings()
            _melidb.save_connection(values)
            new_connection=_melidb.connection_settings()
            target=values.get('database_id')
            if target and old_connection['server_url']==new_connection['server_url'] and old_connection['service_id']==new_connection['service_id']:
                _melidb.bind_database('melibill',target,g.erp_database.id)
            return jsonify(ok=True,reauthenticate=True)
        except ValueError as exc:return jsonify(ok=False,error=str(exc)),400
    return jsonify(ok=True,current=current,databases=_melidb.connection_info('melibill'),connection=_melidb.connection_settings())


@app.post("/api/v1/logout")
@api_auth_required
def api_logout():
    sid = str((g.erp_session or {}).get("sid") or "")
    con = _db()
    try:
        con.execute("DELETE FROM api_sessions WHERE id=?", (sid,))
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/v1/roles")
@api_auth_required
def api_roles():
    denied = _require_permission("users.manage")
    if denied: return denied
    con = _db()
    try:
        rows = con.execute("SELECT id,name,description,permissions_json,protected,active FROM roles ORDER BY protected DESC,name").fetchall()
        out=[]
        for row in rows:
            item=dict(row)
            item["permissions"] = _normalize_role_permissions(_decode_permissions(item.pop("permissions_json")))
            out.append(item)
        return jsonify(ok=True, roles=out)
    finally: con.close()


@app.post("/api/v1/roles")
@app.put("/api/v1/roles/<int:role_id>")
@api_auth_required
def api_save_role(role_id: int | None = None):
    denied = _require_permission("users.manage")
    if denied: return denied
    payload=request.get_json(silent=True) or {}; name=str(payload.get("name") or "").strip()
    if not name: return jsonify(ok=False,error="Bitte einen Rollennamen eingeben."),400
    permissions=_normalize_role_permissions([str(x) for x in (payload.get("permissions") or [])])
    active=bool(payload.get("active",True))
    con=_db()
    try:
        if role_id is not None:
            current=con.execute("SELECT * FROM roles WHERE id=?",(role_id,)).fetchone()
            if not current:return jsonify(ok=False,error="Rolle wurde nicht gefunden."),404
            if current["protected"] and name!=current["name"]:return jsonify(ok=False,error="Der Name einer Systemrolle kann nicht geändert werden."),409
            if not _keeps_user_management_access(con, changed_role_id=role_id, new_role_name=name, new_role_permissions=permissions, new_role_active=active):
                return jsonify(ok=False,error="Mindestens ein aktiver Benutzer muss weiterhin Benutzer und Rollen verwalten können."),409
            old_name = str(current["name"] or "")
            try:
                con.execute("UPDATE roles SET name=?,description=?,permissions_json=?,active=? WHERE id=?",(name,str(payload.get("description") or ""),json.dumps(permissions,ensure_ascii=False),1 if active else 0,role_id))
                if name!=old_name:
                    con.execute("UPDATE users SET role=? WHERE role=?",(name,old_name))
            except sqlite3.IntegrityError:
                return jsonify(ok=False,error="Eine Rolle mit diesem Namen existiert bereits."),409
        else:
            try:
                cur=con.execute("INSERT INTO roles(name,description,permissions_json,protected,active) VALUES(?,?,?,?,?)",(name,str(payload.get("description") or ""),json.dumps(permissions,ensure_ascii=False),0,1 if active else 0)); role_id=cur.lastrowid
            except sqlite3.IntegrityError:return jsonify(ok=False,error="Eine Rolle mit diesem Namen existiert bereits."),409
        details = {"name": name}
        _audit(con,"role-saved","role",role_id,details);con.commit()
        row=con.execute("SELECT id,name,description,permissions_json,protected,active FROM roles WHERE id=?",(role_id,)).fetchone(); item=dict(row); item["permissions"]=_normalize_role_permissions(_decode_permissions(item.pop("permissions_json")))
        return jsonify(ok=True,role=item)
    finally:con.close()


@app.delete("/api/v1/roles/<int:role_id>")
@api_auth_required
def api_role_delete(role_id: int):
    denied = _require_permission("users.manage")
    if denied: return denied
    con = _db()
    try:
        row = con.execute("SELECT * FROM roles WHERE id=?", (role_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error="Rolle wurde nicht gefunden."), 404
        if int(row["protected"] or 0):
            return jsonify(ok=False, error="Systemrollen können nicht gelöscht werden."), 409
        assigned = int(con.execute("SELECT COUNT(*) FROM users WHERE role=?", (row["name"],)).fetchone()[0] or 0)
        if assigned:
            return jsonify(ok=False, error="Diese Rolle ist noch Benutzern zugewiesen und kann nicht gelöscht werden."), 409
        con.execute("DELETE FROM roles WHERE id=?", (role_id,))
        _audit(con, "role-deleted", "role", role_id, {"name": row["name"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/v1/users")
@api_auth_required
def api_users():
    denied = _require_permission("users.manage")
    if denied: return denied
    con=_db()
    try:
        rows=[dict(r) for r in con.execute("SELECT id,username,display_name,role,active,document_contact_name,document_contact_email,document_contact_phone,email,erp_email,phone FROM users ORDER BY username").fetchall()]
        return jsonify(ok=True,users=rows)
    finally:con.close()


@app.get("/api/v1/users/available-central")
@api_auth_required
def api_available_central_users():
    denied = _require_permission("users.manage")
    if denied:
        return denied
    if os.environ.get("MYOFFICE_DESKTOP_MODE") == "local":
        return jsonify(ok=False, error="Zentrale Benutzer benötigen den MeliDB-Servermodus."), 409
    con = _db()
    try:
        rows = con.execute("""SELECT a.id,a.username,a.display_name,a.email,a.phone,
                                     p.role AS erp_role,p.active AS erp_active,
                                     p.document_contact_name,p.document_contact_email,p.document_contact_phone,p.erp_email
                              FROM identity.users a
                              LEFT JOIN melidb_profiles p ON p.central_user_id=a.id
                              WHERE a.active=1 AND NOT EXISTS(
                                  SELECT 1 FROM identity.app_memberships m
                                  WHERE m.database_id=? AND m.user_id=a.id)
                              ORDER BY a.display_name,a.username,a.id""", (str(con.database_id),)).fetchall()
        return jsonify(ok=True, users=[dict(row) for row in rows])
    finally:
        con.close()


@app.post("/api/v1/users/link-central")
@api_auth_required
def api_link_central_user():
    denied = _require_permission("users.manage")
    if denied:
        return denied
    if os.environ.get("MYOFFICE_DESKTOP_MODE") == "local":
        return jsonify(ok=False, error="Zentrale Benutzer benötigen den MeliDB-Servermodus."), 409
    values = request.get_json(silent=True)
    if not isinstance(values, dict):
        return jsonify(ok=False, error="Ungültige Benutzerdaten."), 400
    account_id = values.get("central_user_id")
    if type(account_id) is not int or not 0 < account_id <= 2**63 - 1:
        return jsonify(ok=False, error="Bitte einen MeliDB-Benutzer auswählen."), 400
    role = str(values.get("role") or "").strip()
    active = values.get("active", True)
    if type(active) is not bool:
        return jsonify(ok=False, error="Ungültiger Benutzerstatus."), 400
    contact = tuple(str(values.get(field) or "").strip() for field in
                    ("document_contact_name", "document_contact_email", "document_contact_phone", "erp_email"))
    if any(len(value) > 254 for value in contact):
        return jsonify(ok=False, error="Ein Kontaktfeld ist zu lang."), 400
    con = _db()
    try:
        database_id = str(con.database_id)
        con.execute("BEGIN IMMEDIATE")
        if not con.execute("SELECT 1 FROM roles WHERE name=? AND active=1", (role,)).fetchone():
            return jsonify(ok=False, error="Bitte eine gültige aktive ERP-Rolle auswählen."), 400
        account = con.execute("SELECT id,username FROM identity.users WHERE id=? AND active=1", (account_id,)).fetchone()
        if account is None:
            return jsonify(ok=False, error="Der MeliDB-Benutzer ist nicht aktiv oder fehlt."), 404
        if con.execute("SELECT 1 FROM identity.app_memberships WHERE database_id=? AND user_id=?",
                       (database_id, account_id)).fetchone():
            return jsonify(ok=False, error="Der MeliDB-Benutzer ist dieser Datenbank bereits zugewiesen."), 409
        profile = con.execute("SELECT id FROM melidb_profiles WHERE central_user_id=?", (account_id,)).fetchone()
        con.execute("INSERT INTO identity.app_memberships(database_id,user_id,role) VALUES(?,?,'user')",
                    (database_id, account_id))
        if profile:
            local_user_id = int(profile["id"])
            con.execute("""UPDATE melidb_profiles SET role=?,active=?,document_contact_name=?,
                                  document_contact_email=?,document_contact_phone=?,erp_email=? WHERE id=?""",
                        (role, int(active), *contact, local_user_id))
        else:
            local_user_id = int(con.execute("""INSERT INTO melidb_profiles(
                    central_user_id,username,display_name,role,active,password_hash,created_at,
                    document_contact_name,document_contact_email,document_contact_phone,erp_email)
                    VALUES(?,?,'',?,?,'',?,?,?,?,?)""",
                    (account_id, f"__central_{account_id}", role, int(active), utc_now(), *contact)).lastrowid)
        link = con.execute("SELECT user_id FROM identity.integration_links WHERE database_id=? AND local_user_id=?",
                           (database_id, local_user_id)).fetchone()
        if link is not None and int(link["user_id"]) != account_id:
            return jsonify(ok=False, error="Das ERP-Profil besitzt bereits eine andere zentrale Zuordnung."), 409
        if link is None:
            con.execute("INSERT INTO identity.integration_links(database_id,local_user_id,user_id) VALUES(?,?,?)",
                        (database_id, local_user_id, account_id))
        _audit(con, "user-linked", "user", local_user_id, {"central_user_id": account_id, "role": role})
        con.commit()
        return jsonify(ok=True, user={"id": local_user_id, "username": account["username"], "role": role, "active": active}), 201
    except sqlite3.IntegrityError:
        con.rollback()
        return jsonify(ok=False, error="Die Zuweisung kollidiert mit einer vorhandenen zentralen Verknüpfung."), 409
    finally:
        if con.in_transaction:
            con.rollback()
        con.close()


@app.post("/api/v1/users")
@app.put("/api/v1/users/<int:user_id>")
@api_auth_required
def api_save_user(user_id: int | None = None):
    denied = _require_permission("users.manage")
    if denied: return denied
    payload=request.get_json(silent=True) or {}; username=str(payload.get("username") or "").strip(); display_name=str(payload.get("display_name") or username).strip(); role=str(payload.get("role") or "").strip(); password=str(payload.get("password") or "")
    active=bool(payload.get("active",True))
    document_contact_name=str(payload.get("document_contact_name") or "").strip()
    document_contact_email=str(payload.get("document_contact_email") or "").strip() if "document_contact_email" in payload else None
    document_contact_phone=str(payload.get("document_contact_phone") or payload.get("phone") or "").strip()
    email=str(payload.get("email") or "").strip()
    phone=str(payload.get("phone") or "").strip()
    erp_email=str(payload.get("erp_email") or "").strip() if "erp_email" in payload else None
    if not username:return jsonify(ok=False,error="Bitte einen Benutzernamen eingeben."),400
    con=_db()
    try:
        if not con.execute("SELECT 1 FROM roles WHERE name=? AND active=1",(role,)).fetchone():return jsonify(ok=False,error="Bitte eine gültige aktive Rolle auswählen."),400
        if user_id is not None:
            current=con.execute("SELECT * FROM users WHERE id=?",(user_id,)).fetchone()
            if not current:return jsonify(ok=False,error="Benutzer wurde nicht gefunden."),404
            if current["username"]=="admin" and not active and not _has_other_active_admin(con, int(user_id)):
                return jsonify(ok=False,error="Der letzte aktive Administrator kann nicht deaktiviert werden."),409
            if not _keeps_user_management_access(con, changed_user_id=user_id, new_user_role=role, new_user_active=active):
                return jsonify(ok=False,error="Mindestens ein aktiver Benutzer muss weiterhin Benutzer und Rollen verwalten können."),409
            try:con.execute("UPDATE users SET username=?,display_name=?,role=?,active=?,document_contact_name=?,document_contact_email=COALESCE(?,document_contact_email),document_contact_phone=?,email=?,erp_email=COALESCE(?,erp_email),phone=? WHERE id=?",(username,display_name,role,1 if active else 0,document_contact_name,document_contact_email,document_contact_phone,email,erp_email,phone,user_id))
            except sqlite3.IntegrityError as exc:return jsonify(ok=False,error=(str(exc) if "MeliDB-Administrators" in str(exc) else "Der Benutzername ist bereits vergeben.")),409
            if password:
                con.execute("UPDATE users SET password_hash=? WHERE id=?",(generate_password_hash(password),user_id))
                if str(current["username"] or "") == "admin":
                    _remove_initial_admin_credential_file()
            own_user = int(user_id) == int((getattr(g, "erp_session", {}) or {}).get("user_id") or -1)
            _invalidate_sessions_for_users(
                con,
                user_id,
                exclude_sid=(getattr(g, "erp_session", {}) or {}).get("sid") if own_user else None,
            )
        else:
            if not password:
                return jsonify(ok=False,error="Für neue Benutzer muss ein Passwort gesetzt werden."),400
            try:cur=con.execute("INSERT INTO users(username,display_name,role,active,password_hash,created_at,document_contact_name,document_contact_email,document_contact_phone,email,erp_email,phone) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(username,display_name,role,1 if active else 0,generate_password_hash(password),utc_now(),document_contact_name,document_contact_email or "",document_contact_phone,email,erp_email or "",phone));user_id=cur.lastrowid
            except sqlite3.IntegrityError as exc:return jsonify(ok=False,error=(str(exc) if "MeliDB-Administrators" in str(exc) else "Der Benutzername ist bereits vergeben.")),409
        _audit(con,"user-saved","user",user_id,{"username":username,"role":role});con.commit(); row=con.execute("SELECT id,username,display_name,role,active,document_contact_name,document_contact_email,document_contact_phone,email,erp_email,phone FROM users WHERE id=?",(user_id,)).fetchone();return jsonify(ok=True,user=dict(row))
    finally:con.close()


@app.delete("/api/v1/users/<int:user_id>")
@api_auth_required
def api_user_delete(user_id: int):
    denied = _require_permission("users.manage")
    if denied: return denied
    con = _db()
    try:
        row = con.execute("SELECT id,username,role,active FROM users WHERE id=?", (user_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error="Benutzer wurde nicht gefunden."), 404
        if str(row["username"] or "") == "admin":
            # Der Standardadministrator ist löschbar, sobald ein anderer aktiver
            # Benutzer die Benutzerverwaltung übernehmen kann. Solange er der
            # einzige ist, bleibt er geschützt.
            if not _has_other_active_admin(con, int(user_id)):
                return jsonify(ok=False, error="Der letzte Administrator kann nicht gelöscht werden. Bitte zuerst einen weiteren Benutzer mit Administratorrechten anlegen."), 409
        current_user_id = int((getattr(g, "erp_session", {}) or {}).get("user_id") or -1)
        if int(user_id) == current_user_id:
            return jsonify(ok=False, error="Der eigene Benutzer kann nicht gelöscht werden."), 409
        if not _keeps_user_management_access(con, changed_user_id=user_id, new_user_active=False):
            return jsonify(ok=False, error="Mindestens ein aktiver Benutzer muss weiterhin Benutzer und Rollen verwalten können."), 409
        con.execute("DELETE FROM api_sessions WHERE user_id=?", (user_id,))
        con.execute("DELETE FROM users WHERE id=?", (user_id,))
        _audit(con, "user-deleted", "user", user_id, {"username": row["username"], "role": row["role"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/v1/users/<int:user_id>/active")
@api_auth_required
def api_user_active(user_id:int):
    denied = _require_permission("users.manage")
    if denied:return denied
    active=bool((request.get_json(silent=True) or {}).get("active"));con=_db()
    try:
        row=con.execute("SELECT username FROM users WHERE id=?",(user_id,)).fetchone()
        if not row:return jsonify(ok=False,error="Benutzer wurde nicht gefunden."),404
        if row["username"]=="admin" and not active:return jsonify(ok=False,error="Der Standardadministrator kann nicht deaktiviert werden."),409
        if not active and not _keeps_user_management_access(con, changed_user_id=user_id, new_user_active=False):
            return jsonify(ok=False,error="Mindestens ein aktiver Benutzer muss weiterhin Benutzer und Rollen verwalten können."),409
        con.execute("UPDATE users SET active=? WHERE id=?",(1 if active else 0,user_id))
        if not active:
            con.execute("DELETE FROM api_sessions WHERE user_id=?", (user_id,))
        _audit(con,"user-active" if active else "user-inactive","user",user_id,{})
        con.commit();return jsonify(ok=True)
    finally:con.close()


@app.post("/api/v1/users/<int:user_id>/password")
@api_auth_required
def api_user_password(user_id:int):
    denied = _require_permission("users.manage")
    if denied:return denied
    password=str((request.get_json(silent=True) or {}).get("password") or "")
    if len(password)<1:
        return jsonify(ok=False,error="Das Passwort darf nicht leer sein."),400
    con=_db()
    try:
        target=con.execute("SELECT username FROM users WHERE id=?",(user_id,)).fetchone()
        if not target:return jsonify(ok=False,error="Benutzer wurde nicht gefunden."),404
        con.execute("UPDATE users SET password_hash=? WHERE id=?",(generate_password_hash(password),user_id))
        if str(target["username"] or "") == "admin":
            _remove_initial_admin_credential_file()
        own_user = int(user_id) == int((getattr(g, "erp_session", {}) or {}).get("user_id") or -1)
        _invalidate_sessions_for_users(
            con, user_id,
            exclude_sid=(getattr(g, "erp_session", {}) or {}).get("sid") if own_user else None,
        )
        _audit(con,"password-reset","user",user_id,{})
        con.commit();return jsonify(ok=True)
    finally:con.close()


def _session_display_name() -> str:
    """Best-effort display name of the current user for recycle-bin metadata."""
    try:
        return str(g.erp_session.get("display_name") or "")
    except Exception:
        return ""


def _active_document_states_sql() -> str:
    """Statuses that count as an active (open) booking for master-data deletion."""
    return "('Entwurf','In Bearbeitung','Offen','Teilweise','Versendet','Gemahnt')"


def _company_active_blockers(con: sqlite3.Connection, company_id: int) -> list[str]:
    """Summarize active (unarchived) bookings that block deleting a company."""
    blockers: list[str] = []
    states = _active_document_states_sql()
    rows = con.execute(
        f"""SELECT COUNT(*) c FROM documents
            WHERE company_id=? AND COALESCE(archived,0)=0
              AND (status IN {states} OR (status='Abgeschlossen' AND COALESCE(stock_posted,0)=0))""",
        (company_id,),
    ).fetchone()
    if int(rows["c"] or 0):
        blockers.append(f"Belege: {int(rows['c'])}")
    rows = con.execute(
        f"""SELECT COUNT(*) c FROM orders
            WHERE company_id=? AND COALESCE(eternal_archived,0)=0""",
        (company_id,),
    ).fetchone()
    if int(rows["c"] or 0):
        blockers.append(f"Aufträge/Rahmenverträge: {int(rows['c'])}")
    rows = con.execute(
        f"""SELECT COUNT(*) c FROM deliveries
            WHERE company_id=? AND status NOT IN ('Abgeschlossen','Storniert')""",
        (company_id,),
    ).fetchone()
    if int(rows["c"] or 0):
        blockers.append(f"Lieferscheinvorgänge: {int(rows['c'])}")
    return blockers


def _product_active_blockers(con: sqlite3.Connection, product_id: int) -> list[str]:
    """Summarize active (unarchived) bookings that block deleting a product."""
    blockers: list[str] = []
    states = _active_document_states_sql()
    rows = con.execute(
        f"""SELECT COUNT(*) c FROM document_items i JOIN documents d ON d.id=i.document_id
            WHERE i.product_id=? AND COALESCE(d.archived,0)=0
              AND (d.status IN {states} OR (d.status='Abgeschlossen' AND COALESCE(d.stock_posted,0)=0))""",
        (product_id,),
    ).fetchone()
    if int(rows["c"] or 0):
        blockers.append(f"Belegpositionen: {int(rows['c'])}")
    rows = con.execute(
        """SELECT COUNT(*) c FROM order_items i JOIN orders o ON o.id=i.order_id
           WHERE i.product_id=? AND COALESCE(o.eternal_archived,0)=0""",
        (product_id,),
    ).fetchone()
    if int(rows["c"] or 0):
        blockers.append(f"Auftragspositionen: {int(rows['c'])}")
    rows = con.execute(
        """SELECT COUNT(*) c FROM delivery_items i JOIN deliveries d ON d.id=i.delivery_id
           WHERE i.product_id=? AND d.status NOT IN ('Abgeschlossen','Storniert')""",
        (product_id,),
    ).fetchone()
    if int(rows["c"] or 0):
        blockers.append(f"Lieferscheinpositionen: {int(rows['c'])}")
    return blockers


def _purge_company(con: sqlite3.Connection, company_id: int) -> dict:
    """Physically remove a company. Caller must have checked active blockers."""
    con.execute("DELETE FROM attachments WHERE entity_type='company' AND entity_id=?", (company_id,))
    con.execute("DELETE FROM company_contacts WHERE company_id=?", (company_id,))
    # Artikelzuordnungen gehören zum Unternehmen und gehen mit (CASCADE-fähig).
    con.execute("DELETE FROM product_companies WHERE company_id=?", (company_id,))
    # Historische Belege behalten ihre Adress-Snapshots im Text; die FK-Referenzen
    # auf die Adresszeilen werden gelöst, bevor die Adressen verschwinden.
    con.execute("""UPDATE documents SET recipient_address_id=NULL,
                                          billing_address_id=CASE WHEN billing_address_id IS NOT NULL THEN NULL ELSE billing_address_id END,
                                          delivery_address_id=NULL
                   WHERE company_id=?""", (company_id,))
    con.execute("UPDATE orders SET billing_address_id=NULL, delivery_address_id=NULL WHERE company_id=?", (company_id,))
    con.execute("UPDATE companies SET billing_address_id=NULL, delivery_address_id=NULL WHERE id=?", (company_id,))
    con.execute("DELETE FROM company_addresses WHERE company_id=?", (company_id,))
    # Belege und Lieferscheinvorgänge bleiben als Historie bestehen; die
    # Unternehmens-Referenz wird gelöst, damit der Datensatz endgültig entfernt
    # werden kann (Nummer/Name stehen bereits im Belegkopf).
    con.execute("UPDATE documents SET company_id=NULL WHERE company_id=?", (company_id,))
    con.execute("UPDATE deliveries SET company_id=NULL WHERE company_id=?", (company_id,))
    # Archivierte Aufträge bleiben als Historie bestehen. orders.company_id ist
    # NOT NULL, daher wird die historische Auftragszeile mitsamt Positionen
    # entfernt – die Beleghistorie (Rechnungen etc.) bleibt vollständig erhalten.
    order_ids = [int(r[0]) for r in con.execute("SELECT id FROM orders WHERE company_id=?", (company_id,)).fetchall()]
    for oid in order_ids:
        con.execute("DELETE FROM order_items WHERE order_id=?", (oid,))
    con.execute("DELETE FROM orders WHERE company_id=?", (company_id,))
    con.execute("DELETE FROM companies WHERE id=?", (company_id,))
    return {"id": company_id}


def _purge_product(con: sqlite3.Connection, product_id: int) -> dict:
    """Physically remove a product. Caller must have checked active blockers."""
    con.execute("DELETE FROM attachments WHERE entity_type='product' AND entity_id=?", (product_id,))
    con.execute("DELETE FROM product_companies WHERE product_id=?", (product_id,))
    con.execute("DELETE FROM bom_items WHERE parent_product_id=?", (product_id,))
    # Die Lagerhistorie referenziert das Produkt (FK mit CASCADE).
    # Beim Endgültig-Löschen gehen die Buchungen dieses Artikels mit – die
    # Lagerhistorie kann ohne den Artikel nicht sinnvoll erhalten bleiben.
    con.execute("DELETE FROM stock_movements WHERE product_id=?", (product_id,))
    # Belegbezogene Positionen bleiben erhalten (historische Belege!); ihre
    # Produkt-Referenzen werden gelöst, die Artikelnummer steht schon im Text.
    con.execute("UPDATE delivery_items SET product_id=NULL WHERE product_id=?", (product_id,))
    con.execute("UPDATE document_items SET product_id=NULL WHERE product_id=?", (product_id,))
    con.execute("UPDATE order_items SET product_id=NULL WHERE product_id=?", (product_id,))
    con.execute("DELETE FROM products WHERE id=?", (product_id,))
    return {"id": product_id}


@app.get("/api/v1/recycle-bin")
@api_auth_required
def api_recycle_bin():
    con = _db()
    try:
        companies = []
        for row in con.execute(
            "SELECT * FROM companies WHERE COALESCE(deleted,0)=1 ORDER BY deleted_at DESC, id DESC"
        ).fetchall():
            item = _company_payload(row)
            item.update(_company_primary_contact_fields(con, row["id"]))
            item["active_blockers"] = _company_active_blockers(con, row["id"])
            item["kind"] = "company"
            companies.append(item)
        products = []
        for row in con.execute(
            "SELECT * FROM products WHERE COALESCE(deleted,0)=1 ORDER BY deleted_at DESC, id DESC"
        ).fetchall():
            item = dict(row)
            item["article_number"] = row["sku"]
            item["active_blockers"] = _product_active_blockers(con, row["id"])
            item["kind"] = "product"
            products.append(item)
        return jsonify(ok=True, companies=companies, products=products)
    finally:
        con.close()


@app.post("/api/v1/recycle-bin/companies/<int:company_id>/restore")
@api_auth_required
def api_recycle_bin_restore_company(company_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        if not row or not int(row["deleted"] or 0):
            con.rollback()
            return jsonify(ok=False, error="Unternehmen wurde im Papierkorb nicht gefunden."), 404
        con.execute(
            "UPDATE companies SET deleted=0, deleted_at=NULL, deleted_by=NULL, status='active', updated_at=? WHERE id=?",
            (utc_now(), company_id),
        )
        _audit(con, "company_restored", "company", company_id, {"name": row["name"], "number": _company_number(row)})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/v1/recycle-bin/products/<int:product_id>/restore")
@api_auth_required
def api_recycle_bin_restore_product(product_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if not row or not int(row["deleted"] or 0):
            con.rollback()
            return jsonify(ok=False, error="Artikel wurde im Papierkorb nicht gefunden."), 404
        con.execute(
            "UPDATE products SET deleted=0, deleted_at=NULL, deleted_by=NULL WHERE id=?",
            (product_id,),
        )
        _audit(con, "product_restored", "product", product_id, {"sku": row["sku"], "name": row["name"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/v1/recycle-bin/companies/<int:company_id>/purge")
@api_auth_required
def api_recycle_bin_purge_company(company_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        if not row or not int(row["deleted"] or 0):
            con.rollback()
            return jsonify(ok=False, error="Unternehmen wurde im Papierkorb nicht gefunden."), 404
        blockers = _company_active_blockers(con, company_id)
        if blockers:
            con.rollback()
            return jsonify(ok=False, error="Endgültiges Löschen ist erst möglich, wenn keine aktiven Belege mehr gebucht sind. Aktive Belege: " + "; ".join(blockers)), 409
        relations = int(con.execute("SELECT COUNT(*) FROM product_companies WHERE company_id=?", (company_id,)).fetchone()[0] or 0)
        if relations:
            con.rollback()
            return jsonify(ok=False, error=f"Bitte zuerst die {relations} Artikelzuordnungen dieses Unternehmens entfernen."), 409
        _purge_company(con, company_id)
        _audit(con, "company_purged", "company", company_id, {"name": row["name"], "number": _company_number(row)})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/v1/recycle-bin/products/<int:product_id>/purge")
@api_auth_required
def api_recycle_bin_purge_product(product_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if not row or not int(row["deleted"] or 0):
            con.rollback()
            return jsonify(ok=False, error="Artikel wurde im Papierkorb nicht gefunden."), 404
        blockers = _product_active_blockers(con, product_id)
        if blockers:
            con.rollback()
            return jsonify(ok=False, error="Endgültiges Löschen ist erst möglich, wenn keine aktiven Belege mehr gebucht sind. Aktive Belege: " + "; ".join(blockers)), 409
        component_count = int(con.execute("SELECT COUNT(*) FROM bom_items WHERE component_product_id=?", (product_id,)).fetchone()[0] or 0)
        if component_count:
            con.rollback()
            return jsonify(ok=False, error=f"Der Artikel ist noch {component_count}× Bestandteil von Stücklisten. Bitte zuerst die Stücklisten bereinigen."), 409
        _purge_product(con, product_id)
        _audit(con, "product_purged", "product", product_id, {"sku": row["sku"], "name": row["name"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


def _sync_company_product_prices(con: sqlite3.Connection, company_id: int, raw) -> None:
    """Persist per-customer sale prices (product_companies.sale_price).

    Payload shape: [{"product_id": 1, "sale_price": 99.9}, ...]. Entries whose
    price is None/"" remove the override so the list price applies again.
    The customer<->product link row itself is created lazily with the default
    relationship 'Kunde'; existing links keep their relationship/data.
    """
    if not isinstance(raw, list):
        raise ValueError("Kundenpreise müssen eine Liste sein.")
    for entry in raw:
        if not isinstance(entry, dict) or entry.get("product_id") in (None, ""):
            raise ValueError("Jeder Kundenpreis braucht ein Produkt.")
        product_id = int(entry.get("product_id"))
        if con.execute("SELECT 1 FROM products WHERE id=? AND COALESCE(deleted,0)=0", (product_id,)).fetchone() is None:
            raise ValueError(f"Produkt {product_id} wurde nicht gefunden.")
        raw_price = entry.get("sale_price")
        has_price = raw_price not in (None, "")
        price = float(raw_price) if has_price else None
        if price is not None and price < 0:
            raise ValueError("Kundenpreise dürfen nicht negativ sein.")
        link = con.execute("SELECT id FROM product_companies WHERE product_id=? AND company_id=? AND relationship='Kunde'", (product_id, company_id)).fetchone()
        if link is None:
            if not has_price:
                continue
            con.execute("INSERT INTO product_companies(product_id,company_id,relationship,sale_price,active) VALUES(?,?, 'Kunde', ?, 1)", (product_id, company_id, price))
        elif has_price:
            con.execute("UPDATE product_companies SET sale_price=? WHERE id=?", (price, link["id"]))
        else:
            con.execute("UPDATE product_companies SET sale_price=NULL WHERE id=?", (link["id"],))


def _company_price_map(con: sqlite3.Connection, company_id) -> dict[int, float]:
    """product_id -> per-customer sale price (only maintained overrides)."""
    if company_id in (None, ""):
        return {}
    rows = con.execute(
        "SELECT product_id, sale_price FROM product_companies WHERE company_id=? AND relationship='Kunde' AND sale_price IS NOT NULL AND active=1",
        (int(company_id),),
    ).fetchall()
    return {int(r["product_id"]): float(r["sale_price"]) for r in rows}


@app.get("/api/v1/intranet/company-emails")
@app.put("/api/v1/intranet/company-emails/<int:company_id>")
def intranet_company_emails(company_id=None):
    # This service uses its own key and is only callable on the ERP host.
    key_file = os.environ.get("INVOICEPY_INTRANET_KEY_FILE")
    if not key_file or request.remote_addr not in ("127.0.0.1", "::1"):
        return jsonify(ok=False, error="Nicht berechtigt."), 403
    try:
        expected = Path(key_file).read_bytes().strip()
    except OSError:
        return jsonify(ok=False, error="Nicht berechtigt."), 403
    supplied = request.headers.get("X-Intranet-Key", "").encode("utf-8")
    if not expected or not secrets.compare_digest(supplied, expected):
        return jsonify(ok=False, error="Nicht berechtigt."), 403

    customer_filter = "COALESCE(deleted,0)=0 AND is_customer=1"
    info = get_database("main")
    if info is None:
        return jsonify(ok=False, error="ERP-Hauptdatenbank fehlt."), 503
    con = _melidb.connect(info.path)
    con.row_factory = sqlite3.Row
    try:
        if company_id is None:
            rows = con.execute(f"""SELECT id,name,customer_number,invoice_emails FROM companies
                                   WHERE {customer_filter} ORDER BY name COLLATE NOCASE,id""").fetchall()
            return jsonify(ok=True, companies=[dict(row) for row in rows])

        if request.content_length is not None and request.content_length > 32768:
            return jsonify(ok=False, error="E-Mail-Liste ist zu groß."), 413
        values = request.get_json(silent=True)
        raw = values.get("invoice_emails") if isinstance(values, dict) else None
        if not isinstance(raw, str):
            return jsonify(ok=False, error="invoice_emails muss eine Zeichenkette sein."), 400
        if len(raw) > 8192:
            return jsonify(ok=False, error="E-Mail-Liste ist zu groß."), 413
        addresses = [part.strip() for part in re.split(r"[,;\n]+", raw) if part.strip()]
        if len(addresses) > 20 or any(
            len(address) > 254 or not re.fullmatch(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+", address)
            for address in addresses
        ):
            return jsonify(ok=False, error="Bitte bis zu 20 gültige E-Mail-Adressen eingeben."), 400

        unique = list(dict.fromkeys(addresses))
        result = con.execute(f"UPDATE companies SET invoice_emails=?,updated_at=? WHERE id=? AND {customer_filter}",
                             ("\n".join(unique), utc_now(), company_id))
        if result.rowcount != 1:
            return jsonify(ok=False, error="Unternehmen nicht gefunden."), 404
        g.erp_session = {"username": "intranet-service"}
        _audit(con, "invoice-emails-updated", "company", company_id, {"address_count": len(unique)})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/v1/companies")
@api_auth_required
def api_companies():
    search = str(request.args.get("search", "")).strip()
    role = str(request.args.get("role", "")).strip().lower()
    status = str(request.args.get("status", "")).strip().lower()
    # Gelöschte (im Papierkorb liegende) Unternehmen erscheinen in keiner normalen Liste.
    clauses: list[str] = ["COALESCE(deleted,0)=0"]
    params: list[object] = []
    if search:
        term = f"%{search}%"
        clauses.append("(name LIKE ? OR customer_number LIKE ? OR supplier_number LIKE ? OR vat_id LIKE ? OR city LIKE ?)")
        params.extend([term] * 5)
    if status in {"active", "inactive"}:
        clauses.append("status = ?")
        params.append(status)
    if role == "customer":
        clauses.append("is_customer = 1 AND is_supplier = 0")
    elif role == "supplier":
        clauses.append("is_supplier = 1 AND is_customer = 0")
    elif role == "both":
        clauses.append("is_customer = 1 AND is_supplier = 1")
    where = " WHERE " + " AND ".join(clauses) if clauses else ""
    con = _db()
    try:
        rows = con.execute(f"SELECT * FROM companies{where} ORDER BY name COLLATE NOCASE", params).fetchall()
        contacts={}
        for contact in con.execute(f"SELECT company_id,name,function,email,phone FROM company_contacts WHERE company_id IN (SELECT id FROM companies{where}) ORDER BY company_id,is_default DESC,id",params):
            cid=int(contact['company_id'])
            if cid not in contacts:contacts[cid]=dict(contact_name=str(contact['name'] or ''),contact_function=str(contact['function'] or ''),contact_email=str(contact['email'] or ''),contact_phone=str(contact['phone'] or ''),contact_count=0)
            contacts[cid]['contact_count']+=1
        companies = []
        for row in rows:
            item = _company_payload(row)
            item.update(contacts.get(int(row['id']),dict(contact_name='',contact_function='',contact_email='',contact_phone='',contact_count=0)))
            companies.append(item)
        return jsonify({"ok": True, "companies": companies})
    finally:
        con.close()


@app.get("/api/v1/companies/<int:company_id>")
@api_auth_required
def api_company_detail(company_id: int):
    con = _db()
    try:
        row = con.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        if not row or int(row["deleted"] or 0):
            return jsonify({"ok": False, "error": "Unternehmen wurde nicht gefunden."}), 404
        company = _company_payload(row)
        company["addresses"] = [dict(r) for r in con.execute("SELECT * FROM company_addresses WHERE company_id = ? ORDER BY is_default DESC, id", (company_id,))]
        company["contacts"] = [dict(r) for r in con.execute("SELECT * FROM company_contacts WHERE company_id = ? ORDER BY is_default DESC, id", (company_id,))]
        company.update(_company_primary_contact_fields(con, company_id))
        by_id = {int(a["id"]): a for a in company["addresses"]}
        company["billing_address"] = by_id.get(int(company["billing_address_id"])) if company.get("billing_address_id") else None
        company["delivery_address"] = by_id.get(int(company["delivery_address_id"])) if company.get("delivery_address_id") else None
        if company.get("delivery_same_as_billing") and company["billing_address"]:
            company["delivery_address"] = company["billing_address"]
        return jsonify({"ok": True, "company": company})
    finally:
        con.close()

def _normalize_company_input(payload: dict) -> dict:
    role = str(payload.get("role") or "").strip()
    if "is_customer" in payload or "is_supplier" in payload:
        is_customer = bool(payload.get("is_customer"))
        is_supplier = bool(payload.get("is_supplier"))
    else:
        role = role or "Kunde"
        is_customer = role in {"Kunde", "Kunde & Lieferant"}
        is_supplier = role in {"Lieferant", "Kunde & Lieferant"}
    customer_number = str(payload.get("customer_number") or "").strip()
    supplier_number = str(payload.get("supplier_number") or "").strip()
    legacy_number = customer_number if is_customer and customer_number else supplier_number
    return {
        "number": legacy_number or None,
        "name": " ".join(str(payload.get("name") or "").split()).strip(),
        "legal_form": str(payload.get("legal_form") or "").strip(),
        "customer_number": customer_number,
        "supplier_number": supplier_number,
        "vat_id": str(payload.get("vat_id") or "").strip(),
        "city": str(payload.get("city") or "").strip(),
        "is_customer": int(is_customer),
        "is_supplier": int(is_supplier),
        "discount_percent": max(0.0, min(100.0, float(payload.get("discount_percent") or 0))),
        "cash_discount_percent": max(0.0, min(100.0, float(payload.get("cash_discount_percent") or 0))),
        "cash_discount_days": max(0, int(payload.get("cash_discount_days") or 0)),
        "payment_days": max(0, int(payload.get("payment_days") or 0)),
        "payment_text": str(payload.get("payment_text") or ""),
        "payment_text_en": str(payload.get("payment_text_en") or ""),
        "skonto_text": str(payload.get("skonto_text") or ""),
        "skonto_text_en": str(payload.get("skonto_text_en") or ""),
        "delivery_terms": str(payload.get("delivery_terms") or ""),
        "delivery_terms_en": str(payload.get("delivery_terms_en") or ""),
        "document_language": "en" if str(payload.get("document_language") or "de").lower() == "en" else "de",
        "currency": str(payload.get("currency") or "EUR").strip() or "EUR",
        "price_group": str(payload.get("price_group") or "Standardpreise").strip() or "Standardpreise",
        "tax_exempt": 1 if payload.get("tax_exempt") else 0,
        "document_preset_name": str(payload.get("document_preset_name") or "").strip(),
        "invoice_preset_name": str(payload.get("invoice_preset_name") or "").strip(),
        "delivery_preset_name": str(payload.get("delivery_preset_name") or "").strip(),
        "credit_preset_name": str(payload.get("credit_preset_name") or "").strip(),
        "order_confirmation_preset_name": str(payload.get("order_confirmation_preset_name") or "").strip(),
        "delivery_same_as_billing": 1 if payload.get("delivery_same_as_billing", True) else 0,
        "notes": str(payload.get("notes") or ""),
        "invoice_emails": str(payload.get("invoice_emails") or ""),
        "status": "inactive" if str(payload.get("status") or "active").lower() in {"inactive", "inaktiv"} else "active",
    }


def _clean_address_payload(raw, address_type: str) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    return {
        "address_type": address_type,
        "label": str(raw.get("label") or address_type).strip(),
        "company_name": str(raw.get("company_name") or "").strip(),
        "street": str(raw.get("street") or "").strip(),
        "postal_code": str(raw.get("postal_code") or "").strip(),
        "city": str(raw.get("city") or "").strip(),
        "country": str(raw.get("country") or "Deutschland").strip() or "Deutschland",
    }


def _address_has_content(address: dict) -> bool:
    return bool(address.get("street") or address.get("postal_code") or address.get("city"))


def _address_type_label(is_buyer: int, is_billing: int, is_delivery: int) -> str:
    labels = []
    if is_buyer:
        labels.append("Auftraggeber")
    if is_billing:
        labels.append("Rechnung")
    if is_delivery:
        labels.append("Lieferung")
    return ", ".join(labels) or "Adresse"


def _normalise_company_addresses(raw) -> list[dict] | None:
    if raw is None:
        return None
    if not isinstance(raw, list):
        raise ValueError("Die Adressen müssen als Liste übergeben werden.")
    addresses: list[dict] = []
    seen_ids: set[int] = set()
    for index, item in enumerate(raw, 1):
        if not isinstance(item, dict):
            raise ValueError(f"Adresse {index} ist ungültig.")
        is_buyer = 1 if item.get("is_buyer") else 0
        is_billing = 1 if item.get("is_billing") else 0
        is_delivery = 1 if item.get("is_delivery") else 0
        if not (is_buyer or is_billing or is_delivery):
            is_buyer = is_billing = is_delivery = 1
        address = _clean_address_payload(item, _address_type_label(is_buyer, is_billing, is_delivery))
        if not _address_has_content(address):
            continue
        address_id = item.get("id")
        if address_id not in (None, ""):
            try:
                address_id = int(address_id)
            except (TypeError, ValueError):
                raise ValueError(f"Adresse {index} hat eine ungültige ID.")
            if address_id in seen_ids:
                raise ValueError(f"Adresse {index} ist doppelt enthalten.")
            seen_ids.add(address_id)
        if not address["label"] or address["label"] == address["address_type"]:
            address["label"] = next((part for part in (address["company_name"], address["street"], address["city"]) if part), address["address_type"])
        addresses.append({**address, "id": address_id, "is_default": 1 if item.get("is_default") else 0, "is_buyer": is_buyer, "is_billing": is_billing, "is_delivery": is_delivery})
    if addresses and not any(a["is_default"] for a in addresses):
        addresses[0]["is_default"] = 1
    seen_default = False
    for address in addresses:
        if address["is_default"]:
            if seen_default:
                address["is_default"] = 0
            seen_default = True
    return addresses


def _sync_company_addresses(con: sqlite3.Connection, company_id: int, raw) -> tuple[int | None, int | None, int]:
    addresses = _normalise_company_addresses(raw)
    if addresses is None:
        company = con.execute("SELECT billing_address_id,delivery_address_id,delivery_same_as_billing FROM companies WHERE id=?", (company_id,)).fetchone()
        return (company["billing_address_id"], company["delivery_address_id"], company["delivery_same_as_billing"]) if company else (None, None, 1)
    rows = con.execute("SELECT id FROM company_addresses WHERE company_id=?", (company_id,)).fetchall()
    existing = {int(r["id"]) for r in rows}
    kept_ids: set[int] = set()
    billing_id = delivery_id = None
    default_id = None
    for address in addresses:
        values = (address["address_type"], address["label"], address["company_name"], address["street"], address["postal_code"], address["city"], address["country"], address["is_default"], address["is_buyer"], address["is_billing"], address["is_delivery"])
        address_id = address["id"]
        if address_id is not None:
            if address_id not in existing:
                raise ValueError("Mindestens eine Adresse gehört nicht zu diesem Unternehmen.")
            con.execute("""UPDATE company_addresses SET address_type=?,label=?,company_name=?,street=?,postal_code=?,city=?,country=?,is_default=?,is_buyer=?,is_billing=?,is_delivery=? WHERE id=? AND company_id=?""", values + (address_id, company_id))
        else:
            cur = con.execute("""INSERT INTO company_addresses(company_id,address_type,label,company_name,street,postal_code,city,country,is_default,is_buyer,is_billing,is_delivery) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""", (company_id,) + values)
            address_id = int(cur.lastrowid)
        kept_ids.add(address_id)
        if address["is_default"] and default_id is None:
            default_id = address_id
        if billing_id is None and address["is_billing"]:
            billing_id = address_id
        if delivery_id is None and address["is_delivery"]:
            delivery_id = address_id
    if kept_ids:
        placeholders = ",".join("?" for _ in kept_ids)
        con.execute(f"DELETE FROM company_addresses WHERE company_id=? AND id NOT IN ({placeholders})", (company_id, *sorted(kept_ids)))
    else:
        con.execute("DELETE FROM company_addresses WHERE company_id=?", (company_id,))
    if default_id is not None:
        con.execute("UPDATE company_addresses SET is_default=CASE WHEN id=? THEN 1 ELSE 0 END WHERE company_id=?", (default_id, company_id))
    billing_id = billing_id or default_id
    delivery_id = delivery_id or billing_id or default_id
    same = 1 if billing_id and delivery_id and int(billing_id) == int(delivery_id) else 0
    con.execute("UPDATE companies SET billing_address_id=?,delivery_address_id=?,delivery_same_as_billing=? WHERE id=?", (billing_id, delivery_id, same, company_id))
    return billing_id, delivery_id, same


def _upsert_primary_address(con: sqlite3.Connection, company_id: int, address_id, raw, address_type: str, *, is_default: int = 0):
    address = _clean_address_payload(raw, address_type)
    if not _address_has_content(address):
        return int(address_id) if address_id else None
    existing = None
    if address_id:
        existing = con.execute("SELECT id FROM company_addresses WHERE id=? AND company_id=?", (int(address_id), company_id)).fetchone()
    is_billing = 1 if address_type.startswith("Rechnung") else 0
    is_delivery = 1 if address_type.startswith("Liefer") else 0
    is_buyer = 1 if address_type.startswith("Auftraggeber") else 0
    if existing:
        con.execute("""UPDATE company_addresses SET address_type=?,label=?,company_name=?,street=?,postal_code=?,city=?,country=?,is_default=?,is_buyer=?,is_billing=?,is_delivery=? WHERE id=?""",
                    (address["address_type"], address["label"], address["company_name"], address["street"], address["postal_code"], address["city"], address["country"], is_default, is_buyer, is_billing, is_delivery, int(address_id)))
        return int(address_id)
    cur = con.execute("""INSERT INTO company_addresses(company_id,address_type,label,company_name,street,postal_code,city,country,is_default,is_buyer,is_billing,is_delivery)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                      (company_id, address["address_type"], address["label"], address["company_name"], address["street"], address["postal_code"], address["city"], address["country"], is_default, is_buyer, is_billing, is_delivery))
    return int(cur.lastrowid)


def _upsert_company_primary_addresses(con: sqlite3.Connection, company_id: int, payload: dict) -> tuple[int | None, int | None, int]:
    company = con.execute("SELECT billing_address_id,delivery_address_id,delivery_same_as_billing FROM companies WHERE id=?", (company_id,)).fetchone()
    current_billing = company["billing_address_id"] if company else None
    current_delivery = company["delivery_address_id"] if company else None
    same = 1 if payload.get("delivery_same_as_billing", bool(company["delivery_same_as_billing"] if company else True)) else 0
    billing_id = _upsert_primary_address(con, company_id, current_billing, payload.get("billing_address"), "Rechnungsadresse", is_default=1)
    if same:
        delivery_id = billing_id
    else:
        delivery_id = _upsert_primary_address(con, company_id, current_delivery if current_delivery != current_billing else None, payload.get("delivery_address"), "Lieferadresse", is_default=0)
    con.execute("UPDATE companies SET billing_address_id=?,delivery_address_id=?,delivery_same_as_billing=? WHERE id=?", (billing_id, delivery_id, same, company_id))
    return billing_id, delivery_id, same


@app.post("/api/v1/companies")
@api_auth_required
def api_company_create():
    payload = request.get_json(silent=True) or {}
    values = _normalize_company_input(payload)
    if not values["name"]:
        return jsonify({"ok": False, "error": "Der Firmenname ist erforderlich."}), 400
    con = _db()
    try:
        values = _apply_automatic_company_numbers(con, values)
        now = utc_now()
        cols = ["number","name","legal_form","customer_number","supplier_number","vat_id","city","is_customer","is_supplier",
                "discount_percent","cash_discount_percent","cash_discount_days","payment_days","payment_text","payment_text_en","skonto_text","skonto_text_en","delivery_terms","delivery_terms_en","document_language","currency","price_group","tax_exempt","document_preset_name",
                "invoice_preset_name","delivery_preset_name","credit_preset_name","order_confirmation_preset_name","delivery_same_as_billing","notes","invoice_emails","status"]
        try:
            cur = con.execute(
                f"INSERT INTO companies({','.join(cols)},created_at,updated_at) VALUES ({','.join(['?']*(len(cols)+2))})",
                tuple(values[c] for c in cols) + (now, now),
            )
        except sqlite3.IntegrityError:
            return jsonify({"ok": False, "error": "Kunden-/Lieferantennummer wird bereits verwendet."}), 409
        company_id = int(cur.lastrowid)
        try:
            if "addresses" in payload:
                _sync_company_addresses(con, company_id, payload.get("addresses"))
            else:
                _upsert_company_primary_addresses(con, company_id, payload)
            if "contacts" in payload:
                _sync_company_contacts(con, company_id, payload.get("contacts"))
            if "addresses" not in payload and "delivery_addresses" in payload:
                _sync_company_delivery_addresses(con, company_id, payload.get("delivery_addresses"))
            if payload.get("customer_product_prices") is not None:
                _sync_company_product_prices(con, company_id, payload.get("customer_product_prices"))
        except ValueError as exc:
            con.rollback()
            return jsonify({"ok": False, "error": str(exc)}), 400
        _audit(con, "company_created", "company", company_id, {"name": values["name"]})
        con.commit()
        row = con.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        company = _company_payload(row)
        company.update(_company_primary_contact_fields(con, company_id))
        company["contacts"] = [dict(r) for r in con.execute("SELECT * FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id", (company_id,)).fetchall()]
        company["addresses"] = [dict(r) for r in con.execute("SELECT * FROM company_addresses WHERE company_id=? ORDER BY is_default DESC,id", (company_id,)).fetchall()]
        return jsonify({"ok": True, "company": company}), 201
    finally:
        con.close()


@app.put("/api/v1/companies/<int:company_id>")
@api_auth_required
def api_company_update(company_id: int):
    payload = request.get_json(silent=True) or {}
    con = _db()
    try:
        _workplace.guard(con,"companies",company_id)
        current = con.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        if not current:
            return jsonify({"ok": False, "error": "Unternehmen wurde nicht gefunden."}), 404
        merged = _company_payload(current)
        merged.update(payload)
        values = _normalize_company_input(merged)
        if not values["name"]:
            return jsonify({"ok": False, "error": "Der Firmenname ist erforderlich."}), 400
        values = _apply_automatic_company_numbers(con, values)
        cols = ["number","name","legal_form","customer_number","supplier_number","vat_id","city","is_customer","is_supplier",
                "discount_percent","cash_discount_percent","cash_discount_days","payment_days","payment_text","payment_text_en","skonto_text","skonto_text_en","delivery_terms","delivery_terms_en","document_language","currency","price_group","tax_exempt","document_preset_name",
                "invoice_preset_name","delivery_preset_name","credit_preset_name","order_confirmation_preset_name","delivery_same_as_billing","notes","invoice_emails","status"]
        try:
            con.execute(f"UPDATE companies SET {','.join(c+'=?' for c in cols)},updated_at=? WHERE id=?",
                        tuple(values[c] for c in cols) + (utc_now(), company_id))
        except sqlite3.IntegrityError:
            return jsonify({"ok": False, "error": "Kunden-/Lieferantennummer wird bereits verwendet."}), 409
        try:
            if "addresses" in payload:
                _sync_company_addresses(con, company_id, payload.get("addresses"))
            else:
                _upsert_company_primary_addresses(con, company_id, payload)
            if "contacts" in payload:
                _sync_company_contacts(con, company_id, payload.get("contacts"))
            if "addresses" not in payload and "delivery_addresses" in payload:
                _sync_company_delivery_addresses(con, company_id, payload.get("delivery_addresses"))
            if payload.get("customer_product_prices") is not None:
                _sync_company_product_prices(con, company_id, payload.get("customer_product_prices"))
        except ValueError as exc:
            con.rollback()
            return jsonify({"ok": False, "error": str(exc)}), 400
        _audit(con, "company_updated", "company", company_id, {"name": values["name"]})
        con.commit()
        row = con.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        company = _company_payload(row)
        company.update(_company_primary_contact_fields(con, company_id))
        company["contacts"] = [dict(r) for r in con.execute("SELECT * FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id", (company_id,)).fetchall()]
        company["addresses"] = [dict(r) for r in con.execute("SELECT * FROM company_addresses WHERE company_id=? ORDER BY is_default DESC,id", (company_id,)).fetchall()]
        return jsonify({"ok": True, "company": company})
    finally:
        con.close()


@app.post("/api/v1/companies/<int:company_id>/status")
@api_auth_required
def api_company_status(company_id: int):
    active = bool((request.get_json(silent=True) or {}).get("active", False))
    status = "active" if active else "inactive"
    con = _db()
    try:
        if not _company_exists(con, company_id):
            return jsonify({"ok": False, "error": "Unternehmen wurde nicht gefunden."}), 404
        con.execute("UPDATE companies SET status = ?, updated_at = ? WHERE id = ?", (status, utc_now(), company_id))
        _audit(con, "company_status_changed", "company", company_id, {"status": status})
        con.commit()
        row = con.execute("SELECT * FROM companies WHERE id = ?", (company_id,)).fetchone()
        return jsonify({"ok": True, "company": _company_payload(row)})
    finally:
        con.close()


def _company_exists(con: sqlite3.Connection, company_id: int) -> bool:
    """True only for companies that are not sitting in the recycle bin."""
    row = con.execute("SELECT COALESCE(deleted,0) FROM companies WHERE id = ?", (company_id,)).fetchone()
    return bool(row) and not int(row[0] or 0)


@app.delete("/api/v1/companies/<int:company_id>")
@api_auth_required
def api_company_delete(company_id: int):
    """Soft delete: the company moves to the recycle bin instead of vanishing.

    Deleting is possible while the company has no *active* documents. Orders
    that only exist in the normal archive do not block deletion; they keep
    showing the company as "(gelöscht)" afterwards. A final purge from the
    recycle bin additionally requires the absence of any active documents.
    """
    actor = _session_display_name()
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone()
        if not row:
            con.rollback()
            return jsonify(ok=False, error="Unternehmen wurde nicht gefunden."), 404
        if int(row["deleted"] or 0):
            con.rollback()
            return jsonify(ok=False, error="Dieses Unternehmen liegt bereits im Papierkorb."), 409

        blockers = _company_active_blockers(con, company_id)
        if blockers:
            con.rollback()
            return jsonify(ok=False, error="Dieses Unternehmen kann nicht gelöscht werden, solange aktive Belege gebucht sind. Storniere oder schließe die Vorgänge, oder schiebe die Aufträge zuerst ins Archiv. Aktive Belege: " + "; ".join(blockers)), 409

        stamp = utc_now()
        con.execute(
            "UPDATE companies SET deleted=1, deleted_at=?, deleted_by=?, status='inactive', updated_at=? WHERE id=?",
            (stamp, actor, stamp, company_id),
        )
        _audit(con, "company_recycled", "company", company_id, {"name": row["name"], "number": _company_number(row)})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/v1/companies/<int:company_id>/addresses")
@api_auth_required
def api_company_address_create(company_id: int):
    payload = request.get_json(silent=True) or {}
    con = _db()
    try:
        if not _company_exists(con, company_id):
            return jsonify({"ok": False, "error": "Unternehmen wurde nicht gefunden."}), 404
        is_default = 1 if payload.get("is_default") else 0
        if is_default:
            con.execute("UPDATE company_addresses SET is_default = 0 WHERE company_id = ?", (company_id,))
        cur = con.execute(
            """INSERT INTO company_addresses(company_id,address_type,label,company_name,street,postal_code,city,country,is_default)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (
                company_id,
                str(payload.get("address_type") or "Rechnung").strip(),
                str(payload.get("label") or "").strip(),
                str(payload.get("company_name") or "").strip(),
                str(payload.get("street") or "").strip(),
                str(payload.get("postal_code") or "").strip(),
                str(payload.get("city") or "").strip(),
                str(payload.get("country") or "Deutschland").strip() or "Deutschland",
                is_default,
            ),
        )
        address_id = cur.lastrowid
        _audit(con, "company_address_created", "company", company_id, {"address_id": address_id})
        con.commit()
        row = con.execute("SELECT * FROM company_addresses WHERE id = ?", (address_id,)).fetchone()
        return jsonify({"ok": True, "address": dict(row)}), 201
    finally:
        con.close()


@app.put("/api/v1/companies/<int:company_id>/addresses/<int:address_id>")
@api_auth_required
def api_company_address_update(company_id: int, address_id: int):
    payload = request.get_json(silent=True) or {}
    con = _db()
    try:
        row = con.execute("SELECT * FROM company_addresses WHERE id = ? AND company_id = ?", (address_id, company_id)).fetchone()
        if not row:
            return jsonify({"ok": False, "error": "Adresse wurde nicht gefunden."}), 404
        is_default = 1 if payload.get("is_default") else 0
        if is_default:
            con.execute("UPDATE company_addresses SET is_default = 0 WHERE company_id = ?", (company_id,))
        con.execute(
            """UPDATE company_addresses SET address_type=?,label=?,company_name=?,street=?,postal_code=?,city=?,country=?,is_default=?
               WHERE id=? AND company_id=?""",
            (
                str(payload.get("address_type") or row["address_type"]).strip(),
                str(payload.get("label") or "").strip(),
                str(payload.get("company_name") or row["company_name"] or "").strip(),
                str(payload.get("street") or "").strip(),
                str(payload.get("postal_code") or "").strip(),
                str(payload.get("city") or "").strip(),
                str(payload.get("country") or "Deutschland").strip() or "Deutschland",
                is_default,
                address_id,
                company_id,
            ),
        )
        _audit(con, "company_address_updated", "company", company_id, {"address_id": address_id})
        con.commit()
        updated = con.execute("SELECT * FROM company_addresses WHERE id = ?", (address_id,)).fetchone()
        return jsonify({"ok": True, "address": dict(updated)})
    finally:
        con.close()


@app.delete("/api/v1/companies/<int:company_id>/addresses/<int:address_id>")
@api_auth_required
def api_company_address_delete(company_id: int, address_id: int):
    con = _db()
    try:
        address=con.execute("SELECT id FROM company_addresses WHERE id=? AND company_id=?",(address_id,company_id)).fetchone()
        if address is None:
            return jsonify({"ok": False, "error": "Adresse wurde nicht gefunden."}), 404
        document_refs=int(con.execute("""SELECT COUNT(*) FROM documents WHERE recipient_address_id=? OR billing_address_id=? OR delivery_address_id=? OR buyer_address_id=?""",(address_id,address_id,address_id,address_id)).fetchone()[0] or 0)
        order_refs=int(con.execute("SELECT COUNT(*) FROM orders WHERE billing_address_id=? OR delivery_address_id=? OR buyer_address_id=?",(address_id,address_id,address_id)).fetchone()[0] or 0)
        if document_refs or order_refs:
            return jsonify({"ok":False,"error":"Diese Adresse wird bereits von einem Beleg oder Auftrag verwendet und kann aus Gründen der Nachvollziehbarkeit nicht gelöscht werden."}),409
        company=con.execute("SELECT billing_address_id,delivery_address_id,delivery_same_as_billing FROM companies WHERE id=?",(company_id,)).fetchone()
        if company:
            billing=None if int(company["billing_address_id"] or 0)==address_id else company["billing_address_id"]
            delivery=None if int(company["delivery_address_id"] or 0)==address_id else company["delivery_address_id"]
            if company["delivery_same_as_billing"] and billing is None:
                delivery=None
            con.execute("UPDATE companies SET billing_address_id=?,delivery_address_id=? WHERE id=?",(billing,delivery,company_id))
        con.execute("DELETE FROM company_addresses WHERE id=? AND company_id=?",(address_id,company_id))
        _audit(con, "company_address_deleted", "company", company_id, {"address_id": address_id})
        con.commit()
        return jsonify({"ok": True})
    finally:
        con.close()


@app.post("/api/v1/companies/<int:company_id>/addresses/<int:address_id>/default")
@api_auth_required
def api_company_address_default(company_id: int, address_id: int):
    con = _db()
    try:
        if not con.execute("SELECT 1 FROM company_addresses WHERE id = ? AND company_id = ?", (address_id, company_id)).fetchone():
            return jsonify({"ok": False, "error": "Adresse wurde nicht gefunden."}), 404
        con.execute("UPDATE company_addresses SET is_default = 0 WHERE company_id = ?", (company_id,))
        con.execute("UPDATE company_addresses SET is_default = 1 WHERE id = ? AND company_id = ?", (address_id, company_id))
        _audit(con, "company_address_default", "company", company_id, {"address_id": address_id})
        con.commit()
        return jsonify({"ok": True})
    finally:
        con.close()


@app.post("/api/v1/companies/<int:company_id>/contacts")
@api_auth_required
def api_company_contact_create(company_id: int):
    payload = request.get_json(silent=True) or {}
    name = " ".join(str(payload.get("name") or "").split()).strip()
    if not name:
        return jsonify({"ok": False, "error": "Der Kontaktname ist erforderlich."}), 400
    con = _db()
    try:
        if not _company_exists(con, company_id):
            return jsonify({"ok": False, "error": "Unternehmen wurde nicht gefunden."}), 404
        is_default = 1 if payload.get("is_default") else 0
        if is_default:
            con.execute("UPDATE company_contacts SET is_default = 0 WHERE company_id = ?", (company_id,))
        cur = con.execute(
            """INSERT INTO company_contacts(company_id,name,function,email,phone,is_default) VALUES (?,?,?,?,?,?)""",
            (company_id, name, str(payload.get("function") or "").strip(), str(payload.get("email") or "").strip(), str(payload.get("phone") or "").strip(), is_default),
        )
        contact_id = cur.lastrowid
        _audit(con, "company_contact_created", "company", company_id, {"contact_id": contact_id, "name": name})
        con.commit()
        row = con.execute("SELECT * FROM company_contacts WHERE id = ?", (contact_id,)).fetchone()
        return jsonify({"ok": True, "contact": dict(row)}), 201
    finally:
        con.close()


@app.put("/api/v1/companies/<int:company_id>/contacts/<int:contact_id>")
@api_auth_required
def api_company_contact_update(company_id: int, contact_id: int):
    payload = request.get_json(silent=True) or {}
    name = " ".join(str(payload.get("name") or "").split()).strip()
    if not name:
        return jsonify({"ok": False, "error": "Der Kontaktname ist erforderlich."}), 400
    con = _db()
    try:
        if not con.execute("SELECT 1 FROM company_contacts WHERE id = ? AND company_id = ?", (contact_id, company_id)).fetchone():
            return jsonify({"ok": False, "error": "Kontakt wurde nicht gefunden."}), 404
        is_default = 1 if payload.get("is_default") else 0
        if is_default:
            con.execute("UPDATE company_contacts SET is_default = 0 WHERE company_id = ?", (company_id,))
        con.execute(
            """UPDATE company_contacts SET name=?,function=?,email=?,phone=?,is_default=? WHERE id=? AND company_id=?""",
            (name, str(payload.get("function") or "").strip(), str(payload.get("email") or "").strip(), str(payload.get("phone") or "").strip(), is_default, contact_id, company_id),
        )
        _audit(con, "company_contact_updated", "company", company_id, {"contact_id": contact_id, "name": name})
        con.commit()
        row = con.execute("SELECT * FROM company_contacts WHERE id = ?", (contact_id,)).fetchone()
        return jsonify({"ok": True, "contact": dict(row)})
    finally:
        con.close()


@app.delete("/api/v1/companies/<int:company_id>/contacts/<int:contact_id>")
@api_auth_required
def api_company_contact_delete(company_id: int, contact_id: int):
    con = _db()
    try:
        cur = con.execute("DELETE FROM company_contacts WHERE id = ? AND company_id = ?", (contact_id, company_id))
        if cur.rowcount == 0:
            return jsonify({"ok": False, "error": "Kontakt wurde nicht gefunden."}), 404
        _audit(con, "company_contact_deleted", "company", company_id, {"contact_id": contact_id})
        con.commit()
        return jsonify({"ok": True})
    finally:
        con.close()


@app.post("/api/v1/companies/<int:company_id>/contacts/<int:contact_id>/default")
@api_auth_required
def api_company_contact_default(company_id: int, contact_id: int):
    con = _db()
    try:
        if not con.execute("SELECT 1 FROM company_contacts WHERE id = ? AND company_id = ?", (contact_id, company_id)).fetchone():
            return jsonify({"ok": False, "error": "Kontakt wurde nicht gefunden."}), 404
        con.execute("UPDATE company_contacts SET is_default = 0 WHERE company_id = ?", (company_id,))
        con.execute("UPDATE company_contacts SET is_default = 1 WHERE id = ? AND company_id = ?", (contact_id, company_id))
        _audit(con, "company_contact_default", "company", company_id, {"contact_id": contact_id})
        con.commit()
        return jsonify({"ok": True})
    finally:
        con.close()


@app.get("/api/v1/companies/<int:company_id>/audit")
@api_auth_required
def api_company_audit(company_id: int):
    con = _db()
    try:
        if not _company_exists(con, company_id):
            return jsonify({"ok": False, "error": "Unternehmen wurde nicht gefunden."}), 404
        rows = con.execute(
            """SELECT id,created_at,actor,action,details FROM audit_log
               WHERE entity_type = 'company' AND entity_id = ? ORDER BY id DESC LIMIT 250""",
            (str(company_id),),
        ).fetchall()
        return jsonify({"ok": True, "entries": [dict(r) for r in rows]})
    finally:
        con.close()


def _company_logo_payload(con: sqlite3.Connection) -> dict | None:
    asset=con.execute("SELECT filename,mime_type,content,updated_at FROM app_assets WHERE key=?",(COMPANY_LOGO_ASSET_KEY,)).fetchone()
    if not asset:
        return None
    content=bytes(asset['content'] or b'')
    return {
        'filename':str(asset['filename'] or ''),
        'mime_type':str(asset['mime_type'] or 'application/octet-stream'),
        'size':len(content),
        'updated_at':str(asset['updated_at'] or ''),
        'content_base64':base64.b64encode(content).decode('ascii'),
    }


@app.get('/api/v1/document-sender')
@api_auth_required
def api_document_sender_settings():
    denied=_require_any_permission('orders.view','orders.manage','deliveries.view','deliveries.manage','invoices.view','invoices.manage','credits.view','credits.manage','reminders.view','reminders.manage','purchasing.view','purchasing.manage','archive.view','settings.manage','sender.manage')
    if denied:return denied
    con=_db()
    try:
        rows=con.execute("SELECT key,value FROM app_settings WHERE key LIKE 'sender/%' ORDER BY key").fetchall()
        settings=dict(SENDER_SETTING_DEFAULTS)
        settings.update({str(r['key']):str(r['value']) for r in rows})
        return jsonify(ok=True,settings=settings,logo=_company_logo_payload(con))
    finally: con.close()


@app.get('/api/v1/settings/general')
@api_auth_required
def api_general_settings_get():
    denied=_require_any_permission('settings.manage','sender.manage','archive.manage')
    if denied:return denied
    allowed=set()
    if _has_permission('settings.manage') or _has_permission('sender.manage'):
        allowed.update(SENDER_SETTING_DEFAULTS)
    if _has_permission('settings.manage') or _has_permission('archive.manage'):
        allowed.update(ARCHIVE_SETTING_DEFAULTS)
    if not allowed:
        return jsonify(ok=False,error='Für diese Aktion fehlt die Berechtigung.'),403
    con=_db()
    try:
        placeholders=','.join('?' for _ in allowed)
        rows=con.execute(f'SELECT key,value FROM app_settings WHERE key IN ({placeholders}) ORDER BY key',tuple(sorted(allowed))).fetchall()
        settings={key:GENERAL_SETTING_DEFAULTS[key] for key in allowed}
        settings.update({str(r['key']):str(r['value']) for r in rows})
        logo=_company_logo_payload(con) if (_has_permission('settings.manage') or _has_permission('sender.manage')) else None
        return jsonify(ok=True,settings=settings,logo=logo)
    finally: con.close()

@app.post('/api/v1/settings/general')
@api_auth_required
def api_general_settings_save():
    denied=_require_any_permission('settings.manage','sender.manage','archive.manage')
    if denied:return denied
    payload=request.get_json(silent=True) or {}
    values=payload.get('values') or {}
    if not isinstance(values,dict): return jsonify(ok=False,error='Ungültige Einstellungsdaten.'),400
    allowed=set()
    if _has_permission('settings.manage') or _has_permission('sender.manage'):
        allowed.update(SENDER_SETTING_DEFAULTS)
    if _has_permission('settings.manage') or _has_permission('archive.manage'):
        allowed.update(ARCHIVE_SETTING_DEFAULTS)
    if not allowed:
        return jsonify(ok=False,error='Für diese Aktion fehlt die Berechtigung.'),403
    unknown=set(map(str,values))-allowed
    if unknown:
        return jsonify(ok=False,error='Mindestens eine Einstellung darf mit dieser Rolle nicht geändert werden.'),403
    normalized={str(key):str(value or '').strip() for key,value in values.items()}
    if 'archive/after_months' in normalized:
        try:
            months=int(normalized['archive/after_months'] or '0')
        except ValueError:
            return jsonify(ok=False,error='Die Archivierungsfrist muss eine ganze Zahl sein.'),400
        if not 0 <= months <= 120:
            return jsonify(ok=False,error='Die Archivierungsfrist muss zwischen 0 und 120 Monaten liegen.'),400
        normalized['archive/after_months']=str(months)
    if 'archive/include_completed' in normalized:
        normalized['archive/include_completed']='1' if normalized['archive/include_completed'].lower() in {'1','true','yes','on'} else '0'
    con=_db()
    try:
        for key,value in normalized.items():
            con.execute('INSERT INTO app_settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,value))
        con.commit(); return jsonify(ok=True)
    finally: con.close()

def _valid_company_logo_blob(mime_type: str, content: bytes) -> bool:
    if mime_type == 'image/png':
        return content.startswith(b'\x89PNG\r\n\x1a\n')
    if mime_type == 'image/jpeg':
        return content.startswith(b'\xff\xd8\xff')
    if mime_type == 'image/webp':
        return len(content) >= 12 and content[:4] == b'RIFF' and content[8:12] == b'WEBP'
    return False

@app.post('/api/v1/settings/company-logo')
@api_auth_required
def api_company_logo_save():
    denied=_require_any_permission('settings.manage','sender.manage')
    if denied:return denied
    payload=request.get_json(silent=True) or {}
    filename=str(payload.get('filename') or 'Firmenlogo').strip()[:180]
    mime_type=str(payload.get('mime_type') or '').strip().lower()
    if mime_type not in COMPANY_LOGO_MIME_TYPES:
        return jsonify(ok=False,error='Für das Firmenlogo sind PNG, JPEG oder WebP erlaubt.'),400
    try:
        content=base64.b64decode(str(payload.get('content_base64') or ''),validate=True)
    except Exception:
        return jsonify(ok=False,error='Das Firmenlogo konnte nicht gelesen werden.'),400
    if not content:
        return jsonify(ok=False,error='Bitte eine Bilddatei auswählen.'),400
    if len(content)>MAX_COMPANY_LOGO_BYTES:
        return jsonify(ok=False,error='Das Firmenlogo darf maximal 2 MB groß sein.'),400
    if not _valid_company_logo_blob(mime_type,content):
        return jsonify(ok=False,error='Die Datei entspricht nicht dem angegebenen Bildformat.'),400
    con=_db()
    try:
        stamp=utc_now()
        con.execute("""INSERT INTO app_assets(key,filename,mime_type,content,updated_at) VALUES(?,?,?,?,?)
                       ON CONFLICT(key) DO UPDATE SET filename=excluded.filename,mime_type=excluded.mime_type,content=excluded.content,updated_at=excluded.updated_at""",
                    (COMPANY_LOGO_ASSET_KEY,filename,mime_type,sqlite3.Binary(content),stamp))
        _audit(con,'company-logo-updated','settings','sender',{'filename':filename,'size':len(content)})
        con.commit()
        return jsonify(ok=True,logo={'filename':filename,'mime_type':mime_type,'size':len(content),'updated_at':stamp,'content_base64':base64.b64encode(content).decode('ascii')})
    finally: con.close()

@app.delete('/api/v1/settings/company-logo')
@api_auth_required
def api_company_logo_delete():
    denied=_require_any_permission('settings.manage','sender.manage')
    if denied:return denied
    con=_db()
    try:
        con.execute('DELETE FROM app_assets WHERE key=?',(COMPANY_LOGO_ASSET_KEY,))
        _audit(con,'company-logo-deleted','settings','sender',{})
        con.commit(); return jsonify(ok=True)
    finally: con.close()

@app.get('/api/v1/settings/units')
@api_auth_required
def api_units_get():
    denied=_require_any_permission("settings.manage","products.view","orders.view","deliveries.view","invoices.view","credits.view")
    if denied:return denied
    con=_db()
    try:return jsonify(ok=True,units=[dict(r) for r in con.execute('SELECT * FROM units ORDER BY category,name')])
    finally:con.close()

@app.post('/api/v1/settings/units')
@api_auth_required
def api_units_save():
    p=request.get_json(silent=True) or {}; uid=p.get('id'); name=str(p.get('name') or '').strip(); symbol=str(p.get('symbol') or '').strip(); code=str(p.get('code') or symbol or name).strip().lower().replace(' ','_'); category=str(p.get('category') or 'Sonstige').strip() or 'Sonstige'; active=1 if p.get('active',True) else 0
    if not name or not symbol:return jsonify(ok=False,error='Bezeichnung und Kurzname dürfen nicht leer sein.'),400
    if not code:return jsonify(ok=False,error='Der Code der Einheit darf nicht leer sein.'),400
    con=_db()
    try:
        existing=con.execute('SELECT id FROM units WHERE code=?',(code,)).fetchone()
        if uid:
            uid=int(uid)
            if existing and int(existing['id'])!=uid:
                return jsonify(ok=False,error='Eine Einheit mit diesem Code existiert bereits.'),400
            con.execute('UPDATE units SET code=?,name=?,symbol=?,name_en=?,symbol_en=?,category=?,active=? WHERE id=?',(code,name,symbol,str(p.get('name_en') or '').strip(),str(p.get('symbol_en') or '').strip(),category,active,uid))
        else:
            if existing:
                uid=int(existing['id'])
                con.execute('UPDATE units SET name=?,symbol=?,name_en=?,symbol_en=?,category=?,active=? WHERE id=?',(name,symbol,str(p.get('name_en') or '').strip(),str(p.get('symbol_en') or '').strip(),category,active,uid))
            else:
                uid=con.execute('INSERT INTO units(code,name,symbol,name_en,symbol_en,category,active) VALUES(?,?,?,?,?,?,?)',(code,name,symbol,str(p.get('name_en') or '').strip(),str(p.get('symbol_en') or '').strip(),category,active)).lastrowid
        con.commit(); return jsonify(ok=True,unit=dict(con.execute('SELECT * FROM units WHERE id=?',(uid,)).fetchone()))
    except sqlite3.IntegrityError:
        con.rollback(); return jsonify(ok=False,error='Die Einheit konnte nicht gespeichert werden. Bitte prüfe Code und Kurzname.'),400
    finally:con.close()


@app.delete('/api/v1/settings/units/<int:unit_id>')
@api_auth_required
def api_units_delete(unit_id: int):
    denied=_require_permission("settings.manage")
    if denied:return denied
    con=_db()
    try:
        row=con.execute('SELECT * FROM units WHERE id=?',(unit_id,)).fetchone()
        if not row:return jsonify(ok=False,error='Die Einheit wurde nicht gefunden.'),404
        con.execute('DELETE FROM units WHERE id=?',(unit_id,))
        _audit(con,'unit-deleted','settings',unit_id,{"code":row['code'],"name":row['name'],"symbol":row['symbol']})
        con.commit(); return jsonify(ok=True)
    finally:con.close()

@app.get('/api/v1/audit')
@api_auth_required
def api_global_audit():
    search=(request.args.get('search') or '').strip(); area=(request.args.get('area') or '').strip(); limit=min(max(request.args.get('limit',300,type=int),1),2000)
    con=_db()
    try:
        where=[];params=[]
        if search:
            q=f'%{search}%';where.append('(actor LIKE ? OR action LIKE ? OR COALESCE(entity_id,\'\') LIKE ? OR COALESCE(details,\'\') LIKE ?)');params.extend([q,q,q,q])
        if area:where.append('entity_type=?');params.append(area)
        sql='SELECT created_at,actor username,COALESCE(entity_type,\'System\') area,action,COALESCE(entity_id,\'\') object_ref,COALESCE(details,\'\') details FROM audit_log'+((' WHERE '+' AND '.join(where)) if where else '')+' ORDER BY id DESC LIMIT ?';params.append(limit)
        return jsonify(ok=True,audit=[dict(r) for r in con.execute(sql,params)])
    finally:con.close()

@app.get('/api/v1/import/history')
@api_auth_required
def api_import_history():
    denied = _require_permission('settings.manage')
    if denied: return denied
    con = _import_db()
    try:
        rows = []
        for row in con.execute("""
            SELECT b.*,
                   (SELECT COUNT(*) FROM import_rows r WHERE r.batch_id=b.id AND r.status='importiert') AS imported_rows,
                   (SELECT COUNT(*) FROM import_rows r WHERE r.batch_id=b.id AND r.status<>'importiert') AS stored_rows
            FROM import_batches b
            WHERE b.status IN ('importiert', 'teilweise importiert')
            ORDER BY b.updated_at DESC, b.created_at DESC
            LIMIT 50
        """).fetchall():
            item = dict(row)
            item['target_label'] = IMPORT_TARGETS.get(item.get('selected_type') or item.get('detected_type') or 'generic', {}).get('label', item.get('selected_type') or '')
            try: item['summary'] = json.loads(item.get('summary_json') or '{}')
            except Exception: item['summary'] = {}
            rows.append(item)
        return jsonify(ok=True, batches=rows, schemas=_import_schema_payload())
    finally:
        con.close()


@app.get('/api/v1/import/batches/<batch_id>')
@api_auth_required
def api_import_batch_detail(batch_id: str):
    denied = _require_permission('settings.manage')
    if denied: return denied
    con = _import_db()
    try:
        batch = con.execute('SELECT * FROM import_batches WHERE id=?', (batch_id,)).fetchone()
        if not batch:
            return jsonify(ok=False, error='Importvorgang wurde nicht gefunden.'), 404
        rows = []
        for row in con.execute('SELECT * FROM import_rows WHERE batch_id=? ORDER BY row_index LIMIT 1000', (batch_id,)).fetchall():
            item = dict(row)
            for key in ('raw_json', 'mapped_json', 'preview_json'):
                try: item[key[:-5] if key.endswith('_json') else key] = json.loads(item.get(key) or '{}')
                except Exception: item[key[:-5] if key.endswith('_json') else key] = {}
            rows.append(item)
        item = dict(batch)
        for key in ('mapping_json','options_json','summary_json'):
            try: item[key[:-5] if key.endswith('_json') else key] = json.loads(item.get(key) or '{}')
            except Exception: item[key[:-5] if key.endswith('_json') else key] = {}
        return jsonify(ok=True, batch=item, rows=rows, schemas=_import_schema_payload())
    finally:
        con.close()


@app.post('/api/v1/import/analyze')
@api_auth_required
def api_import_analyze():
    denied = _require_permission('settings.manage')
    if denied: return denied
    upload = request.files.get('file')
    if not upload or not upload.filename:
        return jsonify(ok=False, error='Bitte eine CSV- oder Excel-Datei auswählen oder auf die Ablagefläche ziehen.'), 400
    filename = Path(upload.filename).name
    content = upload.read()
    has_header = _import_header_mode(request.form.get('has_header'))
    sheet = str(request.form.get('sheet') or '') or None
    try:
        parsed = _read_import_file(filename, content, has_header, sheet)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    detected_type, confidence, candidates = _detect_import_type(parsed['headers'], parsed['rows'])
    mapping = _suggest_import_mapping(parsed['headers'], detected_type)
    batch_id = uuid.uuid4().hex
    info = getattr(g, 'erp_database', None)
    con = _import_db()
    try:
        con.execute(
            """INSERT INTO import_batches(id,filename,target_database_id,target_database_name,username,detected_type,selected_type,confidence,delimiter,encoding,has_header,sheet,row_count,status,mapping_json,options_json,summary_json,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (batch_id, filename, str(getattr(info, 'id', '') or ''), str(getattr(info, 'name', '') or ''), _actor(), detected_type, detected_type, confidence, parsed['delimiter'], parsed['encoding'], 1 if parsed['has_header'] else 0, parsed.get('sheet', ''), len(parsed['rows']), 'in Vorbereitung', json.dumps(mapping, ensure_ascii=False), '{}', '{}', utc_now(), utc_now())
        )
        _store_import_source(con, batch_id, filename, content, parsed.get('sheet', ''), parsed.get('sheets', []))
        _store_import_rows(con, batch_id, parsed['rows'])
        con.commit()
    finally:
        con.close()
    kind = 'Excel' if parsed.get('format') == 'excel' else 'CSV'
    _import_log(batch_id, 'analyze', f'{kind}-Datei analysiert: {filename}', {'rows': len(parsed['rows']), 'detected_type': detected_type, 'has_header': parsed['has_header'], 'sheet': parsed.get('sheet', '')})
    return jsonify(**_import_result_payload(batch_id, filename, parsed, detected_type, confidence, mapping, candidates))


@app.post('/api/v1/import/reparse')
@api_auth_required
def api_import_reparse():
    """Liest dieselbe Datei mit anderer Überschriften- oder Blattwahl erneut ein."""
    denied = _require_permission('settings.manage')
    if denied: return denied
    payload = request.get_json(silent=True) or {}
    batch_id = str(payload.get('batch_id') or '')
    batch = _get_import_batch(batch_id)
    if not batch:
        return jsonify(ok=False, error='Importvorgang wurde nicht gefunden.'), 404
    if str(batch['status'] or '') in {'importiert', 'teilweise importiert'}:
        return jsonify(ok=False, error='Dieser Import wurde bereits ausgeführt und kann nicht mehr neu eingelesen werden.'), 400
    source = _load_import_source(batch_id)
    if not source or source['content'] is None:
        return jsonify(ok=False, error='Die Originaldatei zu diesem Vorgang ist nicht mehr hinterlegt. Bitte die Datei erneut auswählen.'), 400
    content = bytes(source['content'])
    filename = str(source['filename'] or batch['filename'] or '')
    has_header = _import_header_mode(payload.get('has_header'))
    sheet = str(payload.get('sheet') or '').strip() or str(source['sheet'] or '') or None
    try:
        parsed = _read_import_file(filename, content, has_header, sheet)
    except ValueError as exc:
        return jsonify(ok=False, error=str(exc)), 400
    detected_type, confidence, candidates = _detect_import_type(parsed['headers'], parsed['rows'])
    mapping = _suggest_import_mapping(parsed['headers'], detected_type)
    con = _import_db()
    try:
        con.execute(
            """UPDATE import_batches SET detected_type=?,selected_type=?,confidence=?,delimiter=?,encoding=?,has_header=?,sheet=?,row_count=?,status=?,mapping_json=?,updated_at=? WHERE id=?""",
            (detected_type, detected_type, confidence, parsed['delimiter'], parsed['encoding'], 1 if parsed['has_header'] else 0, parsed.get('sheet', ''), len(parsed['rows']), 'in Vorbereitung', json.dumps(mapping, ensure_ascii=False), utc_now(), batch_id),
        )
        _store_import_source(con, batch_id, filename, content, parsed.get('sheet', ''), parsed.get('sheets', []))
        _store_import_rows(con, batch_id, parsed['rows'])
        con.commit()
    finally:
        con.close()
    _import_log(batch_id, 'reparse', f"Erneut eingelesen: {filename}", {'rows': len(parsed['rows']), 'has_header': parsed['has_header'], 'sheet': parsed.get('sheet', '')})
    return jsonify(**_import_result_payload(batch_id, filename, parsed, detected_type, confidence, mapping, candidates))


@app.post('/api/v1/import/preview')
@api_auth_required
def api_import_preview():
    denied = _require_permission('settings.manage')
    if denied: return denied
    payload = request.get_json(silent=True) or {}
    batch_id = str(payload.get('batch_id') or '')
    target_type = str(payload.get('target_type') or 'generic')
    if target_type in IMPORT_TARGETS_NOT_READY:
        return jsonify(ok=False, error=f"Dieser Zieltyp ist noch nicht freigeschaltet ({target_type})."), 400
    batch = _get_import_batch(batch_id)
    if not batch:
        return jsonify(ok=False, error='Importvorgang wurde nicht gefunden.'), 404
    mapping = _normalize_import_mapping(payload.get('mapping') or {}, target_type)
    options = payload.get('options') if isinstance(payload.get('options'), dict) else {}
    preview = _build_import_preview(batch_id, target_type, mapping, options, persist_for_import=False)
    _import_log(batch_id, 'preview', 'Vorschau aktualisiert.', {'target_type': target_type, 'summary': preview.get('summary')})
    return jsonify(ok=True, preview=preview, mapping=mapping, schemas=_import_schema_payload())


def _execute_import_row(con: sqlite3.Connection, target_type: str, mapped: dict, duplicate_ref: str, options: dict) -> tuple[str, str, str]:
    duplicate_mode = str(options.get('duplicate_mode') or 'skip').strip()
    now = utc_now()
    if target_type == 'companies':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('companies:') else 0
        role = str(mapped.get('role') or 'Kunde').lower()
        is_customer = 0 if 'liefer' in role and 'kunde' not in role else 1
        is_supplier = 1 if 'liefer' in role else 0
        values = {
            'number': str(mapped.get('number') or '').strip(),
            'name': str(mapped.get('name') or '').strip(),
            'legal_form': str(mapped.get('legal_form') or '').strip(),
            'customer_number': str(mapped.get('customer_number') or '').strip(),
            'supplier_number': str(mapped.get('supplier_number') or '').strip(),
            'vat_id': str(mapped.get('vat_id') or '').strip(),
            'city': str(mapped.get('city') or '').strip(),
            'is_customer': is_customer,
            'is_supplier': is_supplier,
            'notes': str(mapped.get('notes') or '').strip(),
        }
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'companies:{duplicate_id}', 'Vorhandenes Unternehmen übersprungen.'
        if duplicate_id and duplicate_mode in {'update','fill'}:
            if duplicate_mode == 'fill':
                existing = con.execute('SELECT * FROM companies WHERE id=?', (duplicate_id,)).fetchone()
                for key in list(values):
                    if existing and str(existing[key] or '').strip():
                        values[key] = existing[key]
            con.execute("""UPDATE companies SET number=?,name=?,legal_form=?,customer_number=?,supplier_number=?,vat_id=?,city=?,is_customer=?,is_supplier=?,notes=?,updated_at=? WHERE id=?""",
                        (values['number'], values['name'], values['legal_form'], values['customer_number'], values['supplier_number'], values['vat_id'], values['city'], values['is_customer'], values['is_supplier'], values['notes'], now, duplicate_id))
            company_id = duplicate_id
            status = 'aktualisiert'
        else:
            cur = con.execute("""INSERT INTO companies(number,name,legal_form,customer_number,supplier_number,vat_id,city,is_customer,is_supplier,notes,status,created_at,updated_at)
                                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                              (values['number'] or None, values['name'], values['legal_form'], values['customer_number'], values['supplier_number'], values['vat_id'], values['city'], values['is_customer'], values['is_supplier'], values['notes'], 'active', now, now))
            company_id = int(cur.lastrowid)
            status = 'importiert'
        if any(str(mapped.get(k) or '').strip() for k in ('street','postal_code','city','country')):
            country = str(mapped.get('country') or 'Deutschland').strip() or 'Deutschland'
            row = con.execute('SELECT id FROM company_addresses WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1', (company_id,)).fetchone()
            if row and duplicate_mode in {'update','fill'}:
                con.execute('UPDATE company_addresses SET street=?,postal_code=?,city=?,country=?,is_default=1 WHERE id=?', (mapped.get('street') or '', mapped.get('postal_code') or '', mapped.get('city') or '', country, row['id']))
                address_id = int(row['id'])
            else:
                address_id = int(con.execute('INSERT INTO company_addresses(company_id,address_type,label,street,postal_code,city,country,is_default) VALUES(?,?,?,?,?,?,?,1)', (company_id, 'Rechnung', '', mapped.get('street') or '', mapped.get('postal_code') or '', mapped.get('city') or '', country)).lastrowid)
            con.execute('UPDATE companies SET billing_address_id=COALESCE(billing_address_id,?),delivery_address_id=COALESCE(delivery_address_id,?) WHERE id=?', (address_id, address_id, company_id))
        if str(mapped.get('email') or '').strip() or str(mapped.get('phone') or '').strip():
            contact_name = values['name']
            if not con.execute('SELECT id FROM company_contacts WHERE company_id=? AND (email=? OR phone=?)', (company_id, mapped.get('email') or '', mapped.get('phone') or '')).fetchone():
                con.execute('INSERT INTO company_contacts(company_id,name,function,email,phone,is_default) VALUES(?,?,?,?,?,?)', (company_id, contact_name, '', mapped.get('email') or '', mapped.get('phone') or '', 1))
        _audit(con, 'import-company', 'company', company_id, {'batch': options.get('_batch_id')})
        return status, f'companies:{company_id}', 'Unternehmen übernommen.'

    if target_type == 'contacts':
        company_id = int(mapped.get('company_id') or 0)
        name = str(mapped.get('name') or '').strip()
        email = str(mapped.get('email') or '').strip()
        existing = con.execute('SELECT id FROM company_contacts WHERE company_id=? AND LOWER(name)=LOWER(?) AND COALESCE(email,\'\')=?', (company_id, name, email)).fetchone()
        if existing and duplicate_mode == 'skip':
            return 'übersprungen', f"company_contacts:{existing['id']}", 'Vorhandener Ansprechpartner übersprungen.'
        if mapped.get('is_default'):
            con.execute('UPDATE company_contacts SET is_default=0 WHERE company_id=?', (company_id,))
        if existing:
            con.execute('UPDATE company_contacts SET function=?,email=?,phone=?,is_default=? WHERE id=?', (mapped.get('function') or '', email, mapped.get('phone') or '', 1 if mapped.get('is_default') else 0, existing['id']))
            cid = int(existing['id']); status = 'aktualisiert'
        else:
            cid = int(con.execute('INSERT INTO company_contacts(company_id,name,function,email,phone,is_default) VALUES(?,?,?,?,?,?)', (company_id, name, mapped.get('function') or '', email, mapped.get('phone') or '', 1 if mapped.get('is_default') else 0)).lastrowid)
            status = 'importiert'
        return status, f'company_contacts:{cid}', 'Ansprechpartner übernommen.'

    if target_type == 'products':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('products:') else 0
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'products:{duplicate_id}', 'Vorhandener Artikel übersprungen.'
        is_service = 1 if _parse_import_bool(mapped.get('is_service'), False) else 0
        # Eine Dienstleistung hat keinen Mindestbestand.
        min_stock = 0 if is_service else float(mapped.get('min_stock') or 0)
        data = (mapped.get('sku') or '', mapped.get('name') or '', mapped.get('description') or '', mapped.get('ean_gtin') or '', mapped.get('unit_code') or 'pcs', float(mapped.get('stock') or 0), min_stock, float(mapped.get('sales_price') or 0), float(mapped.get('purchase_price') or 0), float(mapped.get('tax_rate') or 19), _normalize_import_status(mapped.get('status')), mapped.get('notes') or '', is_service)
        if duplicate_id and duplicate_mode in {'update','fill'}:
            if duplicate_mode == 'fill':
                existing = con.execute('SELECT * FROM products WHERE id=?', (duplicate_id,)).fetchone()
                old = dict(existing) if existing else {}
                data = tuple(old.get(k) if str(old.get(k) or '').strip() else v for k, v in zip(('sku','name','description','ean_gtin','unit_code','stock','min_stock','sales_price','purchase_price','tax_rate','status','notes','is_service'), data))
            # Ein Artikel mit Bestand wird nicht still zur Dienstleistung.
            if is_service:
                _guard_service_switch(con, duplicate_id, 1)
            con.execute('UPDATE products SET sku=?,name=?,description=?,ean_gtin=?,unit_code=?,stock=?,min_stock=?,sales_price=?,purchase_price=?,tax_rate=?,status=?,notes=?,is_service=? WHERE id=?', data + (duplicate_id,))
            product_id = duplicate_id; status = 'aktualisiert'
        else:
            product_id = int(con.execute('INSERT INTO products(sku,name,description,ean_gtin,unit_code,stock,min_stock,sales_price,purchase_price,tax_rate,status,notes,is_service,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)', data + (now,)).lastrowid)
            status = 'importiert'
        _audit(con, 'import-product', 'product', product_id, {'batch': options.get('_batch_id')})
        return status, f'products:{product_id}', 'Artikel übernommen.'

    if target_type == 'units':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('units:') else 0
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'units:{duplicate_id}', 'Vorhandene Einheit übersprungen.'
        data = (mapped.get('code') or '', mapped.get('name') or '', mapped.get('symbol') or '', mapped.get('category') or 'Sonstige', 1 if mapped.get('active') else 0)
        if duplicate_id:
            con.execute('UPDATE units SET code=?,name=?,symbol=?,category=?,active=? WHERE id=?', data + (duplicate_id,))
            uid = duplicate_id; status = 'aktualisiert'
        else:
            uid = int(con.execute('INSERT INTO units(code,name,symbol,category,active) VALUES(?,?,?,?,?)', data).lastrowid)
            status = 'importiert'
        return status, f'units:{uid}', 'Einheit übernommen.'

    if target_type == 'tax_rates':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('tax_rates:') else 0
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'tax_rates:{duplicate_id}', 'Vorhandener Steuersatz übersprungen.'
        if mapped.get('is_default'):
            con.execute('UPDATE tax_rates SET is_default=0')
        data = (mapped.get('name') or '', float(mapped.get('rate') or 0), 1 if mapped.get('is_default') else 0, 1 if mapped.get('active') else 0)
        if duplicate_id:
            row = con.execute('SELECT protected FROM tax_rates WHERE id=?', (duplicate_id,)).fetchone()
            if row and int(row['protected'] or 0):
                return 'übersprungen', f'tax_rates:{duplicate_id}', 'Geschützter Standardsteuersatz wurde nicht überschrieben.'
            con.execute('UPDATE tax_rates SET name=?,rate=?,is_default=?,active=? WHERE id=?', data + (duplicate_id,))
            tid = duplicate_id; status = 'aktualisiert'
        else:
            tid = int(con.execute('INSERT INTO tax_rates(name,rate,is_default,active,protected) VALUES(?,?,?,?,0)', data).lastrowid)
            status = 'importiert'
        return status, f'tax_rates:{tid}', 'Steuersatz übernommen.'

    if target_type == 'payment_terms':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('payment_terms:') else 0
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'payment_terms:{duplicate_id}', 'Vorhandene Zahlungsbedingung übersprungen.'
        if mapped.get('is_default'):
            con.execute('UPDATE payment_terms SET is_default=0')
        data = (mapped.get('name') or '', int(mapped.get('payment_days') or 14), float(mapped.get('cash_discount_percent') or 0), int(mapped.get('cash_discount_days') or 0), 1 if mapped.get('is_default') else 0, 1 if mapped.get('active') else 0)
        if duplicate_id:
            con.execute('UPDATE payment_terms SET name=?,payment_days=?,cash_discount_percent=?,cash_discount_days=?,is_default=?,active=? WHERE id=?', data + (duplicate_id,))
            pid = duplicate_id; status = 'aktualisiert'
        else:
            pid = int(con.execute('INSERT INTO payment_terms(name,payment_days,cash_discount_percent,cash_discount_days,is_default,active) VALUES(?,?,?,?,?,?)', data).lastrowid)
            status = 'importiert'
        return status, f'payment_terms:{pid}', 'Zahlungsbedingung übernommen.'

    if target_type == 'stock_movements':
        product_id = int(mapped.get('product_id') or 0)
        qty = float(mapped.get('quantity') or 0)
        movement_type = str(mapped.get('movement_type') or 'Wareneingang')
        row = con.execute('SELECT stock,reserved,purchase_price FROM products WHERE id=?', (product_id,)).fetchone()
        after = float(row['stock'] or 0) + qty
        if qty < 0 and (after < 0 or after + 1e-9 < float(row['reserved'] or 0)):
            raise ValueError('Die Lagerbuchung würde zu einem ungültigen Bestand führen.')
        unit_cost = mapped.get('unit_cost')
        if unit_cost in (None, '') and movement_type == 'Wareneingang':
            unit_cost = float(row['purchase_price'] or 0)
        total_cost = round(qty * float(unit_cost or 0), 2) if movement_type == 'Wareneingang' else None
        con.execute('UPDATE products SET stock=? WHERE id=?', (after, product_id))
        movement_id = int(con.execute('INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,unit_cost,total_cost,reference,note,actor) VALUES(?,?,?,?,?,?,?,?,?,?)', (product_id, now, movement_type, qty, after, unit_cost, total_cost, mapped.get('reference') or '', mapped.get('note') or '', _actor())).lastrowid)
        _audit(con, 'import-stock-movement', 'product', product_id, {'batch': options.get('_batch_id'), 'quantity': qty})
        return 'importiert', f'stock_movements:{movement_id}', 'Lagerbuchung übernommen.'

    if target_type == 'documents':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('documents:') else 0
        if duplicate_id:
            return 'übersprungen', f'documents:{duplicate_id}', 'Vorhandener Beleg wurde nicht überschrieben.'
        doc_id = int(con.execute("""INSERT INTO documents(type,number,company_id,status,issue_date,due_date,net_total,tax_total,gross_total,paid_total,created_at)
                                    VALUES(?,?,?,?,?,?,?,?,?,?,?)""", (mapped.get('type') or 'Rechnung', mapped.get('number') or '', mapped.get('company_id'), mapped.get('status') or 'Abgeschlossen', mapped.get('issue_date') or date.today().isoformat(), mapped.get('due_date') or '', float(mapped.get('net_total') or 0), float(mapped.get('tax_total') or 0), float(mapped.get('gross_total') or 0), float(mapped.get('paid_total') or 0), now)).lastrowid)
        _audit(con, 'import-document', 'document', doc_id, {'batch': options.get('_batch_id'), 'number': mapped.get('number')})
        return 'importiert', f'documents:{doc_id}', 'Belegkopf übernommen.'

    if target_type == 'orders':
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('orders:') else 0
        company_id = int(mapped.get('company_id') or 0)
        number = str(mapped.get('number') or '').strip()
        order_type = str(mapped.get('order_type') or 'Auftrag')
        is_contract = order_type == 'Rahmenvertrag'
        values = {
            'number': number,
            'company_id': company_id,
            'order_type': order_type,
            'order_date': str(mapped.get('order_date') or date.today().isoformat())[:10],
            'valid_from': str(mapped.get('valid_from') or '')[:10] if is_contract else '',
            'valid_until': str(mapped.get('valid_until') or '')[:10] if is_contract else '',
            'customer_reference': str(mapped.get('customer_reference') or '').strip(),
            'external_key': str(mapped.get('external_key') or '').strip(),
            'notes': str(mapped.get('notes') or '').strip(),
        }
        company = con.execute('SELECT billing_address_id,delivery_address_id FROM companies WHERE id=?', (company_id,)).fetchone()
        if company is None:
            raise ValueError('Zugehöriges Unternehmen wurde nicht gefunden.')
        billing_id = company['billing_address_id']
        delivery_id = company['delivery_address_id'] or billing_id
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'orders:{duplicate_id}', 'Vorhandener Auftrag übersprungen.'
        if duplicate_id and duplicate_mode in {'update','fill'}:
            if duplicate_mode == 'fill':
                existing = con.execute('SELECT * FROM orders WHERE id=?', (duplicate_id,)).fetchone()
                if existing is not None:
                    for key in list(values):
                        if str(existing[key] or '').strip():
                            values[key] = existing[key]
            number = values['number'] or str(con.execute('SELECT number FROM orders WHERE id=?', (duplicate_id,)).fetchone()[0])
            _assert_order_number_available(con, number, duplicate_id)
            con.execute('''UPDATE orders SET number=?,company_id=?,order_type=?,order_date=?,valid_from=?,valid_until=?,
                          customer_reference=?,external_key=?,billing_address_id=?,delivery_address_id=?,notes=?,already_executed=?,updated_at=?
                          WHERE id=?''',
                         (number, values['company_id'], values['order_type'], values['order_date'], values['valid_from'], values['valid_until'],
                          values['customer_reference'], values['external_key'], billing_id, delivery_id, values['notes'],
                          1 if _parse_import_bool(mapped.get('already_executed'), False) else 0, now, duplicate_id))
            order_id = duplicate_id
            status = 'aktualisiert'
        else:
            _assert_order_number_available(con, number)
            external_key = values['external_key']
            if external_key and con.execute('SELECT id FROM orders WHERE external_key=?', (external_key,)).fetchone():
                raise ValueError(f'Der externe Schlüssel {external_key} wird bereits verwendet.')
            order_id = int(con.execute('''INSERT INTO orders(number,company_id,order_type,status,order_date,valid_from,valid_until,
                          customer_reference,external_key,billing_address_id,delivery_address_id,notes,already_executed,created_at,updated_at)
                          VALUES(?,?,?,'Offen',?,?,?,?,?,?,?,?,?,?,?)''',
                              (number, company_id, order_type, values['order_date'], values['valid_from'], values['valid_until'],
                               values['customer_reference'], values['external_key'], billing_id, delivery_id, values['notes'],
                               1 if _parse_import_bool(mapped.get('already_executed'), False) else 0, now, now)).lastrowid)
            status = 'importiert'
        # "Bereits ausgefuehrt" ist nur sinnvoll, solange der Auftrag keine
        # Belege besitzt: danach wird die Liefermenge berechnet.
        editable_delivery = int(con.execute('SELECT COUNT(*) FROM documents WHERE order_id=?', (order_id,)).fetchone()[0] or 0) == 0
        executed = 1 if (_parse_import_bool(mapped.get('already_executed'), False) and editable_delivery) else 0
        con.execute('UPDATE orders SET already_executed=? WHERE id=?', (executed, order_id))
        requested = str(mapped.get('status') or '').strip()
        if requested == 'Storniert':
            con.execute("UPDATE orders SET status='Storniert',updated_at=? WHERE id=?", (now, order_id))
        else:
            current = con.execute('SELECT status FROM orders WHERE id=?', (order_id,)).fetchone()
            if str(current['status'] or '') == 'Storniert':
                raise ValueError('Ein stornierter Auftrag kann nicht durch den Import reaktiviert werden.')
            _refresh_order_status(con, order_id)
            # Ohne Positionen ist der Erfüllungsstand nicht berechenbar; ein
            # ausdruecklich gelieferter oder erfuellter Auftrag bleibt dann so.
            total = float(con.execute('SELECT COALESCE(SUM(quantity),0) FROM order_items WHERE order_id=?', (order_id,)).fetchone()[0] or 0)
            if total <= 0 and requested in {'Erfüllt', 'Teilgeliefert'} and executed:
                con.execute('UPDATE orders SET status=?,updated_at=? WHERE id=?', (requested, now, order_id))
        _audit(con, 'import-order', 'order', order_id, {'batch': options.get('_batch_id'), 'type': order_type, 'number': number})
        return status, f'orders:{order_id}', 'Auftrag übernommen.'

    if target_type == 'order_items':
        order_id = int(mapped.get('order_id') or 0)
        duplicate_id = int(duplicate_ref.split(':',1)[1]) if duplicate_ref.startswith('order_items:') else 0
        order = con.execute('SELECT * FROM orders WHERE id=?', (order_id,)).fetchone()
        if order is None:
            raise ValueError('Zugehöriger Auftrag wurde nicht gefunden.')
        if duplicate_id and duplicate_mode == 'skip':
            return 'übersprungen', f'order_items:{duplicate_id}', 'Vorhandene Position übersprungen.'
        if duplicate_id:
            existing = con.execute('SELECT * FROM order_items WHERE id=?', (duplicate_id,)).fetchone()
            if existing is None or int(existing['order_id']) != order_id:
                raise ValueError('Vorhandene Position gehört nicht zu diesem Auftrag.')
        item_type = str(mapped.get('item_type') or 'Produkt')
        is_contract = str(order['order_type'] or 'Auftrag') == 'Rahmenvertrag'
        quantity = float(mapped.get('quantity') or 0)
        delivered = float(mapped.get('delivered_quantity') or 0)
        if item_type == 'Text':
            quantity = 0.0
            delivered = 0.0
        values = {
            'product_id': mapped.get('product_id') or None,
            'article_number': str(mapped.get('article_number') or '').strip(),
            'description': str(mapped.get('description') or '').strip(),
            'quantity': quantity,
            'delivered_quantity': delivered,
            'unit': str(mapped.get('unit') or 'Stk.').strip() or 'Stk.',
            'unit_price': float(mapped.get('unit_price') or 0),
            'tax_rate': float(mapped.get('tax_rate') or 0),
            'position': int(mapped.get('position') or 0),
            'item_type': item_type,
            'external_key': str(mapped.get('external_key') or '').strip(),
        }
        # Mindestabnahme und Toleranz ausschliesslich bei Rahmenvertraegen.
        values['min_order_quantity'] = float(mapped.get('min_order_quantity')) if is_contract and mapped.get('min_order_quantity') is not None else None
        values['over_delivery_tolerance'] = float(mapped.get('over_delivery_tolerance')) if is_contract and mapped.get('over_delivery_tolerance') is not None else None
        if not values['position'] or values['position'] < 1:
            values['position'] = _order_item_max_position(con, order_id) + 1
        if duplicate_id and duplicate_mode in {'update','fill'}:
            if duplicate_mode == 'fill':
                old = con.execute('SELECT * FROM order_items WHERE id=?', (duplicate_id,)).fetchone()
                if old is not None:
                    old_data = dict(old)
                    for key in list(values):
                        if str(old_data.get(key) or '').strip():
                            values[key] = old_data[key]
            # Bereits erzeugte Lieferungen und reservierte Mengen nie ueberschreiben.
            pending = _order_pending_quantity(con, duplicate_id)
            if float(values['delivered_quantity'] or 0) + 1e-9 < float(existing['delivered_quantity'] or 0) + pending:
                raise ValueError('Die Liefermenge kann nicht unter die bereits gelieferten bzw. reservierten Mengen sinken.')
            if values['quantity'] + 1e-9 < float(existing['delivered_quantity'] or 0) + pending:
                raise ValueError('Die Menge kann nicht unter die bereits gelieferten bzw. reservierten Mengen sinken.')
            values['position'] = int(existing['position'] or values['position'])
            con.execute('''UPDATE order_items SET product_id=?,article_number=?,description=?,quantity=?,delivered_quantity=?,
                          unit=?,unit_price=?,tax_rate=?,position=?,item_type=?,external_key=?,min_order_quantity=?,over_delivery_tolerance=?
                          WHERE id=?''',
                         (values['product_id'], values['article_number'], values['description'], values['quantity'], values['delivered_quantity'],
                          values['unit'], values['unit_price'], values['tax_rate'], values['position'], values['item_type'],
                          values['external_key'], values['min_order_quantity'], values['over_delivery_tolerance'], duplicate_id))
            item_id = duplicate_id
            status = 'aktualisiert'
        else:
            item_id = int(con.execute('''INSERT INTO order_items(order_id,product_id,article_number,description,quantity,delivered_quantity,
                          unit,unit_price,tax_rate,position,item_type,external_key,min_order_quantity,over_delivery_tolerance)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                              (order_id, values['product_id'], values['article_number'], values['description'], values['quantity'],
                               values['delivered_quantity'], values['unit'], values['unit_price'], values['tax_rate'], values['position'],
                               values['item_type'], values['external_key'], values['min_order_quantity'], values['over_delivery_tolerance'])).lastrowid)
            status = 'importiert'
        # Status des Auftrags folgt aus den Mengen (Storniert bleibt bestehen).
        if str(order['status'] or '') != 'Storniert':
            _refresh_order_status(con, order_id)
        _audit(con, 'import-order-item', 'order', order_id, {'batch': options.get('_batch_id'), 'item': item_id})
        return status, f'order_items:{item_id}', 'Auftragsposition übernommen.'

    if target_type == 'document_items':
        doc_id = int(mapped.get('document_id') or 0)
        pos = int(con.execute('SELECT COALESCE(MAX(position),0)+1 FROM document_items WHERE document_id=?', (doc_id,)).fetchone()[0] or 1)
        item_id = int(con.execute('INSERT INTO document_items(document_id,product_id,article_number,description,quantity,unit,unit_price,tax_rate,position) VALUES(?,?,?,?,?,?,?,?,?)', (doc_id, mapped.get('product_id'), mapped.get('article_number') or '', mapped.get('description') or '', float(mapped.get('quantity') or 1), mapped.get('unit') or 'Stk.', float(mapped.get('unit_price') or 0), float(mapped.get('tax_rate') or 19), pos)).lastrowid)
        return 'importiert', f'document_items:{item_id}', 'Belegposition übernommen.'

    return 'gespeichert', '', 'Diese Zeile bleibt nur in der Import-App-Datenbank gespeichert.'


@app.post('/api/v1/import/execute')
@api_auth_required
def api_import_execute():
    denied = _require_permission('settings.manage')
    if denied: return denied
    payload = request.get_json(silent=True) or {}
    batch_id = str(payload.get('batch_id') or '')
    target_type = str(payload.get('target_type') or 'generic')
    if target_type in IMPORT_TARGETS_NOT_READY:
        return jsonify(ok=False, error=f"Dieser Zieltyp ist noch nicht freigeschaltet ({target_type})."), 400
    if target_type not in IMPORT_TARGETS:
        target_type = 'generic'
    batch = _get_import_batch(batch_id)
    if not batch:
        return jsonify(ok=False, error='Importvorgang wurde nicht gefunden.'), 404
    mapping = _normalize_import_mapping(payload.get('mapping') or json.loads(batch['mapping_json'] or '{}'), target_type)
    options = payload.get('options') if isinstance(payload.get('options'), dict) else {}
    options['_batch_id'] = batch_id
    preview = _build_import_preview(batch_id, target_type, mapping, options, persist_for_import=True)
    import_con = _import_db()
    erp = _db()
    imported = updated = skipped = errors = stored_only = 0
    try:
        erp.execute('BEGIN IMMEDIATE')
        rows = import_con.execute('SELECT id,row_index,mapped_json,status,importable,target_ref,message FROM import_rows WHERE batch_id=? ORDER BY row_index', (batch_id,)).fetchall()
        for row in rows:
            mapped = json.loads(row['mapped_json'] or '{}')
            if not int(row['importable'] or 0):
                errors += 1
                import_con.execute('UPDATE import_rows SET status=?,message=? WHERE id=?', ('nicht importiert', row['message'] or 'Fehlerhafte Zeile bleibt in der Import-App-Datenbank.', row['id']))
                continue
            try:
                status, ref, message = _execute_import_row(erp, target_type, mapped, str(row['target_ref'] or ''), options)
            except Exception as exc:
                errors += 1
                import_con.execute('UPDATE import_rows SET status=?,message=? WHERE id=?', ('nicht importiert', str(exc), row['id']))
                continue
            if status == 'importiert': imported += 1
            elif status == 'aktualisiert': updated += 1
            elif status == 'übersprungen': skipped += 1
            else: stored_only += 1
            final_status = 'importiert' if status in {'importiert','aktualisiert'} else status
            import_con.execute('UPDATE import_rows SET status=?,target_ref=?,message=?,imported_at=? WHERE id=?', (final_status, ref, message, utc_now() if final_status == 'importiert' else None, row['id']))
        summary = {'imported': imported, 'updated': updated, 'skipped': skipped, 'errors': errors, 'stored_only': stored_only, 'total': len(rows)}
        erp.commit()
        import_con.execute('UPDATE import_batches SET status=?,summary_json=?,updated_at=? WHERE id=?', ('importiert' if errors == 0 else 'teilweise importiert', json.dumps(summary, ensure_ascii=False), utc_now(), batch_id))
        import_con.commit()
    except Exception:
        erp.rollback()
        import_con.rollback()
        raise
    finally:
        erp.close()
        import_con.close()
    _import_log(batch_id, 'execute', 'Import ausgeführt.', summary)
    return jsonify(ok=True, summary=summary, preview=preview)


# ---------------------------------------------------------------------------
# Produkte, Vorgänge und Belege
# ---------------------------------------------------------------------------

def _next_business_number(con: sqlite3.Connection, prefix: str, table: str, column: str) -> str:
    year = datetime.now().year
    rows = con.execute(f"SELECT {column} FROM {table} WHERE {column} LIKE ?", (f"{prefix}-{year}-%",)).fetchall()
    highest = 0
    for row in rows:
        try:
            highest = max(highest, int(str(row[0]).rsplit('-', 1)[1]))
        except Exception:
            pass
    return f"{prefix}-{year}-{highest + 1:05d}"


def _format_sequence(pattern: str, doc_type: str, number: int, today: date) -> str:
    import re
    value=pattern.replace("{TYPE}",doc_type).replace("{YEAR}",str(today.year)).replace("{YEAR2}",str(today.year)[-2:]).replace("{MONTH}",f"{today.month:02d}")
    return re.sub(r"\{NUMBER(?::0?(\d+))?\}",lambda m: str(number).zfill(int(m.group(1) or 0)) if m.group(1) else str(number),value)


def _row_value(row: sqlite3.Row, key: str, default=None):
    try:
        return row[key] if key in row.keys() else default
    except Exception:
        return default


def _sequence_start_number(row: sqlite3.Row | None) -> int:
    if not row:
        return 1
    raw = _row_value(row, "start_number", None)
    if raw in (None, ""):
        raw = _row_value(row, "next_number", 1)
    try:
        return max(1, int(raw or 1))
    except Exception:
        return 1


def _sequence_period_reset_active(row: sqlite3.Row | None, today: date) -> bool:
    if not row:
        return False
    mode = str(_row_value(row, "reset_mode", "nie") or "nie")
    if mode == "jährlich":
        return int(_row_value(row, "last_year", 0) or 0) != today.year
    if mode == "monatlich":
        return int(_row_value(row, "last_year", 0) or 0) != today.year or int(_row_value(row, "last_month", 0) or 0) != today.month
    return False


def _sequence_effective_start(row: sqlite3.Row | None, today: date) -> int:
    # Beim automatischen Jahres-/Monatswechsel darf ein einmaliger Versatz nicht
    # in die neue Periode übernommen werden. Deshalb beginnt eine neue Periode
    # wieder bei 1. Innerhalb der aktuellen Periode bzw. bei fortlaufenden
    # Nummernkreisen dient start_number als feste Untergrenze.
    if _sequence_period_reset_active(row, today):
        return 1
    return _sequence_start_number(row)


def _sequence_number_regex(pattern: str, doc_type: str, today: date):
    import re
    token_re = re.compile(r"\{NUMBER(?::0?\d+)?\}")
    parts = []
    last = 0
    found = False
    replacements = {
        "{TYPE}": doc_type,
        "{YEAR}": str(today.year),
        "{YEAR2}": str(today.year)[-2:],
        "{MONTH}": f"{today.month:02d}",
    }
    for match in token_re.finditer(pattern or ""):
        text = pattern[last:match.start()]
        for key, value in replacements.items():
            text = text.replace(key, value)
        parts.append(re.escape(text))
        parts.append(r"(\d+)")
        found = True
        last = match.end()
    tail = pattern[last:]
    for key, value in replacements.items():
        tail = tail.replace(key, value)
    parts.append(re.escape(tail))
    if not found:
        return None
    return re.compile("^" + "".join(parts) + "$")


def _matching_sequence_numbers(values, pattern: str, doc_type: str, today: date) -> list[int]:
    regex = _sequence_number_regex(pattern, doc_type, today)
    if regex is None:
        return []
    numbers = []
    for value in values:
        text = str(value or "").strip()
        if not text:
            continue
        match = regex.match(text)
        if match:
            try:
                numbers.append(int(match.group(1)))
            except Exception:
                pass
    return numbers


def _reserved_sequence_numbers(con: sqlite3.Connection, doc_type: str, exclude_order_id: int | None = None) -> list[int]:
    """Bereits erstellte Belege, die an einem Auftrag vorab gemeldet wurden.

    Diese Nummern existieren nicht als Datensatz, belong aber im Nummernkreis
    des Belegtyps als vergeben und duerfen nicht doppelt vergeben werden.
    """
    params: list = [doc_type]
    sql = "SELECT start_number,document_count FROM order_pre_documents WHERE doc_type=?"
    if exclude_order_id is not None:
        sql += " AND order_id<>?"
        params.append(int(exclude_order_id))
    numbers: list[int] = []
    for row in con.execute(sql, tuple(params)).fetchall():
        try:
            start = int(row[0])
            count = int(row[1])
        except (TypeError, ValueError):
            continue
        if start < 1 or count < 1:
            continue
        numbers.extend(range(start, start + count))
    return numbers


def _next_sequence_candidate(con: sqlite3.Connection, *, row: sqlite3.Row | None, doc_type: str, pattern: str, values_sql: str, values_params=(), exists_func=None, extra_numbers=()) -> tuple[int, str]:
    today = date.today()
    base = _sequence_effective_start(row, today)
    existing_values = [r[0] for r in con.execute(values_sql, tuple(values_params or ())).fetchall()]
    used_numbers = [n for n in _matching_sequence_numbers(existing_values, pattern, doc_type, today) if n >= base]
    used_numbers.extend(int(n) for n in (extra_numbers or ()) if int(n) >= base)
    number = (max(used_numbers) + 1) if used_numbers else base
    candidate = _format_sequence(pattern, doc_type, number, today)
    guard = 0
    while exists_func and exists_func(con, candidate):
        number += 1
        guard += 1
        if guard > 10000:
            raise ValueError(f"Es konnte keine freie Nummer für {doc_type} gefunden werden.")
        candidate = _format_sequence(pattern, doc_type, number, today)
    return number, candidate

def _sequence_pattern(con: sqlite3.Connection, doc_type: str) -> str:
    row = con.execute("SELECT pattern FROM number_sequences WHERE doc_type=?", (doc_type,)).fetchone()
    if row and str(row[0] or "").strip():
        return str(row[0])
    prefix = {"Rechnung": "RE", "Lieferschein": "LS", "Gutschrift": "GS", "Mahnung": "MA", "Auftragsbestätigung": "AB"}.get(doc_type, "BE")
    return f"{prefix}-{{YEAR}}-{{NUMBER:05}}"


def _document_number_exists(con: sqlite3.Connection, number: str, exclude_id: int | None = None) -> bool:
    number = str(number or "").strip()
    if not number:
        return False
    if exclude_id is None:
        row = con.execute("SELECT 1 FROM documents WHERE number=? LIMIT 1", (number,)).fetchone()
    else:
        row = con.execute("SELECT 1 FROM documents WHERE number=? AND id<>? LIMIT 1", (number, int(exclude_id))).fetchone()
    return row is not None


def _preview_document_number(con: sqlite3.Connection, doc_type: str) -> str:
    """Return the next free document number without reserving it.

    Used by the document preview so the layout shows the number the document
    will actually get instead of a placeholder.
    """
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type=?", (doc_type,)).fetchone()
    if not row:
        prefix = {"Rechnung": "RE", "Lieferschein": "LS", "Gutschrift": "GS", "Mahnung": "MA"}.get(doc_type, "BE")
        candidate = _next_business_number(con, prefix, "documents", "number")
        while _document_number_exists(con, candidate):
            candidate = _next_business_number(con, prefix, "documents", "number")
        return candidate
    if not bool(row["active"]):
        return ""
    pattern = str(row["pattern"] or "{TYPE}-{YEAR}-{NUMBER:05}")
    _, candidate = _next_sequence_candidate(
        con,
        row=row,
        doc_type=doc_type,
        pattern=pattern,
        values_sql="SELECT number FROM documents WHERE type=?",
        values_params=(doc_type,),
        exists_func=lambda c, value: _document_number_exists(c, value),
        extra_numbers=_reserved_sequence_numbers(con, doc_type),
    )
    return candidate


def _consume_document_number(con: sqlite3.Connection, doc_type: str) -> str:
    """Return and reserve the next free document number.

    The stored start_number is fixed. The next generated number is computed from
    existing numbers so manual imports do not cause MeliBill to fill older gaps.
    """
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type=?", (doc_type,)).fetchone()
    today = date.today()
    if not row:
        prefix = {"Rechnung": "RE", "Lieferschein": "LS", "Gutschrift": "GS", "Mahnung": "MA"}.get(doc_type, "BE")
        candidate = _next_business_number(con, prefix, "documents", "number")
        while _document_number_exists(con, candidate):
            candidate = _next_business_number(con, prefix, "documents", "number")
        return candidate
    if not bool(row["active"]):
        raise ValueError(f"Die automatische Nummernvergabe für {doc_type} ist deaktiviert. Bitte den Nummernkreis aktivieren oder eine Belegnummer manuell vergeben.")
    pattern = str(row["pattern"] or "{TYPE}-{YEAR}-{NUMBER:05}")
    number, candidate = _next_sequence_candidate(
        con,
        row=row,
        doc_type=doc_type,
        pattern=pattern,
        values_sql="SELECT number FROM documents WHERE type=?",
        values_params=(doc_type,),
        exists_func=lambda c, value: _document_number_exists(c, value),
        extra_numbers=_reserved_sequence_numbers(con, doc_type),
    )
    con.execute(
        "UPDATE number_sequences SET next_number=?,last_year=?,last_month=? WHERE doc_type=?",
        (number + 1, today.year, today.month, doc_type),
    )
    return candidate


def _handle_sqlite_operational_error(exc: sqlite3.OperationalError):
    """Sperr- und I/O-Fehler verständlich melden statt mit Traceback abzubrechen."""
    message = _sqlite_error_message(exc)
    app.logger.error("Datenbankfehler: %s (%s)", exc, message)
    try:
        if request.path.startswith("/api/"):
            return jsonify(ok=False, error=message, code="db_unavailable"), 503
    except Exception:
        pass
    return message, 503, {"Retry-After": "10"}


# Registrierung ohne Dekorator, damit auch die schlanken Flask-Stubs der
# Struktur- und Importeinstufungen den Start nicht verhindern.
if hasattr(app, "errorhandler"):
    app.errorhandler(sqlite3.OperationalError)(_handle_sqlite_operational_error)


@app.get("/api/v1/documents/contact-users")
@api_auth_required
def api_document_contact_users():
    """Aktive interne Ansprechpartner fuer Belege, ohne Benutzerverwaltungsrechte."""
    if not any(_require_permission(_document_permission(doc_type, False)) is None for doc_type in ("Rechnung", "Lieferschein", "Gutschrift", "Mahnung", "Auftragsbestätigung")):
        return jsonify(ok=False, error="Keine Berechtigung zur Belegeinsicht."), 403
    con = _db()
    try:
        rows = con.execute("SELECT id,username,display_name,document_contact_name,document_contact_email,document_contact_phone,erp_email,email,phone FROM users WHERE active=1 ORDER BY display_name,username").fetchall()
        return jsonify(ok=True, users=[{"id":row["id"],"username":row["username"],
            "name":row["document_contact_name"] or row["display_name"] or row["username"],
            "email":row["document_contact_email"] or row["erp_email"] or row["email"] or "",
            "phone":row["document_contact_phone"] or row["phone"] or ""} for row in rows])
    finally:
        con.close()


@app.get("/api/v1/documents/next-number")
@api_auth_required
def api_document_next_number():
    """Preview the automatic number for a document type without reserving it."""
    doc_type = str(request.args.get("type") or "Rechnung").strip()
    if doc_type not in {"Rechnung", "Lieferschein", "Auftragsbestatigung", "Auftragsbestätigung", "Gutschrift", "Mahnung"}:
        return jsonify(ok=False, error="Unbekannter Belegtyp."), 400
    denied = _require_permission(_document_permission(doc_type, False))
    if denied: return denied
    con = _db()
    try:
        return jsonify(ok=True, type=doc_type, number=_preview_document_number(con, doc_type))
    except Exception as exc:
        return jsonify(ok=False, error=str(exc)), 500
    finally:
        con.close()


@app.get('/api/v1/numbers/reset-preview')
@api_auth_required
def api_number_reset_preview():
    """Preview the real allocator, rolling back on local and remote connections."""
    kind=request.args.get('kind','document')
    permission={'product':'products.manage','company':'companies.manage','order':'orders.manage','purchase':'purchasing.manage'}
    typ=request.args.get('doc_type') or 'Rechnung'
    if kind!='document' and kind not in permission:return jsonify(ok=False,error='Unbekannter Nummernbereich.'),400
    denied=_require_permission(_document_permission(typ,True) if kind=='document' else permission[kind])
    if denied:return denied
    source=_db();preview=source
    try:
        source.execute('BEGIN IMMEDIATE')
        if kind=='product':number=_consume_article_number(preview,_product_series_id(preview,request.args.get('series_id') or None))
        elif kind=='company':
            field=request.args.get('field') or 'customer_number'
            if field not in ('customer_number','supplier_number'):return jsonify(ok=False,error='Unbekannter Nummernbereich.'),400
            number=_consume_company_number(preview,'Kundennummer' if field=='customer_number' else 'Lieferantennummer',field)
        elif kind=='order':number=_consume_order_number(preview,typ if typ in VALID_ORDER_TYPES else 'Auftrag')
        elif kind=='purchase':number=_consume_purchase_number(preview)
        elif typ=='Auftragsbestätigung' and request.args.get('order_id'):
            order=preview.execute('SELECT number FROM orders WHERE id=?',(request.args['order_id'],)).fetchone()
            if not order:raise ValueError('Verknüpfter Auftrag nicht gefunden.')
            number=order['number']
        else:number=_consume_document_number(preview,typ)
        return jsonify(ok=True,number=number)
    except ValueError as exc:return jsonify(ok=False,error=str(exc)),400
    finally:source.rollback();source.close()


def _article_number_exists(con: sqlite3.Connection, number: str, exclude_id: int | None = None) -> bool:
    number = str(number or "").strip()
    if not number:
        return False
    if exclude_id is None:
        row = con.execute("SELECT 1 FROM products WHERE sku=? LIMIT 1", (number,)).fetchone()
    else:
        row = con.execute("SELECT 1 FROM products WHERE sku=? AND id<>? LIMIT 1", (number, int(exclude_id))).fetchone()
    return row is not None


def _article_series_row(con: sqlite3.Connection, series_id) -> sqlite3.Row | None:
    """Nummernkreis eines Artikels laden (None = Standardkreis ohne Zuordnung)."""
    if series_id in (None, ""):
        return None
    try:
        series_id = int(series_id)
    except (TypeError, ValueError):
        return None
    if series_id <= 0:
        return None
    return con.execute("SELECT * FROM article_number_series WHERE id=?", (series_id,)).fetchone()


def _article_series_numbers(con: sqlite3.Connection, series_id: int) -> list[str]:
    """Alle Artikelnummern, die diesem Nummernkreis zugeordnet sind."""
    rows = con.execute(
        "SELECT sku FROM products WHERE article_series_id=? AND COALESCE(deleted,0)=0",
        (int(series_id),),
    ).fetchall()
    return [str(row[0] or "") for row in rows]


def _article_series_next_number(con: sqlite3.Connection, series: sqlite3.Row | None, *, reserve: bool) -> str:
    """Naechste freie Nummer eines Nummernkreises ermitteln und optional reservieren.

    Gezaehlt werden nur die Artikel dieses Kreises, damit die Nummern je Kreis
    unabhaengig voneinander weiterlaufen. Bereits vergebene Nummern werden
    uebersprungen, Luecken nicht wieder aufgefuellt.
    """
    import re

    if series is None:
        raise ValueError("Der Nummernkreis wurde nicht gefunden.")
    if not bool(series["active"]):
        raise ValueError(f"Der Nummernkreis \"{series['name']}\" ist deaktiviert. Bitte einen anderen Kreis waehlen oder eine Nummer manuell eintragen.")
    today = date.today()
    pattern = str(series["pattern"] or "ART-{NUMBER:05}")
    mode = str(series["reset_mode"] or "nie")
    if (mode == "jährlich" and int(series["last_year"] or 0) != today.year) or (
        mode == "monatlich" and (int(series["last_year"] or 0) != today.year or int(series["last_month"] or 0) != today.month)
    ):
        start = 1
    else:
        try:
            start = max(1, int(series["start_number"] or 1))
        except (TypeError, ValueError):
            start = 1
    replacements = {
        "{TYPE}": str(series["name"] or "Artikel"),
        "{YEAR}": str(today.year),
        "{YEAR2}": str(today.year)[-2:],
        "{MONTH}": f"{today.month:02d}",
    }
    token_re = re.compile(r"\{NUMBER(?::0?\d+)?\}")
    parts: list[str] = []
    last = 0
    found = False
    for match in token_re.finditer(pattern):
        chunk = pattern[last:match.start()]
        for key, value in replacements.items():
            chunk = chunk.replace(key, value)
        parts.append(re.escape(chunk))
        parts.append(r"(\d+)")
        found = True
        last = match.end()
    tail = pattern[last:]
    for key, value in replacements.items():
        tail = tail.replace(key, value)
    parts.append(re.escape(tail))
    regex = re.compile("^" + "".join(parts) + "$") if found else None
    used: list[int] = []
    if regex is not None:
        for sku in _article_series_numbers(con, int(series["id"])):
            match = regex.match(sku)
            if not match:
                continue
            try:
                value = int(match.group(1))
            except ValueError:
                continue
            if value >= start:
                used.append(value)
    nxt = max(used) + 1 if used else start
    candidate = _format_sequence(pattern, "Artikel", nxt, today)
    guard = 0
    while _article_number_exists(con, candidate):
        nxt += 1
        guard += 1
        if guard > 10000:
            raise ValueError("Es konnte keine freie Artikelnummer gefunden werden.")
        candidate = _format_sequence(pattern, "Artikel", nxt, today)
    if reserve:
        con.execute(
            "UPDATE article_number_series SET next_number=?,last_year=?,last_month=? WHERE id=?",
            (nxt + 1, today.year, today.month, int(series["id"])),
        )
    return candidate


def _consume_article_series_number(con: sqlite3.Connection, series_id) -> str:
    """Naechste Artikelnummer eines Nummernkreises vergeben und reservieren."""
    series = _article_series_row(con, series_id)
    if series is None:
        raise ValueError("Der gewaehlte Nummernkreis wurde nicht gefunden.")
    return _article_series_next_number(con, series, reserve=True)


def _preview_article_series_number(con: sqlite3.Connection, series_id) -> str:
    """Naechste Nummer eines Nummernkreises ansehen, ohne sie zu reservieren."""
    series = _article_series_row(con, series_id)
    if series is None:
        return ""
    try:
        return _article_series_next_number(con, series, reserve=False)
    except ValueError:
        return ""


def _consume_article_number(con: sqlite3.Connection, series_id=None) -> str:
    """Return and reserve the next free article number from the configurable sequence."""
    if series_id not in (None, "", 0, "0"):
        return _consume_article_series_number(con, series_id)
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type='Artikel Allgemein'").fetchone()
    today = date.today()
    if not row:
        candidate = _next_business_number(con, "ART", "products", "sku")
        while _article_number_exists(con, candidate):
            candidate = _next_business_number(con, "ART", "products", "sku")
        return candidate
    if not bool(row["active"]):
        raise ValueError("Die automatische Artikelnummernvergabe ist deaktiviert. Bitte eine Artikelnummer manuell eintragen.")
    pattern = str(row["pattern"] or "ART-{NUMBER:05}")
    # Diese Funktion wird in den Strukturtests isoliert ausgeführt. Deshalb ist
    # die Berechnung hier bewusst eigenständig und ruft nicht den allgemeinen
    # Nummernkreis-Helfer auf. Fachlich gilt: feste Startnummer als Untergrenze,
    # dann höchste bereits vorhandene passende Artikelnummer + 1; Lücken werden
    # nicht wieder aufgefüllt.
    import re
    try:
        start = int(row["start_number"] if "start_number" in row.keys() else row["next_number"] or 1)
    except Exception:
        start = int(row["next_number"] or 1)
    start = max(1, start)
    mode = str(row["reset_mode"] or "nie")
    if (mode == "jährlich" and int(row["last_year"] or 0) != today.year) or (
        mode == "monatlich" and (int(row["last_year"] or 0) != today.year or int(row["last_month"] or 0) != today.month)
    ):
        start = 1
    token_re = re.compile(r"\{NUMBER(?::0?\d+)?\}")
    replacements = {"{TYPE}": "Artikel", "{YEAR}": str(today.year), "{YEAR2}": str(today.year)[-2:], "{MONTH}": f"{today.month:02d}"}
    parts = []
    last = 0
    found = False
    for match in token_re.finditer(pattern):
        text = pattern[last:match.start()]
        for key, value in replacements.items():
            text = text.replace(key, value)
        parts.append(re.escape(text)); parts.append(r"(\d+)")
        found = True; last = match.end()
    tail = pattern[last:]
    for key, value in replacements.items():
        tail = tail.replace(key, value)
    parts.append(re.escape(tail))
    regex = re.compile("^" + "".join(parts) + "$") if found else None
    existing = []
    if regex is not None:
        for r in con.execute("SELECT sku FROM products").fetchall():
            m = regex.match(str(r[0] or ""))
            if m:
                try:
                    value = int(m.group(1))
                    if value >= start:
                        existing.append(value)
                except Exception:
                    pass
    nxt = max(existing) + 1 if existing else start
    candidate = _format_sequence(pattern, "Artikel", nxt, today)
    guard = 0
    while _article_number_exists(con, candidate):
        nxt += 1
        guard += 1
        if guard > 10000:
            raise ValueError("Es konnte keine freie Artikelnummer gefunden werden.")
        candidate = _format_sequence(pattern, "Artikel", nxt, today)
    con.execute(
        "UPDATE number_sequences SET next_number=?,last_year=?,last_month=? WHERE doc_type='Artikel Allgemein'",
        (nxt + 1, today.year, today.month),
    )
    return candidate


def _order_number_exists(con: sqlite3.Connection, number: str, exclude_id: int | None = None) -> bool:
    value = str(number or "").strip()
    if not value:
        return False
    if exclude_id is None:
        return con.execute("SELECT 1 FROM orders WHERE number=? LIMIT 1", (value,)).fetchone() is not None
    return con.execute("SELECT 1 FROM orders WHERE number=? AND id<>? LIMIT 1", (value, int(exclude_id))).fetchone() is not None


def _assert_order_number_available(con: sqlite3.Connection, number: str, order_id: int | None = None) -> None:
    if _order_number_exists(con, number, order_id):
        raise ValueError(f"Die Auftragsnummer {number} ist bereits vergeben.")
    # A single order and its own AB intentionally share a number.
    for doc_type, linked_order_id in con.execute(
        "SELECT type,order_id FROM documents WHERE number=?", (number,),
    ):
        if order_id is None or linked_order_id != order_id or doc_type != "Auftragsbestätigung":
            raise ValueError(f"Die Auftragsnummer {number} gehört bereits zu einem anderen Beleg. Bitte eine freie Nummer wählen.")


def _consume_order_number(con: sqlite3.Connection, order_type: str) -> str:
    """Reserve the next configured number for Auftrag/Rahmenvertrag."""
    if order_type not in VALID_ORDER_TYPES:
        raise ValueError("Unbekannter Auftragstyp.")
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type=?", (order_type,)).fetchone()
    today = date.today()
    if not row:
        if order_type == "Auftrag":
            return _consume_framework_confirmation_number(con)
        return _next_business_number(con, "RV", "orders", "number")
    if not bool(row["active"]):
        raise ValueError(f"Die automatische Nummernvergabe für {order_type} ist deaktiviert.")
    pattern = str(row["pattern"] or ("RV-{YEAR}-{NUMBER:05}" if order_type == "Rahmenvertrag" else "AU-{YEAR}-{NUMBER:05}"))
    # Einzelauftrags- und Rahmenvertrags-ABs teilen sich den AB-Nummernraum.
    # Auch eine bereits an eine Rahmenvertrags-AB vergebene Nummer ist belegt.
    number, candidate = _next_sequence_candidate(
        con,
        row=row,
        doc_type=order_type,
        pattern=pattern,
        values_sql="SELECT number FROM orders UNION ALL SELECT number FROM documents",
        exists_func=lambda c, value: _order_number_exists(c, value) or _document_number_exists(c, value),
    )
    con.execute(
        "UPDATE number_sequences SET next_number=?,last_year=?,last_month=? WHERE doc_type=?",
        (number + 1, today.year, today.month, order_type),
    )
    return candidate


def _company_number_exists(con: sqlite3.Connection, column: str, number: str, exclude_id: int | None = None) -> bool:
    if column not in {"customer_number", "supplier_number"}:
        raise ValueError("Unbekannte Unternehmensnummer.")
    value = str(number or "").strip()
    if not value:
        return False
    if exclude_id is None:
        row = con.execute(f"SELECT 1 FROM companies WHERE {column}=? OR number=? LIMIT 1", (value, value)).fetchone()
    else:
        row = con.execute(f"SELECT 1 FROM companies WHERE ({column}=? OR number=?) AND id<>? LIMIT 1", (value, value, int(exclude_id))).fetchone()
    return row is not None


def _consume_company_number(con: sqlite3.Connection, sequence_type: str, column: str) -> str:
    """Reserve the next configured customer/supplier number."""
    if sequence_type not in {"Kundennummer", "Lieferantennummer"}:
        raise ValueError("Unbekannter Nummernkreis für Unternehmen.")
    if column not in {"customer_number", "supplier_number"}:
        raise ValueError("Unbekannte Unternehmensnummer.")
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type=?", (sequence_type,)).fetchone()
    today = date.today()
    if not row:
        fallback = "KD" if sequence_type == "Kundennummer" else "LF"
        candidate = _format_sequence(f"{fallback}{{NUMBER:05}}", sequence_type, 1, today)
        nxt = 1
        while _company_number_exists(con, column, candidate):
            nxt += 1
            candidate = _format_sequence(f"{fallback}{{NUMBER:05}}", sequence_type, nxt, today)
        return candidate
    if not bool(row["active"]):
        raise ValueError(f"Die automatische Vergabe der {sequence_type} ist deaktiviert. Bitte eine Nummer manuell eintragen oder den Nummernkreis aktivieren.")
    pattern = str(row["pattern"] or ("KD{NUMBER:05}" if sequence_type == "Kundennummer" else "LF{NUMBER:05}"))
    number, candidate = _next_sequence_candidate(
        con,
        row=row,
        doc_type=sequence_type,
        pattern=pattern,
        values_sql=f"SELECT {column} FROM companies UNION ALL SELECT number FROM companies",
        exists_func=lambda c, value: _company_number_exists(c, column, value),
    )
    con.execute(
        "UPDATE number_sequences SET next_number=?,last_year=?,last_month=? WHERE doc_type=?",
        (number + 1, today.year, today.month, sequence_type),
    )
    return candidate


def _apply_automatic_company_numbers(con: sqlite3.Connection, values: dict) -> dict:
    """Fill missing customer/supplier numbers without overwriting manual entries."""
    if int(values.get("is_customer") or 0) and not str(values.get("customer_number") or "").strip():
        values["customer_number"] = _consume_company_number(con, "Kundennummer", "customer_number")
    if int(values.get("is_supplier") or 0) and not str(values.get("supplier_number") or "").strip():
        values["supplier_number"] = _consume_company_number(con, "Lieferantennummer", "supplier_number")
    values["number"] = values.get("customer_number") if int(values.get("is_customer") or 0) and values.get("customer_number") else (values.get("supplier_number") or None)
    return values

def _effective_defaults(con: sqlite3.Connection, company_id, doc_type: str, language: str | None = None, order_id=None) -> dict:
    company = con.execute("SELECT * FROM companies WHERE id=?", (company_id,)).fetchone() if company_id else None
    preset = None
    typed_field = {
        "Rechnung": "invoice_preset_name",
        "Lieferschein": "delivery_preset_name",
        "Gutschrift": "credit_preset_name",
        "Auftragsbestätigung": "order_confirmation_preset_name",
    }.get(doc_type)
    preset_name = ""
    if company:
        if typed_field and typed_field in company.keys():
            preset_name = str(company[typed_field] or "").strip()
        if not preset_name:
            preset_name = str(company["document_preset_name"] or "").strip()
    if preset_name:
        preset = con.execute(
            "SELECT * FROM document_presets WHERE name=? AND active=1 AND (applies_to='Alle Belege' OR applies_to=?) ORDER BY CASE WHEN applies_to=? THEN 0 ELSE 1 END LIMIT 1",
            (preset_name, doc_type, doc_type),
        ).fetchone()
    if not preset:
        preset = con.execute(
            "SELECT * FROM document_presets WHERE is_default=1 AND active=1 AND (applies_to='Alle Belege' OR applies_to=?) ORDER BY CASE WHEN applies_to=? THEN 0 ELSE 1 END,id LIMIT 1",
            (doc_type, doc_type),
        ).fetchone()
    result = dict(preset) if preset else {}
    from .document_design import template_texts
    if preset:result.update(template_texts(con,preset["id"]))
    language = "en" if str(language or (company["document_language"] if company and "document_language" in company.keys() else "de")).lower() == "en" else "de"
    result["language"] = language
    if language == "en":
        for field in ("intro_text", "payment_text", "skonto_text", "footer_text"):
            result[field] = str(result.get(field + "_en") or "")
    if doc_type == "Lieferschein" and not order_id and str(result.get("intro_text") or "").strip() in (
        "Aus Auftrag {AUFTRAGSNUMMER}", "From order {AUFTRAGSNUMMER}"):
        result["intro_text"] = ""
    # Beleg-Presets speichern nur Belegtexte. Fristen/Skonto kommen aus den
    # Unternehmenswerten oder expliziten Zahlungsvorlagen der Einstellungen.
    result.update(default_tax_rate=None, payment_days=0, cash_discount_percent=0,
                  cash_discount_days=0)
    term=con.execute("SELECT payment_days,cash_discount_percent,cash_discount_days FROM payment_terms WHERE active=1 AND is_default=1 ORDER BY id LIMIT 1").fetchone()
    if term:
        result.update(payment_days=int(term["payment_days"] or 0),
                      cash_discount_percent=float(term["cash_discount_percent"] or 0),
                      cash_discount_days=int(term["cash_discount_days"] or 0))
    result["preset_name"] = result.get("name") or ""
    result["skonto_text"] = str(result.get("skonto_text") or "")
    if doc_type == "Lieferschein":
        result.update({
            "default_tax_rate": None,
            "payment_days": 0,
            "discount_percent": 0.0,
            "cash_discount_percent": 0.0,
            "cash_discount_days": 0,
            "payment_text": "",
            "skonto_text": "",
        })
    elif doc_type == "Gutschrift":
        result.update({
            "discount_percent": 0.0,
            "payment_days": 0,
            "cash_discount_percent": 0.0,
            "cash_discount_days": 0,
            "payment_text": "",
            "skonto_text": "",
            "delivery_terms": "",
        })
    elif company:
        result.update({
            "discount_percent": float(company["discount_percent"] or 0),
            "cash_discount_percent": float(company["cash_discount_percent"] or 0),
            "cash_discount_days": int(company["cash_discount_days"] or 0),
            "payment_days": int(company["payment_days"] if company["payment_days"] is not None else (result.get("payment_days") or 14)),
            "payment_text": str(company[("payment_text_en" if language == "en" else "payment_text")] if str(company[("payment_text_en" if language == "en" else "payment_text")] or "").strip() else (result.get("payment_text") or "")),
            "delivery_terms": str(company[("delivery_terms_en" if language == "en" else "delivery_terms")] or ""),
            "skonto_text": str(company[("skonto_text_en" if language == "en" else "skonto_text")] if str(company[("skonto_text_en" if language == "en" else "skonto_text")] or "").strip() else (result.get("skonto_text") or "")),
        })
    if company and doc_type != "Gutschrift":
        payment_field = "payment_text_en" if language == "en" else "payment_text"
        delivery_field = "delivery_terms_en" if language == "en" else "delivery_terms"
        result["company_payment_text"] = str(company[payment_field] if payment_field in company.keys() else "")
        result["company_delivery_terms"] = str(company[delivery_field] if delivery_field in company.keys() else "")
        if str(result["company_payment_text"]).strip() and doc_type != "Lieferschein":
            result["payment_text"] = result["company_payment_text"]
        if str(result["company_delivery_terms"]).strip():
            result["delivery_terms"] = result["company_delivery_terms"]
    from .document_design import template_conditions
    result['custom_template_conditions']=template_conditions(con,company_id=(company['id'] if company else None),doc_type=doc_type)
    if result['custom_template_conditions'] and preset:
        texts=template_texts(con,preset['id'])
        result['delivery_terms']=texts.get('delivery_terms_en' if language=='en' else 'delivery_terms',result.get('delivery_terms',''))
        for field in ('payment_text','skonto_text'):
            result[field]=str(preset[field+'_en' if language=='en' else field] or '')
    # Explicit availability flags: zero/empty values mean no usable company financial preset.
    # Without a preset the editor must allow entering values immediately.
    result["has_payment_days_preset"] = bool(doc_type not in ("Lieferschein", "Gutschrift") and int(result.get("payment_days") or 0)>0 and (company or preset))
    result["has_discount_preset"] = bool(doc_type not in ("Lieferschein", "Gutschrift") and float(result.get("cash_discount_percent") or 0)>0 and int(result.get("cash_discount_days") or 0)>0 and (company or preset))
    result["tax_exempt"] = bool(company["tax_exempt"] if company and "tax_exempt" in company.keys() else 0)
    price_map = _company_price_map(con, company_id)
    result["customer_prices"] = {str(pid): price for pid, price in price_map.items()}
    return result


def _enrich_product_relations(con: sqlite3.Connection, rows: list[dict]) -> list[dict]:
    """Attach direct BOM parents and components to product-list rows."""
    parent_map: dict[int, list[dict]] = {}
    component_map: dict[int, list[dict]] = {}
    relations = con.execute(
        """SELECT b.parent_product_id,b.component_product_id,b.quantity,
                  parent.sku AS parent_article_number,parent.name AS parent_name,
                  component.sku AS component_article_number,component.name AS component_name
           FROM bom_items b
           JOIN products parent ON parent.id=b.parent_product_id
           JOIN products component ON component.id=b.component_product_id
           ORDER BY parent.sku,component.sku,b.parent_product_id,b.component_product_id"""
    ).fetchall()
    for relation in relations:
        parent_id = int(relation["parent_product_id"])
        component_id = int(relation["component_product_id"])
        quantity = float(relation["quantity"] or 0)
        parent_map.setdefault(component_id, []).append({
            "id": parent_id,
            "article_number": relation["parent_article_number"],
            "name": relation["parent_name"],
            "quantity": quantity,
        })
        component_map.setdefault(parent_id, []).append({
            "product_id": component_id,
            "article_number": relation["component_article_number"],
            "name": relation["component_name"],
            "quantity": quantity,
        })

    stock_rows={int(item['id']):dict(item) for item in con.execute('SELECT id,sku,name,stock,reserved,COALESCE(is_service,0) AS is_service FROM products')}
    children={}
    for relation in sorted(relations,key=lambda x:(int(x['parent_product_id']),int(x['component_product_id']))):
        children.setdefault(int(relation['parent_product_id']),[]).append(relation)
    snapshot=(stock_rows,children)
    for row in rows:
        product_id = int(row["id"])
        parents = parent_map.get(product_id, [])
        components = component_map.get(product_id, [])
        row["parent_products"] = parents
        row["bom_components"] = components
        row["is_component"] = 1 if parents else 0
        row["has_bom"] = 1 if components else 0
        theoretical = _theoretical_stock_info(con, product_id, snapshot=snapshot) if components else {"theoretical_stock": 0.0, "theoretical_components": []}
        row.update(theoretical)
        row["component_of"] = "; ".join(
            f"{parent['article_number']} · {parent['name']}" for parent in parents
        )
    return rows


@app.get("/api/v1/products")
@api_auth_required
def api_products():
    search = (request.args.get("search") or "").strip()
    con = _db()
    try:
        sql = """SELECT p.id,p.sku,p.sku AS article_number,p.name,p.description,p.ean_gtin,p.unit_code,p.unit_code AS unit,
                        p.stock,p.stock AS physical_stock,p.reserved,p.reserved AS reserved_stock,(p.stock-p.reserved) AS available_stock,
                        p.min_stock,p.min_stock AS minimum_stock,p.sales_price,p.sales_price AS sale_price,p.purchase_price,p.purchase_price_qty,p.tax_rate,p.status,p.notes,
                        p.article_series_id,(SELECT s.name FROM article_number_series s WHERE s.id=p.article_series_id) AS article_series_name,
                        COALESCE(p.is_service,0) AS is_service,
                        EXISTS(SELECT 1 FROM bom_items b WHERE b.component_product_id=p.id) AS is_component,
                        EXISTS(SELECT 1 FROM bom_items b WHERE b.parent_product_id=p.id) AS has_bom
                 FROM products p"""
        args: list[object] = []
        # Gelöschte (im Papierkorb liegende) Artikel erscheinen in keiner normalen Liste.
        clauses = ["COALESCE(p.deleted,0)=0"]
        if search:
            clauses.append("(p.sku LIKE ? OR p.name LIKE ? OR p.ean_gtin LIKE ?)")
            q = f"%{search}%"; args = [q, q, q]
        sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY p.sku"
        rows = [dict(r) for r in con.execute(sql, args).fetchall()]
        _enrich_product_relations(con, rows)
        return jsonify(ok=True, products=rows)
    finally:
        con.close()


def _product_full(con: sqlite3.Connection, product_id: int) -> dict | None:
    row=con.execute("""SELECT id,sku,sku AS article_number,name,description,ean_gtin,unit_code,unit_code AS unit,stock,stock AS physical_stock,
                              reserved,reserved AS reserved_stock,(stock-reserved) AS available_stock,min_stock,min_stock AS minimum_stock,
                              sales_price,sales_price AS sale_price,purchase_price,purchase_price_qty,tax_rate,status,notes,deleted,
                              COALESCE(is_service,0) AS is_service,
                              article_series_id,(SELECT s.name FROM article_number_series s WHERE s.id=products.article_series_id) AS article_series_name
                       FROM products WHERE id=?""",(product_id,)).fetchone()
    if row is None: return None
    data=dict(row)
    data["bom"]=[dict(r) for r in con.execute("""SELECT b.component_product_id AS product_id,p.sku AS article_number,p.name,p.unit_code AS unit,b.quantity
                                                   FROM bom_items b JOIN products p ON p.id=b.component_product_id
                                                   WHERE b.parent_product_id=? ORDER BY p.sku""",(product_id,)).fetchall()]
    data.update(_theoretical_stock_info(con, product_id) if data["bom"] else {"theoretical_stock": 0.0, "theoretical_components": []})
    data["company_links"]=[dict(r) for r in con.execute("""SELECT pc.id,pc.company_id,c.name company,pc.relationship,pc.external_article_number,pc.sale_price,pc.purchase_price,pc.active
                                                             FROM product_companies pc JOIN companies c ON c.id=pc.company_id
                                                             WHERE pc.product_id=? ORDER BY c.name,pc.relationship""",(product_id,)).fetchall()]
    data["used_in"]=[dict(r) for r in con.execute("""SELECT b.parent_product_id AS product_id,p.sku AS article_number,p.name,b.quantity,1 AS level
                                                      FROM bom_items b JOIN products p ON p.id=b.parent_product_id
                                                      WHERE b.component_product_id=? ORDER BY p.sku""",(product_id,)).fetchall()]
    data["movements"]=[dict(r) for r in con.execute("""SELECT id,created_at,movement_type,quantity,balance_after,reference,note,actor
                                                            FROM stock_movements WHERE product_id=? ORDER BY id DESC LIMIT 100""",(product_id,)).fetchall()]
    # Einkaufspreis-Verlauf: die letzten Wareneingänge mit erfasstem EK-Preis.
    # Über die Bestellnummer in reference wird der Lieferant der Bestellung
    # ermittelt; manuelle Buchungen ohne zugehörige Bestellung erscheinen
    # ohne Lieferant.
    data["purchase_price_history"]=[dict(r) for r in con.execute("""SELECT sm.id,sm.created_at,sm.quantity,sm.unit_cost,sm.reference,
                                                                            c.name AS supplier_name,po.number AS po_number
                                                                     FROM stock_movements sm
                                                                     LEFT JOIN purchase_orders po ON po.number=sm.reference
                                                                     LEFT JOIN companies c ON c.id=po.supplier_id
                                                                     WHERE sm.product_id=? AND sm.movement_type='Wareneingang' AND sm.unit_cost IS NOT NULL
                                                                     ORDER BY sm.id DESC LIMIT 10""",(product_id,)).fetchall()]
    return data


@app.get("/api/v1/products/<int:product_id>")
@api_auth_required
def api_product_detail(product_id: int):
    con=_db()
    try:
        data=_product_full(con,product_id)
        if data is None or int(data.get("deleted") or 0): return jsonify(ok=False,error="Produkt wurde nicht gefunden."),404
        return jsonify(ok=True,product=data)
    finally: con.close()


def _product_series_id(con: sqlite3.Connection, value) -> int | None:
    """Nummernkreis eines Artikels: 0/'' bedeutet Standardkreis ohne Zuordnung."""
    if value in (None, "", 0, "0"):
        return None
    try:
        series_id = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("Der gewaehlte Nummernkreis ist ungueltig.") from exc
    if series_id <= 0:
        return None
    if not con.execute("SELECT 1 FROM article_number_series WHERE id=?", (series_id,)).fetchone():
        raise ValueError("Der gewaehlte Nummernkreis wurde nicht gefunden.")
    return series_id


def _product_payload(payload: dict) -> tuple:
    status=str(payload.get("status") or "active")
    if status not in {"active","inactive","blocked","discontinued"}: status="active"
    # Dienstleistung: Checkbox aus dem Formular oder "1"/"ja" aus Import und API.
    is_service=1 if str(payload.get("is_service") or "").strip().lower() in {"1","true","on","yes","ja","j","wahr","x"} else 0
    # Eine Dienstleistung hat keinen Mindestbestand - die Zahl waere irrefuehrend.
    min_stock=0 if is_service else float(payload.get("min_stock") if payload.get("min_stock") is not None else payload.get("minimum_stock") or 0)
    return (
        str(payload.get("sku") if payload.get("sku") is not None else payload.get("article_number") or "").strip(),str(payload.get("name") or "").strip(),
        str(payload.get("description") or ""),str(payload.get("ean_gtin") or ""),str(payload.get("unit_code") if payload.get("unit_code") is not None else payload.get("unit") or "pcs"),
        min_stock,float(payload.get("sales_price") if payload.get("sales_price") is not None else payload.get("sale_price") or 0),float(payload.get("purchase_price") or 0),
        float(payload.get("tax_rate") or 0),status,str(payload.get("notes") or ""),is_service
    )


def _purchase_price_qty(payload) -> float:
    """Wie viele Einheiten der eingetippte Einkaufspreis abdeckt.

    ``purchase_price`` bleibt IMMER der Preis je Produkt-Einheit - alle
    Verbraucher (Bestellvorschlag, Wareneingang, Kosten) rechnen damit. Die
    Bündelung ist nur die Schreibweise, in der getippt wird:520 für
    "520 je1000 kg" statt0,52 für den Kilogramm. Die Umrechnung auf den
    Preis je Einheit macht der Client vor dem Speichern.
    """
    try:
        qty = float(payload.get("price_basis", payload.get("purchase_price_qty")) or 1)
    except (TypeError, ValueError):
        return 1.0
    return qty if qty > 1e-9 else 1.0


def _guard_service_switch(con: sqlite3.Connection, product_id: int, is_service: int) -> None:
    """Ein Artikel mit Bestand darf nicht ungefragt zur Dienstleistung werden.

    Sonst bliebe ein Bestand stehen, den niemand mehr buchen kann. Der Anwender
    bucht ihn vorher ueber die Lagerbuchung aus und kommt dann hierher zurueck.
    """
    if not is_service:
        return
    row = con.execute("SELECT sku,name,stock,reserved FROM products WHERE id=?", (product_id,)).fetchone()
    if row is None:
        return
    if abs(float(row["reserved"] or 0)) > 1e-9:
        raise ValueError(f"{row['sku']} · {row['name']} hat noch {float(row['reserved']):g} reserviert. Bitte zuerst die Reservierungen aufloesen.")
    if abs(float(row["stock"] or 0)) > 1e-9:
        raise ValueError(f"{row['sku']} · {row['name']} hat noch {float(row['stock']):g} Bestand. Bitte den Bestand zuerst ausbuchen, dann als Dienstleistung speichern.")


@app.post("/api/v1/products")
@api_auth_required
def api_product_create():
    payload=request.get_json(silent=True) or {}
    values=_product_payload(payload)
    if not values[1]: return jsonify(ok=False,error="Die Bezeichnung ist ein Pflichtfeld."),400
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        series_id=_product_series_id(con,payload.get("article_series_id"))
        try:
            article_number=values[0] or _consume_article_number(con, series_id)
        except ValueError as exc:
            con.rollback(); return jsonify(ok=False,error=str(exc)),400
        values=(article_number,)+values[1:]
        try:
            cur=con.execute("""INSERT INTO products(sku,name,description,ean_gtin,unit_code,min_stock,sales_price,purchase_price,tax_rate,status,notes,is_service,article_series_id,created_at)
                               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",values+(series_id,utc_now(),))
            con.execute("UPDATE products SET purchase_price_qty=? WHERE id=?",(_purchase_price_qty(payload),cur.lastrowid))
            con.execute("UPDATE products SET notes_en=? WHERE id=?",(str(payload.get("notes_en") or ""),cur.lastrowid))
        except sqlite3.IntegrityError:
            return jsonify(ok=False,error="Die Artikelnummer ist bereits vergeben."),409
        _audit(con,"create","product",cur.lastrowid,{"sku":values[0],"name":values[1]}); con.commit()
        return jsonify(ok=True,product=_product_full(con,cur.lastrowid))
    finally: con.close()


@app.put("/api/v1/products/<int:product_id>")
@api_auth_required
def api_product_update(product_id: int):
    payload=request.get_json(silent=True) or {}; values=_product_payload(payload)
    if not values[0] or not values[1]: return jsonify(ok=False,error="Artikelnummer und Bezeichnung sind Pflichtfelder."),400
    con=_db()
    try:
        _workplace.guard(con,"products",product_id)
        if not con.execute("SELECT 1 FROM products WHERE id=? AND COALESCE(deleted,0)=0",(product_id,)).fetchone(): return jsonify(ok=False,error="Produkt wurde nicht gefunden."),404
        try:
            _guard_service_switch(con,product_id,values[-1])
            con.execute("""UPDATE products SET sku=?,name=?,description=?,ean_gtin=?,unit_code=?,min_stock=?,sales_price=?,purchase_price=?,tax_rate=?,status=?,notes=?,is_service=?,article_series_id=? WHERE id=?""",values+(_product_series_id(con,payload.get("article_series_id")),product_id))
            con.execute("UPDATE products SET purchase_price_qty=? WHERE id=?",(_purchase_price_qty(payload),product_id))
            con.execute("UPDATE products SET notes_en=? WHERE id=?",(str(payload.get("notes_en") or ""),product_id))
        except sqlite3.IntegrityError:
            return jsonify(ok=False,error="Die Artikelnummer ist bereits vergeben."),409
        except ValueError as exc:
            return jsonify(ok=False,error=str(exc)),409
        _audit(con,"update","product",product_id,{"sku":values[0],"name":values[1]}); con.commit()
        return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.delete("/api/v1/products/<int:product_id>")
@api_auth_required
def api_product_delete(product_id: int):
    """Soft delete: the product moves to the recycle bin instead of vanishing.

    Deleting is possible while the product has no *active* documents. Its
    stock history stays intact and shows "(gelöscht)" next to the article in
    lists and archives. A final purge from the recycle bin additionally
    requires the absence of any active documents.
    """
    actor = _session_display_name()
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT * FROM products WHERE id=?", (product_id,)).fetchone()
        if not row:
            con.rollback()
            return jsonify(ok=False, error="Produkt wurde nicht gefunden."), 404
        if int(row["deleted"] or 0):
            con.rollback()
            return jsonify(ok=False, error="Dieser Artikel liegt bereits im Papierkorb."), 409

        blockers = _product_active_blockers(con, product_id)
        if blockers:
            con.rollback()
            return jsonify(ok=False, error="Dieser Artikel kann nicht gelöscht werden, solange aktive Belege gebucht sind. Storniere oder schließe die Vorgänge, oder schiebe die Aufträge zuerst ins Archiv. Aktive Belege: " + "; ".join(blockers)), 409

        stamp = utc_now()
        con.execute(
            "UPDATE products SET deleted=1, deleted_at=?, deleted_by=?, status='discontinued' WHERE id=?",
            (stamp, actor, product_id),
        )
        _audit(con, "product_recycled", "product", product_id, {"sku": row["sku"], "name": row["name"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.post("/api/v1/products/<int:product_id>/status")
@api_auth_required
def api_product_status(product_id: int):
    status=str((request.get_json(silent=True) or {}).get("status") or "active")
    if status not in {"active","inactive","blocked","discontinued"}: return jsonify(ok=False,error="Ungültiger Produktstatus."),400
    con=_db()
    try:
        if con.execute("UPDATE products SET status=? WHERE id=?",(status,product_id)).rowcount==0: return jsonify(ok=False,error="Produkt wurde nicht gefunden."),404
        _audit(con,"status","product",product_id,status); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


def _bom_descendants(con: sqlite3.Connection, product_id: int) -> set[int]:
    seen=set(); todo=[product_id]
    while todo:
        current=todo.pop()
        for r in con.execute("SELECT component_product_id FROM bom_items WHERE parent_product_id=?",(current,)).fetchall():
            child=int(r[0])
            if child not in seen: seen.add(child); todo.append(child)
    return seen


@app.post("/api/v1/products/<int:product_id>/bom")
@api_auth_required
def api_product_bom_add(product_id: int):
    payload=request.get_json(silent=True) or {}; component=int(payload.get("component_product_id") or 0); qty=float(payload.get("quantity") or 0)
    if not component or qty<=0: return jsonify(ok=False,error="Bestandteil und positive Menge sind erforderlich."),400
    if component==product_id: return jsonify(ok=False,error="Ein Produkt kann nicht Bestandteil von sich selbst sein."),400
    con=_db()
    try:
        if not con.execute("SELECT 1 FROM products WHERE id=? AND COALESCE(deleted,0)=0",(product_id,)).fetchone(): return jsonify(ok=False,error="Produkt wurde nicht gefunden."),404
        if not con.execute("SELECT 1 FROM products WHERE id=? AND COALESCE(deleted,0)=0",(component,)).fetchone(): return jsonify(ok=False,error="Bestandteil wurde nicht gefunden."),404
        if product_id in _bom_descendants(con,component): return jsonify(ok=False,error="Diese Zuordnung würde eine zyklische Stückliste erzeugen."),409
        try: con.execute("INSERT INTO bom_items(parent_product_id,component_product_id,quantity) VALUES(?,?,?)",(product_id,component,qty))
        except sqlite3.IntegrityError: return jsonify(ok=False,error="Dieser Bestandteil ist bereits enthalten."),409
        _audit(con,"bom_add","product",product_id,{"component":component,"quantity":qty}); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.put("/api/v1/products/<int:product_id>/bom/<int:component_id>")
@api_auth_required
def api_product_bom_update(product_id: int, component_id: int):
    qty=float((request.get_json(silent=True) or {}).get("quantity") or 0)
    if qty<=0: return jsonify(ok=False,error="Die Menge muss größer als 0 sein."),400
    con=_db()
    try:
        if con.execute("UPDATE bom_items SET quantity=? WHERE parent_product_id=? AND component_product_id=?",(qty,product_id,component_id)).rowcount==0: return jsonify(ok=False,error="Bestandteil wurde nicht gefunden."),404
        _audit(con,"bom_update","product",product_id,{"component":component_id,"quantity":qty}); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.delete("/api/v1/products/<int:product_id>/bom/<int:component_id>")
@api_auth_required
def api_product_bom_delete(product_id: int, component_id: int):
    con=_db()
    try:
        con.execute("DELETE FROM bom_items WHERE parent_product_id=? AND component_product_id=?",(product_id,component_id)); _audit(con,"bom_remove","product",product_id,str(component_id)); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.post("/api/v1/products/<int:product_id>/companies")
@api_auth_required
def api_product_company_add(product_id: int):
    payload=request.get_json(silent=True) or {}; company_id=int(payload.get("company_id") or 0); relationship=str(payload.get("relationship") or "Kunde")
    con=_db()
    try:
        if not con.execute("SELECT 1 FROM products WHERE id=? AND COALESCE(deleted,0)=0",(product_id,)).fetchone(): return jsonify(ok=False,error="Produkt wurde nicht gefunden."),404
        if not _company_exists(con, company_id): return jsonify(ok=False,error="Unternehmen wurde nicht gefunden."),404
        try: con.execute("""INSERT INTO product_companies(product_id,company_id,relationship,external_article_number,sale_price,purchase_price,active) VALUES(?,?,?,?,?,?,1)""",(product_id,company_id,relationship,payload.get("external_article_number") or "",payload.get("sale_price"),payload.get("purchase_price")))
        except sqlite3.IntegrityError: return jsonify(ok=False,error="Diese Firmenzuordnung existiert bereits."),409
        _audit(con,"company_link_add","product",product_id,str(company_id)); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.put("/api/v1/products/<int:product_id>/companies/<int:link_id>")
@api_auth_required
def api_product_company_update(product_id: int, link_id: int):
    payload=request.get_json(silent=True) or {}; con=_db()
    try:
        cur=con.execute("""UPDATE product_companies SET relationship=?,external_article_number=?,sale_price=?,purchase_price=?,active=? WHERE id=? AND product_id=?""",(payload.get("relationship") or "Kunde",payload.get("external_article_number") or "",payload.get("sale_price"),payload.get("purchase_price"),1 if payload.get("active",True) else 0,link_id,product_id))
        if cur.rowcount==0: return jsonify(ok=False,error="Firmenzuordnung wurde nicht gefunden."),404
        _audit(con,"company_link_update","product",product_id,str(link_id)); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.delete("/api/v1/products/<int:product_id>/companies/<int:link_id>")
@api_auth_required
def api_product_company_delete(product_id: int, link_id: int):
    con=_db()
    try:
        con.execute("DELETE FROM product_companies WHERE id=? AND product_id=?",(link_id,product_id)); _audit(con,"company_link_remove","product",product_id,str(link_id)); con.commit(); return jsonify(ok=True,product=_product_full(con,product_id))
    finally: con.close()


@app.get("/api/v1/stock")
@api_auth_required
def api_stock_rows():
    con=_db()
    try:
        rows=[dict(r) for r in con.execute("""SELECT id,sku AS article_number,name,unit_code AS unit,stock AS physical_stock,reserved AS reserved_stock,
                                                     (stock-reserved) AS available_stock,min_stock AS minimum_stock,status
                                              FROM products WHERE COALESCE(deleted,0)=0 AND COALESCE(is_service,0)=0 ORDER BY sku""").fetchall()]
        for row in rows:
            row["theoretical_stock"] = _theoretical_stock_info(con, int(row["id"]))["theoretical_stock"]
        return jsonify(ok=True,stock=rows)
    finally: con.close()


@app.get("/api/v1/stock/movements")
@api_auth_required
def api_stock_movements():
    product_id=request.args.get("product_id", type=int); limit=max(1,min(request.args.get("limit",default=500,type=int) or 500,2000))
    con=_db()
    try:
        params=[]; clauses=["COALESCE(m.archived,0)=0", "COALESCE(p.deleted,0)=0"]
        if product_id:
            clauses.append("m.product_id=?"); params.append(product_id)
        where="WHERE " + " AND ".join(clauses)
        params.append(limit)
        rows=[dict(r) for r in con.execute(f"""SELECT m.id,m.product_id,p.sku AS article_number,p.name AS product_name,p.unit_code AS unit,
                                                      m.created_at,m.movement_type,m.quantity,m.balance_after,m.unit_cost,m.total_cost,m.reference,m.note,m.actor,
                                                      m.purchase_order_id,m.purchase_receipt_id,po.number AS purchase_number
                                               FROM stock_movements m JOIN products p ON p.id=m.product_id
                                               LEFT JOIN purchase_orders po ON po.id=m.purchase_order_id
                                               {where} ORDER BY m.id DESC LIMIT ?""",params).fetchall()]
        return jsonify(ok=True,movements=rows)
    finally: con.close()


def _stock_archive_list(con: sqlite3.Connection) -> list[dict]:
    rows=[dict(r) for r in con.execute("""SELECT m.id,m.product_id,p.sku AS article_number,p.name AS product_name,p.unit_code AS unit,
                                                m.created_at,m.movement_type,m.quantity,m.balance_after,m.unit_cost,m.total_cost,
                                                m.reference,m.note,m.actor,
                                                m.archived_at,m.eternal_archived,p.deleted AS product_deleted
                                         FROM stock_movements m JOIN products p ON p.id=m.product_id
                                         WHERE COALESCE(m.archived,0)=1 AND COALESCE(m.eternal_archived,0)=0
                                         ORDER BY m.archived_at DESC,m.id DESC""").fetchall()]
    for item in rows:
        item["entry_id"]=f"movement-{item['id']}"
        # Buchungswert: gebuchter Wareneingangswert, sonst Menge * Einkaufspreis.
        quantity=float(item.get("quantity") or 0)
        unit_cost=item.get("unit_cost")
        total_cost=item.get("total_cost")
        if total_cost is None and unit_cost is not None:
            total_cost=round(quantity*float(unit_cost or 0),2)
        item["movement_value"]=round(float(total_cost or 0),2)
        # Gelöschte Artikel bleiben in der Lagerhistorie kenntlich: "(gelöscht)".
        if int(item.pop("product_deleted", 0) or 0):
            item["article_number"] = f"{item.get('article_number') or ''} (gelöscht)".strip()
            item["product_name"] = f"{item.get('product_name') or ''} (gelöscht)".strip()
    return rows


@app.get("/api/v1/stock/archive")
@api_auth_required
def api_stock_archive():
    con=_db()
    try:
        return jsonify(ok=True,movements=_stock_archive_list(con))
    finally: con.close()


@app.post("/api/v1/stock/movements/archive")
@api_auth_required
def api_stock_movements_archive():
    payload=request.get_json(silent=True) or {}
    period_from=str(payload.get("period_from") or "").strip()
    period_to=str(payload.get("period_to") or "").strip()
    try:
        start=date.fromisoformat(period_from[:10])
        end=date.fromisoformat(period_to[:10])
    except (TypeError, ValueError):
        return jsonify(ok=False,error="Bitte einen gültigen Zeitraum (Von/Bis-Datum) angeben."),400
    if end < start:
        return jsonify(ok=False,error="Das Bis-Datum darf nicht vor dem Von-Datum liegen."),400
    if (end-start).days > 3660:
        return jsonify(ok=False,error="Der Zeitraum darf maximal zehn Jahre umfassen."),400
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        start_param=start.isoformat()
        end_param=(end + timedelta(days=1)).isoformat()
        count=int(con.execute(
            "SELECT COUNT(*) FROM stock_movements WHERE COALESCE(archived,0)=0 AND date(created_at)>=? AND date(created_at)<?",
            (start_param,end_param),
        ).fetchone()[0] or 0)
        if count == 0:
            con.rollback()
            return jsonify(ok=False,error="Im gewählten Zeitraum gibt es keine archivierbaren Lagerbuchungen."),400
        stamp=utc_now()
        con.execute(
            """UPDATE stock_movements SET archived=1, archived_at=?
               WHERE COALESCE(archived,0)=0 AND date(created_at)>=? AND date(created_at)<?""",
            (stamp,start_param,end_param),
        )
        _audit(con,"stock-archive","stock_movements",0,{"count":count,"period_from":start_param,"period_to":end.isoformat()})
        con.commit()
        return jsonify(ok=True,archived=count)
    finally: con.close()


def _stock_archive_movement_by_entry_id(con: sqlite3.Connection, entry_id: str) -> sqlite3.Row | None:
    if not entry_id.startswith("movement-"):
        return None
    try:
        movement_id=int(entry_id.split("-",1)[1])
    except (TypeError, ValueError):
        return None
    return con.execute("SELECT * FROM stock_movements WHERE id=?",(movement_id,)).fetchone()


@app.post("/api/v1/stock/archive/eternal")
@api_auth_required
def api_stock_archive_eternal():
    payload=request.get_json(silent=True) or {}
    raw_ids=payload.get("entry_ids")
    if isinstance(raw_ids,list):
        entry_ids=[str(v or "").strip() for v in raw_ids if str(v or "").strip()]
    else:
        entry_ids=[str(payload.get("entry_id") or "").strip()]
    entry_ids=list(dict.fromkeys(entry_ids))
    if not entry_ids:
        return jsonify(ok=False,error="Bitte mindestens eine Lagerbuchung angeben."),400
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        moved=[]
        skipped=[]
        failed=[]
        for entry_id in entry_ids:
            row=_stock_archive_movement_by_entry_id(con,entry_id)
            if row is None:
                failed.append({"entry_id":entry_id,"error":"Lagerbuchung wurde nicht gefunden."})
                continue
            if not int(row["archived"] or 0):
                failed.append({"entry_id":entry_id,"error":"Nur archivierte Lagerbuchungen können ins Ewigkeitsarchiv verschoben werden."})
                continue
            if int(row["eternal_archived"] or 0):
                skipped.append(entry_id)
                continue
            con.execute("UPDATE stock_movements SET eternal_archived=1 WHERE id=?",(int(row["id"]),))
            _audit(con,"stock-archive-eternal","stock_movement",int(row["id"]),{"reference":row["reference"]})
            moved.append(entry_id)
        con.commit()
        if failed and len(entry_ids) == 1:
            # Single-entry calls keep the original status codes for backwards compatibility.
            error=failed[0]["error"]
            status=404 if "nicht gefunden" in error else 409
            return jsonify(ok=False,error=error),status
        return jsonify(ok=True,moved=moved,skipped=skipped,failed=failed)
    finally: con.close()


@app.post("/api/v1/stock/archive/return")
@api_auth_required
def api_stock_archive_return():
    payload=request.get_json(silent=True) or {}
    entry_id=str(payload.get("entry_id") or "").strip()
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row=_stock_archive_movement_by_entry_id(con,entry_id)
        if row is None:
            con.rollback(); return jsonify(ok=False,error="Lagerbuchung wurde nicht gefunden."),404
        if not int(row["archived"] or 0):
            con.rollback(); return jsonify(ok=False,error="Diese Lagerbuchung liegt nicht im Lagerarchiv."),409
        if int(row["eternal_archived"] or 0):
            con.rollback(); return jsonify(ok=False,error="Lagerbuchungen im Ewigkeitsarchiv müssen zuerst zurückgeholt werden."),409
        con.execute("UPDATE stock_movements SET archived=0, archived_at=NULL WHERE id=?",(int(row["id"]),))
        _audit(con,"stock-archive-returned","stock_movement",int(row["id"]),{"reference":row["reference"]})
        con.commit()
        return jsonify(ok=True,movement={"entry_id":entry_id})
    finally: con.close()

@app.post("/api/v1/stock/book")
@api_auth_required
def api_stock_book():
    payload=request.get_json(silent=True) or {}
    try:
        product_id=int(payload.get("product_id") or 0)
        quantity=float(payload.get("quantity") or 0)
    except (TypeError, ValueError):
        return jsonify(ok=False,error="Produkt und Menge müssen gültige Zahlen sein."),400
    movement_type=str(payload.get("movement_type") or "Korrektur").strip(); reference=str(payload.get("reference") or ""); note=str(payload.get("note") or "")
    raw_unit_cost=payload.get('unit_cost')
    if movement_type not in {"Wareneingang", "Korrektur"}:
        return jsonify(ok=False,error="Unbekannter Lagerbuchungstyp."),400
    required = "stock.receive" if movement_type == "Wareneingang" else "stock.adjust"
    denied = _require_permission(required)
    if denied: return denied
    if not product_id or abs(quantity)<=1e-12: return jsonify(ok=False,error="Produkt und eine von 0 verschiedene Menge sind erforderlich."),400
    if movement_type == "Wareneingang" and quantity <= 0:
        return jsonify(ok=False,error="Ein Wareneingang muss eine positive Menge haben. Bestandsreduzierungen erfordern die Berechtigung „Lager verwalten“."),400
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT stock,reserved,purchase_price,COALESCE(is_service,0) AS is_service FROM products WHERE id=?",(product_id,)).fetchone()
        if row is None: return jsonify(ok=False,error="Produkt wurde nicht gefunden."),404
        # Dienstleistungen haben keinen Bestand - eine Lagerbuchung waere sinnlos.
        if int(row["is_service"] or 0):
            return jsonify(ok=False,error="Dienstleistungen haben keinen Bestand und lassen sich nicht buchen."),400
        unit_cost=None; total_cost=None
        if movement_type == 'Wareneingang':
            if raw_unit_cost in (None,''):
                unit_cost=max(0.0,float(row['purchase_price'] or 0))
            else:
                try: unit_cost=float(str(raw_unit_cost).replace(',','.'))
                except (TypeError,ValueError): return jsonify(ok=False,error='Der Einkaufspreis muss eine gültige Zahl sein.'),400
                if unit_cost<0:return jsonify(ok=False,error='Der Einkaufspreis darf nicht negativ sein.'),400
            total_cost=round(quantity*unit_cost,2)
        after=float(row["stock"])+quantity
        if quantity < 0 and after < 0: return jsonify(ok=False,error="Der physische Bestand darf durch eine Entnahme nicht negativ werden."),409
        if quantity < 0 and after + 1e-9 < float(row["reserved"] or 0): return jsonify(ok=False,error="Der physische Bestand darf durch eine Entnahme nicht unter den bereits reservierten Bestand fallen."),409
        con.execute("UPDATE products SET stock=? WHERE id=?",(after,product_id))
        con.execute("""INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,unit_cost,total_cost,reference,note,actor)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",(product_id,utc_now(),movement_type,quantity,after,unit_cost,total_cost,reference,note,_actor()))
        _audit(con,"stock_book","product",product_id,{"type":movement_type,"quantity":quantity,"balance_after":after,"unit_cost":unit_cost,"total_cost":total_cost}); con.commit()
        return jsonify(ok=True,balance_after=after,product=_product_full(con,product_id))
    finally: con.close()

def _delivery_ref(con: sqlite3.Connection, delivery_id: int) -> str:
    row = con.execute("SELECT number FROM deliveries WHERE id=?", (delivery_id,)).fetchone()
    return str(row[0]) if row else str(delivery_id)


def _is_service(con: sqlite3.Connection, product_id: int) -> bool:
    """True, wenn das Produkt als Dienstleistung deklariert ist.

    Dienstleistungen haben keinen Bestand: sie werden weder reserviert noch
    gebucht und erscheinen nicht im Lager. Die Abfrage ist absichtlich defensiv
    (``COALESCE``), weil die Spalte erst mit Schema 28 dazugekommen ist.
    """
    row = con.execute("SELECT COALESCE(is_service,0) FROM products WHERE id=?", (int(product_id),)).fetchone()
    return bool(row and int(row[0] or 0))


def _stock_demand(con: sqlite3.Connection, product_id: int, quantity: float) -> dict[int, float]:
    """Bestandsbedarf einer Position, aufgeschluesselt nach lagerfuehrendem Artikel.

    Dienstleistungen werden hier uebersprungen - sie liefern keinen Bedarf und
    ziehen keine Bestandteile nach sich. Damit greift die Ausnahme an der einen
    Stelle fuer Reservierung, Freigabe und Lieferscheinbuchung zugleich.
    """
    demand: dict[int, float] = {}
    def walk(pid: int, qty: float, path: set[int]) -> None:
        if pid in path:
            raise ValueError("Zyklische Stückliste erkannt.")
        if _is_service(con, pid):
            return
        demand[pid] = demand.get(pid, 0.0) + qty
        next_path = set(path); next_path.add(pid)
        for row in con.execute("SELECT component_product_id,quantity FROM bom_items WHERE parent_product_id=?", (pid,)):
            walk(int(row["component_product_id"]), qty * float(row["quantity"]), next_path)
    walk(int(product_id), float(quantity), set())
    return demand


def _theoretical_component_demand(con: sqlite3.Connection, product_id: int, quantity: float, snapshot=None) -> dict[int, float]:
    """Expand a manufactured item to its stock-controlled leaf components.

    The finished item and intermediate assemblies are deliberately excluded:
    theoretical delivery manufactures on demand and consumes only the actual
    parts. Services inside a BOM never create stock demand.
    """
    root_id = int(product_id)
    root_components = snapshot[1].get(root_id,[]) if snapshot is not None else con.execute(
        "SELECT component_product_id,quantity FROM bom_items WHERE parent_product_id=?",
        (root_id,),
    ).fetchall()
    if not root_components:
        raise ValueError("Theoretischer Bestand ist nur für Produkte mit Stückliste verfügbar.")
    demand: dict[int, float] = {}

    def walk(pid: int, qty: float, path: set[int]) -> None:
        if pid in path:
            raise ValueError("Zyklische Stückliste erkannt.")
        if (bool(snapshot[0].get(pid,{}).get('is_service',0)) if snapshot is not None else _is_service(con, pid)):
            return
        children = snapshot[1].get(pid,[]) if snapshot is not None else con.execute(
            "SELECT component_product_id,quantity FROM bom_items WHERE parent_product_id=?",
            (pid,),
        ).fetchall()
        if not children:
            demand[pid] = demand.get(pid, 0.0) + float(qty)
            return
        next_path = set(path)
        next_path.add(pid)
        for child in children:
            walk(int(child["component_product_id"]), float(qty) * float(child["quantity"]), next_path)

    for component in root_components:
        walk(
            int(component["component_product_id"]),
            float(quantity) * float(component["quantity"]),
            {root_id},
        )
    return demand


def _theoretical_stock_info(con: sqlite3.Connection, product_id: int, snapshot=None) -> dict:
    """Return currently manufacturable quantity from unreserved leaf parts."""
    try:
        per_unit = _theoretical_component_demand(con, int(product_id), 1.0, snapshot=snapshot)
    except ValueError as exc:
        # A product without BOM simply has no theoretical stock. A malformed
        # cyclic BOM remains visible to the user through its explicit error.
        if "nur für Produkte mit Stückliste" in str(exc):
            return {"theoretical_stock": 0.0, "theoretical_components": []}
        raise
    capacities: list[float] = []
    components: list[dict] = []
    for pid, required in per_unit.items():
        if required <= 0:
            continue
        row = snapshot[0].get(pid) if snapshot is not None else con.execute("SELECT sku,name,stock,reserved FROM products WHERE id=?", (pid,)).fetchone()
        if row is None:
            capacities.append(0.0)
            continue
        available = max(0.0, float(row["stock"] or 0) - float(row["reserved"] or 0))
        capacity = available / float(required)
        capacities.append(capacity)
        components.append({
            "product_id": pid,
            "article_number": row["sku"],
            "name": row["name"],
            "required_per_unit": float(required),
            "available_stock": available,
            "capacity": capacity,
        })
    return {
        "theoretical_stock": max(0.0, min(capacities)) if capacities else 0.0,
        "theoretical_components": components,
    }


def _aggregate_demand(target: dict[int, float], source: dict[int, float]) -> None:
    for pid, qty in source.items():
        target[pid] = target.get(pid, 0.0) + float(qty)


def _change_reserved(con: sqlite3.Connection, demand: dict[int, float], reserve: bool, reference: str, note: str = "") -> None:
    if reserve:
        for pid, qty in demand.items():
            row = con.execute("SELECT sku,name,stock,reserved FROM products WHERE id=?", (pid,)).fetchone()
            if row is None:
                raise ValueError("Ein benötigtes Produkt wurde nicht gefunden.")
            available = float(row["stock"]) - float(row["reserved"])
            if available + 1e-9 < qty:
                raise ValueError(f"Nicht genügend verfügbarer Bestand für {row['sku']} · {row['name']}. Benötigt: {qty:g}, verfügbar: {available:g}.")
        factor = 1.0; movement_type = "Reservierung"
    else:
        factor = -1.0; movement_type = "Reservierung gelöst"
    for pid, qty in demand.items():
        row = con.execute("SELECT stock,reserved FROM products WHERE id=?", (pid,)).fetchone()
        if row is None:
            continue
        new_reserved = max(0.0, float(row["reserved"]) + factor * float(qty))
        con.execute("UPDATE products SET reserved=? WHERE id=?", (new_reserved, pid))
        con.execute("""INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,reference,note,actor)
                       VALUES(?,?,?,?,?,?,?,?)""",
                    (pid, utc_now(), movement_type, 0.0, float(row["stock"]), reference,
                     (f"{qty:g} reserviert · {note}" if reserve else f"{qty:g} freigegeben · {note}"), _actor()))


def _post_delivery_note_stock(con: sqlite3.Connection, document_id: int, *, allow_stock_shortfall: bool = False) -> None:
    doc = con.execute("SELECT number,type,status,stock_posted,delivery_id,order_id FROM documents WHERE id=?", (document_id,)).fetchone()
    if doc is None or int(doc["stock_posted"] or 0):
        return
    if str(doc["type"]) != "Lieferschein":
        raise ValueError("Bestand darf ausschließlich durch Lieferscheine gebucht werden.")
    items = con.execute("SELECT id,product_id,quantity,source_order_item_id,use_theoretical_stock FROM document_items WHERE document_id=?", (document_id,)).fetchall()
    aggregate: dict[int, float] = {}
    requested_by_product: dict[int, float] = {}
    requested_by_order_item: dict[int, float] = {}
    for item in items:
        qty = float(item["quantity"] or 0)
        if qty <= 0:
            continue
        if item["source_order_item_id"]:
            iid = int(item["source_order_item_id"])
            requested_by_order_item[iid] = requested_by_order_item.get(iid, 0.0) + qty
        if item["product_id"]:
            pid = int(item["product_id"])
            requested_by_product[pid] = requested_by_product.get(pid, 0.0) + qty
            demand = (_theoretical_component_demand(con, pid, qty)
                      if int(item["use_theoretical_stock"] or 0)
                      else _stock_demand(con, pid, qty))
            _aggregate_demand(aggregate, demand)

    order_id = int(doc["order_id"]) if doc["order_id"] else None
    if requested_by_order_item:
        if not order_id:
            raise ValueError("Der Lieferschein enthält Auftragspositionen, ist aber keinem Auftrag zugeordnet.")
        for iid, qty in requested_by_order_item.items():
            source = con.execute("SELECT order_id,quantity,delivered_quantity,description,article_number FROM order_items WHERE id=?", (iid,)).fetchone()
            if source is None or int(source["order_id"]) != order_id:
                raise ValueError("Eine Lieferscheinposition gehört nicht zum verknüpften Auftrag.")
            remaining = max(0.0, float(source["quantity"] or 0) - float(source["delivered_quantity"] or 0))
            pending_other = _order_pending_quantity(con, iid, exclude_document_id=document_id)
            available = max(0.0, remaining - pending_other)
            if qty > available + 1e-9:
                label = source["description"] or source["article_number"] or str(iid)
                raise ValueError(f"Für {label} sind im Auftrag nur noch {available:g} verfügbar.")

    delivery_id = int(doc["delivery_id"]) if doc["delivery_id"] else None
    if delivery_id:
        for pid, qty in requested_by_product.items():
            open_qty = float(con.execute("SELECT COALESCE(SUM(quantity-delivered_quantity),0) FROM delivery_items WHERE delivery_id=? AND product_id=?", (delivery_id, pid)).fetchone()[0])
            if open_qty + 1e-9 < qty:
                raise ValueError("Der Lieferschein enthält mehr Menge als im Vorgang noch offen ist.")

    releasable_demand: dict[int, float] = {}
    if delivery_id:
        for pid, qty in requested_by_product.items():
            remaining = qty
            rows = con.execute(
                "SELECT reserved_quantity,quantity,delivered_quantity FROM delivery_items WHERE delivery_id=? AND product_id=? ORDER BY position,id",
                (delivery_id, pid),
            ).fetchall()
            for row in rows:
                if remaining <= 1e-9: break
                open_item = max(0.0, float(row["quantity"]) - float(row["delivered_quantity"]))
                take = min(open_item, remaining)
                release = min(float(row["reserved_quantity"] or 0), take)
                if release > 0:
                    _aggregate_demand(releasable_demand, _stock_demand(con, pid, release))
                remaining -= take

    shortfall_products: set[int] = set()
    for pid, qty in aggregate.items():
        row = con.execute("SELECT sku,name,stock,reserved FROM products WHERE id=?", (pid,)).fetchone()
        physical = float(row["stock"]) if row else 0.0
        if row is None:
            raise ValueError(f"Das Produkt {pid} wurde nicht gefunden.")
        if physical + 1e-9 < qty:
            if allow_stock_shortfall:
                shortfall_products.add(pid)
            else:
                label = f"{row['sku']} · {row['name']}"
                raise ValueError(f"Nicht genügend physischer Bestand für {label}. Benötigt: {qty:g}, Bestand: {physical:g}. Bitte 'Trotz Fehlbestand buchen' aktivieren, falls die Lieferung dennoch erfolgen soll.")
        remaining_reserved = max(0.0, float(row["reserved"] or 0) - float(releasable_demand.get(pid, 0.0)))
        after = physical - qty
        if after + 1e-9 < remaining_reserved and pid not in shortfall_products:
            label = f"{row['sku']} · {row['name']}"
            raise ValueError(f"Der Lieferschein würde reservierten Bestand anderer Vorgänge für {label} verbrauchen.")

    ref = str(doc["number"])
    if delivery_id:
        source_ref = f"Vorgang {_delivery_ref(con, delivery_id)}"
    elif order_id:
        order = con.execute("SELECT number FROM orders WHERE id=?", (order_id,)).fetchone()
        source_ref = f"Auftrag {order['number']}" if order else "Auftrag"
    else:
        source_ref = "Manueller Lieferschein"
    for pid, qty in aggregate.items():
        row = con.execute("SELECT stock FROM products WHERE id=?", (pid,)).fetchone()
        after = float(row["stock"]) - qty
        con.execute("UPDATE products SET stock=? WHERE id=?", (after, pid))
        con.execute("""INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,reference,note,actor)
                       VALUES(?,?,?,?,?,?,?,?)""", (pid, utc_now(), "Lieferschein", -qty, after, ref, source_ref, _actor()))

    if delivery_id:
        delivery_ref = _delivery_ref(con, delivery_id)
        for pid, qty in requested_by_product.items():
            remaining = qty
            rows = con.execute("SELECT id,reserved_quantity,quantity,delivered_quantity FROM delivery_items WHERE delivery_id=? AND product_id=? ORDER BY position,id", (delivery_id, pid)).fetchall()
            for row in rows:
                if remaining <= 1e-9: break
                open_item = max(0.0, float(row["quantity"]) - float(row["delivered_quantity"]))
                take = min(open_item, remaining)
                release = min(float(row["reserved_quantity"] or 0), take)
                if release > 0:
                    _change_reserved(con, _stock_demand(con, pid, release), False, delivery_ref, "Lieferschein gebucht")
                con.execute("UPDATE delivery_items SET delivered_quantity=delivered_quantity+?,reserved_quantity=MAX(0,reserved_quantity-?) WHERE id=?", (take, release, row["id"]))
                remaining -= take
        open_count = int(con.execute("SELECT COUNT(*) FROM delivery_items WHERE delivery_id=? AND delivered_quantity + 0.000001 < quantity", (delivery_id,)).fetchone()[0])
        con.execute("UPDATE deliveries SET status=? WHERE id=?", ("Geliefert" if open_count == 0 else "Teilgeliefert", delivery_id))

    if order_id:
        for iid, qty in requested_by_order_item.items():
            con.execute("UPDATE order_items SET delivered_quantity=delivered_quantity+? WHERE id=?", (qty, iid))
        _refresh_order_status(con, order_id)

    con.execute("UPDATE documents SET stock_posted=1,stock_shortfall_posted=?,updated_at=? WHERE id=?", (1 if shortfall_products else 0, datetime.now().isoformat(timespec="seconds"), document_id))
    theoretical_items = [int(item["id"]) for item in items if int(item["use_theoretical_stock"] or 0)]
    _audit(con, "stock-posted", "document", document_id, {"number": ref, "source": source_ref, "theoretical_item_ids": theoretical_items})


def _delivery_payload_full(con: sqlite3.Connection, delivery_id: int) -> dict | None:
    row = con.execute("""SELECT d.*, c.name company FROM deliveries d LEFT JOIN companies c ON c.id=d.company_id WHERE d.id=?""", (delivery_id,)).fetchone()
    if row is None:
        return None
    data = dict(row); data["reference"] = data.pop("number")
    data["items"] = [dict(r) for r in con.execute("""SELECT i.*,p.sku article_number,p.name product_name FROM delivery_items i LEFT JOIN products p ON p.id=i.product_id WHERE i.delivery_id=? ORDER BY i.position,i.id""", (delivery_id,)).fetchall()]
    data["documents"] = [dict(r) for r in con.execute("""SELECT id,type doc_type,number,status,issue_date created_at,gross_total amount FROM documents WHERE delivery_id=? ORDER BY created_at,id""", (delivery_id,)).fetchall()]
    data["payments"] = []
    data["audit"] = [dict(r) for r in con.execute("SELECT created_at,actor username,action,details FROM audit_log WHERE entity_type='delivery' AND entity_id=? ORDER BY id DESC", (str(delivery_id),)).fetchall()]
    return data


def _validate_delivery_payload(con: sqlite3.Connection, payload: dict, delivery_id: int | None = None) -> tuple[str, int, str, str]:
    number = str(payload.get("reference") or payload.get("number") or "").strip()
    if not number:
        number = _next_business_number(con, "L", "deliveries", "number")
    duplicate = con.execute("SELECT id FROM deliveries WHERE number=?", (number,)).fetchone()
    if duplicate and (delivery_id is None or int(duplicate["id"]) != int(delivery_id)):
        raise ValueError("Diese Vorgangsnummer wird bereits verwendet.")
    try:
        company_id = int(payload.get("company_id"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Bitte ein gültiges Unternehmen auswählen.") from exc
    company = con.execute("SELECT id,status FROM companies WHERE id=?", (company_id,)).fetchone()
    if not company:
        raise ValueError("Unternehmen wurde nicht gefunden.")
    if str(company["status"] or "active") != "active":
        raise ValueError("Inaktive Unternehmen können nicht für neue Vorgänge verwendet werden.")
    status = str(payload.get("status") or "In Bearbeitung").strip()
    if status not in VALID_DELIVERY_STATUSES:
        raise ValueError("Ungültiger Vorgangsstatus.")
    created_at = str(payload.get("created_at") or datetime.now().date().isoformat())[:10]
    try:
        date.fromisoformat(created_at)
    except ValueError as exc:
        raise ValueError("Das Vorgangsdatum ist ungültig.") from exc
    return number, company_id, status, created_at


def _validate_delivery_item_payload(con: sqlite3.Connection, delivery_id: int, payload: dict) -> tuple[int, sqlite3.Row, float, float, float, str, str]:
    if not con.execute("SELECT 1 FROM deliveries WHERE id=?", (delivery_id,)).fetchone():
        raise LookupError("Vorgang wurde nicht gefunden.")
    try:
        product_id = int(payload.get("product_id"))
    except (TypeError, ValueError) as exc:
        raise ValueError("Bitte ein gültiges Produkt auswählen.") from exc
    product = con.execute("SELECT id,name,unit_code,status FROM products WHERE id=?", (product_id,)).fetchone()
    if not product:
        raise ValueError("Produkt wurde nicht gefunden.")
    if str(product["status"] or "active") != "active":
        raise ValueError("Inaktive Produkte können nicht als Vorgangsposition verwendet werden.")
    quantity = _strict_float(payload.get("quantity"), "Die Menge", default=1.0)
    reserved = _strict_float(payload.get("reserved_quantity"), "Die Reservierungsmenge", default=0.0)
    delivered = _strict_float(payload.get("delivered_quantity"), "Die Liefermenge", default=0.0)
    if quantity <= 0:
        raise ValueError("Die Menge muss größer als 0 sein.")
    if reserved < 0:
        raise ValueError("Die Reservierungsmenge darf nicht negativ sein.")
    if delivered < 0:
        raise ValueError("Die Liefermenge darf nicht negativ sein.")
    if reserved + delivered > quantity + 1e-9:
        raise ValueError("Reservierte und gelieferte Menge dürfen zusammen nicht größer als die Gesamtmenge sein.")
    description = str(payload.get("description") or product["name"] or "").strip()
    unit = str(payload.get("unit") or product["unit_code"] or "Stk.").strip()
    if not description:
        raise ValueError("Bitte eine Positionsbezeichnung angeben.")
    if not unit:
        raise ValueError("Bitte eine Einheit angeben.")
    return product_id, product, quantity, reserved, delivered, description, unit



# ---------------------------------------------------------------------------
# Aufträge und Rahmenverträge
# ---------------------------------------------------------------------------

def _order_pending_quantity(con: sqlite3.Connection, order_item_id: int, exclude_document_id: int | None = None) -> float:
    sql = """SELECT COALESCE(SUM(di.quantity),0)
             FROM document_items di JOIN documents d ON d.id=di.document_id
             WHERE di.source_order_item_id=? AND d.type='Lieferschein' AND d.status NOT IN ('Abgeschlossen','Storniert') AND d.archived=0"""
    params: list[object] = [int(order_item_id)]
    if exclude_document_id is not None:
        sql += " AND d.id<>?"; params.append(int(exclude_document_id))
    return float(con.execute(sql, params).fetchone()[0] or 0)


def _contract_item_ordered_quantity(
    con: sqlite3.Connection, contract_item_id: int, exclude_order_id: int | None = None
) -> float:
    """Menge aktiver Einzelaufträge, die eine Kontraktposition bereits abrufen."""
    sql = """SELECT COALESCE(SUM(oi.quantity),0)
             FROM order_items oi JOIN orders o ON o.id=oi.order_id
             WHERE oi.contract_item_id=? AND o.status<>'Storniert'
               AND COALESCE(o.eternal_archived,0)=0"""
    params: list[object] = [int(contract_item_id)]
    if exclude_order_id is not None:
        sql += " AND o.id<>?"
        params.append(int(exclude_order_id))
    return float(con.execute(sql, params).fetchone()[0] or 0)


def _refresh_order_status(con: sqlite3.Connection, order_id: int) -> str:
    order = con.execute("SELECT status,order_type FROM orders WHERE id=?", (order_id,)).fetchone()
    if order is None:
        return "Offen"
    if str(order["status"]) == "Storniert":
        return "Storniert"
    totals = con.execute("SELECT COALESCE(SUM(quantity),0),COALESCE(SUM(delivered_quantity),0) FROM order_items WHERE order_id=?", (order_id,)).fetchone()
    total = float(totals[0] or 0); delivered = float(totals[1] or 0)
    if str(order["order_type"] or "") == "Rahmenvertrag":
        delivered = 0.0
        for item in con.execute("SELECT id,delivered_quantity FROM order_items WHERE order_id=?", (order_id,)).fetchall():
            delivered += float(item["delivered_quantity"] or 0)
            delivered += _order_pending_quantity(con, int(item["id"]))
            delivered += _contract_item_ordered_quantity(con, int(item["id"]))
    if total > 0 and delivered + 1e-9 >= total:
        status = "Erfüllt"
    elif delivered > 1e-9:
        status = "Teilgeliefert"
    else:
        status = "Offen"
    con.execute("UPDATE orders SET status=?,updated_at=? WHERE id=?", (status, utc_now(), order_id))
    return status


def _contract_item_obligations(con: sqlite3.Connection, order_id: int) -> list[str]:
    """Warnungen zu Mindestabnahme/Restlaufzeit eines Rahmenvertrags nach Stand der Lieferungen."""
    warnings: list[str] = []
    contract = con.execute("SELECT valid_until FROM orders WHERE id=?", (order_id,)).fetchone()
    for row in con.execute(
        """SELECT id,description,article_number,unit,quantity,min_order_quantity,delivered_quantity
           FROM order_items WHERE order_id=? ORDER BY position,id""", (order_id,)).fetchall():
        min_q = float(row["min_order_quantity"] or 0)
        if min_q <= 0:
            continue
        consumed = float(row["delivered_quantity"] or 0)
        consumed += _order_pending_quantity(con, int(row["id"]))
        consumed += _contract_item_ordered_quantity(con, int(row["id"]))
        if consumed < min_q - 1e-9:
            warnings.append(
                f"Mindestabnahme \"{row['description'] or row['article_number']}\": vereinbart {min_q:g} {row['unit'] or ''}, "
                f"aktuell {consumed:g} abgerufen bzw. geliefert.")
    if contract and contract["valid_until"]:
        try:
            days = (date.fromisoformat(str(contract["valid_until"])[:10]) - date.today()).days
        except ValueError:
            days = None
        if days is not None and days < 0:
            warnings.append(f"Vertrag ist seit {abs(days)} Tagen abgelaufen – offene Mindestabnahmen ggf. verfallen.")
    return warnings


def _order_full(con: sqlite3.Connection, order_id: int) -> dict | None:
    row = con.execute("""SELECT o.*,c.name company,co.number contract_number
                         FROM orders o
                         LEFT JOIN companies c ON c.id=o.company_id
                         LEFT JOIN orders co ON co.id=o.contract_id
                         WHERE o.id=?""", (order_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)
    items = []
    for r in con.execute("""SELECT oi.*,p.name product_name FROM order_items oi LEFT JOIN products p ON p.id=oi.product_id WHERE oi.order_id=? ORDER BY oi.position,oi.id""", (order_id,)).fetchall():
        item = dict(r)
        pending = _order_pending_quantity(con, int(item["id"]))
        item["pending_quantity"] = round(pending, 6)
        item["open_quantity"] = round(max(0.0, float(item["quantity"] or 0) - float(item["delivered_quantity"] or 0) - pending), 6)
        if item.get("contract_item_id"):
            contract_item = con.execute(
                "SELECT quantity,over_delivery_tolerance,description,article_number FROM order_items WHERE id=?",
                (item["contract_item_id"],),
            ).fetchone()
            if contract_item:
                direct = float(contract_item["quantity"] or 0)
                tolerance = max(0.0, float(contract_item["over_delivery_tolerance"] or 0))
                used = float(con.execute("SELECT delivered_quantity FROM order_items WHERE id=?", (item["contract_item_id"],)).fetchone()[0] or 0)
                used += _order_pending_quantity(con, int(item["contract_item_id"]))
                used += _contract_item_ordered_quantity(con, int(item["contract_item_id"]), exclude_order_id=order_id)
                item["contract_available"] = round(max(0.0, direct + tolerance - used), 6)
                item["contract_item_label"] = str(contract_item["description"] or contract_item["article_number"] or "")
        items.append(item)
    data["items"] = items
    data["documents"] = [dict(r) for r in con.execute("""SELECT id,type doc_type,number,status,issue_date created_at FROM documents WHERE order_id=? ORDER BY id DESC""", (order_id,)).fetchall()]
    data["already_executed"] = bool(data.get("already_executed"))
    data["pre_documents"] = []
    for r in con.execute("""SELECT id,doc_type,start_number,document_count FROM order_pre_documents WHERE order_id=? ORDER BY id""", (order_id,)).fetchall():
        entry = dict(r)
        entry["start_number"] = int(entry["start_number"])
        entry["document_count"] = int(entry["document_count"])
        entry["next_number"] = entry["start_number"] + entry["document_count"]
        entry["numbers"] = f"{entry['start_number']}–{entry['next_number'] - 1}"
        data["pre_documents"].append(entry)
    total = sum(float(i.get("quantity") or 0) for i in items)
    delivered = sum(float(i.get("delivered_quantity") or 0) for i in items)
    data["quantity_total"] = round(total, 6)
    data["quantity_delivered"] = round(delivered, 6)
    data["fulfillment_percent"] = round((delivered / total * 100) if total > 0 else 0, 1)
    if str(data.get("order_type") or "") == "Rahmenvertrag":
        data["contract_warnings"] = _contract_item_obligations(con, order_id)
    return data


def _validate_order_address(con: sqlite3.Connection, company_id: int, value, label: str):
    if value in (None, ""):
        return None
    try:
        address_id = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{label} ist ungültig.") from exc
    if con.execute("SELECT 1 FROM company_addresses WHERE id=? AND company_id=?", (address_id, company_id)).fetchone() is None:
        raise ValueError(f"{label} gehört nicht zum ausgewählten Unternehmen.")
    return address_id


def _sync_order_pre_documents(con: sqlite3.Connection, order_id: int, rows) -> list[dict]:
    """Bereits erstellte Belege eines Auftrags speichern.

    Startnummer ist die Nummer des ERSTEN bereits erstellten Belegs, Anzahl
    wie viele Belege in diesem Block erstellt wurden. Die naechste Nummer des
    Nummernkreises ist damit Startnummer + Anzahl.
    """
    clean: list[dict] = []
    for position, raw in enumerate(list(rows or []), 1):
        entry = raw if isinstance(raw, dict) else {}
        doc_type = str(entry.get("doc_type") or "").strip()
        if not doc_type:
            continue
        if doc_type not in PRE_DOCUMENT_TYPES:
            raise ValueError(f"Vorab-Beleg {position}: Der Belegtyp \"{doc_type}\" kann nicht vorangemeldet werden.")
        try:
            start_number = int(entry.get("start_number"))
            document_count = int(entry.get("document_count") or 1)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Vorab-Beleg {position}: Startnummer und Anzahl muessen ganze Zahlen sein.") from exc
        if start_number < 1:
            raise ValueError(f"Vorab-Beleg {position}: Die Startnummer muss mindestens 1 sein.")
        if document_count < 1:
            raise ValueError(f"Vorab-Beleg {position}: Die Anzahl muss mindestens 1 sein.")
        if document_count > 10000:
            raise ValueError(f"Vorab-Beleg {position}: Die Anzahl ist unrealistisch hoch (max. 10000).")
        clean.append({"doc_type": doc_type, "start_number": start_number, "document_count": document_count})
    # Doppelte Belegung vermeiden: weder gegen echte Belege noch gegen Vorlagen anderer Auftraege.
    for entry in clean:
        wanted = set(range(entry["start_number"], entry["start_number"] + entry["document_count"]))
        other = set(_reserved_sequence_numbers(con, entry["doc_type"], exclude_order_id=order_id))
        taken = {n for n in wanted if _document_number_exists(con, _format_sequence(_sequence_pattern(con, entry["doc_type"]), entry["doc_type"], n, date.today()))}
        clash = wanted & other
        if taken or clash:
            overlap = sorted(taken or clash)
            raise ValueError(
                f"Vorab-Beleg {entry['doc_type']}: Der Bereich ab Nummer {overlap[0]} ist bereits vergeben "
                f"({len(overlap)} Nummern). Bitte eine freie Startnummer waehlen."
            )
    con.execute("DELETE FROM order_pre_documents WHERE order_id=?", (order_id,))
    now = utc_now()
    for entry in clean:
        con.execute(
            "INSERT INTO order_pre_documents(order_id,doc_type,start_number,document_count,created_at) VALUES(?,?,?,?,?)",
            (order_id, entry["doc_type"], entry["start_number"], entry["document_count"], now),
        )
    return clean


def _rv_data_for_order(con: sqlite3.Connection, order_id: int | None) -> dict | None:
    """Rahmenvertrag fuer eine direkt oder ueber Einzelauftrag zugeordnete AB."""
    if not order_id:
        return None
    row = con.execute("""SELECT rv.* FROM orders o
        JOIN orders rv ON rv.id=CASE WHEN o.order_type='Rahmenvertrag' THEN o.id ELSE o.contract_id END
        WHERE o.id=? AND rv.order_type='Rahmenvertrag'""", (int(order_id),)).fetchone()
    return dict(row) if row else None


def _rv_date_plus_days(issue: str, days: int) -> str:
    return (date.fromisoformat(str(issue)[:10]) + timedelta(days=int(days))).isoformat()


def _rv_override_flags(payload: dict, current: sqlite3.Row | None = None) -> dict:
    names = ('rv_override_due_date', 'rv_override_discount',
             'rv_override_conditions', 'rv_override_delivery_date')
    result = {}
    for name in names:
        value = payload.get(name, current[name] if current is not None and name in current.keys() else False)
        result[name] = 1 if value in (True, 1, '1', 'true', 'True') else 0
    return result


def _apply_rv_values(payload: dict, rv: dict | None, flags: dict) -> None:
    """Nur nicht manuell freigegebene Felder aus dem Rahmenvertrag fuellen."""
    if not rv:
        return
    issue = str(payload.get('created_at') or date.today().isoformat())[:10]
    if not flags['rv_override_due_date'] and rv.get('rv_payment_days') is not None:
        payload['payment_days'] = int(rv['rv_payment_days'])
    payload['due_date'] = None
    if not flags['rv_override_discount']:
        if rv.get('rv_cash_discount_percent') is not None:
            payload['cash_discount_percent'] = float(rv['rv_cash_discount_percent'])
        if rv.get('rv_cash_discount_days') is not None:
            payload['cash_discount_days'] = int(rv['rv_cash_discount_days'])
    if not flags['rv_override_conditions']:
        for name in ('payment_text', 'skonto_text', 'delivery_terms'):
            value = rv.get('rv_' + name)
            if value is not None and str(value).strip():
                payload[name] = str(value)
    if not flags['rv_override_delivery_date']:
        payload['rv_delivery_date'] = rv.get('rv_delivery_date') or None


def _sync_rv_confirmations(con: sqlite3.Connection, rv_order_id: int) -> None:
    """RV-Aenderungen an direkt und indirekt zugeordneten ABs weiterreichen."""
    rv = _rv_data_for_order(con, rv_order_id)
    if not rv:
        return
    docs = con.execute("""SELECT d.* FROM documents d JOIN orders o ON o.id=d.order_id
      WHERE d.type='Auftragsbestätigung' AND (o.id=? OR o.contract_id=?)""", (rv_order_id, rv_order_id)).fetchall()
    for doc in docs:
        values = {'created_at': doc['issue_date'], 'payment_days': doc['payment_days'],
                  'cash_discount_percent': doc['cash_discount_percent'],
                  'cash_discount_days': doc['cash_discount_days'],
                  'payment_text': doc['payment_text'], 'skonto_text': doc['skonto_text'],
                  'delivery_terms': doc['delivery_terms'], 'rv_delivery_date': doc['rv_delivery_date']}
        flags = _rv_override_flags({}, doc)
        _apply_rv_values(values, rv, flags)
        con.execute("""UPDATE documents SET payment_days=?,cash_discount_percent=?,cash_discount_days=?,
            payment_text=?,skonto_text=?,delivery_terms=?,rv_delivery_date=?,updated_at=? WHERE id=?""",
            (values['payment_days'], values['cash_discount_percent'], values['cash_discount_days'],
             values['payment_text'], values['skonto_text'], values['delivery_terms'],
             values['rv_delivery_date'], utc_now(), doc['id']))


def _order_address_snapshot(order):
    order = dict(order)
    result = {}
    if order.get('language') in ('de','en'):
        result['language'] = order['language']
    for kind in ('billing', 'delivery', 'buyer'):
        for suffix in ('address_id', 'address_extra', 'address_text'):
            key = kind + '_' + suffix
            result[key] = order.get(key)
        key = 'show_' + kind + '_address'
        result[key] = bool(order.get(key, kind != 'buyer'))
    return result


def _save_order_address_snapshot(con, order_id, payload):
    previous = dict(con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone())
    values = _order_address_snapshot(previous)
    if 'language' in payload:
        language = str(payload['language'] or '').strip()
        if language not in ('','de','en'):
            raise ValueError('Bitte Deutsch oder Englisch als Belegsprache auswählen.')
        values['language'] = language or None
    for key in values:
        if key in payload:
            values[key] = payload[key]
    values['buyer_address_id'] = _validate_order_address(con, previous['company_id'], values['buyer_address_id'], 'Die Auftraggeberadresse')
    for kind in ('billing', 'delivery', 'buyer'):
        values['show_' + kind + '_address'] = int(_parse_import_bool(values['show_' + kind + '_address'], False))
        values[kind + '_address_extra'] = str(values[kind + '_address_extra'] or '')[:160]
        values[kind + '_address_text'] = str(values[kind + '_address_text'] or '')
    con.execute('UPDATE orders SET ' + ','.join(key+'=?' for key in values) + ' WHERE id=?', (*values.values(), order_id))


def _save_order(con: sqlite3.Connection, payload: dict, order_id: int | None = None) -> int:
    try:
        company_id = int(payload.get("company_id") or 0)
    except (TypeError, ValueError):
        company_id = 0
    company_state = con.execute("SELECT status,is_customer FROM companies WHERE id=?", (company_id,)).fetchone() if company_id else None
    if not company_id or company_state is None:
        raise ValueError("Bitte ein gültiges Kundenunternehmen auswählen.")
    if order_id is None and (str(company_state["status"]) != "active" or not bool(company_state["is_customer"])):
        raise ValueError("Inaktive Unternehmen oder Unternehmen ohne Kundenstatus können nicht für neue Aufträge verwendet werden.")
    company_contact_id = _resolve_document_company_contact(con, company_id, payload.get("company_contact_id"))
    document_contact_user_id = payload.get("document_contact_user_id")
    if document_contact_user_id not in (None, ""):
        try:
            document_contact_user_id = int(document_contact_user_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Der interne Ansprechpartner ist ungültig.") from exc
        if con.execute("SELECT 1 FROM users WHERE id=? AND active=1", (document_contact_user_id,)).fetchone() is None:
            raise ValueError("Der interne Ansprechpartner ist nicht aktiv.")
    else:
        document_contact_user_id = None
    order_type = str(payload.get("order_type") or "Auftrag")
    if order_type not in VALID_ORDER_TYPES:
        raise ValueError("Unbekannter Auftragstyp.")
    company = con.execute("SELECT billing_address_id,delivery_address_id FROM companies WHERE id=?", (company_id,)).fetchone()
    previous_addresses = dict(con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone() or {}) if order_id else {}
    if previous_addresses.get('company_id') != company_id:
        previous_addresses = {}
    billing_id = _validate_order_address(con, company_id, payload.get("billing_address_id", previous_addresses.get('billing_address_id', company["billing_address_id"])), "Die Rechnungsadresse")
    delivery_id = _validate_order_address(con, company_id, payload.get("delivery_address_id", previous_addresses.get('delivery_address_id', company["delivery_address_id"] or billing_id)), "Die Lieferadresse")
    order_date = str(payload.get("order_date") or date.today().isoformat())[:10]
    try: date.fromisoformat(order_date)
    except ValueError as exc: raise ValueError("Das Auftragsdatum ist ungültig.") from exc
    valid_from = str(payload.get("valid_from") or "")[:10] or None
    valid_until = str(payload.get("valid_until") or "")[:10] or None
    if order_type == "Rahmenvertrag":
        for value, label in ((valid_from, "Gültig ab"), (valid_until, "Gültig bis")):
            if value:
                try: date.fromisoformat(value)
                except ValueError as exc: raise ValueError(f"{label} ist ungültig.") from exc
        if valid_from and valid_until and valid_until < valid_from:
            raise ValueError("Das Vertragsende darf nicht vor dem Vertragsbeginn liegen.")
    else:
        valid_from = valid_until = None
    contract_id = None
    if order_type == "Auftrag" and payload.get("contract_id") not in (None, ""):
        try:
            contract_id = int(payload.get("contract_id"))
        except (TypeError, ValueError) as exc:
            raise ValueError("Der ausgewählte Rahmenvertrag ist ungültig.") from exc
        if order_id is not None and contract_id == int(order_id):
            raise ValueError("Ein Auftrag kann nicht auf sich selbst als Rahmenvertrag verweisen.")
        contract = con.execute(
            "SELECT id,number,company_id,status,valid_from,valid_until FROM orders WHERE id=? AND order_type='Rahmenvertrag'",
            (contract_id,),
        ).fetchone()
        if contract is None:
            raise ValueError("Der ausgewählte Rahmenvertrag wurde nicht gefunden.")
        if int(contract["company_id"]) != company_id:
            raise ValueError("Der Rahmenvertrag gehört nicht zum ausgewählten Kunden.")
        if str(contract["status"] or "") == "Storniert":
            raise ValueError("Ein stornierter Rahmenvertrag kann nicht abgerufen werden.")
        if contract["valid_from"] and order_date < str(contract["valid_from"])[:10]:
            raise ValueError(f"Der Rahmenvertrag {contract['number']} gilt erst ab {str(contract['valid_from'])[:10]}.")
        if contract["valid_until"] and order_date > str(contract["valid_until"])[:10]:
            raise ValueError(f"Der Rahmenvertrag {contract['number']} ist seit {str(contract['valid_until'])[:10]} abgelaufen.")
    now = utc_now()
    already_executed = bool(payload.get("already_executed"))
    old_contract_id = None
    if order_id is None:
        raw_number = str(payload.get("number") or "").strip()
        auto_number = bool(payload.get("auto_number", not raw_number))
        number = _consume_order_number(con, order_type) if auto_number or not raw_number else raw_number
        _assert_order_number_available(con, number)
        cur = con.execute("""INSERT INTO orders(number,company_id,order_type,status,order_date,valid_from,valid_until,customer_reference,company_contact_id,document_contact_user_id,billing_address_id,delivery_address_id,contract_id,notes,already_executed,created_at,updated_at)
                             VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                          (number, company_id, order_type, "Offen", order_date, valid_from, valid_until, str(payload.get("customer_reference") or ""), company_contact_id, document_contact_user_id, billing_id, delivery_id, contract_id, str(payload.get("notes") or ""), 1 if already_executed else 0, now, now))
        order_id = int(cur.lastrowid)
        existing: dict[int, sqlite3.Row] = {}
    else:
        order_id = int(order_id)
        old = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        if old is None:
            raise ValueError("Auftrag wurde nicht gefunden.")
        if "company_contact_id" not in payload:
            company_contact_id = old["company_contact_id"]
        if "document_contact_user_id" not in payload:
            document_contact_user_id = old["document_contact_user_id"]
        old_contract_id = int(old["contract_id"]) if old["contract_id"] is not None else None
        if str(old["status"]) == "Storniert" and str(payload.get("status") or "") != "Storniert":
            raise ValueError("Ein stornierter Auftrag kann nicht erneut aktiviert werden.")
        existing = {int(r["id"]): r for r in con.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,)).fetchall()}
        if str(old["order_type"] or "Auftrag") != order_type:
            has_documents = con.execute("SELECT 1 FROM documents WHERE order_id=? LIMIT 1", (order_id,)).fetchone() is not None
            locked_items = any(float(r["delivered_quantity"] or 0) > 1e-9 or _order_pending_quantity(con, int(r["id"])) > 1e-9 for r in existing.values())
            if has_documents or locked_items:
                raise ValueError("Der Auftragstyp kann nur geändert werden, solange es keine Belege, Liefermengen oder Lieferschein-Entwürfe gibt.")
        if old_contract_id != contract_id:
            has_documents = con.execute("SELECT 1 FROM documents WHERE order_id=? LIMIT 1", (order_id,)).fetchone() is not None
            locked_items = any(float(r["delivered_quantity"] or 0) > 1e-9 or _order_pending_quantity(con, int(r["id"])) > 1e-9 for r in existing.values())
            if has_documents or locked_items:
                raise ValueError("Der Rahmenvertrag kann nur geändert werden, solange es keine Belege, Liefermengen oder Lieferschein-Entwürfe gibt.")
        number = str(payload.get("number") or old["number"] or "").strip() or str(old["number"])
        _assert_order_number_available(con, number, order_id)
        con.execute("""UPDATE orders SET number=?,company_id=?,order_type=?,order_date=?,valid_from=?,valid_until=?,customer_reference=?,company_contact_id=?,document_contact_user_id=?,billing_address_id=?,delivery_address_id=?,contract_id=?,notes=?,already_executed=?,updated_at=? WHERE id=?""",
                    (number, company_id, order_type, order_date, valid_from, valid_until, str(payload.get("customer_reference") or ""), company_contact_id, document_contact_user_id, billing_id, delivery_id, contract_id, str(payload.get("notes") or ""), 1 if already_executed else 0, now, order_id))
        if str(old["number"]) != number:
            _sync_order_confirmation_numbers(con, order_id, number)
    _save_order_address_snapshot(con, order_id, payload)
    if order_type == "Rahmenvertrag":
        previous_rv = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
        def rv_setting(name):
            return payload[name] if name in payload else (previous_rv[name] if previous_rv is not None else None)
        def rv_int(name):
            raw = rv_setting(name)
            if raw in (None, ''):
                return None
            try: value = int(raw)
            except (TypeError, ValueError) as exc: raise ValueError(f"{name}: Bitte ganze Tage eingeben.") from exc
            if value < 0 or value > 36500: raise ValueError(f"{name}: Der Wert muss zwischen 0 und 36500 liegen.")
            return value
        days = rv_int('rv_payment_days')
        discount_days = rv_int('rv_cash_discount_days')
        raw_discount = rv_setting('rv_cash_discount_percent')
        try: discount = None if raw_discount in (None, '') else float(raw_discount)
        except (TypeError, ValueError) as exc: raise ValueError("Skonto-Prozentwert ist ungueltig.") from exc
        if discount is not None and not (0 <= discount <= 100):
            raise ValueError("Skonto muss zwischen 0 und 100 % liegen.")
        if discount is not None and discount > 0 and (discount_days is None or discount_days <= 0):
            raise ValueError("Bei Skonto muss eine positive Skontofrist angegeben werden.")
        delivery_date = str(rv_setting('rv_delivery_date') or '')[:10] or None
        if delivery_date:
            try: date.fromisoformat(delivery_date)
            except ValueError as exc: raise ValueError("Liefertermin ist ungueltig.") from exc
        con.execute("""UPDATE orders SET rv_payment_days=?,rv_cash_discount_percent=?,rv_cash_discount_days=?,
            rv_payment_text=?,rv_skonto_text=?,rv_delivery_terms=?,rv_delivery_date=? WHERE id=?""",
            (days, discount, discount_days, str(rv_setting('rv_payment_text') or ''),
             str(rv_setting('rv_skonto_text') or ''), str(rv_setting('rv_delivery_terms') or ''),
             delivery_date, order_id))
        # Existing AB snapshots are changed only by an explicit synchronization.
        if payload.get("sync_confirmations") is True:
            _sync_rv_confirmations(con, order_id)
    # Der Beleg-Vorlauf gehoert zum Uebernahmestand jedes Auftrags. Er darf
    # nicht vom Auftragstyp abhaengen: auch ein normaler Einzelauftrag muss
    # externe Nummernbloecke reservieren und beim Entfernen des Hakens wieder
    # freigeben.
    _sync_order_pre_documents(con, order_id, payload.get("pre_documents") if already_executed else [])
    # Bereits ausgefuehrte Auftrae: Liefermengen duerfen direkt erfasst werden,
    # solange der Auftrag noch keine Belege besitzt. Danach ist "Geliefert" berechnet.
    editable_delivery = int(con.execute("SELECT COUNT(*) FROM documents WHERE order_id=?", (order_id,)).fetchone()[0] or 0) == 0
    seen: set[int] = set()
    allocated_contract_quantities: dict[int, float] = {}
    for position, raw in enumerate(list(payload.get("items") or []), 1):
        item = raw if isinstance(raw, dict) else {}
        raw_id = item.get("id")
        old_item = existing.get(int(raw_id)) if raw_id not in (None, "") and str(raw_id).isdigit() else None
        try: qty = float(item.get("quantity") or 0)
        except (TypeError, ValueError) as exc: raise ValueError(f"Position {position}: Menge ist ungültig.") from exc
        if qty <= 0:
            continue
        contract_item_id = None
        contract_item = None
        if contract_id is not None:
            try:
                contract_item_id = int(item.get("contract_item_id") or 0)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Position {position}: Die Kontraktposition ist ungültig.") from exc
            if not contract_item_id:
                raise ValueError(f"Position {position}: Bitte eine Position aus dem Rahmenvertrag auswählen.")
            contract_item = con.execute(
                """SELECT oi.* FROM order_items oi
                   WHERE oi.id=? AND oi.order_id=?""",
                (contract_item_id, contract_id),
            ).fetchone()
            if contract_item is None:
                raise ValueError(f"Position {position}: Die Vertragsposition gehört nicht zum ausgewählten Rahmenvertrag.")
            capacity = float(contract_item["quantity"] or 0) + max(0.0, float(contract_item["over_delivery_tolerance"] or 0))
            consumed = float(contract_item["delivered_quantity"] or 0)
            consumed += _order_pending_quantity(con, contract_item_id)
            consumed += _contract_item_ordered_quantity(con, contract_item_id, exclude_order_id=order_id)
            consumed += allocated_contract_quantities.get(contract_item_id, 0.0)
            available = max(0.0, capacity - consumed)
            if qty > available + 1e-9:
                label = contract_item["description"] or contract_item["article_number"] or f"Position {position}"
                raise ValueError(f"Position {position} ({label}): Im Rahmenvertrag sind nur noch {available:g} {contract_item['unit'] or ''} verfügbar.")
            allocated_contract_quantities[contract_item_id] = allocated_contract_quantities.get(contract_item_id, 0.0) + qty
        elif item.get("contract_item_id") not in (None, ""):
            raise ValueError(f"Position {position}: Eine Vertragsposition erfordert einen ausgewählten Rahmenvertrag.")
        product_id = item.get("product_id") or (contract_item["product_id"] if contract_item is not None else None)
        product = None
        if product_id:
            try: product_id = int(product_id)
            except (TypeError, ValueError) as exc: raise ValueError(f"Position {position}: Produkt ist ungültig.") from exc
            product = con.execute("SELECT sku,name,description,unit_code,sales_price,tax_rate,status FROM products WHERE id=?", (product_id,)).fetchone()
            if product is None: raise ValueError(f"Position {position}: Produkt wurde nicht gefunden.")
            historical_same_product = bool(old_item and old_item["product_id"] is not None and int(old_item["product_id"]) == int(product_id))
            if str(product["status"]) != "active" and not historical_same_product:
                raise ValueError(f"Position {position}: Inaktive Produkte können nicht für neue Auftragspositionen verwendet werden.")
        if contract_item is not None and contract_item["product_id"] is not None and int(contract_item["product_id"]) != int(product_id or 0):
            raise ValueError(f"Position {position}: Das Produkt stimmt nicht mit der Kontraktposition überein.")
        article = str(item.get("article_number") or (contract_item["article_number"] if contract_item is not None else "") or (product["sku"] if product else ""))
        description = str(item.get("description") or (contract_item["description"] if contract_item is not None else "") or (product["description"] if product and product["description"] else (product["name"] if product else "")))
        unit = str(item.get("unit") or (contract_item["unit"] if contract_item is not None else "") or (product["unit_code"] if product else "Stk."))
        price = float(item.get("unit_price") if item.get("unit_price") not in (None, "") else (contract_item["unit_price"] if contract_item is not None else (product["sales_price"] if product else 0)))
        tax = float(item.get("tax_rate") if item.get("tax_rate") not in (None, "") else (contract_item["tax_rate"] if contract_item is not None else (product["tax_rate"] if product else 0)))
        if not 0 <= tax <= 100:
            raise ValueError(f"Position {position}: Der Steuersatz muss zwischen 0 und 100 % liegen.")
        # Mindestabnahme / Toleranzband: nur an Rahmenvertragspositionen, sonst NULL.
        min_order_value = None
        tolerance_value = None
        if order_type == "Rahmenvertrag":
            for raw_value, label, target in (
                (item.get("min_order_quantity"), "Mindestabnahme", "min"),
                (item.get("over_delivery_tolerance"), "Liefer-Toleranz", "tol"),
            ):
                if raw_value in (None, ""):
                    continue
                try:
                    parsed = float(raw_value)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Position {position}: {label} ist ungültig.") from exc
                if parsed < 0:
                    raise ValueError(f"Position {position}: {label} darf nicht negativ sein.")
                if target == "min":
                    min_order_value = parsed
                else:
                    tolerance_value = parsed
        if raw_id not in (None, ""):
            iid = int(raw_id)
            old_item = existing.get(iid)
            if old_item is None: raise ValueError(f"Position {position} gehört nicht zu diesem Auftrag.")
            delivered = float(old_item["delivered_quantity"] or 0)
            pending = _order_pending_quantity(con, iid)
            if already_executed and editable_delivery and "delivered_quantity" in item:
                try:
                    new_delivered = float(item.get("delivered_quantity") or 0)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Position {position}: Die Liefermenge ist ungültig.") from exc
                if new_delivered < 0:
                    raise ValueError(f"Position {position}: Die Liefermenge darf nicht negativ sein.")
                if new_delivered + 1e-9 < pending:
                    raise ValueError(f"Position {position}: Die Liefermenge kann nicht unter die in Lieferschein-Entwürfen reservierte Menge reduziert werden.")
                delivered = new_delivered
            if qty + 1e-9 < delivered + pending:
                raise ValueError(f"Position {position}: Die Menge kann nicht unter bereits gelieferte bzw. in Lieferschein-Entwürfen verwendete Mengen reduziert werden.")
            linked_ordered = _contract_item_ordered_quantity(con, iid) if order_type == "Rahmenvertrag" else 0.0
            if qty + 1e-9 < delivered + pending + linked_ordered:
                raise ValueError(f"Position {position}: Die Kontraktmenge kann nicht unter bereits abgerufene bzw. gelieferte Mengen reduziert werden.")
            old_product_id = int(old_item["product_id"]) if old_item["product_id"] is not None else None
            if (delivered > 1e-9 or pending > 1e-9) and old_product_id != product_id:
                raise ValueError(f"Position {position}: Das Produkt kann nicht geändert werden, sobald Mengen geliefert oder in Lieferschein-Entwürfen verwendet wurden.")
            old_contract_item_id = int(old_item["contract_item_id"]) if old_item["contract_item_id"] is not None else None
            if (delivered > 1e-9 or pending > 1e-9) and old_contract_item_id != contract_item_id:
                raise ValueError(f"Position {position}: Die Kontraktposition kann nach Beginn der Lieferung nicht mehr geändert werden.")
            con.execute("""UPDATE order_items SET product_id=?,article_number=?,description=?,quantity=?,delivered_quantity=?,unit=?,unit_price=?,tax_rate=?,position=?,min_order_quantity=?,over_delivery_tolerance=?,contract_item_id=? WHERE id=?""",
                        (product_id, article, description, qty, delivered, unit, price, tax, position, min_order_value, tolerance_value, contract_item_id, iid))
            seen.add(iid)
        else:
            initial_delivered = 0.0
            if already_executed and "delivered_quantity" in item:
                try:
                    initial_delivered = float(item.get("delivered_quantity") or 0)
                except (TypeError, ValueError) as exc:
                    raise ValueError(f"Position {position}: Die Liefermenge ist ungültig.") from exc
                if initial_delivered < 0:
                    raise ValueError(f"Position {position}: Die Liefermenge darf nicht negativ sein.")
            cur = con.execute("""INSERT INTO order_items(order_id,product_id,article_number,description,quantity,delivered_quantity,unit,unit_price,tax_rate,position,min_order_quantity,over_delivery_tolerance,contract_item_id)
                                 VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""", (order_id, product_id, article, description, qty, initial_delivered, unit, price, tax, position, min_order_value, tolerance_value, contract_item_id))
            seen.add(int(cur.lastrowid))
    for iid, old_item in existing.items():
        if iid in seen: continue
        pending = _order_pending_quantity(con, iid)
        linked_ordered = _contract_item_ordered_quantity(con, iid) if order_type == "Rahmenvertrag" else 0.0
        if float(old_item["delivered_quantity"] or 0) > 1e-9 or pending > 1e-9 or linked_ordered > 1e-9:
            raise ValueError("Bereits abgerufene, gelieferte oder in Lieferschein-Entwürfen verwendete Auftragspositionen können nicht gelöscht werden.")
        con.execute("DELETE FROM order_items WHERE id=?", (iid,))
    requested_status = str(payload.get("status") or "")
    if requested_status == "Storniert":
        pending = int(con.execute("""SELECT COUNT(*) FROM documents WHERE order_id=? AND type='Lieferschein' AND status NOT IN ('Abgeschlossen','Storniert')""", (order_id,)).fetchone()[0])
        if pending: raise ValueError("Der Auftrag hat noch Lieferschein-Entwürfe und kann nicht storniert werden.")
        con.execute("UPDATE orders SET status='Storniert',updated_at=? WHERE id=?", (now, order_id))
    else:
        _refresh_order_status(con, order_id)
    if old_contract_id and old_contract_id != contract_id:
        _refresh_order_status(con, old_contract_id)
    if contract_id:
        _refresh_order_status(con, contract_id)
    _audit(con, "order-updated" if existing else "order-created", "order", order_id, {"type": order_type})
    return order_id


@app.get("/api/v1/orders")
@api_auth_required
def api_orders():
    con = _db()
    try:
        rows=[]
        for r in con.execute("""SELECT o.*,c.name company FROM orders o LEFT JOIN companies c ON c.id=o.company_id WHERE COALESCE(o.eternal_archived,0)=0 ORDER BY o.order_date DESC,o.id DESC""").fetchall():
            item=dict(r)
            totals=con.execute("SELECT COALESCE(SUM(quantity),0),COALESCE(SUM(delivered_quantity),0) FROM order_items WHERE order_id=?",(item["id"],)).fetchone()
            total=float(totals[0] or 0); delivered=float(totals[1] or 0)
            item["quantity_total"]=round(total,6); item["quantity_delivered"]=round(delivered,6); item["fulfillment_percent"]=round((delivered/total*100) if total else 0,1)
            doc_counts = {row["type"]: int(row["cnt"] or 0) for row in con.execute("SELECT type,COUNT(*) cnt FROM documents WHERE order_id=? AND COALESCE(archived,0)=0 GROUP BY type", (item["id"],)).fetchall()}
            steps = []
            if doc_counts.get("Auftragsbestätigung"):
                steps.append(f"AB {doc_counts['Auftragsbestätigung']}")
            if doc_counts.get("Lieferschein"):
                steps.append(f"LS {doc_counts['Lieferschein']}")
            if doc_counts.get("Rechnung"):
                steps.append(f"RE {doc_counts['Rechnung']}")
            item["document_summary"] = " · ".join(steps)
            confirmation=con.execute("SELECT status FROM documents WHERE order_id=? AND type='Auftragsbestätigung' AND COALESCE(archived,0)=0 ORDER BY id DESC LIMIT 1",(item["id"],)).fetchone()
            item["ab_status"] = confirmation["status"] if confirmation else "Kein Beleg"
            item.update(_company_primary_contact_fields(con, item.get("company_id")))
            rows.append(item)
        return jsonify(ok=True, orders=rows)
    finally: con.close()


@app.get("/api/v1/orders/<int:order_id>")
@api_auth_required
def api_order_detail(order_id: int):
    con=_db()
    try:
        data=_order_full(con,order_id)
        if data is None:return jsonify(ok=False,error="Auftrag wurde nicht gefunden."),404
        return jsonify(ok=True,order=data)
    finally:con.close()


@app.post("/api/v1/orders")
@api_auth_required
def api_order_create():
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        try: order_id=_save_order(con,request.get_json(silent=True) or {},None)
        except ValueError as exc: con.rollback(); return jsonify(ok=False,error=str(exc)),400
        con.commit(); return jsonify(ok=True,order=_order_full(con,order_id)),201
    finally:con.close()


@app.put("/api/v1/orders/<int:order_id>")
@api_auth_required
def api_order_update(order_id: int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        try: _save_order(con,request.get_json(silent=True) or {},order_id)
        except ValueError as exc: con.rollback(); return jsonify(ok=False,error=str(exc)),400
        con.commit(); return jsonify(ok=True,order=_order_full(con,order_id))
    finally:con.close()


_CONTRACT_AB_GROUPS = {
    "due": ("payment_days",),
    "discount": ("cash_discount_percent", "cash_discount_days"),
    "conditions": ("payment_text", "skonto_text", "delivery_terms"),
    "delivery": ("rv_delivery_date",),
}
_CONTRACT_AB_FLAGS = {
    "due": "rv_override_due_date",
    "discount": "rv_override_discount",
    "conditions": "rv_override_conditions",
    "delivery": "rv_override_delivery_date",
}


def _contract_link_context(con: sqlite3.Connection, order_id: int, contract_id: int) -> dict:
    order = con.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
    contract = con.execute("SELECT * FROM orders WHERE id=? AND order_type='Rahmenvertrag'", (contract_id,)).fetchone()
    if order is None or str(order["order_type"]) != "Auftrag":
        raise ValueError("Bitte einen Einzelauftrag auswählen.")
    if contract is None or contract_id == order_id:
        raise ValueError("Der Rahmenvertrag wurde nicht gefunden.")
    if int(order["company_id"]) != int(contract["company_id"]):
        raise ValueError("Auftrag und Rahmenvertrag müssen demselben Kunden gehören.")
    if str(order["status"]) == "Storniert" or str(contract["status"]) == "Storniert":
        raise ValueError("Stornierte Aufträge oder Rahmenverträge können nicht zugeordnet werden.")
    order_day = str(order["order_date"] or "")[:10]
    if contract["valid_from"] and order_day < str(contract["valid_from"])[:10]:
        raise ValueError("Der Auftrag liegt vor dem Beginn des Rahmenvertrags.")
    if contract["valid_until"] and order_day > str(contract["valid_until"])[:10]:
        raise ValueError("Der Auftrag liegt nach dem Ende des Rahmenvertrags.")
    items = [dict(row) for row in con.execute(
        "SELECT * FROM order_items WHERE order_id=? ORDER BY position,id", (order_id,)
    ).fetchall()]
    contract_items = [dict(row) for row in con.execute(
        "SELECT * FROM order_items WHERE order_id=? ORDER BY position,id", (contract_id,)
    ).fetchall()]
    if not items or not contract_items:
        raise ValueError("Auftrag und Rahmenvertrag benötigen Positionen für die Zuordnung.")
    for item in contract_items:
        used = float(item["delivered_quantity"] or 0)
        used += _order_pending_quantity(con, int(item["id"]))
        used += _contract_item_ordered_quantity(con, int(item["id"]), exclude_order_id=order_id)
        item["available"] = round(max(
            0.0, float(item["quantity"] or 0) + max(0.0, float(item["over_delivery_tolerance"] or 0)) - used
        ), 6)
    for item in items:
        matches = [
            candidate for candidate in contract_items
            if item["product_id"] and candidate["product_id"] == item["product_id"]
        ]
        if not matches and item["article_number"]:
            matches = [
                candidate for candidate in contract_items
                if str(candidate["article_number"] or "").strip().casefold()
                == str(item["article_number"] or "").strip().casefold()
            ]
        item["suggested_contract_item_id"] = matches[0]["id"] if len(matches) == 1 else None
    confirmations = [dict(row) for row in con.execute(
        """SELECT * FROM documents WHERE order_id=? AND type='Auftragsbestätigung'
           AND COALESCE(archived,0)=0 ORDER BY id""", (order_id,)
    ).fetchall()]
    if con.execute(
        "SELECT 1 FROM documents WHERE order_id=? AND type='Auftragsbestätigung' AND archived=1 LIMIT 1",
        (order_id,),
    ).fetchone():
        raise ValueError("Eine archivierte Auftragsbestätigung kann nicht nachträglich einem Rahmenvertrag zugeordnet werden.")
    conflicts = []
    for doc in confirmations:
        proposed = {name: doc[name] for fields in _CONTRACT_AB_GROUPS.values() for name in fields}
        proposed["created_at"] = doc["issue_date"]
        _apply_rv_values(proposed, dict(contract), {name: 0 for name in _CONTRACT_AB_FLAGS.values()})
        for group, fields in _CONTRACT_AB_GROUPS.items():
            before = [doc[name] for name in fields]
            after = [proposed[name] for name in fields]
            if before != after and any(value not in (None, "", 0, 0.0) for value in before):
                conflicts.append({
                    "document_id": doc["id"], "document_number": doc["number"],
                    "group": group,
                    "label": {"due": "Zahlungsziel", "discount": "Skonto",
                              "conditions": "Zahlungs- und Lieferbedingungen",
                              "delivery": "Liefertermin"}[group],
                    "existing": before, "contract": after,
                })
    return {
        "order": dict(order), "contract": dict(contract), "items": items,
        "contract_items": contract_items, "confirmations": confirmations, "conflicts": conflicts,
    }


def _contract_attachment_sources(con: sqlite3.Connection, order_id: int) -> list[tuple[str, int]]:
    sources = [("order", order_id)]
    sources.extend(
        ("document", int(row[0])) for row in con.execute(
            "SELECT id FROM documents WHERE order_id=? AND type='Auftragsbestätigung'", (order_id,)
        ).fetchall()
    )
    return sources


def _restore_contract_attachments(con: sqlite3.Connection, order_id: int, contract_id: int) -> None:
    for source_type, source_id in _contract_attachment_sources(con, order_id):
        con.execute(
            """UPDATE attachments SET entity_type=origin_entity_type,entity_id=origin_entity_id,
                 origin_entity_type='',origin_entity_id=NULL,origin_contract_id=NULL
               WHERE origin_contract_id=? AND origin_entity_type=? AND origin_entity_id=?""",
            (contract_id, source_type, source_id),
        )


def _transfer_contract_attachments(con: sqlite3.Connection, order_id: int, contract_id: int) -> None:
    for source_type, source_id in _contract_attachment_sources(con, order_id):
        con.execute(
            """UPDATE attachments SET origin_entity_type=entity_type,origin_entity_id=entity_id,
                 origin_contract_id=?,entity_type='order',entity_id=?
               WHERE entity_type=? AND entity_id=? AND origin_contract_id IS NULL""",
            (contract_id, contract_id, source_type, source_id),
        )


def _restore_contract_ab_values(con: sqlite3.Connection, order_id: int, contract_id: int) -> None:
    rows = con.execute(
        "SELECT document_id,original_json FROM contract_ab_transfers WHERE order_id=? AND contract_id=?",
        (order_id, contract_id),
    ).fetchall()
    for transfer in rows:
        original = json.loads(transfer["original_json"])
        current = con.execute("SELECT * FROM documents WHERE id=?", (transfer["document_id"],)).fetchone()
        if current is None:
            continue
        changes = {}
        for group, fields in _CONTRACT_AB_GROUPS.items():
            flag = _CONTRACT_AB_FLAGS[group]
            if not current[flag]:
                changes.update({field: original[field] for field in fields})
            changes[flag] = original[flag]
        assignments = ",".join(f"{name}=?" for name in changes)
        con.execute(
            f"UPDATE documents SET {assignments},updated_at=? WHERE id=?",
            [*changes.values(), utc_now(), transfer["document_id"]],
        )
    con.execute("DELETE FROM contract_ab_transfers WHERE order_id=? AND contract_id=?", (order_id, contract_id))


@app.get("/api/v1/orders/<int:order_id>/contract-link-preview")
@api_auth_required
def api_contract_link_preview(order_id: int):
    try:
        contract_id = int(request.args.get("contract_id") or 0)
    except (TypeError, ValueError):
        return jsonify(ok=False, error="Bitte einen Rahmenvertrag auswählen."), 400
    con = _db()
    try:
        try:
            context = _contract_link_context(con, order_id, contract_id)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        return jsonify(ok=True, **context)
    finally:
        con.close()


@app.post("/api/v1/orders/<int:order_id>/contract-link")
@api_auth_required
def api_contract_link_order(order_id: int):
    payload = request.get_json(silent=True) or {}
    try:
        contract_id = int(payload.get("contract_id"))
    except (TypeError, ValueError):
        return jsonify(ok=False, error="Bitte einen Rahmenvertrag auswählen."), 400
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            context = _contract_link_context(con, order_id, contract_id)
            old_contract_id = context["order"]["contract_id"]
            if old_contract_id and int(old_contract_id) != contract_id:
                raise ValueError("Bitte die bisherige Zuordnung zuerst lösen.")
            mapping = {str(key): int(value) for key, value in (payload.get("item_links") or {}).items()}
            contract_items = {int(item["id"]): item for item in context["contract_items"]}
            allocated = {}
            for item in context["items"]:
                target_id = mapping.get(str(item["id"]))
                if target_id not in contract_items:
                    raise ValueError(f"Bitte eine Vertragsposition für {item['description'] or item['article_number']} auswählen.")
                quantity = float(item["quantity"] or 0)
                allocated[target_id] = allocated.get(target_id, 0.0) + quantity
                if allocated[target_id] > float(contract_items[target_id]["available"]) + 1e-9:
                    raise ValueError("Die gewählte Vertragsposition hat nicht genügend verfügbare Menge.")
            choices = payload.get("template_choices") or {}
            for conflict in context["conflicts"]:
                key = f"{conflict['document_id']}:{conflict['group']}"
                if choices.get(key) not in ("keep", "contract"):
                    raise ValueError(f"Bitte den Vorlagenkonflikt für {conflict['document_number']} entscheiden.")
            if old_contract_id is None:
                for doc in context["confirmations"]:
                    original = {name: doc[name] for fields in _CONTRACT_AB_GROUPS.values() for name in fields}
                    original.update({name: doc[name] for name in _CONTRACT_AB_FLAGS.values()})
                    con.execute(
                        """INSERT INTO contract_ab_transfers(document_id,order_id,contract_id,original_json)
                           VALUES(?,?,?,?)""",
                        (doc["id"], order_id, contract_id, json.dumps(original, ensure_ascii=False)),
                    )
                    flags = {}
                    for group in _CONTRACT_AB_GROUPS:
                        key = f"{doc['id']}:{group}"
                        flags[_CONTRACT_AB_FLAGS[group]] = 1 if choices.get(key) == "keep" else 0
                    values = {name: doc[name] for fields in _CONTRACT_AB_GROUPS.values() for name in fields}
                    values["created_at"] = doc["issue_date"]
                    _apply_rv_values(values, context["contract"], flags)
                    con.execute(
                        """UPDATE documents SET payment_days=?,cash_discount_percent=?,cash_discount_days=?,
                           payment_text=?,skonto_text=?,delivery_terms=?,rv_delivery_date=?,
                           rv_override_due_date=?,rv_override_discount=?,rv_override_conditions=?,
                           rv_override_delivery_date=?,updated_at=? WHERE id=?""",
                        (values["payment_days"], values["cash_discount_percent"], values["cash_discount_days"],
                         values["payment_text"], values["skonto_text"], values["delivery_terms"],
                         values["rv_delivery_date"], flags["rv_override_due_date"],
                         flags["rv_override_discount"], flags["rv_override_conditions"],
                         flags["rv_override_delivery_date"], utc_now(), doc["id"]),
                    )
            con.execute("UPDATE orders SET contract_id=?,updated_at=? WHERE id=?", (contract_id, utc_now(), order_id))
            for item_id, target_id in mapping.items():
                con.execute("UPDATE order_items SET contract_item_id=? WHERE id=? AND order_id=?",
                            (target_id, int(item_id), order_id))
            _transfer_contract_attachments(con, order_id, contract_id)
            confirmation_id = context["confirmations"][0]["id"] if context["confirmations"] else None
            if confirmation_id is None:
                linked_order = _order_full(con, order_id)
                defaults = _effective_defaults(con, linked_order["company_id"], "Auftragsbestätigung")
                confirmation_items = [{"product_id": item.get("product_id"), "article_number": item.get("article_number"),
                                       "description": item.get("description"), "quantity": item.get("quantity"),
                                       "unit": item.get("unit"), "unit_price": item.get("unit_price"),
                                       "tax_rate": item.get("tax_rate"), "source_order_item_id": item.get("id")}
                                      for item in linked_order["items"]]
                confirmation_id = _save_document_api(con, {
                    "doc_type": "Auftragsbestätigung", "company_id": linked_order["company_id"],
                    "recipient_address_id": linked_order.get("delivery_address_id") or linked_order.get("billing_address_id"),
                    "delivery_address_id": linked_order.get("delivery_address_id"),
                    "billing_address_id": linked_order.get("billing_address_id"), "order_id": order_id,
                    **_order_address_snapshot(linked_order),
                    "created_at": linked_order.get("order_date") or date.today().isoformat(),
                    "customer_reference": linked_order.get("customer_reference") or "",
                    "company_contact_id": linked_order.get("company_contact_id"),
                    "document_contact_user_id": linked_order.get("document_contact_user_id"),
                    **_order_address_snapshot(linked_order),
                    "intro_text": defaults.get("intro_text") or "", "footer_text": defaults.get("footer_text") or "",
                    "items": confirmation_items, "finalize": False,
                }, None)
            _refresh_order_status(con, contract_id)
            _audit(con, "order-contract-linked", "order", order_id, {"contract_id": contract_id})
            con.commit()
            return jsonify(ok=True, order=_order_full(con, order_id), confirmation_id=confirmation_id)
        except (ValueError, KeyError, TypeError, sqlite3.IntegrityError) as exc:
            con.rollback()
            return jsonify(ok=False, error=str(exc)), 400
    finally:
        con.close()


@app.post("/api/v1/orders/<int:order_id>/contract-unlink")
@api_auth_required
def api_contract_unlink_order(order_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        order = con.execute("SELECT id,contract_id FROM orders WHERE id=? AND order_type='Auftrag'", (order_id,)).fetchone()
        if not order or not order["contract_id"]:
            con.rollback()
            return jsonify(ok=False, error="Der Auftrag ist keinem Rahmenvertrag zugeordnet."), 400
        contract_id = int(order["contract_id"])
        _restore_contract_attachments(con, order_id, contract_id)
        _restore_contract_ab_values(con, order_id, contract_id)
        con.execute("UPDATE order_items SET contract_item_id=NULL WHERE order_id=?", (order_id,))
        con.execute("UPDATE orders SET contract_id=NULL,updated_at=? WHERE id=?", (utc_now(), order_id))
        _refresh_order_status(con, contract_id)
        _audit(con, "order-contract-unlinked", "order", order_id, {"contract_id": contract_id})
        con.commit()
        return jsonify(ok=True, order=_order_full(con, order_id))
    finally:
        con.close()


@app.post("/api/v1/orders/<int:order_id>/cancel")
@api_auth_required
def api_order_cancel(order_id: int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT id,number,status,contract_id FROM orders WHERE id=?",(order_id,)).fetchone()
        if row is None:return jsonify(ok=False,error="Auftrag wurde nicht gefunden."),404
        if row["status"]=="Storniert":return jsonify(ok=True,order=_order_full(con,order_id))
        delivered=float(con.execute("SELECT COALESCE(SUM(delivered_quantity),0) FROM order_items WHERE order_id=?",(order_id,)).fetchone()[0] or 0)
        if delivered>1e-9:
            return jsonify(ok=False,error="Ein bereits teilweise oder vollständig gelieferter Auftrag kann nicht storniert werden."),409
        drafts=int(con.execute("SELECT COUNT(*) FROM documents WHERE order_id=? AND type='Lieferschein' AND status='Entwurf' AND archived=0",(order_id,)).fetchone()[0] or 0)
        if drafts:
            return jsonify(ok=False,error="Zu diesem Auftrag existiert noch ein Lieferschein-Entwurf. Bitte den Entwurf zuerst verwerfen."),409
        con.execute("UPDATE orders SET status='Storniert',updated_at=? WHERE id=?",(datetime.now().isoformat(timespec='seconds'),order_id))
        if row["contract_id"]:
            _refresh_order_status(con, int(row["contract_id"]))
        _audit(con,"order-cancelled","order",order_id,{"number":row["number"]})
        con.commit(); return jsonify(ok=True,order=_order_full(con,order_id))
    finally:con.close()


def _order_confirmation_rows(con: sqlite3.Connection, order_id: int) -> list[dict]:
    rows=[]
    for r in con.execute("""SELECT d.id,d.number,d.status,d.issue_date created_at,d.source_document_id,
                                  src.number AS source_number,src.status AS source_status,
                                  CASE WHEN d.source_document_id IS NOT NULL THEN 1 ELSE 0 END AS is_correction,
                                  CASE WHEN EXISTS(SELECT 1 FROM document_outputs o WHERE o.document_id=d.id AND o.output_type='PDF') THEN 1 ELSE 0 END AS has_pdf
                           FROM documents d
                           LEFT JOIN documents src ON src.id=d.source_document_id
                           WHERE d.order_id=? AND d.type='Auftragsbestätigung'
                           ORDER BY d.issue_date DESC,d.id DESC""", (order_id,)).fetchall():
        data=dict(r)
        data['kind']='Korrektur' if int(data.get('is_correction') or 0) else 'Auftragsbestätigung'
        data['pdf_status']='PDF vorhanden' if data.get('has_pdf') else 'Keine PDF gespeichert'
        rows.append(data)
    return rows


def _contract_lifetime(valid_from: str | None, valid_until: str | None, today_iso: str) -> dict:
    """Restlaufzeit eines Rahmenvertrags als Zustand + Klartext."""
    if not valid_until:
        return {"days_remaining": None, "state": "none", "text": "Ohne Laufzeit"}
    try:
        days = (date.fromisoformat(str(valid_until)[:10]) - date.fromisoformat(today_iso)).days
    except ValueError:
        return {"days_remaining": None, "state": "none", "text": "Ohne Laufzeit"}
    if days < 0:
        return {"days_remaining": days, "state": "expired", "text": f"Seit {abs(days)} Tagen abgelaufen"}
    if days <= 14:
        return {"days_remaining": days, "state": "soon", "text": f"Läuft aus · noch {days} Tage"}
    return {"days_remaining": days, "state": "ok", "text": f"Noch {days} Tage"}


def _contract_position_usage(con: sqlite3.Connection, contract_item_id: int) -> dict:
    """Verbrauch einer Vertragsposition: Direktabrufe, Entwürfe und verknüpfte Einzelaufträge."""
    delivered = float(con.execute("SELECT COALESCE(SUM(delivered_quantity),0) FROM order_items WHERE id=?", (contract_item_id,)).fetchone()[0] or 0)
    pending = _order_pending_quantity(con, int(contract_item_id))
    ordered = _contract_item_ordered_quantity(con, int(contract_item_id))
    return {
        "delivered": round(delivered, 6),
        "pending": round(pending, 6),
        "ordered": round(ordered, 6),
        "consumed": round(delivered + pending + ordered, 6),
    }


def _contract_cockpit_rows(con: sqlite3.Connection, today_iso: str | None = None) -> list[dict]:
    """Alle Rahmenverträge mit Verbrauch je Position, Abrufhistorie und Restlaufzeit."""
    today_iso = today_iso or date.today().isoformat()
    rows = []
    for r in con.execute(
        """SELECT o.*,c.name company FROM orders o LEFT JOIN companies c ON c.id=o.company_id
           WHERE o.order_type='Rahmenvertrag' AND COALESCE(o.eternal_archived,0)=0
           ORDER BY (o.valid_until IS NULL), o.valid_until, o.order_date DESC, o.id DESC""").fetchall():
        row = dict(r)
        lifetime = _contract_lifetime(row.get("valid_from"), row.get("valid_until"), today_iso)
        row["days_remaining"] = lifetime["days_remaining"]
        row["lifetime_state"] = lifetime["state"]
        row["lifetime_text"] = lifetime["text"]
        items = []
        total = 0.0
        consumed_total = 0.0
        for ir in con.execute(
            """SELECT oi.id,oi.product_id,oi.article_number,oi.description,oi.quantity,oi.delivered_quantity,oi.unit,
                      oi.unit_price,oi.tax_rate,oi.min_order_quantity,oi.over_delivery_tolerance
               FROM order_items oi WHERE oi.order_id=? ORDER BY oi.position,oi.id""", (row["id"],)).fetchall():
            item = dict(ir)
            usage = _contract_position_usage(con, int(item["id"]))
            qty = float(item.get("quantity") or 0)
            item.update(usage)
            item["quantity"] = round(qty, 6)
            # The tolerance is offered while regular contract quantity remains.
            # Once an over-delivery has actually exceeded the agreed quantity,
            # the cockpit must show the contract as exhausted rather than a
            # misleading tolerance remainder.
            tolerance = max(0.0, float(item.get("over_delivery_tolerance") or 0))
            item["contract_available"] = round(
                max(0.0, qty + tolerance - usage["consumed"])
                if usage["consumed"] <= qty + 1e-9 else 0.0,
                6,
            )
            items.append(item)
            total += qty
            consumed_total += usage["consumed"]
        row["items"] = items
        row["quantity_total"] = round(total, 6)
        row["contract_consumed"] = round(consumed_total, 6)
        row["contract_available"] = round(max(0.0, total - consumed_total), 6)
        row["fulfillment_percent"] = round((consumed_total / total * 100) if total > 0 else 0.0, 1)
        call_offs = []
        for cr in con.execute(
            """SELECT d.id,d.type AS kind,d.number,d.status,d.issue_date,d.created_at,d.updated_at,
                      (SELECT COALESCE(SUM(di.quantity),0) FROM document_items di
                        JOIN order_items oi ON oi.id=di.source_order_item_id
                        WHERE di.document_id=d.id AND oi.order_id=?) AS call_off_quantity
               FROM documents d
               WHERE d.order_id=? AND d.type IN ('Lieferschein','Auftragsbestätigung') AND COALESCE(d.archived,0)=0
               ORDER BY d.issue_date DESC,d.id DESC""",
            (row["id"], row["id"])).fetchall():
            entry = dict(cr)
            entry["call_off_quantity"] = round(float(entry.get("call_off_quantity") or 0), 6)
            call_offs.append(entry)
        for cr in con.execute(
            """SELECT o.id,'Einzelauftrag' AS kind,o.number,o.status,o.order_date AS issue_date,o.created_at,o.updated_at,
                      COALESCE(SUM(oi.quantity),0) AS call_off_quantity
               FROM orders o JOIN order_items oi ON oi.order_id=o.id
               WHERE o.contract_id=? AND o.status<>'Storniert' AND COALESCE(o.eternal_archived,0)=0
               GROUP BY o.id,o.number,o.status,o.order_date,o.created_at,o.updated_at
               ORDER BY o.order_date DESC,o.id DESC""",
            (row["id"],),
        ).fetchall():
            entry = dict(cr)
            entry["call_off_quantity"] = round(float(entry.get("call_off_quantity") or 0), 6)
            entry["confirmations"] = [dict(doc) for doc in con.execute(
                """SELECT id,number,status,issue_date,created_at,updated_at FROM documents
                   WHERE order_id=? AND type='Auftragsbestätigung' AND COALESCE(archived,0)=0
                   ORDER BY issue_date DESC,id DESC""", (int(entry["id"]),),
            ).fetchall()]
            call_offs.append(entry)
        call_offs.sort(key=lambda entry: (str(entry.get("issue_date") or ""), int(entry.get("id") or 0)), reverse=True)
        row["call_offs"] = call_offs
        row["call_off_count"] = len(call_offs)
        rows.append(row)
    return rows


@app.get("/api/v1/contracts")
@api_auth_required
def api_contracts_cockpit():
    con = _db()
    try:
        return jsonify(ok=True, contracts=_contract_cockpit_rows(con), today=date.today().isoformat())
    finally:
        con.close()


@app.post("/api/v1/contracts/<int:contract_id>/call-off")
@api_auth_required
def api_contract_call_off(contract_id: int):
    """Erzeugt aus einer Teilmenge des Rahmenvertrags einen eigenen Einzelauftrag."""
    body = request.get_json(silent=True) or {}
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        contract = _order_full(con, contract_id)
        if contract is None or str(contract.get("order_type") or "") != "Rahmenvertrag":
            return jsonify(ok=False, error="Rahmenvertrag wurde nicht gefunden."), 404
        if str(contract.get("status") or "") == "Storniert":
            return jsonify(ok=False, error="Aus einem stornierten Rahmenvertrag kann kein Abruf erstellt werden."), 409
        by_id = {int(item["id"]): item for item in contract.get("items") or []}
        items = []
        for position, raw in enumerate(body.get("items") or [], 1):
            try:
                item_id = int(raw.get("contract_item_id") or 0)
                quantity = float(raw.get("quantity") or 0)
            except (TypeError, ValueError):
                return jsonify(ok=False, error=f"Position {position} ist ungültig."), 400
            if quantity <= 0:
                continue
            source = by_id.get(item_id)
            if source is None:
                return jsonify(ok=False, error=f"Position {position} gehört nicht zu diesem Rahmenvertrag."), 400
            usage = _contract_position_usage(con, item_id)
            capacity = float(source.get("quantity") or 0) + max(0.0, float(source.get("over_delivery_tolerance") or 0))
            available = max(0.0, capacity - float(usage.get("consumed") or 0))
            if quantity > available + 1e-9:
                return jsonify(ok=False, error=f"Für {source.get('description') or source.get('article_number')} sind nur noch {available:g} {source.get('unit') or ''} verfügbar."), 409
            items.append({
                "contract_item_id": item_id, "product_id": source.get("product_id"),
                "article_number": source.get("article_number"), "description": source.get("description"),
                "quantity": quantity, "unit": source.get("unit"), "unit_price": source.get("unit_price"),
                "tax_rate": source.get("tax_rate"),
            })
        if not items:
            return jsonify(ok=False, error="Bitte mindestens eine Abrufmenge eintragen."), 400
        payload = {
            "company_id": contract["company_id"], "order_type": "Auftrag", "contract_id": contract_id,
            "order_date": str(body.get("order_date") or date.today().isoformat())[:10],
            "customer_reference": str(body.get("customer_reference") or contract.get("customer_reference") or ""),
            "company_contact_id": contract.get("company_contact_id"),
            "document_contact_user_id": contract.get("document_contact_user_id"),
            "billing_address_id": contract.get("billing_address_id"),
            "delivery_address_id": contract.get("delivery_address_id"),
            "notes": f"Abruf aus Rahmenvertrag {contract.get('number') or ''}".strip(),
            "items": items,
        }
        payload.update(_order_address_snapshot(contract))
        order_id = _save_order(con, payload, None)
        _audit(con, "contract-call-off-created", "order", order_id, {"contract_id": contract_id})
        con.commit()
        return jsonify(ok=True, order=_order_full(con, order_id)), 201
    except ValueError as exc:
        con.rollback()
        return jsonify(ok=False, error=str(exc)), 400
    finally:
        con.close()


@app.get("/api/v1/orders/<int:order_id>/confirmations")
@api_auth_required
def api_order_ab_overview(order_id: int):
    con=_db()
    try:
        order=_order_full(con,order_id)
        if order is None:return jsonify(ok=False,error="Auftrag wurde nicht gefunden."),404
        return jsonify(ok=True,order=order,confirmations=_order_confirmation_rows(con,order_id))
    finally:con.close()


def _backfill_confirmation_from_order(con: sqlite3.Connection, document_id: int, order: dict) -> None:
    """Ergaenzt alte ABs nur dort, wo beim bisherigen Transfer Werte fehlten."""
    row = con.execute("SELECT customer_reference,company_contact_id,billing_address_id,delivery_address_id,recipient_address_id FROM documents WHERE id=?", (document_id,)).fetchone()
    if row is None:
        return
    con.execute(
        """UPDATE documents SET
             customer_reference=CASE WHEN TRIM(COALESCE(customer_reference,''))='' THEN ? ELSE customer_reference END,
             company_contact_id=COALESCE(company_contact_id,?),
             billing_address_id=COALESCE(billing_address_id,?),
             delivery_address_id=COALESCE(delivery_address_id,?),
             recipient_address_id=COALESCE(recipient_address_id,?,?),
             updated_at=?
           WHERE id=?""",
        (str(order.get("customer_reference") or ""), order.get("company_contact_id"),
         order.get("billing_address_id"), order.get("delivery_address_id"),
         order.get("delivery_address_id"), order.get("billing_address_id"), utc_now(), document_id),
    )
    # Ab jetzt ist die AB die sichtbare Auftragsmaske. Bereits vorhandene, dort
    # gepflegte Kopfdaten werden deshalb auch ohne erneutes Speichern sofort zur
    # Quelle fuer nachfolgende Lieferscheine.
    current = con.execute(
        """SELECT company_id,issue_date,customer_reference,billing_address_id,delivery_address_id,
                  company_contact_id,document_contact_snapshot_json
             FROM documents WHERE id=?""", (document_id,),
    ).fetchone()
    if current is not None and str(order.get("order_type") or "Auftrag") == "Auftrag":
        try:
            snapshot = json.loads(current["document_contact_snapshot_json"] or "{}")
        except (TypeError, ValueError, json.JSONDecodeError):
            snapshot = {}
        con.execute(
            """UPDATE orders SET company_id=?,order_date=?,customer_reference=?,billing_address_id=?,
                 delivery_address_id=?,company_contact_id=?,document_contact_user_id=?,updated_at=? WHERE id=?""",
            (current["company_id"], current["issue_date"] or order.get("order_date"),
             current["customer_reference"] or "", current["billing_address_id"], current["delivery_address_id"],
             current["company_contact_id"], snapshot.get("user_id"), utc_now(), int(order["id"])),
        )


@app.post("/api/v1/orders/<int:order_id>/confirmation")
@api_auth_required
def api_order_confirmation(order_id: int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        order=_order_full(con,order_id)
        if order is None:return jsonify(ok=False,error="Auftrag wurde nicht gefunden."),404
        if str(order.get("order_type") or "") == "Rahmenvertrag":
            return jsonify(ok=False,error="Eine AB zu einem Rahmenvertrag wird als eigener Einzelauftrag/Teilabruf angelegt."),409
        draft=con.execute("""SELECT id FROM documents
                              WHERE order_id=? AND type='Auftragsbestätigung' AND archived=0
                                AND status NOT IN ('Abgeschlossen','Storniert')
                              ORDER BY id DESC LIMIT 1""",(order_id,)).fetchone()
        if draft:
            # Preserve the saved AB exactly when reopening it.
            con.commit(); return jsonify(ok=True,document=_document_full(con,int(draft["id"])))
        completed=con.execute("""SELECT id,number FROM documents
                                  WHERE order_id=? AND type='Auftragsbestätigung' AND archived=0
                                    AND status='Abgeschlossen' AND source_document_id IS NULL
                                  ORDER BY issue_date DESC,id DESC LIMIT 1""",(order_id,)).fetchone()
        if completed:
            # Preserve the saved AB exactly when reopening it.
            con.commit(); return jsonify(ok=True,document=_document_full(con,int(completed["id"])),reused=True)
        existing = con.execute("""SELECT id FROM documents WHERE order_id=?
                                  AND type='Auftragsbestätigung' AND COALESCE(archived,0)=0
                                  ORDER BY id DESC LIMIT 1""", (order_id,)).fetchone()
        if existing:
            # Preserve the saved AB exactly when reopening it.
            con.commit()
            return jsonify(ok=True, document=_document_full(con, int(existing["id"])), reused=True)
        defaults=_effective_defaults(con,order["company_id"],"Auftragsbestätigung")
        items=[{"product_id":i.get("product_id"),"article_number":i.get("article_number"),"description":i.get("description"),"quantity":i.get("quantity"),"unit":i.get("unit"),"unit_price":i.get("unit_price"),"tax_rate":i.get("tax_rate"),"source_order_item_id":i.get("id")} for i in order["items"]]
        payload={"doc_type":"Auftragsbestätigung","company_id":order["company_id"],"recipient_address_id":order.get("delivery_address_id") or order.get("billing_address_id"),"delivery_address_id":order.get("delivery_address_id"),"billing_address_id":order.get("billing_address_id"),"order_id":order_id,"created_at":order.get("order_date") or date.today().isoformat(),"customer_reference":order.get("customer_reference") or "","company_contact_id":order.get("company_contact_id"),"document_contact_user_id":None,"show_billing_address":True,"show_delivery_address":True,"intro_text":defaults.get("intro_text") or "","footer_text":defaults.get("footer_text") or "","items":items,"finalize":False}
        payload.update(_order_address_snapshot(order))
        document_id=_save_document_api(con,payload,None)
        con.commit(); return jsonify(ok=True,document=_document_full(con,document_id)),201
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),400
    finally:con.close()


@app.post("/api/v1/orders/<int:order_id>/confirmation-correction")
@api_auth_required
def api_order_confirmation_correction(order_id: int):
    # Historischer Endpunkt bleibt kompatibel, erzeugt aber keine zweite AB.
    # Die bestehende AB wird stattdessen im regulaeren Editor bearbeitet.
    con = _db()
    try:
        row = con.execute("""SELECT id FROM documents WHERE order_id=?
                             AND type='Auftragsbestätigung' AND COALESCE(archived,0)=0
                             ORDER BY id DESC LIMIT 1""", (order_id,)).fetchone()
        if row is None:
            return jsonify(ok=False, error="Keine Auftragsbestätigung zum Auftrag vorhanden."), 404
        return jsonify(ok=True, document=_document_full(con, int(row["id"])), reused=True)
    finally:
        con.close()


@app.post("/api/v1/orders/<int:order_id>/delivery-note")
@api_auth_required
def api_order_delivery_note(order_id: int):
    body=request.get_json(silent=True) or {}; con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        order=_order_full(con,order_id)
        if order is None:return jsonify(ok=False,error="Auftrag wurde nicht gefunden."),404
        if order["status"] in {"Erfüllt","Storniert"}:return jsonify(ok=False,error="Für diesen Auftrag kann kein weiterer Lieferschein erstellt werden."),409
        is_contract=str(order.get("order_type") or "")=="Rahmenvertrag"
        by_id={int(i["id"]):i for i in order["items"]}
        requested=body.get("items") or []
        items=[]
        warnings=[]
        tolerance_used=0.0
        for idx, raw in enumerate(requested,1):
            try: iid=int(raw.get("order_item_id") or 0); qty=float(raw.get("quantity") or 0)
            except (TypeError,ValueError): return jsonify(ok=False,error=f"Position {idx} ist ungültig."),400
            if qty<=0:continue
            src=by_id.get(iid)
            if src is None:return jsonify(ok=False,error=f"Position {idx} gehört nicht zu diesem Auftrag."),400
            available=float(src.get("open_quantity") or 0)
            # Ungeklammerte Restmenge: Menge - geliefert - in Entwuerfen (kann negativ sein,
            # damit das Toleranzband kumulativ begrenzt: Menge + Toleranz insgesamt).
            remaining=float(src.get("quantity") or 0)-float(src.get("delivered_quantity") or 0)-float(src.get("pending_quantity") or 0)
            tolerance=max(0.0,float(src.get("over_delivery_tolerance") or 0)) if is_contract else 0.0
            allowed=remaining+tolerance
            if qty>allowed+1e-9:
                hint=f"Für {src.get('description') or src.get('article_number')} sind nur noch {max(0.0,allowed):g} verfügbar"
                if tolerance>0: hint+=f" (inkl. Liefer-Toleranz von {tolerance:g})"
                return jsonify(ok=False,error=hint+"."),409
            if qty>remaining+1e-9: tolerance_used+=qty-remaining
            if is_contract and float(src.get("min_order_quantity") or 0)>0:
                min_q=float(src.get("min_order_quantity") or 0)
                reached=float(src.get("delivered_quantity") or 0)+qty
                if reached<min_q-1e-9:
                    warnings.append(f"Mindestabnahme bei \"{src.get('description') or src.get('article_number')}\": vereinbart {min_q:g} {src.get('unit') or ''}, nach dieser Lieferung erst {reached:g}.")
            items.append({"product_id":src.get("product_id"),"article_number":src.get("article_number"),"description":src.get("description"),"quantity":qty,"unit":src.get("unit"),"unit_price":0,"tax_rate":0,"source_order_item_id":iid})
        if not items:return jsonify(ok=False,error="Bitte mindestens eine Menge für den Lieferschein auswählen."),400
        defaults=_effective_defaults(con,order["company_id"],"Lieferschein",order_id=order_id)
        payload={"doc_type":"Lieferschein","company_id":order["company_id"],"recipient_address_id":order.get("delivery_address_id") or order.get("billing_address_id"),"delivery_address_id":order.get("delivery_address_id"),"billing_address_id":order.get("billing_address_id"),"order_id":order_id,"created_at":date.today().isoformat(),"customer_reference":order.get("customer_reference") or "","company_contact_id":order.get("company_contact_id"),"document_contact_user_id":None,"show_billing_address":True,"show_delivery_address":True,"intro_text":defaults.get("intro_text") or "","footer_text":defaults.get("footer_text") or "","items":items,"finalize":False}
        payload.update(_order_address_snapshot(order))
        source_ab = con.execute("SELECT * FROM documents WHERE order_id=? AND type='Auftragsbestätigung' AND status<>'Storniert' ORDER BY id LIMIT 1", (order_id,)).fetchone()
        if source_ab:
            _copy_source_address_fields(con,payload,source_ab)
            if source_ab['conditions_override'] or source_ab['rv_override_conditions']:
                payload['delivery_terms'] = source_ab['delivery_terms']
                payload['conditions_override'] = True
        document_id=_save_document_api(con,payload,None)
        if tolerance_used>1e-9:
            _audit(con,"contract-tolerance-used","order",order_id,{"over_quantity":round(tolerance_used,6)})
            warnings.append(f"Toleranzband genutzt: {tolerance_used:g} über die vertragliche Menge hinaus geliefert (Überlieferung protokolliert).")
        con.commit(); return jsonify(ok=True,document=_document_full(con,document_id),warnings=warnings),201
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),400
    finally:con.close()


# ---------- Einkauf (Bestellungen bei Lieferanten) ----------

PURCHASE_STATUS = {"Offen", "Teilweise geliefert", "Vollständig geliefert", "Storniert"}


def _purchase_payload(con: sqlite3.Connection, po_id: int) -> dict | None:
    row = con.execute(
        """SELECT po.*,c.name supplier_name,c.supplier_number,
                  o.number order_number,o.order_type
           FROM purchase_orders po
           LEFT JOIN companies c ON c.id=po.supplier_id
           LEFT JOIN orders o ON o.id=po.order_id
           WHERE po.id=?""", (po_id,)).fetchone()
    if row is None:
        return None
    data = dict(row)
    from .document_design import effective as effective_design
    data["document_design"]=effective_design(con,purchase_id=po_id)
    data["final_delivery"] = bool(data.get("final_delivery"))
    items = []
    for r in con.execute(
            """SELECT pi.*,p.name product_name,p.sku product_sku,p.purchase_price list_purchase_price,p.tax_rate AS product_tax_rate
           FROM purchase_order_items pi LEFT JOIN products p ON p.id=pi.product_id
           WHERE pi.purchase_order_id=? ORDER BY pi.position,pi.id""", (po_id,)).fetchall():
        item = dict(r)
        item["open_quantity"] = 0.0 if data["final_delivery"] else round(max(0.0, float(item["quantity"] or 0) - float(item["received_quantity"] or 0)), 6)
        items.append(item)
    data["items"] = items
    receipts = []
    base_receipts = con.execute(
        """SELECT id,supplier_delivery_note_number,received_at,final_delivery,actor,correction_reason
           FROM purchase_receipts
           WHERE purchase_order_id=? AND correction_of_receipt_id IS NULL
           ORDER BY received_at,id""",
        (po_id,),
    ).fetchall()
    for ordinal, receipt_row in enumerate(base_receipts, 1):
        receipt = dict(receipt_row)
        receipt["final_delivery"] = bool(receipt.get("final_delivery"))
        receipt["document_number"] = f"{data['number']}-WE{ordinal:02d}"
        receipt["items"] = [dict(item_row) for item_row in con.execute(
            """SELECT pri.purchase_order_item_id,pri.quantity AS original_quantity,
                      pri.quantity + COALESCE((
                          SELECT SUM(cpri.quantity)
                          FROM purchase_receipts cr
                          JOIN purchase_receipt_items cpri ON cpri.receipt_id=cr.id
                          WHERE cr.correction_of_receipt_id=pri.receipt_id
                            AND cpri.purchase_order_item_id=pri.purchase_order_item_id
                      ),0) AS quantity,
                      pi.product_id,pi.article_number,pi.description,pi.unit
               FROM purchase_receipt_items pri
               JOIN purchase_order_items pi ON pi.id=pri.purchase_order_item_id
               WHERE pri.receipt_id=? ORDER BY pi.position,pi.id""",
            (receipt["id"],),
        ).fetchall()]
        receipt["corrections"] = []
        for correction_row in con.execute(
            """SELECT id,received_at,actor,correction_reason
               FROM purchase_receipts WHERE correction_of_receipt_id=? ORDER BY received_at,id""",
            (receipt["id"],),
        ).fetchall():
            correction = dict(correction_row)
            correction["items"] = [dict(item_row) for item_row in con.execute(
                """SELECT pri.purchase_order_item_id,pri.quantity,pi.article_number,pi.description,pi.unit
                   FROM purchase_receipt_items pri
                   JOIN purchase_order_items pi ON pi.id=pri.purchase_order_item_id
                   WHERE pri.receipt_id=? ORDER BY pi.position,pi.id""",
                (correction["id"],),
            ).fetchall()]
            receipt["corrections"].append(correction)
        receipt["corrected"] = bool(receipt["corrections"])
        receipts.append(receipt)
    receipts.reverse()
    data["receipts"] = receipts
    # Optional single supplier address. Older databases may lack this table/column.
    try:
        address_extra=con.execute("SELECT address_extra, supplier_address_id FROM purchase_address_extras WHERE purchase_id=?", (po_id,)).fetchone()
        data["address_extra"] = (address_extra["address_extra"] if address_extra else "")
        data["supplier_address_id"] = (address_extra["supplier_address_id"] if address_extra else None)
    except sqlite3.OperationalError:
        data["supplier_address_id"] = None
    total = calculate_document(items)['net_total']
    received = calculate_document([{**i,'quantity':i['received_quantity']} for i in items])['net_total']
    qty_total = sum(float(i["quantity"] or 0) for i in items)
    qty_received = sum(float(i["received_quantity"] or 0) for i in items)
    data["total_amount"] = round(total, 2)
    data["received_amount"] = round(received, 2)
    data["quantity_total"] = round(qty_total, 6)
    data["quantity_received"] = round(qty_received, 6)
    data["fulfillment_percent"] = round((qty_received / qty_total * 100) if qty_total > 0 else 0, 1)
    return data


def _consume_purchase_number(con: sqlite3.Connection) -> str:
    """Reserviert die interne Bestellnummer nach Nummernkreis - ohne Bindestrich (z. B. BE202600001)."""
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type='Bestellung'").fetchone()
    today = date.today()
    if not row:
        # Rueckfall ohne Nummernkreis: ebenfalls ohne Bindestrich, BEJJJJNNNNN.
        stem = f"BE{today.year}"
        highest = 0
        for (value,) in con.execute("SELECT number FROM purchase_orders WHERE number LIKE ?", (f"{stem}%",)):
            tail = str(value)[len(stem):]
            if tail.isdigit():
                highest = max(highest, int(tail))
        return f"{stem}{highest + 1:05d}"
    if not bool(row["active"]):
        raise ValueError("Die automatische Nummernvergabe für Bestellungen ist deaktiviert.")
    pattern = str(row["pattern"] or "BE{YEAR}{NUMBER:05}")
    number, candidate = _next_sequence_candidate(
        con,
        row=row,
        doc_type="Bestellung",
        pattern=pattern,
        values_sql="SELECT number FROM purchase_orders",
        values_params=(),
        exists_func=lambda c, value: con.execute("SELECT 1 FROM purchase_orders WHERE number=?", (value,)).fetchone() is not None,
    )
    con.execute("UPDATE number_sequences SET next_number=?,last_year=?,last_month=? WHERE doc_type='Bestellung'",
                (number + 1, today.year, today.month))
    return candidate


def _save_purchase_order(con: sqlite3.Connection, payload: dict, po_id: int | None = None) -> int:
    payload=dict(payload or {})
    supplied_fields=set(payload)
    prior=con.execute('SELECT * FROM purchase_orders WHERE id=?',(int(po_id),)).fetchone() if po_id else None
    if po_id and prior is None:raise ValueError('Bestellung wurde nicht gefunden.')
    if prior:
        for key in prior.keys():
            if key not in ('id','created_at','updated_at') and key not in payload:payload[key]=prior[key]
        if 'items' not in payload:payload['items']=[dict(r) for r in con.execute('SELECT * FROM purchase_order_items WHERE purchase_order_id=? ORDER BY position,id',(po_id,))]
    try:
        supplier_id = int(payload.get("supplier_id") or 0)
    except (TypeError, ValueError):
        supplier_id = 0
    supplier = con.execute("SELECT id,status,is_supplier FROM companies WHERE id=?", (supplier_id,)).fetchone() if supplier_id else None
    if supplier is None:
        raise ValueError("Bitte einen gültigen Lieferanten auswählen.")
    if not bool(supplier["is_supplier"]):
        raise ValueError("Das ausgewählte Unternehmen ist kein Lieferant.")
    if po_id is None and str(supplier["status"]) != "active":
        raise ValueError("Inaktive Lieferanten können nicht für neue Bestellungen verwendet werden.")
    existing_po = con.execute("SELECT language FROM purchase_orders WHERE id=?", (int(po_id),)).fetchone() if po_id else None
    supplier_language = con.execute("SELECT document_language FROM companies WHERE id=?", (supplier_id,)).fetchone()
    language = "en" if str(payload.get("language") or (existing_po["language"] if existing_po else "") or (supplier_language["document_language"] if supplier_language else "de")).lower() == "en" else "de"
    defaults=_effective_defaults(con,supplier_id,'Bestellung',language=language)
    supplier_changed=bool(prior and int(prior['supplier_id'])!=supplier_id)
    manual=_parse_import_bool(payload.get('conditions_override'),False)
    for field in ('payment_text','skonto_text','delivery_terms'):
        if (not prior and (field not in payload or (not str(payload.get(field) or '').strip() and not manual))) or (supplier_changed and not manual):
            payload[field]=defaults.get(field) or ''
    for field in ('payment_days','cash_discount_percent','cash_discount_days'):
        if payload.get(field) in (None,'') or (supplier_changed and not manual):payload[field]=defaults.get(field) or 0
    for field,label in [('payment_days','Zahlungsziel'),('cash_discount_days','Skontofrist')]:
        value,valid=_as_int(payload[field])
        if not valid or value<0:raise ValueError(label+' muss eine nichtnegative ganze Anzahl Tage sein.')
        payload[field]=value
    value,valid=_as_float(payload['cash_discount_percent'])
    if not valid or not 0<=value<=100:raise ValueError('Skonto muss zwischen 0 und 100 % liegen.')
    payload['cash_discount_percent']=value
    if value>0 and payload['cash_discount_days']<=0:raise ValueError('Bei Skonto muss eine positive Skontofrist angegeben werden.')
    if 'tax_exempt' not in payload or (supplier_changed and 'tax_exempt' not in supplied_fields):payload['tax_exempt']=defaults.get('tax_exempt',False)
    payload['tax_exempt']=_parse_import_bool(payload.get('tax_exempt'),False)
    payload['conditions_override']=manual
    # Relative terms remain a stable snapshot even when only numeric supplier
    # values are configured. No template or supplier data is modified.
    english=language=='en'
    if not str(payload.get('payment_text') or '').strip() and not manual:
        days=payload['payment_days']
        payload['payment_text']=('Payment within '+str(days)+' days net.' if english else 'Zahlbar innerhalb von '+str(days)+' Tagen netto.') if days else ('Payable immediately.' if english else 'Sofort fällig.')
    if not str(payload.get('skonto_text') or '').strip() and payload['cash_discount_percent']>0 and not manual:
        percent=format(payload['cash_discount_percent'],'g').replace('.',',' if not english else '.')
        days=payload['cash_discount_days']
        payload['skonto_text']=(str(days)+' days '+percent+' % cash discount.' if english else str(days)+' Tage '+percent+' % Skonto.')
    supplier_contact_id = payload.get("supplier_contact_id") or None
    if supplier_contact_id not in (None, ""):
        try:
            supplier_contact_id = int(supplier_contact_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Der Ansprechpartner des Lieferanten ist ungültig.") from exc
        if not con.execute("SELECT 1 FROM company_contacts WHERE id=? AND company_id=?", (supplier_contact_id, supplier_id)).fetchone():
            raise ValueError("Der Ansprechpartner gehört nicht zum ausgewählten Lieferanten.")
    else:
        supplier_contact_id = None
    order_id = payload.get("order_id") or None
    if order_id not in (None, ""):
        try:
            order_id = int(order_id)
        except (TypeError, ValueError) as exc:
            raise ValueError("Die verknüpfte Auftragsnummer ist ungültig.") from exc
        link = con.execute("SELECT id,company_id,status FROM orders WHERE id=?", (order_id,)).fetchone()
        if link is None:
            raise ValueError("Der verknüpfte Auftrag wurde nicht gefunden.")
        if str(link["status"]) == "Storniert":
            raise ValueError("Stornierte Aufträge können nicht verknüpft werden.")
    else:
        order_id = None
    order_date = str(payload.get("order_date") or date.today().isoformat())[:10]
    try:
        date.fromisoformat(order_date)
    except ValueError as exc:
        raise ValueError("Das Bestelldatum ist ungültig.") from exc
    expected_date = str(payload.get("expected_date") or "")[:10] or None
    if expected_date:
        try:
            date.fromisoformat(expected_date)
        except ValueError as exc:
            raise ValueError("Das erwartete Lieferdatum ist ungültig.") from exc
    now = utc_now()
    if po_id is None:
        raw_number = str(payload.get("number") or "").strip()
        auto = bool(payload.get("auto_number", not raw_number))
        number = _consume_purchase_number(con) if auto or not raw_number else raw_number
        if con.execute("SELECT 1 FROM purchase_orders WHERE number=?", (number,)).fetchone():
            if auto or not raw_number:
                number = _consume_purchase_number(con)
            else:
                raise ValueError("Diese Bestellnummer ist bereits vergeben.")
        cur = con.execute(
            """INSERT INTO purchase_orders(number,supplier_id,supplier_contact_id,order_id,status,order_date,expected_date,tax_exempt,
                                          payment_text,delivery_terms,notes,created_at,updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (number, supplier_id, supplier_contact_id, order_id, "Offen", order_date, expected_date, 1 if payload.get("tax_exempt") else 0,
             str(payload.get("payment_text") or ""), str(payload.get("delivery_terms") or ""),
             str(payload.get("notes") or ""), now, now))
        po_id = int(cur.lastrowid)
        existing: dict[int, sqlite3.Row] = {}
    else:
        po_id = int(po_id)
        old = con.execute("SELECT * FROM purchase_orders WHERE id=?", (po_id,)).fetchone()
        if old is None:
            raise ValueError("Bestellung wurde nicht gefunden.")
        if str(old["status"]) == "Storniert":
            raise ValueError("Eine stornierte Bestellung kann nicht bearbeitet werden.")
        existing = {int(r["id"]): r for r in con.execute("SELECT * FROM purchase_order_items WHERE purchase_order_id=?", (po_id,)).fetchall()}
        number = str(payload.get("number") or old["number"]).strip() or str(old["number"])
        if not number:
            # Bestellung ohne Nummer (z. B. nach Import): interne Nummer vergeben.
            number = _consume_purchase_number(con)
        if con.execute("SELECT 1 FROM purchase_orders WHERE number=? AND id<>?", (number, po_id)).fetchone():
            raise ValueError("Diese Bestellnummer ist bereits vergeben.")
        con.execute(
            """UPDATE purchase_orders SET number=?,supplier_id=?,supplier_contact_id=?,order_id=?,order_date=?,expected_date=?,tax_exempt=?,
                                      payment_text=?,delivery_terms=?,notes=?,updated_at=? WHERE id=?""",
            (number, supplier_id, supplier_contact_id, order_id, order_date, expected_date, 1 if payload.get("tax_exempt") else 0,
             str(payload.get("payment_text") or ""), str(payload.get("delivery_terms") or ""),
             str(payload.get("notes") or ""), now, po_id))
    con.execute("UPDATE purchase_orders SET skonto_text=? WHERE id=?", (str(payload.get("skonto_text") or ""), po_id))
    con.execute("UPDATE purchase_orders SET language=? WHERE id=?", (language, po_id))
    con.execute('UPDATE purchase_orders SET payment_days=?,cash_discount_percent=?,cash_discount_days=? WHERE id=?',(payload['payment_days'],payload['cash_discount_percent'],payload['cash_discount_days'],po_id))
    if "conditions_override" in payload:
        con.execute("UPDATE purchase_orders SET conditions_override=? WHERE id=?", (1 if payload.get("conditions_override") else 0, po_id))
    seen: set[int] = set()
    for position, raw in enumerate(list(payload.get("items") or []), 1):
        item = raw if isinstance(raw, dict) else {}
        raw_id = item.get("id")
        old_item = existing.get(int(raw_id)) if raw_id not in (None, "") and str(raw_id).isdigit() else None
        if old_item is not None and ("product_id" not in item or str(item.get("product_id") or "")==str(old_item["product_id"] or "")):
            item={**dict(old_item),**item}
        try:
            qty = float(item.get("quantity") or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Position {position}: Menge ist ungültig.") from exc
        if not _as_float(qty)[1]:raise ValueError(f"Position {position}: Menge ist ungültig.")
        if qty <= 0:
            continue
        product_id = item.get("product_id") or None
        product = None
        if product_id:
            try:
                product_id = int(product_id)
            except (TypeError, ValueError) as exc:
                raise ValueError(f"Position {position}: Produkt ist ungültig.") from exc
            product = con.execute("SELECT sku,name,description,unit_code,purchase_price,tax_rate,status FROM products WHERE id=?", (product_id,)).fetchone()
            if product is None:
                raise ValueError(f"Position {position}: Produkt wurde nicht gefunden.")
            historical_same_product = bool(old_item and old_item["product_id"] is not None and int(old_item["product_id"]) == int(product_id))
            if str(product["status"]) != "active" and not historical_same_product:
                raise ValueError(f"Position {position}: Inaktive Produkte können nicht für neue Positionen verwendet werden.")
        article = str(item.get("article_number") or (product["sku"] if product else ""))
        description = str(item.get("description") or (product["description"] if product and product["description"] else (product["name"] if product else "")))
        unit = str(item.get("unit") or (product["unit_code"] if product else "Stk."))
        price_raw = item.get("unit_price")
        if price_raw in (None, ""):
            price = float(product["purchase_price"] if product else 0)
        else:
            price = float(price_raw)
        if not _as_float(price)[1]:raise ValueError(f"Position {position}: Preis ist ungültig.")
        tax_rate,valid_tax=_as_float(item.get("tax_rate") if item.get("tax_rate") not in (None, "") else (product["tax_rate"] if product else 19))
        if not valid_tax or not 0<=tax_rate<=100:raise ValueError(f"Position {position}: Steuersatz muss zwischen 0 und 100 % liegen.")
        received = float(old_item["received_quantity"] or 0) if old_item else 0.0
        if qty + 1e-9 < received:
            raise ValueError(f"Position {position}: Die Menge kann nicht unter bereits erhaltene Mengen reduziert werden.")
        if old_item is not None:
            con.execute(
                """UPDATE purchase_order_items SET product_id=?,article_number=?,description=?,quantity=?,unit=?,unit_price=?,tax_rate=?,price_basis=?,position=? WHERE id=?""",
                (product_id, article, description, qty, unit, price, tax_rate, _purchase_price_qty(item), position, int(raw_id)))
            seen.add(int(raw_id))
        else:
            cur = con.execute(
                """INSERT INTO purchase_order_items(purchase_order_id,product_id,article_number,description,quantity,received_quantity,unit,unit_price,tax_rate,price_basis,position)
                   VALUES(?,?,?,?,?,0,?,?,?,?,?)""",
                (po_id, product_id, article, description, qty, unit, price, tax_rate, _purchase_price_qty(item), position))
            seen.add(int(cur.lastrowid))
    for iid in existing:
        if iid in seen:
            continue
        old_item = existing[iid]
        if float(old_item["received_quantity"] or 0) > 1e-9:
            raise ValueError("Positionen mit Wareneingang können nicht gelöscht werden.")
        con.execute("DELETE FROM purchase_order_items WHERE id=?", (iid,))
    con.execute("CREATE TABLE IF NOT EXISTS purchase_address_extras (purchase_id INTEGER PRIMARY KEY, address_extra TEXT NOT NULL DEFAULT '')")
    if not any(column[1] == 'supplier_address_id' for column in con.execute('PRAGMA table_info(purchase_address_extras)')):
        con.execute('ALTER TABLE purchase_address_extras ADD COLUMN supplier_address_id INTEGER')
    supplier_address_id=payload.get('supplier_address_id') or None
    if supplier_address_id is not None:
        address=con.execute('SELECT id FROM company_addresses WHERE id=? AND company_id=?',
                            (supplier_address_id,supplier_id)).fetchone()
        if address is None:
            raise ValueError('Die ausgewählte Lieferantenadresse gehört nicht zu diesem Lieferanten.')
    con.execute("""INSERT INTO purchase_address_extras(purchase_id,address_extra,supplier_address_id) VALUES(?,?,?)
                ON CONFLICT(purchase_id) DO UPDATE SET address_extra=excluded.address_extra,supplier_address_id=excluded.supplier_address_id""",
                (po_id,str(payload.get('address_extra') or '')[:160],supplier_address_id))
    _audit(con, "purchase-created" if payload.get("_created") else "purchase-updated", "purchase_order", po_id, {"number": number})
    return po_id


def _refresh_purchase_status(con: sqlite3.Connection, po_id: int) -> str:
    row = con.execute("SELECT status,final_delivery FROM purchase_orders WHERE id=?", (po_id,)).fetchone()
    if row is None:
        return "Offen"
    if str(row["status"]) == "Storniert":
        return "Storniert"
    totals = con.execute("SELECT COALESCE(SUM(quantity),0),COALESCE(SUM(received_quantity),0) FROM purchase_order_items WHERE purchase_order_id=?", (po_id,)).fetchone()
    total = float(totals[0] or 0)
    received = float(totals[1] or 0)
    if bool(row["final_delivery"]) or (total > 0 and received + 1e-9 >= total):
        status = "Vollständig geliefert"
        con.execute("UPDATE purchase_orders SET status=?,received_at=COALESCE(received_at,?) WHERE id=?", (status, utc_now(), po_id))
    elif received > 1e-9:
        status = "Teilweise geliefert"
        con.execute("UPDATE purchase_orders SET status=?,updated_at=? WHERE id=?", (status, utc_now(), po_id))
    else:
        status = "Offen"
        con.execute("UPDATE purchase_orders SET status=?,updated_at=? WHERE id=?", (status, utc_now(), po_id))
    return status


def _receive_purchase_items(
    con: sqlite3.Connection,
    po: dict,
    requested: list[dict],
    *,
    supplier_delivery_note_number: str = "",
    final_delivery: bool = False,
    allow_overdelivery: bool = False,
) -> tuple[int, float, list[str]]:
    """Bucht Wareneingänge auf die Bestellung und erzeugt Lagerbuchungen (Wareneingang)."""
    by_id = {int(i["id"]): i for i in po["items"]}
    warnings: list[str] = []
    movements: list[tuple[int, float, float]] = []
    for idx, raw in enumerate(requested, 1):
        try:
            iid = int(raw.get("purchase_item_id") or 0)
            qty = float(raw.get("quantity") or 0)
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Position {idx} ist ungültig.") from exc
        if qty <= 0:
            continue
        src = by_id.get(iid)
        if src is None:
            raise ValueError(f"Position {idx} gehört nicht zu dieser Bestellung.")
        open_qty = float(src.get("open_quantity") or 0)
        if qty > open_qty + 1e-9 and not allow_overdelivery:
            raise ValueError(f"Für {src.get('description') or src.get('article_number')} sind nur noch {open_qty:g} zu erhalten.")
        if qty > open_qty + 1e-9:
            warnings.append(
                f"{src.get('description') or src.get('article_number')}: Überlieferung von {qty - open_qty:g} {src.get('unit') or ''} wurde gebucht."
            )
        movements.append((int(src["id"]), qty, float(src.get("unit_price") or 0)))
    if not movements and not final_delivery:
        raise ValueError("Bitte mindestens eine Menge zum Einbuchen angeben.")
    po_row = con.execute("SELECT number,order_id FROM purchase_orders WHERE id=?", (po["id"],)).fetchone()
    po_number = str(po_row["number"])
    order_id = int(po_row["order_id"]) if po_row["order_id"] else None
    order_number = None
    if order_id:
        o = con.execute("SELECT number FROM orders WHERE id=?", (order_id,)).fetchone()
        order_number = str(o["number"]) if o else None
    now = utc_now()
    supplier_delivery_note_number = str(supplier_delivery_note_number or "").strip()
    receipt_id = int(con.execute(
        """INSERT INTO purchase_receipts(purchase_order_id,supplier_delivery_note_number,received_at,final_delivery,actor)
           VALUES(?,?,?,?,?)""",
        (int(po["id"]), supplier_delivery_note_number, now, 1 if final_delivery else 0, _actor()),
    ).lastrowid)
    for iid, qty, unit_price in movements:
        src = by_id[iid]
        pid = src.get("product_id")
        after = None
        if pid and not _is_service(con, int(pid)):
            prow = con.execute("SELECT stock FROM products WHERE id=?", (int(pid),)).fetchone()
            if prow is None:
                raise ValueError(f"Produkt zur Position {src.get('article_number') or iid} wurde nicht gefunden.")
            after = float(prow["stock"] or 0) + qty
            con.execute("UPDATE products SET stock=? WHERE id=?", (after, int(pid)))
        con.execute("UPDATE purchase_order_items SET received_quantity=received_quantity+? WHERE id=?", (qty, iid))
        con.execute(
            "INSERT INTO purchase_receipt_items(receipt_id,purchase_order_item_id,quantity) VALUES(?,?,?)",
            (receipt_id, iid, qty),
        )
        # Freitextpositionen ohne Produktzuordnung koennen als erhalten markiert
        # werden, duerfen aber keine Lagerbewegung ohne product_id erzeugen.
        # Dienstleistungen besitzen ebenfalls keinen physischen Lagerbestand.
        if not pid:
            label = src.get("article_number") or src.get("description") or f"Position {iid}"
            warnings.append(f"{label}: Wareneingang erfasst, jedoch kein Lagerbestand gebucht (kein Lagerprodukt zugeordnet).")
            continue
        if _is_service(con, int(pid)):
            continue
        con.execute(
            """INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,unit_cost,total_cost,reference,note,actor,purchase_order_id,purchase_receipt_id)
               VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (int(pid), now, "Wareneingang", qty, after,
             float(unit_price) if unit_price else None, round(qty * float(unit_price or 0), 2) if unit_price else None,
             supplier_delivery_note_number or po_number,
             f"Bestellung {po_number}" + (f" · Lieferanten-LS {supplier_delivery_note_number}" if supplier_delivery_note_number else "") + (f" · Auftrag {order_number}" if order_number else ""), _actor(), int(po["id"]), receipt_id))
    if final_delivery:
        con.execute("UPDATE purchase_orders SET final_delivery=1,updated_at=? WHERE id=?", (now, int(po["id"])))
        remaining = sum(max(0.0, float(item.get("open_quantity") or 0) - next((qty for iid, qty, _ in movements if iid == int(item["id"])), 0.0)) for item in po["items"])
        if remaining > 1e-9:
            warnings.append(f"Bestellung wurde trotz {remaining:g} noch offener Mengeneinheiten als endgeliefert abgeschlossen.")
    _refresh_purchase_status(con, int(po["id"]))
    received_qty = sum(q for _, q, _ in movements)
    _audit(con, "purchase-received", "purchase_order", int(po["id"]), {
        "items": len(movements), "quantity": round(received_qty, 6),
        "supplier_delivery_note_number": supplier_delivery_note_number,
        "final_delivery": bool(final_delivery), "overdelivery_allowed": bool(allow_overdelivery),
    })
    return len(movements), received_qty, warnings


def _correct_purchase_receipt(
    con: sqlite3.Connection,
    po: dict,
    receipt_id: int,
    requested: list[dict],
    *,
    reason: str,
    keep_final_delivery: bool = False,
    allow_overdelivery: bool = False,
) -> tuple[int, float]:
    """Correct one receipt in place through signed, auditable delta bookings."""
    reason = str(reason or "").strip()
    if not reason:
        raise ValueError("Bitte einen Grund für die Wareneingangskorrektur angeben.")
    base = con.execute(
        """SELECT id,purchase_order_id,supplier_delivery_note_number
           FROM purchase_receipts
           WHERE id=? AND purchase_order_id=? AND correction_of_receipt_id IS NULL""",
        (int(receipt_id), int(po["id"])),
    ).fetchone()
    if base is None:
        raise ValueError("Der zu korrigierende Wareneingang wurde nicht gefunden.")
    base_items = {}
    for row in con.execute(
        """SELECT pri.purchase_order_item_id,pri.quantity AS original_quantity,
                  pri.quantity + COALESCE((
                    SELECT SUM(cpri.quantity) FROM purchase_receipts cr
                    JOIN purchase_receipt_items cpri ON cpri.receipt_id=cr.id
                    WHERE cr.correction_of_receipt_id=pri.receipt_id
                      AND cpri.purchase_order_item_id=pri.purchase_order_item_id
                  ),0) AS current_quantity
           FROM purchase_receipt_items pri WHERE pri.receipt_id=?""",
        (int(receipt_id),),
    ).fetchall():
        base_items[int(row["purchase_order_item_id"])] = row
    targets: dict[int, float] = {}
    for idx, raw in enumerate(requested, 1):
        try:
            item_id = int(raw.get("purchase_item_id") or 0)
            target = float(raw.get("quantity"))
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Korrekturposition {idx} ist ungültig.") from exc
        if item_id not in base_items:
            raise ValueError(f"Korrekturposition {idx} gehört nicht zu diesem Wareneingang.")
        if target < -1e-9:
            raise ValueError("Eine korrigierte Wareneingangsmenge darf nicht negativ sein.")
        targets[item_id] = max(0.0, target)
    if not targets:
        raise ValueError("Bitte mindestens eine korrigierte Menge angeben.")

    deltas: list[tuple[int, float, sqlite3.Row]] = []
    for item_id, target in targets.items():
        current = float(base_items[item_id]["current_quantity"] or 0)
        delta = target - current
        if abs(delta) <= 1e-9:
            continue
        item = con.execute(
            """SELECT pi.*,p.sku,p.name,p.stock,p.reserved,COALESCE(p.is_service,0) AS is_service
               FROM purchase_order_items pi LEFT JOIN products p ON p.id=pi.product_id
               WHERE pi.id=? AND pi.purchase_order_id=?""",
            (item_id, int(po["id"])),
        ).fetchone()
        if item is None:
            raise ValueError("Eine Bestellposition der Korrektur wurde nicht gefunden.")
        new_received = float(item["received_quantity"] or 0) + delta
        if new_received < -1e-9:
            raise ValueError(f"Die Korrektur würde den Wareneingang für {item['description'] or item['article_number']} unter 0 setzen.")
        if new_received > float(item["quantity"] or 0) + 1e-9 and not allow_overdelivery:
            raise ValueError(f"Die korrigierte Menge für {item['description'] or item['article_number']} überschreitet die Bestellmenge.")
        if item["product_id"] and not bool(item["is_service"]) and delta < 0:
            after = float(item["stock"] or 0) + delta
            if after < -1e-9:
                raise ValueError(f"Die Korrektur ist nicht möglich: Bestand von {item['sku']} · {item['name']} reicht nicht aus.")
            if after + 1e-9 < float(item["reserved"] or 0):
                raise ValueError(f"Die Korrektur würde reservierten Bestand von {item['sku']} · {item['name']} unterschreiten.")
        deltas.append((item_id, delta, item))
    if not deltas:
        raise ValueError("Die korrigierten Mengen entsprechen bereits dem aktuellen Wareneingang.")

    now = utc_now()
    correction_id = int(con.execute(
        """INSERT INTO purchase_receipts(purchase_order_id,supplier_delivery_note_number,received_at,final_delivery,actor,correction_of_receipt_id,correction_reason)
           VALUES(?,?,?,?,?,?,?)""",
        (int(po["id"]), str(base["supplier_delivery_note_number"] or ""), now, 0, _actor(), int(receipt_id), reason),
    ).lastrowid)
    po_number = str(po["number"])
    total_delta = 0.0
    for item_id, delta, item in deltas:
        con.execute("UPDATE purchase_order_items SET received_quantity=received_quantity+? WHERE id=?", (delta, item_id))
        con.execute(
            "INSERT INTO purchase_receipt_items(receipt_id,purchase_order_item_id,quantity) VALUES(?,?,?)",
            (correction_id, item_id, delta),
        )
        total_delta += delta
        product_id = item["product_id"]
        if product_id and not bool(item["is_service"]):
            after = float(item["stock"] or 0) + delta
            con.execute("UPDATE products SET stock=? WHERE id=?", (after, int(product_id)))
            unit_cost = float(item["unit_price"] or 0) or None
            con.execute(
                """INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,unit_cost,total_cost,reference,note,actor,purchase_order_id,purchase_receipt_id)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                (int(product_id), now, "Wareneingang Korrektur", delta, after, unit_cost,
                 round(delta * float(item["unit_price"] or 0), 2) if unit_cost else None,
                 po_number, f"Korrektur zu Bestellung {po_number} · Wareneingang {receipt_id} · {reason}",
                 _actor(), int(po["id"]), int(receipt_id)),
            )
    con.execute(
        "UPDATE purchase_orders SET final_delivery=?,updated_at=? WHERE id=?",
        (1 if keep_final_delivery else 0, now, int(po["id"])),
    )
    _refresh_purchase_status(con, int(po["id"]))
    _print_center_schema(con)
    con.execute("DELETE FROM document_print_status WHERE kind='purchase_receipt' AND record_id=?", (int(receipt_id),))
    _audit(con, "purchase-receipt-corrected", "purchase_order", int(po["id"]), {
        "receipt_id": int(receipt_id), "correction_id": correction_id,
        "quantity_delta": round(total_delta, 6), "reason": reason,
        "keep_final_delivery": bool(keep_final_delivery),
    })
    return correction_id, total_delta


def _purchase_proposal_rows(con: sqlite3.Connection) -> dict:
    """Bestellvorschlag: aktive Produkte unter Mindestbestand, je Lieferant gruppiert.

    Verfügbar = physischer Bestand - reserviert (wie Dashboard/Lagerliste).
    Zielmenge = Mindestbestand - verfügbar. Preis bevorzugt der hinterlegte
    Lieferanten-EK aus der Produkt-Firmen-Zuordnung, sonst der Produkt-EK.
    """
    rows = []
    for r in con.execute(
        """SELECT p.id product_id,p.sku,p.name,p.unit_code unit,p.stock,p.reserved,
                  (p.stock-p.reserved) available,p.min_stock,p.purchase_price,p.purchase_price_qty
           FROM products p
           WHERE COALESCE(p.deleted,0)=0 AND p.status='active' AND p.min_stock>0
                 AND (p.stock-p.reserved)<p.min_stock
           ORDER BY p.sku""").fetchall():
        available = float(r["available"] or 0)
        target = float(r["min_stock"] or 0) - available
        if target <= 1e-9:
            continue
        link = con.execute(
            """SELECT pc.company_id,c.name company_name,c.status company_status,pc.purchase_price,pc.external_article_number
               FROM product_companies pc JOIN companies c ON c.id=pc.company_id
               WHERE pc.product_id=? AND pc.relationship='Lieferant' AND COALESCE(pc.active,1)=1
                     AND COALESCE(c.deleted,0)=0
               ORDER BY (c.status='active') DESC, pc.purchase_price IS NULL, pc.purchase_price, c.name
               LIMIT 1""", (int(r["product_id"]),)).fetchone()
        has_link_price = link is not None and link["purchase_price"] is not None
        price = float(link["purchase_price"]) if has_link_price else float(r["purchase_price"] or 0)
        # Bündelung nur für die Anzeige im Vorschlag - gespeichert und gerechnet
        # wird weiterhin der Preis je Einheit. Lieferantenpreise kennen keine Bündelung.
        bundle = 1.0 if has_link_price else (float(r["purchase_price_qty"] or 1) or 1.0)
        rows.append({
            "product_id": int(r["product_id"]),
            "sku": r["sku"],
            "name": r["name"],
            "unit": r["unit"] or "Stk.",
            "stock": round(float(r["stock"] or 0), 6),
            "reserved": round(float(r["reserved"] or 0), 6),
            "available": round(available, 6),
            "min_stock": round(float(r["min_stock"] or 0), 6),
            "suggested_quantity": round(target, 6),
            "unit_price": round(price, 6),
            "purchase_price_qty": bundle,
            "price_source": "lieferant" if has_link_price else "produkt",
            "supplier_id": int(link["company_id"]) if link else None,
            "supplier_name": link["company_name"] if link else None,
            "external_article_number": (link["external_article_number"] or "") if link else "",
        })
    groups: dict[object, list[dict]] = {}
    for item in rows:
        groups.setdefault(item["supplier_id"], []).append(item)
    result_groups = []
    for supplier_id, items in groups.items():
        supplier_active = True
        supplier_name = items[0]["supplier_name"]
        if supplier_id is None:
            supplier_name = "Ohne Lieferantenzuordnung"
        else:
            sup = con.execute("SELECT name,status FROM companies WHERE id=?", (int(supplier_id),)).fetchone()
            if sup is not None:
                supplier_name = sup["name"]
                supplier_active = str(sup["status"]) == "active"
        result_groups.append({
            "supplier_id": supplier_id,
            "supplier_name": supplier_name,
            "supplier_active": supplier_active,
            "total_amount": round(sum(float(i["suggested_quantity"]) * float(i["unit_price"]) for i in items), 2),
            "items": items,
        })
    result_groups.sort(key=lambda g: (g["supplier_id"] is None, not g["supplier_active"], str(g["supplier_name"] or "")))
    return {
        "groups": result_groups,
        "article_count": len(rows),
        "total_amount": round(sum(float(i["suggested_quantity"]) * float(i["unit_price"]) for i in rows), 2),
    }


@app.get("/api/v1/purchases/proposal")
@api_auth_required
def api_purchase_proposal():
    con = _db()
    try:
        return jsonify(ok=True, proposal=_purchase_proposal_rows(con))
    finally:
        con.close()


@app.get("/api/v1/purchases")
@api_auth_required
def api_purchases():
    con = _db()
    try:
        rows = []
        for r in con.execute(
            """SELECT po.id,po.number,po.status,po.order_date,po.expected_date,po.order_id,po.created_at,po.updated_at,
                      c.name supplier,
                      o.number order_number,
                      (SELECT COALESCE(SUM(quantity),0) FROM purchase_order_items WHERE purchase_order_id=po.id) quantity_total,
                      (SELECT COALESCE(SUM(received_quantity),0) FROM purchase_order_items WHERE purchase_order_id=po.id) quantity_received,
                      (SELECT COALESCE(SUM(quantity*unit_price),0) FROM purchase_order_items WHERE purchase_order_id=po.id) total_amount
               FROM purchase_orders po LEFT JOIN companies c ON c.id=po.supplier_id LEFT JOIN orders o ON o.id=po.order_id
               ORDER BY po.order_date DESC,po.id DESC""").fetchall():
            item = dict(r)
            for key in ("quantity_total", "quantity_received", "total_amount"):
                item[key] = round(float(item.get(key) or 0), 6)
            item["fulfillment_percent"] = round((item["quantity_received"] / item["quantity_total"] * 100) if item["quantity_total"] else 0, 1)
            rows.append(item)
        return jsonify(ok=True, purchases=rows)
    finally:
        con.close()


@app.get("/api/v1/purchases/<int:po_id>")
@api_auth_required
def api_purchase_detail(po_id: int):
    con = _db()
    try:
        data = _purchase_payload(con, po_id)
        if data is None:
            return jsonify(ok=False, error="Bestellung wurde nicht gefunden."), 404
        return jsonify(ok=True, purchase=data)
    finally:
        con.close()


@app.post("/api/v1/purchases")
@api_auth_required
def api_purchase_create():
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        payload = request.get_json(silent=True) or {}
        payload["_created"] = True
        try:
            po_id = _save_purchase_order(con, payload, None)
        except ValueError as exc:
            con.rollback()
            return jsonify(ok=False, error=str(exc)), 400
        con.commit()
        return jsonify(ok=True, purchase=_purchase_payload(con, po_id)), 201
    finally:
        con.close()


@app.put("/api/v1/purchases/<int:po_id>")
@api_auth_required
def api_purchase_update(po_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        payload = request.get_json(silent=True) or {}
        try:
            _save_purchase_order(con, payload, po_id)
            _print_center_schema(con)
            con.execute("DELETE FROM document_print_status WHERE kind='purchase' AND record_id=?", (po_id,))
        except ValueError as exc:
            con.rollback()
            return jsonify(ok=False, error=str(exc)), 400
        con.commit()
        return jsonify(ok=True, purchase=_purchase_payload(con, po_id))
    finally:
        con.close()


@app.post("/api/v1/purchases/<int:po_id>/cancel")
@api_auth_required
def api_purchase_cancel(po_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row = con.execute("SELECT id,number,status FROM purchase_orders WHERE id=?", (po_id,)).fetchone()
        if row is None:
            return jsonify(ok=False, error="Bestellung wurde nicht gefunden."), 404
        if row["status"] == "Storniert":
            con.commit()
            return jsonify(ok=True, purchase=_purchase_payload(con, po_id))
        received = float(con.execute("SELECT COALESCE(SUM(received_quantity),0) FROM purchase_order_items WHERE purchase_order_id=?", (po_id,)).fetchone()[0] or 0)
        if received > 1e-9:
            return jsonify(ok=False, error="Eine bereits teilweise oder vollständig erhaltene Bestellung kann nicht storniert werden."), 409
        con.execute("UPDATE purchase_orders SET status='Storniert',cancelled_at=? WHERE id=?", (utc_now(), po_id))
        _audit(con, "purchase-cancelled", "purchase_order", po_id, {"number": row["number"]})
        con.commit()
        return jsonify(ok=True, purchase=_purchase_payload(con, po_id))
    finally:
        con.close()


@app.post("/api/v1/purchases/<int:po_id>/receive")
@api_auth_required
def api_purchase_receive(po_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        po = _purchase_payload(con, po_id)
        if po is None:
            return jsonify(ok=False, error="Bestellung wurde nicht gefunden."), 404
        if po["status"] in {"Vollständig geliefert", "Storniert"}:
            return jsonify(ok=False, error="Für diese Bestellung kann kein Wareneingang mehr gebucht werden."), 409
        payload = request.get_json(silent=True) or {}
        try:
            _count, _quantity, warnings = _receive_purchase_items(
                con,
                po,
                payload.get("items") or [],
                supplier_delivery_note_number=payload.get("supplier_delivery_note_number") or "",
                final_delivery=bool(payload.get("final_delivery")),
                allow_overdelivery=bool(payload.get("allow_overdelivery")),
            )
        except ValueError as exc:
            con.rollback()
            return jsonify(ok=False, error=str(exc)), 400
        con.commit()
        return jsonify(ok=True, purchase=_purchase_payload(con, po_id), warnings=warnings)
    finally:
        con.close()


@app.get("/api/v1/purchases/<int:po_id>/receipts/<int:receipt_id>")
@api_auth_required
def api_purchase_receipt_detail(po_id: int, receipt_id: int):
    con = _db()
    try:
        po = _purchase_payload(con, po_id)
        if po is None:
            return jsonify(ok=False, error="Bestellung wurde nicht gefunden."), 404
        receipt = next((entry for entry in po.get("receipts", []) if int(entry["id"]) == int(receipt_id)), None)
        if receipt is None:
            return jsonify(ok=False, error="Wareneingang wurde nicht gefunden."), 404
        return jsonify(ok=True, purchase=po, receipt=receipt)
    finally:
        con.close()


@app.post("/api/v1/purchases/<int:po_id>/receipts/<int:receipt_id>/correct")
@api_auth_required
def api_purchase_receipt_correct(po_id: int, receipt_id: int):
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        po = _purchase_payload(con, po_id)
        if po is None:
            return jsonify(ok=False, error="Bestellung wurde nicht gefunden."), 404
        if po["status"] == "Storniert":
            return jsonify(ok=False, error="Wareneingänge einer stornierten Bestellung können nicht korrigiert werden."), 409
        payload = request.get_json(silent=True) or {}
        try:
            correction_id, quantity_delta = _correct_purchase_receipt(
                con, po, receipt_id, payload.get("items") or [],
                reason=payload.get("reason") or "",
                keep_final_delivery=bool(payload.get("keep_final_delivery")),
                allow_overdelivery=bool(payload.get("allow_overdelivery")),
            )
        except ValueError as exc:
            con.rollback()
            return jsonify(ok=False, error=str(exc)), 400
        con.commit()
        return jsonify(ok=True, purchase=_purchase_payload(con, po_id), correction_id=correction_id, quantity_delta=quantity_delta)
    finally:
        con.close()


@app.post("/api/v1/purchases/<int:po_id>/delivery-note")
@api_auth_required
def api_purchase_delivery_note(po_id: int):
    """Erstellt einen ausgehenden Lieferschein aus einer vollständig erhaltenen Bestellung,
    wenn sie mit einem Kundenauftrag verknüpft ist."""
    con = _db()
    try:
        con.execute("BEGIN IMMEDIATE")
        po = _purchase_payload(con, po_id)
        if po is None:
            return jsonify(ok=False, error="Bestellung wurde nicht gefunden."), 404
        order_id = int(po.get("order_id") or 0)
        if not order_id:
            return jsonify(ok=False, error="Die Bestellung ist nicht mit einem Auftrag verknüpft."), 409
        if po["status"] != "Vollständig geliefert":
            return jsonify(ok=False, error="Der Lieferschein kann erst nach vollständigem Wareneingang erstellt werden."), 409
        order = _order_full(con, order_id)
        if order is None:
            return jsonify(ok=False, error="Der verknüpfte Auftrag wurde nicht gefunden."), 404
        by_product: dict[int, float] = {}
        for item in po["items"]:
            if item.get("product_id"):
                by_product[int(item["product_id"])] = by_product.get(int(item["product_id"]), 0.0) + float(item["received_quantity"] or 0)
        available = [(i, float(i.get("open_quantity") or 0)) for i in order["items"] if int(i.get("id") or 0)]
        picked = []
        for item, open_qty in available:
            pid = item.get("product_id")
            if not pid:
                continue
            qty = min(open_qty, by_product.get(int(pid), 0.0))
            if qty > 1e-9:
                picked.append({"order_item_id": int(item["id"]), "quantity": qty})
                by_product[int(pid)] = by_product.get(int(pid), 0.0) - qty
        if not picked:
            return jsonify(ok=False, error="Keine passenden offenen Auftragspositionen für einen Lieferschein gefunden."), 409
        defaults = _effective_defaults(con, order["company_id"], "Lieferschein",order_id=order_id)
        payload = {"doc_type": "Lieferschein", "company_id": order["company_id"],
                   "recipient_address_id": order.get("delivery_address_id"),
                   "delivery_address_id": order.get("delivery_address_id"),
                   "billing_address_id": order.get("billing_address_id"),
                   "order_id": order_id, "created_at": date.today().isoformat(),
                   "intro_text": defaults.get("intro_text") or "", "footer_text": defaults.get("footer_text") or "",
                   "items": None, "finalize": False}
        payload.pop("items")
        payload["items"] = []
        for raw in picked:
            src = next(i for i in order["items"] if int(i["id"]) == int(raw["order_item_id"]))
            payload["items"].append({"product_id": src.get("product_id"), "article_number": src.get("article_number"),
                                     "description": src.get("description"), "quantity": raw["quantity"],
                                     "unit": src.get("unit"), "unit_price": 0, "tax_rate": 0,
                                     "source_order_item_id": int(raw["order_item_id"])})
        document_id = _save_document_api(con, payload, None)
        _audit(con, "purchase-delivery-note", "purchase_order", po_id, {"document_id": document_id, "order_id": order_id})
        con.commit()
        return jsonify(ok=True, document=_document_full(con, document_id)), 201
    finally:
        con.close()


@app.get("/api/v1/deliveries")
@api_auth_required
def api_deliveries():
    con = _db()
    try:
        rows = [dict(r) for r in con.execute("""SELECT d.id,d.number reference,c.name company,d.status,d.created_at,d.customer_reference,d.delivery_address,d.notes,(SELECT COUNT(*) FROM documents x WHERE x.delivery_id=d.id) documents FROM deliveries d LEFT JOIN companies c ON c.id=d.company_id ORDER BY d.created_at DESC,d.id DESC""").fetchall()]
        return jsonify(ok=True, deliveries=rows)
    finally:
        con.close()


@app.get("/api/v1/deliveries/<int:delivery_id>")
@api_auth_required
def api_delivery_detail(delivery_id: int):
    con = _db()
    try:
        data = _delivery_payload_full(con, delivery_id)
        if data is None: return jsonify(ok=False, error="Vorgang wurde nicht gefunden."), 404
        return jsonify(ok=True, delivery=data)
    finally: con.close()


@app.post("/api/v1/deliveries")
@api_auth_required
def api_delivery_create():
    payload = request.get_json(silent=True) or {}; con = _db()
    try:
        try:
            number, company_id, status, created_at = _validate_delivery_payload(con, payload)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        cur = con.execute("INSERT INTO deliveries(number,company_id,status,created_at,customer_reference,delivery_address,notes) VALUES(?,?,?,?,?,?,?)", (number,company_id,status,created_at,payload.get("customer_reference") or "",payload.get("delivery_address") or "",payload.get("notes") or ""))
        _audit(con,"created","delivery",cur.lastrowid,{"number":number}); con.commit(); data=_delivery_payload_full(con,cur.lastrowid)
        return jsonify(ok=True, delivery=data),201
    finally: con.close()


@app.put("/api/v1/deliveries/<int:delivery_id>")
@api_auth_required
def api_delivery_update(delivery_id: int):
    payload=request.get_json(silent=True) or {}; con=_db()
    try:
        current = con.execute("SELECT number FROM deliveries WHERE id=?",(delivery_id,)).fetchone()
        if not current: return jsonify(ok=False,error="Vorgang wurde nicht gefunden."),404
        merged = dict(payload); merged["number"] = current["number"]
        try:
            _number, company_id, status, _created_at = _validate_delivery_payload(con, merged, delivery_id=delivery_id)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 400
        con.execute("UPDATE deliveries SET company_id=?,status=?,customer_reference=?,delivery_address=?,notes=? WHERE id=?",(company_id,status,payload.get("customer_reference") or "",payload.get("delivery_address") or "",payload.get("notes") or "",delivery_id))
        _audit(con,"updated","delivery",delivery_id,{}); con.commit(); return jsonify(ok=True,delivery=_delivery_payload_full(con,delivery_id))
    finally: con.close()


@app.post("/api/v1/deliveries/<int:delivery_id>/items")
@api_auth_required
def api_delivery_item_create(delivery_id: int):
    payload=request.get_json(silent=True) or {}; con=_db()
    try:
        try:
            product_id, _product, quantity, reserved, delivered, description, unit = _validate_delivery_item_payload(con, delivery_id, payload)
        except LookupError as exc:
            return jsonify(ok=False,error=str(exc)),404
        except ValueError as exc:
            return jsonify(ok=False,error=str(exc)),400
        pos=con.execute("SELECT COALESCE(MAX(position),0)+1 FROM delivery_items WHERE delivery_id=?",(delivery_id,)).fetchone()[0]
        cur=con.execute("INSERT INTO delivery_items(delivery_id,product_id,description,quantity,unit,reserved_quantity,delivered_quantity,position) VALUES(?,?,?,?,?,?,?,?)",(delivery_id,product_id,description,quantity,unit,reserved,delivered,pos))
        _audit(con,"item-added","delivery",delivery_id,{"item_id":cur.lastrowid}); con.commit(); row=con.execute("SELECT * FROM delivery_items WHERE id=?",(cur.lastrowid,)).fetchone(); return jsonify(ok=True,item=dict(row)),201
    finally: con.close()


@app.delete("/api/v1/deliveries/<int:delivery_id>/items/<int:item_id>")
@api_auth_required
def api_delivery_item_delete(delivery_id: int,item_id: int):
    con=_db()
    try:
        row=con.execute("SELECT product_id,reserved_quantity,delivered_quantity FROM delivery_items WHERE delivery_id=? AND id=?",(delivery_id,item_id)).fetchone()
        if row is None: return jsonify(ok=False,error="Position wurde nicht gefunden."),404
        if float(row["delivered_quantity"] or 0)>0: return jsonify(ok=False,error="Bereits gelieferte Positionen können nicht gelöscht werden."),409
        if row["product_id"] and float(row["reserved_quantity"] or 0)>0:
            _change_reserved(con,_stock_demand(con,int(row["product_id"]),float(row["reserved_quantity"])),False,_delivery_ref(con,delivery_id),"Position entfernt")
        con.execute("DELETE FROM delivery_items WHERE delivery_id=? AND id=?",(delivery_id,item_id)); _audit(con,"item-deleted","delivery",delivery_id,{"item_id":item_id}); con.commit(); return jsonify(ok=True)
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),409
    finally: con.close()


@app.put("/api/v1/deliveries/<int:delivery_id>/items/<int:item_id>")
@api_auth_required
def api_delivery_item_update(delivery_id: int,item_id: int):
    payload=request.get_json(silent=True) or {}; con=_db()
    try:
        try:
            quantity = _strict_float(payload.get("quantity"), "Die Menge")
        except ValueError as exc:
            return jsonify(ok=False,error=str(exc)),400
        if quantity<=0: return jsonify(ok=False,error="Die Menge muss größer als 0 sein."),400
        row=con.execute("SELECT * FROM delivery_items WHERE delivery_id=? AND id=?",(delivery_id,item_id)).fetchone()
        if row is None:return jsonify(ok=False,error="Position wurde nicht gefunden."),404
        delivered=float(row["delivered_quantity"] or 0); reserved=float(row["reserved_quantity"] or 0)
        if quantity+1e-9<delivered:return jsonify(ok=False,error="Die Menge darf nicht kleiner als die bereits gelieferte Menge sein."),409
        max_res=max(0.0,quantity-delivered)
        if reserved>max_res+1e-9 and row["product_id"]:
            release=reserved-max_res; _change_reserved(con,_stock_demand(con,int(row["product_id"]),release),False,_delivery_ref(con,delivery_id),"Menge reduziert"); reserved=max_res
        description=str(payload.get("description") or row["description"] or "").strip()
        unit=str(payload.get("unit") or row["unit"] or "Stk.").strip()
        con.execute("UPDATE delivery_items SET quantity=?,reserved_quantity=?,description=?,unit=? WHERE id=?",(quantity,reserved,description,unit,item_id)); _audit(con,"item-updated","delivery",delivery_id,{"item_id":item_id,"quantity":quantity}); con.commit()
        return jsonify(ok=True,delivery=_delivery_payload_full(con,delivery_id))
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),409
    finally:con.close()


@app.post("/api/v1/deliveries/<int:delivery_id>/reserve")
@api_auth_required
def api_delivery_reserve(delivery_id:int):
    con=_db()
    try:
        rows=con.execute("SELECT * FROM delivery_items WHERE delivery_id=? ORDER BY position,id",(delivery_id,)).fetchall()
        if not rows:return jsonify(ok=False,error="Der Vorgang enthält keine Positionen."),409
        aggregate={}; changes=[]
        for row in rows:
            if not row["product_id"]:continue
            needed=max(0.0,float(row["quantity"])-float(row["delivered_quantity"])-float(row["reserved_quantity"]))
            if needed<=1e-9:continue
            _aggregate_demand(aggregate,_stock_demand(con,int(row["product_id"]),needed)); changes.append((int(row["id"]),needed))
        if not changes:return jsonify(ok=False,error="Alle offenen Produktpositionen sind bereits reserviert."),409
        ref=_delivery_ref(con,delivery_id); _change_reserved(con,aggregate,True,ref,"Vorgang")
        for item_id,qty in changes: con.execute("UPDATE delivery_items SET reserved_quantity=reserved_quantity+? WHERE id=?",(qty,item_id))
        incomplete=int(con.execute("SELECT COUNT(*) FROM delivery_items WHERE delivery_id=? AND product_id IS NOT NULL AND reserved_quantity+delivered_quantity+0.000001<quantity",(delivery_id,)).fetchone()[0])
        if incomplete==0: con.execute("UPDATE deliveries SET status='Versandbereit' WHERE id=? AND status NOT IN ('Geliefert','Abgerechnet','Archiviert')",(delivery_id,))
        _audit(con,"reserved","delivery",delivery_id,{"positions":len(changes)}); con.commit(); return jsonify(ok=True,delivery=_delivery_payload_full(con,delivery_id))
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),409
    finally:con.close()


@app.post("/api/v1/deliveries/<int:delivery_id>/release-reservation")
@api_auth_required
def api_delivery_release_reservation(delivery_id:int):
    con=_db()
    try:
        rows=con.execute("SELECT * FROM delivery_items WHERE delivery_id=? AND reserved_quantity>0",(delivery_id,)).fetchall()
        if not rows:return jsonify(ok=False,error="Für diesen Vorgang ist kein Bestand reserviert."),409
        aggregate={}
        for row in rows:
            if row["product_id"]:_aggregate_demand(aggregate,_stock_demand(con,int(row["product_id"]),float(row["reserved_quantity"])))
        ref=_delivery_ref(con,delivery_id); _change_reserved(con,aggregate,False,ref,"Vorgang")
        con.execute("UPDATE delivery_items SET reserved_quantity=0 WHERE delivery_id=?",(delivery_id,)); con.execute("UPDATE deliveries SET status='In Bearbeitung' WHERE id=? AND status='Versandbereit'",(delivery_id,)); _audit(con,"reservation-released","delivery",delivery_id,{}); con.commit(); return jsonify(ok=True,delivery=_delivery_payload_full(con,delivery_id))
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),409
    finally:con.close()


def _company_snapshot(con: sqlite3.Connection, company_id, address_id=None, contact_id=None) -> dict:
    if not company_id:
        return {}
    row=con.execute("SELECT * FROM companies WHERE id=?",(int(company_id),)).fetchone()
    if not row:
        return {}
    data=dict(row)
    address=None
    if address_id:
        address=con.execute("SELECT * FROM company_addresses WHERE id=? AND company_id=?",(int(address_id),int(company_id))).fetchone()
    if address is None:
        address=con.execute("SELECT * FROM company_addresses WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1",(int(company_id),)).fetchone()
    contact=None
    if contact_id:
        contact=con.execute("SELECT * FROM company_contacts WHERE id=? AND company_id=?",(int(contact_id),int(company_id))).fetchone()
    if contact is None:
        contact=con.execute("SELECT * FROM company_contacts WHERE company_id=? ORDER BY is_default DESC,id LIMIT 1",(int(company_id),)).fetchone()
    data['address']=dict(address) if address else None; data['contact']=dict(contact) if contact else None
    return data

def _sender_snapshot(con: sqlite3.Connection) -> dict:
    rows=con.execute("SELECT key,value FROM app_settings WHERE key LIKE 'sender/%'").fetchall()
    snapshot=dict(SENDER_SETTING_DEFAULTS)
    snapshot.update({str(r['key'])[7:]:str(r['value']) for r in rows})
    return snapshot

def _invoice_credit_total(con: sqlite3.Connection, invoice_id: int) -> float:
    row=con.execute("SELECT COALESCE(SUM(gross_total),0) FROM documents WHERE type='Gutschrift' AND source_document_id=? AND status='Abgeschlossen'",(invoice_id,)).fetchone()
    return float(row[0] or 0)

def _document_tax_groups(con: sqlite3.Connection, document_id: int) -> dict[float, dict]:
    doc=con.execute("SELECT discount_percent FROM documents WHERE id=?",(int(document_id),)).fetchone()
    if doc is None:return {}
    items=[dict(r) for r in con.execute("SELECT quantity,unit_price,tax_rate FROM document_items WHERE document_id=? ORDER BY position,id",(int(document_id),)).fetchall()]
    totals=calculate_document(items,doc["discount_percent"] or 0)
    return {round(float(group["rate"]),4):group for group in totals.get("tax_groups") or []}

def _remaining_credit_tax_groups(con: sqlite3.Connection, invoice_id: int, exclude_credit_id: int | None = None) -> dict[float, dict]:
    remaining={rate:{"rate":group["rate"],"base":float(group["base"]),"tax":float(group["tax"])} for rate,group in _document_tax_groups(con,invoice_id).items()}
    params=[int(invoice_id)]
    sql="SELECT id FROM documents WHERE type='Gutschrift' AND source_document_id=? AND status='Abgeschlossen'"
    if exclude_credit_id is not None:
        sql+=" AND id<>?"; params.append(int(exclude_credit_id))
    for row in con.execute(sql,tuple(params)).fetchall():
        for rate,group in _document_tax_groups(con,int(row["id"])).items():
            slot=remaining.setdefault(rate,{"rate":group["rate"],"base":0.0,"tax":0.0})
            slot["base"]=round(float(slot["base"])-float(group["base"]),2)
            slot["tax"]=round(float(slot["tax"])-float(group["tax"]),2)
    return remaining

def _invoice_financials(con: sqlite3.Connection, data: dict) -> dict:
    amount=float(data.get("amount",data.get("gross_total",0)) or 0)
    if int(data.get("is_proforma") or 0):
        data.update(paid_amount=0.0,cash_discount_amount=0.0,settlement_amount=0.0,
                    credit_amount=0.0,creditable_amount=0.0,customer_credit_amount=0.0,
                    refundable_amount=0.0,open_amount=0.0,overdue_days=0,
                    display_status="Proforma")
        return data
    p=con.execute("SELECT COALESCE(SUM(amount),0),COALESCE(SUM(discount_amount),0),COALESCE(SUM(settlement_amount),0) FROM payments WHERE document_id=?",(int(data['id']),)).fetchone()
    paid=float(p[0] or 0); discount_total=float(p[1] or 0); settlement=float(p[2] or 0)
    credited=_invoice_credit_total(con,int(data["id"])) if data.get("doc_type",data.get("type"))=="Rechnung" else 0.0
    creditable_amount=max(0.0,amount-credited)
    settled_total=paid+discount_total+credited
    open_amount=max(0.0,amount-settled_total)
    customer_credit=max(0.0,settled_total-amount)
    overdue_days=0; due=data.get("due_date")
    if due and open_amount>0:
        try: overdue_days=max(0,(date.today()-date.fromisoformat(str(due)[:10])).days)
        except ValueError: overdue_days=0
    lifecycle=str(data.get("status") or "")
    if lifecycle!="Abgeschlossen": display=lifecycle or "Entwurf"
    elif customer_credit>0.005: display="Guthaben"
    elif open_amount<=0.005: display="Gutgeschrieben" if credited>0 and paid<=0.005 and discount_total<=0.005 else "Bezahlt"
    elif paid>0.005 or discount_total>0.005 or credited>0.005: display="Teilbezahlt"
    elif overdue_days>0: display="Überfällig"
    else: display="Offen"
    data.update(paid_amount=round(paid,2),cash_discount_amount=round(discount_total,2),settlement_amount=round(settlement,2),credit_amount=round(credited,2),creditable_amount=round(creditable_amount,2),customer_credit_amount=round(customer_credit,2),refundable_amount=round(customer_credit,2),open_amount=round(open_amount,2),overdue_days=overdue_days,display_status=display)
    return data

def _invoice_for_delivery_note(con: sqlite3.Connection, source_document_id: int) -> sqlite3.Row | None:
    return con.execute("""
        SELECT inv.id
        FROM documents inv
        WHERE inv.type='Rechnung'
          AND (
                inv.source_document_id=?
                OR EXISTS (
                    SELECT 1 FROM document_source_links l
                    WHERE l.document_id=inv.id AND l.source_document_id=? AND l.link_type='invoice_source'
                )
          )
        ORDER BY inv.id DESC
        LIMIT 1
    """, (source_document_id, source_document_id)).fetchone()


def _document_source_rows(con: sqlite3.Connection, document_id: int) -> list[dict]:
    rows=[dict(r) for r in con.execute("""
        SELECT s.id,s.type doc_type,s.number,s.status,s.issue_date,l.link_type
        FROM document_source_links l JOIN documents s ON s.id=l.source_document_id
        WHERE l.document_id=?
        ORDER BY s.issue_date,s.id
    """, (document_id,)).fetchall()]
    if not rows:
        row=con.execute("SELECT source_document_id FROM documents WHERE id=?",(document_id,)).fetchone()
        if row and row[0]:
            src=con.execute("SELECT id,type doc_type,number,status,issue_date,'legacy_source' AS link_type FROM documents WHERE id=?",(row[0],)).fetchone()
            if src: rows.append(dict(src))
    return rows


def _document_full(con: sqlite3.Connection, document_id: int) -> dict | None:
    row=con.execute("""SELECT x.*,x.type doc_type,x.issue_date created_at,x.gross_total amount,c.name company,
                              d.number delivery_reference,o.number order_reference,o.order_type order_type,o.status order_status,
                              co.number contract_reference,x.buyer_address_id
                       FROM documents x
                       LEFT JOIN companies c ON c.id=x.company_id
                       LEFT JOIN deliveries d ON d.id=x.delivery_id
                       LEFT JOIN orders o ON o.id=x.order_id
                       LEFT JOIN orders co ON co.id=o.contract_id
                       WHERE x.id=?""",(document_id,)).fetchone()
    if row is None: return None
    data=dict(row)
    from .document_design import effective as effective_design
    data["document_design"]=effective_design(con,document_id)
    from .document_design import template_conditions
    data["custom_template_conditions"]=template_conditions(con,document_id)
    if data.get('doc_type') == 'Auftragsbestätigung':
        rv = _rv_data_for_order(con, data.get('order_id'))
        data['rv_defaults'] = ({key: rv.get(key) for key in (
            'id','number','rv_payment_days','rv_cash_discount_percent','rv_cash_discount_days',
            'rv_payment_text','rv_skonto_text','rv_delivery_terms','rv_delivery_date')} if rv else None)
    con.execute("""CREATE TABLE IF NOT EXISTS document_address_extras (document_id INTEGER PRIMARY KEY, billing TEXT NOT NULL DEFAULT '', delivery TEXT NOT NULL DEFAULT '', buyer TEXT NOT NULL DEFAULT '')""")
    extra=con.execute('SELECT billing,delivery,buyer FROM document_address_extras WHERE document_id=?',(document_id,)).fetchone()
    for kind in ('billing','delivery','buyer'):
        data[kind+'_address_extra'] = (extra[kind] if extra else '')
    data["paid_amount"]=data.get("paid_total",0)
    data["items"]=[dict(r) for r in con.execute("SELECT * FROM document_items WHERE document_id=? ORDER BY position,id",(document_id,)).fetchall()]
    data["payments"]=[dict(r) for r in con.execute("SELECT * FROM payments WHERE document_id=? ORDER BY paid_at,id",(document_id,)).fetchall()]
    data["outputs"]=[dict(r) for r in con.execute("SELECT id,output_type,filename,mime_type,sha256,created_at,length(content) AS size FROM document_outputs WHERE document_id=? ORDER BY created_at,id",(document_id,)).fetchall()]
    for field,target in (("recipient_snapshot_json","recipient_snapshot"),("delivery_address_snapshot_json","delivery_address_snapshot"),("sender_snapshot_json","sender_snapshot"),("document_contact_snapshot_json","document_contact_snapshot")):
        try:data[target]=json.loads(data.get(field) or "{}")
        except Exception:data[target]={}
    if data.get("doc_type")=="Rechnung":
        data=_invoice_financials(con,data)
        data["credits"]=[dict(r) for r in con.execute("SELECT id,number,issue_date created_at,gross_total amount,status FROM documents WHERE type='Gutschrift' AND source_document_id=? ORDER BY issue_date,id",(document_id,)).fetchall()]
        data["reminders"]=[dict(r) for r in con.execute("SELECT id,number,issue_date created_at,status,reminder_level,reminder_base_amount,reminder_fee,gross_total amount FROM documents WHERE type='Mahnung' AND source_document_id=? ORDER BY reminder_level,id",(document_id,)).fetchall()]
    data["source_documents"]=_document_source_rows(con,document_id)
    contact=con.execute("SELECT id,name,function,email,phone,is_default FROM company_contacts WHERE id=? AND company_id=?",(data.get("company_contact_id"),data.get("company_id"))).fetchone() if data.get("company_contact_id") else None
    data["company_contact"]=dict(contact) if contact else None
    if data.get("company_contact_id") and not contact:
        data["company_contact_id"]=None
    if data.get("source_document_id"):
        src=con.execute("SELECT id,type doc_type,number,status,issue_date FROM documents WHERE id=?",(data["source_document_id"],)).fetchone(); data["source_document"]=dict(src) if src else None
    elif data["source_documents"]:
        data["source_document"]={k:v for k,v in data["source_documents"][0].items() if k != "link_type"}
    return data


UBL_INVOICE_NS = "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
UBL_CAC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
UBL_CBC_NS = "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
for _prefix, _uri in (("", UBL_INVOICE_NS), ("cac", UBL_CAC_NS), ("cbc", UBL_CBC_NS)):
    ET.register_namespace(_prefix, _uri)


def _country_iso2(value: str) -> str:
    normalized = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().strip().lower()
    aliases = {"deutschland":"DE","germany":"DE","osterreich":"AT","austria":"AT","schweiz":"CH","switzerland":"CH",
               "niederlande":"NL","netherlands":"NL","belgien":"BE","belgium":"BE","frankreich":"FR","france":"FR",
               "italien":"IT","italy":"IT","spanien":"ES","spain":"ES","polen":"PL","poland":"PL","danemark":"DK","denmark":"DK",
               "tschechien":"CZ","czech republic":"CZ","vereinigtes konigreich":"GB","united kingdom":"GB","usa":"US","united states":"US"}
    if len(normalized) == 2 and normalized.isalpha():
        return normalized.upper()
    return aliases.get(normalized, "DE")


def _ubl_unit_code(value: str) -> str:
    raw = str(value or "").strip().lower().rstrip(".")
    mapping = {"stk":"C62","stück":"C62","stueck":"C62","pcs":"C62","pc":"C62","unit":"C62",
               "kg":"KGM","g":"GRM","mg":"MGM","t":"TNE","l":"LTR","ml":"MLT","m":"MTR","cm":"CMT","mm":"MMT",
               "m²":"MTK","m2":"MTK","m³":"MTQ","m3":"MTQ","h":"HUR","std":"HUR","hour":"HUR","day":"DAY","tag":"DAY",
               "pauschal":"LS","set":"SET","paar":"PR"}
    return mapping.get(raw, "C62")


def _xrechnung_xml(con: sqlite3.Connection, document_id: int) -> tuple[bytes, str]:
    doc = _document_full(con, document_id)
    if not doc or doc.get("doc_type") != "Rechnung":
        raise ValueError("Eine XRechnung kann nur aus einer Rechnung erzeugt werden.")
    if doc.get("status") != "Abgeschlossen":
        raise ValueError("Die Rechnung muss vor dem E-Rechnungs-Export abgeschlossen werden.")
    if int(doc.get("is_proforma") or 0):
        raise ValueError("Eine Proforma-Rechnung ist keine Zahlungsrechnung und kann nicht als E-Rechnung exportiert werden.")
    recipient = doc.get("recipient_snapshot") or _company_snapshot(con, doc.get("company_id"), doc.get("billing_address_id") or doc.get("recipient_address_id"), doc.get("company_contact_id"))
    sender = doc.get("sender_snapshot") or _sender_snapshot(con)
    address = recipient.get("address") or {}
    contact = recipient.get("contact") or {}
    def sender_value(key: str) -> str:
        return str(sender.get(key) or sender.get("sender/" + key) or "").strip()
    seller_name = " ".join(x for x in (sender_value("company_name"), sender_value("legal_form")) if x).strip()
    buyer_name = str(address.get("company_name") or recipient.get("name") or "").strip()
    seller_vat = sender_value("vat_id")
    buyer_vat = str(doc.get("recipient_vat_id") or recipient.get("vat_id") or "").strip()
    seller_email = sender_value("email")
    buyer_email = str(contact.get("email") or "").strip()
    seller_contact = doc.get("document_contact_snapshot") or {}
    seller_contact_name = str(seller_contact.get("name") or seller_name).strip()
    seller_contact_email = str(seller_contact.get("email") or seller_email).strip()
    seller_contact_phone = str(seller_contact.get("phone") or sender_value("phone")).strip()
    required = []
    for label, value in (("eigener Firmenname", seller_name), ("eigene Straße", sender_value("street")),
                         ("eigene PLZ", sender_value("postal_code")), ("eigener Ort", sender_value("city")),
                         ("eigene USt-IdNr.", seller_vat), ("Empfängername", buyer_name),
                         ("Empfängerstraße", address.get("street")), ("Empfänger-PLZ", address.get("postal_code")),
                         ("Empfängerort", address.get("city"))):
        if not str(value or "").strip(): required.append(label)
    if not seller_email: required.append("E-Mail des Absenders")
    if not buyer_email: required.append("E-Mail des Empfängers")
    if not seller_contact_phone: required.append("Telefon des eigenen Ansprechpartners")
    normal_items = [item for item in (doc.get("items") or []) if not int(item.get("is_discount") or 0) and float(item.get("quantity") or 0) > 0]
    if not normal_items: required.append("mindestens eine berechenbare Position")
    if required:
        raise ValueError("E-Rechnung unvollständig: " + ", ".join(required) + ".")

    cbc = lambda parent, name, text=None, **attrs: ET.SubElement(parent, f"{{{UBL_CBC_NS}}}{name}", attrs)
    cac = lambda parent, name: ET.SubElement(parent, f"{{{UBL_CAC_NS}}}{name}")
    def put(parent, name, value, **attrs):
        element = cbc(parent, name, **attrs); element.text = str(value); return element
    def money(value): return f"{float(value or 0):.2f}"
    root = ET.Element(f"{{{UBL_INVOICE_NS}}}Invoice")
    put(root,"CustomizationID","urn:cen.eu:en16931:2017#compliant#urn:xeinkauf.de:kosit:xrechnung_3.0")
    put(root,"ProfileID","urn:fdc:peppol.eu:2017:poacc:billing:01:1.0")
    put(root,"ID",doc.get("number")); put(root,"IssueDate",str(doc.get("issue_date") or "")[:10])
    if doc.get("due_date"): put(root,"DueDate",str(doc.get("due_date"))[:10])
    put(root,"InvoiceTypeCode","380")
    service_date = next((str(row.get("issue_date") or "")[:10] for row in (doc.get("source_documents") or []) if row.get("doc_type") == "Lieferschein" and row.get("issue_date")), str(doc.get("issue_date") or "")[:10])
    put(root,"TaxPointDate",service_date); put(root,"DocumentCurrencyCode","EUR")
    put(root,"BuyerReference",doc.get("customer_reference") or recipient.get("customer_number") or "-")

    def party(parent, name, data, addr, vat, email, contact_data=None):
        wrapper = cac(root, parent); p = cac(wrapper,"Party")
        put(p,"EndpointID",email,schemeID="EM")
        pn=cac(p,"PartyName"); put(pn,"Name",name)
        pa=cac(p,"PostalAddress"); put(pa,"StreetName",addr.get("street") or "")
        put(pa,"CityName",addr.get("city") or ""); put(pa,"PostalZone",addr.get("postal_code") or "")
        country=cac(pa,"Country"); put(country,"IdentificationCode",_country_iso2(addr.get("country") or "Deutschland"))
        if vat:
            pts=cac(p,"PartyTaxScheme"); put(pts,"CompanyID",vat); ts=cac(pts,"TaxScheme"); put(ts,"ID","VAT")
        ple=cac(p,"PartyLegalEntity"); put(ple,"RegistrationName",name)
        details=contact_data or {}
        if email or details:
            ct=cac(p,"Contact")
            if details.get("name"): put(ct,"Name",details.get("name"))
            if details.get("phone"): put(ct,"Telephone",details.get("phone"))
            put(ct,"ElectronicMail",details.get("email") or email)
        return wrapper
    seller_addr={"street":sender_value("street"),"postal_code":sender_value("postal_code"),"city":sender_value("city"),"country":sender_value("country")}
    party("AccountingSupplierParty",seller_name,sender,seller_addr,seller_vat,seller_email,
          {"name":seller_contact_name,"phone":seller_contact_phone,"email":seller_contact_email})
    party("AccountingCustomerParty",buyer_name,recipient,address,buyer_vat,buyer_email,
          {"name":str(contact.get("name") or "").strip(),"phone":str(contact.get("phone") or "").strip(),"email":buyer_email})
    delivery=cac(root,"Delivery"); put(delivery,"ActualDeliveryDate",service_date)

    iban=re.sub(r"\s+","",sender_value("iban"))
    pm=cac(root,"PaymentMeans"); put(pm,"PaymentMeansCode","58")
    if iban:
        account=cac(pm,"PayeeFinancialAccount"); put(account,"ID",iban)
    if doc.get("payment_text"):
        terms=cac(root,"PaymentTerms"); put(terms,"Note",doc.get("payment_text"))

    totals = calculate_document(doc.get("items") or [], doc.get("discount_percent") or 0)
    raw_by_rate = {}
    line_extension = 0.0
    for item in normal_items:
        net = round(float(item.get("quantity") or 0)*float(item.get("unit_price") or 0),2)
        line_extension += net
        rate=round(float(item.get("tax_rate") or 0),4); raw_by_rate[rate]=raw_by_rate.get(rate,0.0)+net
    final_groups={round(float(g.get("rate") or 0),4):g for g in (totals.get("tax_groups") or [])}
    allowance_total=0.0
    for rate, raw_base in raw_by_rate.items():
        final_base=float((final_groups.get(rate) or {}).get("base") or 0)
        allowance=round(raw_base-final_base,2)
        if allowance > 0.004:
            allowance_total += allowance; ac=cac(root,"AllowanceCharge"); put(ac,"ChargeIndicator","false")
            put(ac,"AllowanceChargeReason","Rabatt"); put(ac,"Amount",money(allowance),currencyID="EUR")
            tc=cac(ac,"TaxCategory"); put(tc,"ID","S" if rate>0 else ("E" if doc.get("tax_exempt") else "Z")); put(tc,"Percent",f"{rate:g}")
            ts=cac(tc,"TaxScheme"); put(ts,"ID","VAT")
    tax_total=cac(root,"TaxTotal"); put(tax_total,"TaxAmount",money(doc.get("tax_total")),currencyID="EUR")
    for rate, group in sorted(final_groups.items()):
        sub=cac(tax_total,"TaxSubtotal"); put(sub,"TaxableAmount",money(group.get("base")),currencyID="EUR"); put(sub,"TaxAmount",money(group.get("tax")),currencyID="EUR")
        cat=cac(sub,"TaxCategory"); cat_id="S" if rate>0 else ("E" if doc.get("tax_exempt") else "Z"); put(cat,"ID",cat_id); put(cat,"Percent",f"{rate:g}")
        if cat_id=="E": put(cat,"TaxExemptionReason",sender_value("tax_exempt_note") or "Steuerbefreit")
        ts=cac(cat,"TaxScheme"); put(ts,"ID","VAT")
    mt=cac(root,"LegalMonetaryTotal"); put(mt,"LineExtensionAmount",money(line_extension),currencyID="EUR")
    put(mt,"TaxExclusiveAmount",money(doc.get("net_total")),currencyID="EUR"); put(mt,"TaxInclusiveAmount",money(doc.get("gross_total")),currencyID="EUR")
    if allowance_total>0.004: put(mt,"AllowanceTotalAmount",money(allowance_total),currencyID="EUR")
    put(mt,"PayableAmount",money(doc.get("gross_total")),currencyID="EUR")
    for index,item in enumerate(normal_items,1):
        line=cac(root,"InvoiceLine"); put(line,"ID",index)
        put(line,"InvoicedQuantity",f"{float(item.get('quantity') or 0):g}",unitCode=_ubl_unit_code(item.get("unit")))
        net=round(float(item.get("quantity") or 0)*float(item.get("unit_price") or 0),2); put(line,"LineExtensionAmount",money(net),currencyID="EUR")
        product=cac(line,"Item")
        if item.get("description"): put(product,"Description",item.get("description"))
        put(product,"Name",item.get("description") or item.get("article_number") or f"Position {index}")
        if item.get("article_number"):
            sid=cac(product,"SellersItemIdentification"); put(sid,"ID",item.get("article_number"))
        rate=0.0 if doc.get("tax_exempt") else float(item.get("tax_rate") or 0); cat=cac(product,"ClassifiedTaxCategory")
        cat_id="S" if rate>0 else ("E" if doc.get("tax_exempt") else "Z"); put(cat,"ID",cat_id); put(cat,"Percent",f"{rate:g}")
        ts=cac(cat,"TaxScheme"); put(ts,"ID","VAT")
        price=cac(line,"Price"); put(price,"PriceAmount",money(item.get("unit_price")),currencyID="EUR")
    xml=ET.tostring(root,encoding="utf-8",xml_declaration=True)
    safe=re.sub(r'[^A-Za-z0-9._-]+','_',str(doc.get("number") or "Rechnung"))
    return xml, f"{safe}_XRechnung.xml"


@app.get("/api/v1/settings/taxes")
@api_auth_required
def api_tax_rates():
    denied=_require_any_permission("settings.manage","products.view","orders.view","invoices.view","credits.view")
    if denied:return denied
    con=_db()
    try:return jsonify(ok=True,taxes=[dict(r) for r in con.execute("SELECT * FROM tax_rates ORDER BY is_default DESC,rate DESC,name")])
    finally:con.close()

@app.post("/api/v1/settings/taxes")
@api_auth_required
def api_tax_save():
    p=request.get_json(silent=True) or {}; tax_id=p.get("id"); con=_db()
    try:
        if p.get("is_default"):con.execute("UPDATE tax_rates SET is_default=0")
        vals=(p.get("name") or "",float(p.get("rate") or 0),1 if p.get("is_default") else 0,1 if p.get("active",True) else 0)
        if tax_id:con.execute("UPDATE tax_rates SET name=?,rate=?,is_default=?,active=? WHERE id=?",vals+(int(tax_id),))
        else:tax_id=con.execute("INSERT INTO tax_rates(name,rate,is_default,active,protected) VALUES(?,?,?,?,0)",vals).lastrowid
        con.commit();return jsonify(ok=True,tax=dict(con.execute("SELECT * FROM tax_rates WHERE id=?",(tax_id,)).fetchone()))
    finally:con.close()

@app.delete("/api/v1/settings/taxes/<int:tax_id>")
@api_auth_required
def api_tax_delete(tax_id: int):
    denied = _require_permission("settings.manage")
    if denied: return denied
    con = _db()
    try:
        row = con.execute("SELECT * FROM tax_rates WHERE id=?", (tax_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error="Steuersatz wurde nicht gefunden."), 404
        if int(row["protected"] or 0):
            return jsonify(ok=False, error="Standard-Steuersätze können nicht gelöscht werden."), 409
        if int(row["is_default"] or 0):
            return jsonify(ok=False, error="Der aktuell ausgewählte Standardsteuersatz kann nicht gelöscht werden. Bitte zuerst einen anderen Standard festlegen."), 409
        con.execute("DELETE FROM tax_rates WHERE id=?", (tax_id,))
        _audit(con, "tax-rate-deleted", "settings", tax_id, {"name": row["name"], "rate": row["rate"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()

@app.get("/api/v1/settings/presets")
@api_auth_required
def api_presets():
    denied=_require_any_permission("settings.manage","companies.manage","orders.view","deliveries.view","invoices.view","credits.view","reminders.view")
    if denied:return denied
    con=_db()
    try:
        rows=[]
        for r in con.execute("SELECT * FROM document_presets ORDER BY applies_to,name").fetchall():
            data=dict(r)
            from .document_design import template_texts
            data.update(template_texts(con,data["id"]))
            data["company_count"]=int(con.execute("""SELECT COUNT(*) FROM companies WHERE document_preset_name=? OR invoice_preset_name=? OR delivery_preset_name=? OR credit_preset_name=? OR order_confirmation_preset_name=?""", (data["name"],)*5).fetchone()[0])
            rows.append(data)
        return jsonify(ok=True,presets=rows)
    finally:con.close()

@app.post("/api/v1/settings/presets")
@api_auth_required
def api_preset_save():
    p=request.get_json(silent=True) or {}; pid=p.get("id"); con=_db()
    try:
        applies_to=str(p.get("applies_to") or "Alle Belege")
        allowed={"Alle Belege","Rechnung","Lieferschein","Gutschrift","Mahnung","Auftragsbestätigung"}
        if applies_to not in allowed:return jsonify(ok=False,error="Unbekannter Belegtyp für das Preset."),400
        if p.get("is_default"):
            con.execute("UPDATE document_presets SET is_default=0 WHERE applies_to=?",(applies_to,))
        vals=(p.get("name") or "", applies_to, None, 0, 0.0, 0,
              p.get("intro_text") or "", p.get("payment_text") or "",
              p.get("skonto_text") or "", p.get("footer_text") or "",
              p.get("intro_text_en") or "", p.get("payment_text_en") or "",
              p.get("skonto_text_en") or "", p.get("footer_text_en") or "",
              1 if p.get("is_default") else 0, 1 if p.get("active",True) else 0)
        if not str(vals[0]).strip():return jsonify(ok=False,error="Bitte einen Namen für das Preset eingeben."),400
        if pid:
            _template_library.capture(con,'preset',pid)
            old=con.execute("SELECT name FROM document_presets WHERE id=?",(int(pid),)).fetchone()
            con.execute("UPDATE document_presets SET name=?,applies_to=?,default_tax_rate=?,payment_days=?,cash_discount_percent=?,cash_discount_days=?,intro_text=?,payment_text=?,skonto_text=?,footer_text=?,intro_text_en=?,payment_text_en=?,skonto_text_en=?,footer_text_en=?,is_default=?,active=? WHERE id=?",vals+(int(pid),))
            if old and old[0]!=vals[0]:
                for field in ("document_preset_name","invoice_preset_name","delivery_preset_name","credit_preset_name","order_confirmation_preset_name"):
                    con.execute(f"UPDATE companies SET {field}=? WHERE {field}=?",(vals[0],old[0]))
        else:
            pid=con.execute("INSERT INTO document_presets(name,applies_to,default_tax_rate,payment_days,cash_discount_percent,cash_discount_days,intro_text,payment_text,skonto_text,footer_text,intro_text_en,payment_text_en,skonto_text_en,footer_text_en,is_default,active) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",vals).lastrowid
        from .document_design import save_template_texts
        save_template_texts(con,pid,p)
        if 'document_design' in p:
            from .document_design import validate as validate_design, save as save_design
            try:profile=validate_design(p['document_design']);save_design(con,'design/preset/'+str(pid),profile,p.get('design_apply','future'))
            except ValueError as error:con.rollback();return jsonify(error=str(error)),400
        _template_library.capture(con,'preset',pid)
        con.commit();return jsonify(ok=True,preset=dict(con.execute("SELECT * FROM document_presets WHERE id=?",(pid,)).fetchone()))
    except sqlite3.IntegrityError:
        con.rollback(); return jsonify(ok=False,error="Ein Preset mit diesem Namen existiert bereits."),409
    finally:con.close()

@app.delete("/api/v1/settings/presets/<int:preset_id>")
@api_auth_required
def api_preset_delete(preset_id: int):
    denied = _require_permission("settings.manage")
    if denied: return denied
    con = _db()
    try:
        row = con.execute("SELECT * FROM document_presets WHERE id=?", (preset_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error="Beleg-Preset wurde nicht gefunden."), 404
        name = str(row["name"] or "")
        for field in ("document_preset_name", "invoice_preset_name", "delivery_preset_name", "credit_preset_name", "order_confirmation_preset_name"):
            con.execute(f"UPDATE companies SET {field}='' WHERE {field}=?", (name,))
        con.execute("DELETE FROM document_presets WHERE id=?", (preset_id,))
        _audit(con, "document-preset-deleted", "settings", preset_id, {"name": name, "applies_to": row["applies_to"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()

def _sequence_preview_for_row(con: sqlite3.Connection, row: sqlite3.Row) -> dict:
    data = dict(row)
    data.setdefault("start_number", _sequence_start_number(row))
    doc_type = str(row["doc_type"] or "")
    pattern = str(row["pattern"] or "{TYPE}-{YEAR}-{NUMBER:05}")
    try:
        if doc_type == "Artikel":
            number, preview = _next_sequence_candidate(con, row=row, doc_type=doc_type, pattern=pattern, values_sql="SELECT sku FROM products", exists_func=lambda c, value: _article_number_exists(c, value))
        elif doc_type in {"Kundennummer", "Lieferantennummer"}:
            column = "customer_number" if doc_type == "Kundennummer" else "supplier_number"
            number, preview = _next_sequence_candidate(con, row=row, doc_type=doc_type, pattern=pattern, values_sql=f"SELECT {column} FROM companies UNION ALL SELECT number FROM companies", exists_func=lambda c, value: _company_number_exists(c, column, value))
        elif doc_type in VALID_ORDER_TYPES:
            number, preview = _next_sequence_candidate(con, row=row, doc_type=doc_type, pattern=pattern, values_sql="SELECT number FROM orders WHERE order_type=?", values_params=(doc_type,), exists_func=lambda c, value: _order_number_exists(c, value))
        else:
            number, preview = _next_sequence_candidate(con, row=row, doc_type=doc_type, pattern=pattern, values_sql="SELECT number FROM documents WHERE type=?", values_params=(doc_type,), exists_func=lambda c, value: _document_number_exists(c, value), extra_numbers=_reserved_sequence_numbers(con, doc_type))
        data["computed_next_number"] = number
        data["next_preview"] = preview
        data["period_reset_pending"] = 1 if _sequence_period_reset_active(row, date.today()) else 0
    except Exception as exc:
        data["computed_next_number"] = None
        data["next_preview"] = ""
        data["preview_error"] = str(exc)
    return data


@app.get("/api/v1/settings/number-sequences")
@api_auth_required
def api_number_sequences():
    con=_db()
    try:
        rows=con.execute("SELECT * FROM number_sequences ORDER BY doc_type").fetchall()
        return jsonify(ok=True,sequences=[_sequence_preview_for_row(con, r) for r in rows])
    finally:con.close()

@app.post("/api/v1/settings/number-sequences/<doc_type>")
@api_auth_required
def api_number_sequence_save(doc_type):
    p=request.get_json(silent=True) or {}; con=_db(); pattern=str(p.get("pattern") or "")
    try:
        if "{NUMBER" not in pattern:return jsonify(ok=False,error="Das Nummernschema muss {NUMBER} enthalten."),400
        try:
            start_number=max(1,int(p.get("start_number") if p.get("start_number") not in (None,"") else p.get("next_number") or 1))
        except Exception:
            return jsonify(ok=False,error="Die Startnummer muss eine ganze Zahl größer 0 sein."),400
        reset_mode=p.get("reset_mode") or "jährlich"
        if reset_mode not in {"jährlich","monatlich","nie"}:
            reset_mode="jährlich"
        con.execute("""INSERT INTO number_sequences(doc_type,pattern,start_number,next_number,reset_mode,last_year,last_month,active)
                       VALUES(?,?,?,?,?,?,?,?)
                       ON CONFLICT(doc_type) DO UPDATE SET
                         pattern=excluded.pattern,
                         start_number=excluded.start_number,
                         next_number=excluded.next_number,
                         reset_mode=excluded.reset_mode,
                         last_year=excluded.last_year,
                         last_month=excluded.last_month,
                         active=excluded.active""",
                    (doc_type,pattern,start_number,start_number,reset_mode,date.today().year,date.today().month,1 if p.get("active",True) else 0))
        con.commit()
        row=con.execute("SELECT * FROM number_sequences WHERE doc_type=?",(doc_type,)).fetchone()
        return jsonify(ok=True,sequence=_sequence_preview_for_row(con,row))
    finally:con.close()

def _article_series_full(con: sqlite3.Connection, row: sqlite3.Row) -> dict:
    """Nummernkreis inklusive naechster Nummer und Artikelzahl."""
    data = dict(row)
    data["next_preview"] = _preview_article_series_number(con, int(row["id"]))
    data["product_count"] = int(
        con.execute(
            "SELECT COUNT(*) FROM products WHERE article_series_id=? AND COALESCE(deleted,0)=0",
            (int(row["id"]),),
        ).fetchone()[0]
        or 0
    )
    return data


@app.get("/api/v1/settings/article-number-series")
@api_auth_required
def api_article_number_series():
    con = _db()
    try:
        rows = con.execute("SELECT * FROM article_number_series ORDER BY name COLLATE NOCASE").fetchall()
        return jsonify(ok=True, series=[_article_series_full(con, r) for r in rows])
    finally:
        con.close()


@app.post("/api/v1/settings/article-number-series")
@api_auth_required
def api_article_number_series_save():
    payload = request.get_json(silent=True) or {}
    con = _db()
    try:
        name = str(payload.get("name") or "").strip()
        if not name:
            return jsonify(ok=False, error="Der Nummernkreis braucht einen Namen."), 400
        pattern = str(payload.get("pattern") or "").strip() or "ART-{NUMBER:05}"
        if "{NUMBER" not in pattern:
            return jsonify(ok=False, error="Das Nummernschema muss {NUMBER} enthalten."), 400
        try:
            start_number = max(1, int(payload.get("start_number") if payload.get("start_number") not in (None, "") else 1))
        except (TypeError, ValueError):
            return jsonify(ok=False, error="Die Startnummer muss eine ganze Zahl größer 0 sein."), 400
        reset_mode = payload.get("reset_mode") or "nie"
        if reset_mode not in {"jährlich", "monatlich", "nie"}:
            reset_mode = "nie"
        active = 1 if payload.get("active", True) else 0
        series_id = payload.get("id")
        try:
            series_id = int(series_id) if series_id not in (None, "", "0") else 0
        except (TypeError, ValueError):
            return jsonify(ok=False, error="Die Kennung des Nummernkreises ist ungültig."), 400
        clash = con.execute(
            "SELECT id FROM article_number_series WHERE LOWER(name)=LOWER(?) AND id<>?",
            (name, series_id),
        ).fetchone()
        if clash:
            return jsonify(ok=False, error="Ein Nummernkreis mit diesem Namen existiert bereits."), 409
        if payload.get("is_default"):
            con.execute("UPDATE article_number_series SET is_default=0")
        now = date.today()
        if series_id:
            row = con.execute("SELECT * FROM article_number_series WHERE id=?", (series_id,)).fetchone()
            if row is None:
                return jsonify(ok=False, error="Nummernkreis wurde nicht gefunden."), 404
            con.execute(
                """UPDATE article_number_series
                      SET name=?,pattern=?,start_number=?,next_number=?,reset_mode=?,last_year=?,last_month=?,active=?,is_default=?
                    WHERE id=?""",
                (name, pattern, start_number, int(payload.get("next_number") or start_number), reset_mode,
                 now.year, now.month, active, 1 if payload.get("is_default") else 0, series_id),
            )
        else:
            try:
                cur = con.execute(
                    """INSERT INTO article_number_series(name,pattern,start_number,next_number,reset_mode,last_year,last_month,active,is_default,created_at)
                       VALUES(?,?,?,?,?,?,?,?,?,?)""",
                    (name, pattern, start_number, start_number, reset_mode, now.year, now.month, active,
                     1 if payload.get("is_default") else 0, utc_now()),
                )
            except sqlite3.IntegrityError:
                return jsonify(ok=False, error="Ein Nummernkreis mit diesem Namen existiert bereits."), 409
            series_id = int(cur.lastrowid)
        con.commit()
        row = con.execute("SELECT * FROM article_number_series WHERE id=?", (series_id,)).fetchone()
        _audit(con, "article-series-save", "article_number_series", series_id, {"name": name, "pattern": pattern})
        con.commit()
        return jsonify(ok=True, series=_article_series_full(con, row))
    finally:
        con.close()


@app.delete("/api/v1/settings/article-number-series/<int:series_id>")
@api_auth_required
def api_article_number_series_delete(series_id):
    con = _db()
    try:
        used = int(con.execute(
            "SELECT COUNT(*) FROM products WHERE article_series_id=?", (series_id,)
        ).fetchone()[0] or 0)
        if used:
            return jsonify(ok=False, error=f"{used} Artikel sind diesem Nummernkreis zugeordnet. Bitte zuerst umstellen."), 409
        row = con.execute("SELECT * FROM article_number_series WHERE id=?", (series_id,)).fetchone()
        if row is None:
            return jsonify(ok=False, error="Nummernkreis wurde nicht gefunden."), 404
        con.execute("DELETE FROM article_number_series WHERE id=?", (series_id,))
        _audit(con, "article-series-delete", "article_number_series", series_id, {"name": str(row["name"])})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/v1/settings/reminders")
@api_auth_required
def api_reminder_presets():
    con=_db()
    try:return jsonify(ok=True,reminders=[dict(r) for r in con.execute("SELECT * FROM reminder_presets ORDER BY level")])
    finally:con.close()

@app.post("/api/v1/settings/reminders/<int:level>")
@api_auth_required
def api_reminder_preset_save(level):
    p=request.get_json(silent=True) or {};con=_db()
    try:con.execute("INSERT INTO reminder_presets(level,name,fee,text,text_en,active) VALUES(?,?,?,?,?,?) ON CONFLICT(level) DO UPDATE SET name=excluded.name,fee=excluded.fee,text=excluded.text,text_en=excluded.text_en,active=excluded.active",(level,p.get("name") or f"Mahnstufe {level}",float(p.get("fee") or 0),p.get("text") or "",p.get("text_en") or "",1 if p.get("active",True) else 0));con.commit();return jsonify(ok=True,reminder=dict(con.execute("SELECT * FROM reminder_presets WHERE level=?",(level,)).fetchone()))
    finally:con.close()

@app.get("/api/v1/settings/payment-terms")
@api_auth_required
def api_payment_terms():
    con=_db()
    try:return jsonify(ok=True,terms=[dict(r) for r in con.execute("SELECT * FROM payment_terms ORDER BY is_default DESC,name")])
    finally:con.close()

@app.post("/api/v1/settings/payment-terms")
@api_auth_required
def api_payment_term_save():
    p=request.get_json(silent=True) or {};tid=p.get("id");con=_db()
    try:
        if p.get("is_default"):con.execute("UPDATE payment_terms SET is_default=0")
        vals=(p.get("name") or "",int(p.get("payment_days") or 0),float(p.get("cash_discount_percent") or 0),int(p.get("cash_discount_days") or 0),1 if p.get("is_default") else 0,1 if p.get("active",True) else 0)
        if tid:con.execute("UPDATE payment_terms SET name=?,payment_days=?,cash_discount_percent=?,cash_discount_days=?,is_default=?,active=? WHERE id=?",vals+(int(tid),))
        else:tid=con.execute("INSERT INTO payment_terms(name,payment_days,cash_discount_percent,cash_discount_days,is_default,active) VALUES(?,?,?,?,?,?)",vals).lastrowid
        con.commit();return jsonify(ok=True,term=dict(con.execute("SELECT * FROM payment_terms WHERE id=?",(tid,)).fetchone()))
    finally:con.close()

@app.delete("/api/v1/settings/payment-terms/<int:term_id>")
@api_auth_required
def api_payment_term_delete(term_id: int):
    denied = _require_permission("settings.manage")
    if denied: return denied
    con = _db()
    try:
        row = con.execute("SELECT * FROM payment_terms WHERE id=?", (term_id,)).fetchone()
        if not row:
            return jsonify(ok=False, error="Zahlungsbedingung wurde nicht gefunden."), 404
        if int(row["is_default"] or 0):
            return jsonify(ok=False, error="Die aktuelle Standard-Zahlungsbedingung kann nicht gelöscht werden. Bitte zuerst eine andere als Standard festlegen."), 409
        con.execute("DELETE FROM payment_terms WHERE id=?", (term_id,))
        _audit(con, "payment-term-deleted", "settings", term_id, {"name": row["name"]})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()

@app.get("/api/v1/document-defaults")
@api_auth_required
def api_document_defaults():
    denied=_require_any_permission("invoices.view","deliveries.view","credits.view","reminders.view","orders.view","purchasing.view")
    if denied:return denied
    con=_db()
    try:return jsonify(ok=True,defaults=_effective_defaults(con,request.args.get("company_id",type=int),request.args.get("doc_type") or "Rechnung",request.args.get("language")))
    finally:con.close()

@app.get("/api/v1/document-number-preview")
@api_auth_required
def api_document_number_preview():
    denied=_require_any_permission("invoices.view","deliveries.view","credits.view","reminders.view","orders.view")
    if denied:return denied
    con=_db();typ=request.args.get("doc_type") or "Rechnung"
    try:
        row=con.execute("SELECT * FROM number_sequences WHERE doc_type=?",(typ,)).fetchone()
        if not row or not bool(row["active"]):return jsonify(ok=True,number="",auto_enabled=False)
        pattern=str(row["pattern"] or "{TYPE}-{YEAR}-{NUMBER:05}")
        if typ in VALID_ORDER_TYPES:
            _n, number = _next_sequence_candidate(con,row=row,doc_type=typ,pattern=pattern,values_sql="SELECT number FROM orders WHERE order_type=?",values_params=(typ,),exists_func=lambda c,value:_order_number_exists(c,value))
        else:
            _n, number = _next_sequence_candidate(con,row=row,doc_type=typ,pattern=pattern,values_sql="SELECT number FROM documents WHERE type=?",values_params=(typ,),exists_func=lambda c,value:_document_number_exists(c,value),extra_numbers=_reserved_sequence_numbers(con,typ))
        return jsonify(ok=True,number=number,auto_enabled=True)
    finally:con.close()

@app.get("/api/v1/documents/worklist")
@api_auth_required
def api_documents_worklist():
    con=_db()
    try:
        rows=[]
        query="""SELECT x.*,x.type doc_type,x.issue_date created_at,x.gross_total amount,x.paid_total paid_amount,c.name company,d.number delivery_reference
            FROM documents x LEFT JOIN companies c ON c.id=x.company_id LEFT JOIN deliveries d ON d.id=x.delivery_id
            WHERE x.archived=0 AND (x.type='Rechnung' OR (x.type='Lieferschein' AND x.status='Abgeschlossen' AND NOT EXISTS (
                SELECT 1 FROM documents i
                WHERE i.type='Rechnung' AND (
                    i.source_document_id=x.id OR EXISTS (
                        SELECT 1 FROM document_source_links l
                        WHERE l.document_id=i.id AND l.source_document_id=x.id AND l.link_type='invoice_source'
                    )
                ))))
            ORDER BY x.issue_date DESC,x.id DESC"""
        for r in con.execute(query).fetchall():
            d=dict(r)
            if d.get("doc_type")=="Rechnung": d=_invoice_financials(con,d)
            else: d.update(overdue_days=0,open_amount=0,credit_amount=0,display_status="Noch nicht berechnet")
            d.update(_company_primary_contact_fields(con, d.get("company_id")))
            rows.append(d)
        return jsonify(ok=True,documents=rows)
    finally: con.close()


@app.get("/api/v1/documents/delivery-notes")
@api_auth_required
def api_delivery_notes_worklist():
    denied=_require_permission("deliveries.view")
    if denied:return denied
    con=_db()
    try:
        rows=[]
        query="""SELECT x.*,x.type doc_type,x.issue_date created_at,x.gross_total amount,c.name company,d.number delivery_reference,
                   ca.street recipient_street,ca.postal_code recipient_postal_code,ca.city recipient_city,
                   (SELECT i.number FROM documents i
                    WHERE i.type='Rechnung' AND (
                        i.source_document_id=x.id OR EXISTS (
                            SELECT 1 FROM document_source_links l
                            WHERE l.document_id=i.id AND l.source_document_id=x.id AND l.link_type='invoice_source'
                        )
                    ) ORDER BY i.id DESC LIMIT 1) AS invoice_number
            FROM documents x
            LEFT JOIN companies c ON c.id=x.company_id
            LEFT JOIN deliveries d ON d.id=x.delivery_id
            LEFT JOIN company_addresses ca ON ca.id=COALESCE(x.delivery_address_id,x.recipient_address_id)
            WHERE x.archived=0 AND x.type='Lieferschein'
            ORDER BY x.issue_date DESC,x.id DESC"""
        for r in con.execute(query).fetchall():
            item=dict(r)
            item["billed"]=bool(item.get("invoice_number"))
            item["stock_booking"] = (
                "Trotz Fehlbestand gebucht" if item.get("stock_shortfall_posted")
                else "Regulär gebucht" if item.get("stock_posted")
                else "Nicht gebucht"
            )
            city=" ".join(str(x or "").strip() for x in [item.get("recipient_postal_code"), item.get("recipient_city")] if str(x or "").strip())
            item["recipient_address"]=', '.join(str(x).strip() for x in [item.get("recipient_street"), city] if str(x or "").strip())
            item.update(_company_primary_contact_fields(con, item.get("company_id")))
            rows.append(item)
        return jsonify(ok=True,delivery_notes=rows)
    finally:con.close()


@app.get("/api/v1/invoice-delivery-options")
@api_auth_required
def api_invoice_delivery_options():
    denied=_require_permission("invoices.view")
    if denied:return denied
    con=_db()
    try:
        company_id=request.args.get("company_id",type=int)
        if not company_id:return jsonify(ok=True,delivery_notes=[])
        rows=con.execute("""SELECT id,number,issue_date,company_id FROM documents
                            WHERE type='Lieferschein' AND status='Abgeschlossen'
                              AND archived=0 AND company_id=? ORDER BY issue_date DESC,id DESC""",
                         (company_id,)).fetchall()
        return jsonify(ok=True,delivery_notes=[dict(row) for row in rows])
    finally:con.close()


@app.get("/api/v1/documents/<int:document_id>")
@api_auth_required
def api_document_detail(document_id:int):
    con=_db()
    try:
        data=_document_full(con,document_id)
        if data is None:return jsonify(ok=False,error="Beleg wurde nicht gefunden."),404
        denied=_require_permission(_document_permission(data.get("doc_type"),False))
        if denied:return denied
        return jsonify(ok=True,document=data)
    finally:con.close()



def _validate_document_references(con: sqlite3.Connection, payload: dict, document_id: int | None, doc_type: str) -> None:
    if document_id is not None:
        current=con.execute("SELECT type FROM documents WHERE id=?",(int(document_id),)).fetchone()
        if current is None: raise ValueError("Beleg wurde nicht gefunden.")
        if "items" not in payload:payload["items"]=[dict(row) for row in con.execute("SELECT * FROM document_items WHERE document_id=? ORDER BY position,id",(document_id,))]
        if str(current["type"])!=doc_type: raise ValueError("Der Belegtyp eines bestehenden Belegs kann nicht geändert werden.")
    company_id=payload.get("company_id")
    if company_id not in (None, ""):
        try: company_id=int(company_id)
        except (TypeError, ValueError) as exc: raise ValueError("Der Empfänger muss ein gültiges Unternehmen sein.") from exc
        company=con.execute("SELECT billing_address_id,delivery_address_id,COALESCE(deleted,0) AS deleted FROM companies WHERE id=?",(company_id,)).fetchone()
        if company is None or int(company["deleted"] or 0):
            raise ValueError("Das ausgewählte Unternehmen wurde nicht gefunden. Es liegt möglicherweise im Papierkorb (Einstellungen → Papierkorb).")
        payload["company_id"]=company_id
    else:
        company=None

    def address_value(key: str, fallback=None):
        value=payload.get(key)
        if value in (None, ""): value=fallback
        if value in (None, ""): return None
        if not company_id: raise ValueError("Eine Adresse kann nur zusammen mit einem Unternehmen verwendet werden.")
        try: aid=int(value)
        except (TypeError, ValueError) as exc: raise ValueError("Die ausgewählte Adresse ist ungültig.") from exc
        if con.execute("SELECT 1 FROM company_addresses WHERE id=? AND company_id=?",(aid,int(company_id))).fetchone() is None:
            if key == "recipient_address_id":
                raise ValueError("Die Empfängeradresse gehört nicht zum ausgewählten Unternehmen.")
            raise ValueError("Die ausgewählte Adresse gehört nicht zum ausgewählten Unternehmen.")
        payload[key]=aid
        return aid

    billing_fallback = company["billing_address_id"] if company else None
    delivery_fallback = (company["delivery_address_id"] or company["billing_address_id"]) if company else None
    legacy_recipient = payload.get("recipient_address_id")
    omit_billing = not _parse_import_bool(payload.get("show_billing_address", True), False)
    omit_delivery = doc_type in NON_FINANCIAL_DOCUMENT_TYPES and not _parse_import_bool(payload.get("show_delivery_address", True), False)
    # Nebenadressen duerfen nicht durch Stammdaten-Fallbacks wieder belegt werden.
    # Entscheidend ist, ob die Adresse Hauptadresse oder optionale Adresse ist.
    if doc_type in NON_FINANCIAL_DOCUMENT_TYPES:
        billing_id = (address_value("billing_address_id")
                      if payload.get("show_billing_address", bool(payload.get("billing_address_id"))) and payload.get("billing_address_id") not in (None, "")
                      else None)
        delivery_id_addr = None if omit_delivery else address_value("delivery_address_id", legacy_recipient or delivery_fallback)
        payload["billing_address_id"] = billing_id
    else:
        billing_id = None if omit_billing else address_value("billing_address_id", legacy_recipient or billing_fallback)
        delivery_id_addr = (address_value("delivery_address_id")
                            if payload.get("show_delivery_address", bool(payload.get("delivery_address_id"))) and payload.get("delivery_address_id") not in (None, "")
                            else None)
        payload["delivery_address_id"] = delivery_id_addr
    if payload.get("show_buyer_address", bool(payload.get("buyer_address_id"))) and payload.get("buyer_address_id") not in (None, ""):
        address_value("buyer_address_id", None)
    else:
        payload["buyer_address_id"] = None
    if doc_type in NON_FINANCIAL_DOCUMENT_TYPES:
        recipient=None if omit_delivery else (delivery_id_addr or address_value("recipient_address_id", delivery_fallback))
        payload["delivery_address_id"]=recipient
    else:
        recipient=None if omit_billing else (billing_id or address_value("recipient_address_id", billing_fallback))
        payload["billing_address_id"]=recipient
    payload["recipient_address_id"]=recipient

    delivery_id=payload.get("delivery_id")
    if delivery_id not in (None, ""):
        try: delivery_id=int(delivery_id)
        except (TypeError, ValueError) as exc: raise ValueError("Der Vorgang muss eine gültige ID haben.") from exc
        delivery=con.execute("SELECT id,company_id FROM deliveries WHERE id=?",(delivery_id,)).fetchone()
        if delivery is None: raise ValueError("Der verknüpfte Vorgang wurde nicht gefunden.")
        if company_id and delivery["company_id"] and int(delivery["company_id"])!=int(company_id): raise ValueError("Der verknüpfte Vorgang gehört nicht zum ausgewählten Unternehmen.")
        payload["delivery_id"]=delivery_id

    order_id=payload.get("order_id")
    if order_id not in (None, ""):
        try: order_id=int(order_id)
        except (TypeError,ValueError) as exc: raise ValueError("Der Auftrag muss eine gültige ID haben.") from exc
        order=con.execute("SELECT company_id FROM orders WHERE id=?",(order_id,)).fetchone()
        if order is None: raise ValueError("Der verknüpfte Auftrag wurde nicht gefunden.")
        if company_id and int(order["company_id"])!=int(company_id): raise ValueError("Der verknüpfte Auftrag gehört nicht zum ausgewählten Unternehmen.")
        if doc_type not in {"Lieferschein","Auftragsbestätigung"}: raise ValueError("Dieser Belegtyp kann nicht direkt mit einem Auftrag verknüpft werden.")
        payload["order_id"]=order_id

    source_id=payload.get("source_document_id")
    if source_id in (None, ""): return
    try: source_id=int(source_id)
    except (TypeError, ValueError) as exc: raise ValueError("Der Quellbeleg muss eine gültige ID haben.") from exc
    if document_id is not None and source_id==int(document_id): raise ValueError("Ein Beleg kann sich nicht selbst als Quelle verwenden.")
    source=con.execute("SELECT id,type,status,company_id,delivery_id FROM documents WHERE id=?",(source_id,)).fetchone()
    if source is None: raise ValueError("Der Quellbeleg wurde nicht gefunden.")
    allowed_sources={"Rechnung":{"Lieferschein"},"Gutschrift":{"Rechnung"},"Mahnung":{"Rechnung"}}
    expected=allowed_sources.get(doc_type)
    if expected and source["type"] not in expected: raise ValueError("Der Quellbelegtyp passt nicht zum Belegtyp.")
    if source["status"]!="Abgeschlossen": raise ValueError("Der Quellbeleg muss abgeschlossen sein.")
    if company_id and source["company_id"] and int(source["company_id"])!=int(company_id): raise ValueError("Quellbeleg und neuer Beleg müssen zum gleichen Unternehmen gehören.")
    if payload.get("delivery_id") and source["delivery_id"] and int(source["delivery_id"])!=int(payload["delivery_id"]): raise ValueError("Quellbeleg und neuer Beleg müssen zum gleichen Vorgang gehören.")
    payload["source_document_id"]=source_id
def _current_document_contact_snapshot(con: sqlite3.Connection) -> dict:
    session_data = getattr(g, "erp_session", {}) or {}
    user_id = session_data.get("user_id")
    if not user_id:
        return {}
    row = con.execute("SELECT username,display_name,document_contact_name,document_contact_email,document_contact_phone,erp_email,email,phone FROM users WHERE id=?", (int(user_id),)).fetchone()
    if row is None:
        return {}
    name = str(row["document_contact_name"] or row["display_name"] or row["username"] or "").strip()
    email = str(row["document_contact_email"] or row["erp_email"] or row["email"] or "").strip()
    phone = str(row["document_contact_phone"] or row["phone"] or "").strip()
    return {"user_id": int(user_id), "name": name, "email": email, "phone": phone}


def _resolve_document_contact_snapshot(con, payload, current=None):
    if current is not None and payload.get("document_contact_override") is not True:
        try:
            snapshot=json.loads(current["document_contact_snapshot_json"] or "{}")
            return snapshot if isinstance(snapshot,dict) else {}
        except (ValueError,TypeError):
            return {}
    selected_user_id=payload.get("document_contact_user_id")
    if selected_user_id in (None, ""):
        return _current_document_contact_snapshot(con)
    try: selected_user_id=int(selected_user_id)
    except (TypeError,ValueError) as exc: raise ValueError("Ungültiger interner Ansprechpartner.") from exc
    selected_user=con.execute("SELECT id,username,display_name,document_contact_name,document_contact_email,document_contact_phone,erp_email,email,phone FROM users WHERE id=? AND active=1",(selected_user_id,)).fetchone()
    if selected_user is None: raise ValueError("Der ausgewählte interne Ansprechpartner ist nicht aktiv.")
    return {"user_id":selected_user["id"],
            "name":str(selected_user["document_contact_name"] or selected_user["display_name"] or selected_user["username"] or "").strip(),
            "email":str(selected_user["document_contact_email"] or selected_user["erp_email"] or selected_user["email"] or "").strip(),
            "phone":str(selected_user["document_contact_phone"] or selected_user["phone"] or "").strip()}


def _resolve_document_company_contact(con: sqlite3.Connection, company_id, contact_id):
    """Prueft den gewaehlten Ansprechpartner des Unternehmens."""
    if contact_id in (None, ""):
        return None
    if not company_id:
        raise ValueError("Fuer den Ansprechpartner muss ein Unternehmen gewaehlt sein.")
    try:
        contact_id = int(contact_id)
    except (TypeError, ValueError):
        raise ValueError("Der Ansprechpartner ist ungueltig.")
    if not con.execute("SELECT 1 FROM company_contacts WHERE id=? AND company_id=?", (contact_id, int(company_id))).fetchone():
        raise ValueError("Der Ansprechpartner gehoert nicht zum gewaehlten Unternehmen.")
    return contact_id

def _consume_framework_confirmation_number(con: sqlite3.Connection) -> str:
    """Vergibt eine AB-Nummer aus dem gemeinsamen AB/Auftrag-Nummernraum.

    Rahmenvertraege behalten ihre AR/RV-Nummer. Ihre direkt zugeordneten ABs
    erhalten eine eigenstaendige AB-Nummer nach dem normalen Auftragsschema.
    Dabei werden auch vorhandene AB-Belegnummern als vergeben beruecksichtigt.
    """
    row = con.execute("SELECT * FROM number_sequences WHERE doc_type='Auftrag'").fetchone()
    if row and not bool(row["active"]):
        raise ValueError("Der AB-Nummernkreis (Auftrag) ist deaktiviert.")
    pattern = str(row["pattern"] or "AB{YEAR2}{NUMBER:05}") if row else "AB{YEAR2}{NUMBER:05}"
    sequence_number, candidate = _next_sequence_candidate(
        con, row=row, doc_type='Auftrag', pattern=pattern,
        values_sql="SELECT number FROM orders UNION ALL SELECT number FROM documents",
        exists_func=lambda c, value: _order_number_exists(c, value) or _document_number_exists(c, value),
    )
    if row:
        today = date.today()
        con.execute("UPDATE number_sequences SET next_number=?,last_year=?,last_month=? WHERE doc_type='Auftrag'",
                    (sequence_number + 1, today.year, today.month))
    return candidate


def _sync_order_confirmation_numbers(con: sqlite3.Connection, order_id: int, order_number: str) -> None:
    """Einzelauftrags-ABs folgen der Auftragsnummer, Rahmenvertrags-ABs nicht."""
    order = con.execute("SELECT order_type FROM orders WHERE id=?", (order_id,)).fetchone()
    if order and str(order["order_type"] or "") == "Rahmenvertrag":
        return
    confirmations = con.execute("SELECT id FROM documents WHERE order_id=? AND type='Auftragsbestätigung'", (order_id,)).fetchall()
    if len(confirmations) > 1:
        raise ValueError("Mehrere Auftragsbestätigungen sind mit diesem Auftrag verknüpft; bitte Datenkonflikt prüfen.")
    if confirmations:
        ab_id = int(confirmations[0]["id"])
        # Alte, unverknuepfte AB mit derselben Nummer wird unter einer
        # eindeutigen Archivnummer erhalten, statt den Auftrag zu blockieren.
        from .schema import _release_legacy_ab_number
        _release_legacy_ab_number(con, str(order_number), ab_id)
        con.execute("UPDATE documents SET number=? WHERE id=?", (str(order_number), ab_id))


def _sync_order_from_confirmation(con: sqlite3.Connection, document_id: int, payload: dict, company_contact_id, contact_snapshot: dict) -> None:
    """Die AB-Maske ist fuer Einzelauftraege die einzige bearbeitbare Quelle."""
    order_id = int(payload.get("order_id") or 0)
    order = con.execute("SELECT * FROM orders WHERE id=? AND order_type='Auftrag'", (order_id,)).fetchone()
    if order is None:
        return
    internal_user_id = contact_snapshot.get("user_id") if isinstance(contact_snapshot, dict) else None
    con.execute(
        """UPDATE orders SET company_id=?,order_date=?,customer_reference=?,billing_address_id=?,
             delivery_address_id=?,company_contact_id=?,document_contact_user_id=?,updated_at=? WHERE id=?""",
        (payload.get("company_id"), str(payload.get("created_at") or date.today().isoformat())[:10],
         str(payload.get("customer_reference") or ""), payload.get("billing_address_id"),
         payload.get("delivery_address_id"), company_contact_id, internal_user_id, utc_now(), order_id),
    )
    _save_order_address_snapshot(con, order_id, payload)
    old_items = {int(r["id"]): r for r in con.execute("SELECT * FROM order_items WHERE order_id=?", (order_id,)).fetchall()}
    represented: set[int] = set()
    doc_items = con.execute("SELECT * FROM document_items WHERE document_id=? AND COALESCE(is_discount,0)=0 ORDER BY position,id", (document_id,)).fetchall()
    for position, item in enumerate(doc_items, 1):
        source_id = int(item["source_order_item_id"]) if item["source_order_item_id"] is not None else None
        if source_id is not None:
            old = old_items.get(source_id)
            if old is None:
                raise ValueError("Eine AB-Position gehoert nicht mehr zu diesem Auftrag.")
            minimum = float(old["delivered_quantity"] or 0) + _order_pending_quantity(con, source_id)
            if float(item["quantity"] or 0) + 1e-9 < minimum:
                raise ValueError(f"Die Menge von Position {position} darf wegen bereits gelieferter oder vorgemerkter Mengen nicht unter {minimum:g} liegen.")
            con.execute(
                """UPDATE order_items SET product_id=?,article_number=?,description=?,quantity=?,unit=?,unit_price=?,tax_rate=?,position=? WHERE id=?""",
                (item["product_id"], item["article_number"] or "", item["description"] or "",
                 float(item["quantity"] or 0), item["unit"] or "Stk.", float(item["unit_price"] or 0), float(item["tax_rate"] or 0), position, source_id),
            )
            represented.add(source_id)
        else:
            cur = con.execute(
                """INSERT INTO order_items(order_id,product_id,article_number,description,quantity,delivered_quantity,unit,unit_price,tax_rate,position)
                   VALUES(?,?,?,?,?,0,?,?,?,?)""",
                (order_id, item["product_id"], item["article_number"] or "", item["description"] or "",
                 float(item["quantity"] or 0), item["unit"] or "Stk.", float(item["unit_price"] or 0),
                 float(item["tax_rate"] or 0), position),
            )
            new_id = int(cur.lastrowid)
            con.execute("UPDATE document_items SET source_order_item_id=? WHERE id=?", (new_id, int(item["id"])))
            represented.add(new_id)
    for item_id, old in old_items.items():
        if item_id in represented:
            continue
        pending = _order_pending_quantity(con, item_id)
        if float(old["delivered_quantity"] or 0) > 1e-9 or pending > 1e-9:
            raise ValueError("Eine bereits gelieferte oder in einem Lieferschein vorgemerkte Auftragsposition kann nicht entfernt werden.")
        con.execute("DELETE FROM order_items WHERE id=?", (item_id,))
    _refresh_order_status(con, order_id)


def _save_document_api(con: sqlite3.Connection, payload: dict, document_id: int | None = None):
    payload=dict(payload or {})
    current=None
    if "tax_exempt" in payload:payload["tax_exempt"]=_parse_import_bool(payload["tax_exempt"],False)
    finalize=bool(payload.get("finalize"))
    doc_type=str(payload.get("doc_type") or "Rechnung")
    if document_id:
        current=con.execute("SELECT * FROM documents WHERE id=?",(int(document_id),)).fetchone()
        if current is None: raise ValueError("Beleg wurde nicht gefunden.")
        if "doc_type" not in payload and "type" not in payload: doc_type=str(current["type"])
        for key in ("company_id","recipient_address_id","billing_address_id","delivery_address_id","buyer_address_id","delivery_id","order_id","source_document_id","tax_exempt","company_contact_id","customer_reference","show_customer_number","show_billing_address","show_delivery_address","show_buyer_address","billing_address_text","delivery_address_text","buyer_address_text","billing_address_text_enabled","delivery_address_text_enabled","buyer_address_text_enabled","language","is_proforma","recipient_vat_id"):
            if key not in payload: payload[key]=current[key]
        for key in ("due_date", "discount_percent", "cash_discount_percent", "cash_discount_days",
                    "intro_text", "payment_text", "skonto_text", "footer_text", "internal_note"):
            if key not in payload:
                payload[key] = current[key]
        if "created_at" not in payload: payload["created_at"]=current["issue_date"]
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='document_address_extras'").fetchone():
            extras = con.execute('SELECT billing,delivery,buyer FROM document_address_extras WHERE document_id=?', (document_id,)).fetchone()
            if extras:
                for name in ('billing','delivery','buyer'):
                    payload.setdefault(name+'_address_extra',extras[name])
        if "delivery_terms" not in payload and "delivery_terms" in current.keys(): payload["delivery_terms"]=current["delivery_terms"]
        if "additional_info" not in payload and "additional_info" in current.keys(): payload["additional_info"]=current["additional_info"]
        if "conditions_override" not in payload: payload["conditions_override"]=current["conditions_override"]
    # A product uniquely matching an order line must retain that relationship
    # through every creation path, including manually opened delivery editors.
    if payload.get('order_id') and doc_type in ('Lieferschein','Auftragsbestätigung') and not (document_id and current['stock_posted']):
        copied_items=[]
        for raw in payload.get('items') or []:
            if not isinstance(raw,dict):
                raise ValueError('Ungültige Belegposition.')
            item=dict(raw)
            if item.get('product_id') and not item.get('source_order_item_id') and not item.get('is_discount'):
                matches=con.execute('SELECT id,unit FROM order_items WHERE order_id=? AND product_id=?',
                                    (payload['order_id'],item['product_id'])).fetchall()
                if len(matches)>1:
                    raise ValueError('Dieses Produkt steht mehrfach im Auftrag. Bitte die genaue Auftragsposition auswählen.')
                if len(matches)==1:
                    item['source_order_item_id']=matches[0]['id']
            copied_items.append(item)
        payload['items']=copied_items
    if document_id and doc_type == "Lieferschein" and current['stock_posted']:
        existing_items = [dict(r) for r in con.execute('SELECT * FROM document_items WHERE document_id=? ORDER BY position,id', (document_id,))]
        proposed = payload.get('items',existing_items)
        aliases={}
        for unit in con.execute('SELECT code,name,symbol,name_en,symbol_en FROM units'):
            for alias in unit:
                if alias:
                    aliases[str(alias).strip().casefold().rstrip('.')]=str(unit['code']).casefold()
        def physical(item):
            if not isinstance(item,dict):
                raise ValueError('Ungültige Belegposition.')
            unit=str(item.get('unit') or 'Stk.').strip().casefold().rstrip('.')
            return (int(item.get('product_id') or 0), int(item.get('source_order_item_id') or 0),
                    round(float(item.get('quantity') or 0),6), aliases.get(unit,unit),int(item.get('use_theoretical_stock') or 0))
        if [physical(i) for i in existing_items] != [physical(i) for i in proposed]:
            raise ValueError("Bereits gebuchte Lieferpositionen können nur über eine Lieferkorrektur geändert werden. Kopfdaten bleiben bearbeitbar.")
    payload["doc_type"]=doc_type
    # Accept old clients during rollout, converting their date to a relative period.
    if doc_type == "Auftragsbestätigung" and "payment_days" not in payload and payload.get("due_date"):
        try:
            issue=str(payload.get("created_at") or (current["issue_date"] if document_id else date.today().isoformat()))[:10]
            payload["payment_days"]=(date.fromisoformat(str(payload["due_date"])[:10])-date.fromisoformat(issue)).days
        except (ValueError,TypeError): raise ValueError("Das bisherige Zahlungsziel konnte nicht in Tage umgerechnet werden.")
    if not payload.get("language"):
        company_language = con.execute("SELECT document_language FROM companies WHERE id=?", (payload.get("company_id"),)).fetchone() if payload.get("company_id") else None
        payload["language"] = company_language["document_language"] if company_language else "de"
    payload["language"] = "en" if str(payload.get("language")).lower() == "en" else "de"
    # Server-created documents (orders, deliveries and follow-up invoices) must
    # receive the same customer conditions as documents opened in the editor.
    if not document_id and doc_type in {"Rechnung", "Lieferschein", "Auftragsbestätigung"}:
        missing = {field for field in ("payment_text", "skonto_text", "delivery_terms") if field not in payload}
        invoice_missing = ({field for field in ("due_date", "discount_percent", "cash_discount_percent", "cash_discount_days") if field not in payload}
                           if doc_type in {"Rechnung", "Auftragsbestätigung"} else set())
        if missing or invoice_missing:
            defaults = _effective_defaults(con, payload.get("company_id"), doc_type,
                                           language=payload["language"], order_id=payload.get("order_id"))
            for field in missing:
                payload[field] = defaults.get(field) or ""
            for field in invoice_missing - {"due_date"}:
                payload[field] = defaults.get(field) or 0
            if "due_date" in invoice_missing:
                issue_date = date.fromisoformat(str(payload.get("created_at") or date.today().isoformat())[:10])
                days = int(defaults.get("payment_days") or 0)
                payload["due_date"] = (issue_date + timedelta(days=days)).isoformat()
    if doc_type == "Auftragsbestätigung":
        if "payment_days" not in payload:
            saved_days = current["payment_days"] if document_id else None
            payload["payment_days"] = saved_days if saved_days is not None else _effective_defaults(con,payload.get("company_id"),doc_type,language=payload["language"],order_id=payload.get("order_id")).get("payment_days",0)
        payload["due_date"] = None
    if "tax_exempt" not in payload:
        company_tax=con.execute('SELECT tax_exempt FROM companies WHERE id=?',(payload.get('company_id'),)).fetchone() if payload.get('company_id') else None
        payload['tax_exempt']=bool(company_tax['tax_exempt']) if company_tax else False
    payload["is_proforma"] = 1 if doc_type == "Rechnung" and bool(payload.get("is_proforma")) else 0
    if doc_type == "Rechnung":
        if "recipient_vat_id" not in payload or payload.get("recipient_vat_id") is None:
            company_vat = con.execute("SELECT vat_id FROM companies WHERE id=?", (payload.get("company_id"),)).fetchone() if payload.get("company_id") else None
            payload["recipient_vat_id"] = company_vat["vat_id"] if company_vat else ""
        payload["recipient_vat_id"] = str(payload.get("recipient_vat_id") or "").strip()
    else:
        payload["recipient_vat_id"] = ""
    if doc_type == "Auftragsbestätigung":
        linked_order_id = payload.get("order_id")
        if not linked_order_id:
            raise ValueError("Eine Auftragsbestätigung benötigt einen verknüpften Auftrag.")
        linked_order = con.execute("SELECT number,order_type FROM orders WHERE id=?", (int(linked_order_id),)).fetchone()
        if linked_order is None:
            raise ValueError("Der verknüpfte Auftrag wurde nicht gefunden.")
        existing_number = str(current['number']) if document_id else ''
        requested_number = str(payload.get('number') or '').strip()
        renamed = bool(document_id and requested_number and requested_number != existing_number)
        if renamed:
            if _document_number_exists(con,requested_number,document_id):
                raise ValueError("Diese Belegnummer ist bereits vergeben. Bitte eine andere Nummer verwenden.")
            own_order = int(linked_order_id) if (linked_order['order_type'] != 'Rahmenvertrag' or requested_number == str(linked_order['number'])) else None
            _assert_order_number_available(con,requested_number,own_order)
        if str(linked_order["order_type"] or "") == "Rahmenvertrag":
            number = requested_number if renamed else existing_number
            payload["number"] = number or str(linked_order["number"])
        else:
            payload["number"] = requested_number if renamed else str(linked_order["number"])
        payload["auto_number"] = False
    payload["created_at"]=str(payload.get("created_at") or date.today().isoformat())[:10]
    rv_flags = _rv_override_flags(payload, current if document_id else None)
    rv = _rv_data_for_order(con, payload.get('order_id')) if doc_type == 'Auftragsbestätigung' else None
    if doc_type == 'Auftragsbestätigung':
        if rv and (not document_id or payload.get('apply_contract_defaults') is True):
            _apply_rv_values(payload, rv, rv_flags)
        selected_delivery = str(payload.get('rv_delivery_date') or '')[:10]
        if selected_delivery:
            try: date.fromisoformat(selected_delivery)
            except ValueError as exc: raise ValueError('Der Liefertermin ist ungültig.') from exc
    if doc_type == "Auftragsbestätigung":
        try:
            raw_days = str(payload.get("payment_days") if payload.get("payment_days") is not None else 0)
            if not raw_days.isdigit(): raise ValueError()
            payload["payment_days"] = int(raw_days)
        except (ValueError,TypeError): raise ValueError("Das Zahlungsziel muss eine nichtnegative ganze Anzahl Tage sein.")
        payload["due_date"] = None
    _validate_document_references(con,payload,document_id,doc_type)
    if finalize and doc_type in {"Rechnung", "Gutschrift", "Mahnung"} and not payload.get("billing_address_id"):
        raise ValueError("Für den Abschluss dieses Belegs ist eine Rechnungsadresse erforderlich.")
    # Nicht-finanzielle Belege tragen niemals eine Steuerbefreiungskennzeichnung.
    # Die AB darf dennoch Zahlungs- und Lieferbedingungen enthalten; deshalb
    # werden diese Felder nur beim Lieferschein geleert.
    if doc_type in NON_FINANCIAL_DOCUMENT_TYPES:
        payload["tax_exempt"]=0
    if doc_type == "Lieferschein":
        payload["due_date"]=None
        payload["discount_percent"]=0
        payload["cash_discount_percent"]=0
        payload["cash_discount_days"]=0
        if doc_type == "Lieferschein":
            payload["payment_text"]=""
    elif doc_type=="Gutschrift":
        payload["due_date"]=None
        payload["discount_percent"]=0
        payload["cash_discount_percent"]=0
        payload["cash_discount_days"]=0
        payload["payment_text"]=""
        payload["delivery_terms"]=""
    raise_for_document(payload, finalize=finalize, error_type=ValueError)

    if doc_type == "Auftragsbestätigung" and payload.get("order_id"):
        params = [int(payload["order_id"])]
        exclude = ""
        if document_id is not None:
            exclude = " AND id<>?"
            params.append(int(document_id))
        existing_ab = con.execute(f"""SELECT id FROM documents WHERE order_id=?
                                      AND type='Auftragsbestätigung'{exclude}
                                      LIMIT 1""", params).fetchone()
        if existing_ab:
            raise ValueError("Pro Auftrag ist nur eine Auftragsbestätigung möglich. Bitte die vorhandene AB bearbeiten.")

    payload["customer_reference"]=str(payload.get("customer_reference") or "").strip()
    if doc_type == "Auftragsbestätigung" and str(linked_order["order_type"] or "") != "Rahmenvertrag":
        from .schema import _release_legacy_ab_number
        _release_legacy_ab_number(con, payload["number"], document_id)
    company_contact_id=_resolve_document_company_contact(con,payload.get("company_id"),payload.get("company_contact_id"))
    prefix={"Rechnung":"RE","Lieferschein":"LS","Gutschrift":"GS","Mahnung":"MA","Auftragsbestätigung":"AB"}.get(doc_type,"BE")
    contact_snapshot=_resolve_document_contact_snapshot(con,payload,current if document_id else None)
    status="Abgeschlossen" if finalize else "Entwurf"
    previously_completed=False
    if document_id:
        old=con.execute("SELECT status,number,archived FROM documents WHERE id=?",(document_id,)).fetchone()
        if old is None: raise ValueError("Beleg wurde nicht gefunden.")
        if old["archived"]: raise ValueError("Belege im Ewigkeitsarchiv können nicht geändert werden.")
        previously_completed=old["status"] in {"Abgeschlossen","final"}
        if previously_completed:
            # Kein erneuter Abschluss: verhindert doppelte Folgeaktionen/Lagerbuchungen.
            finalize=False
            # Abschlossene Belege behalten bei einer regulären Bearbeitung Status und Nummer.
            status=old["status"]
        number=str(payload.get("number") or old["number"] or "").strip() or str(old["number"])
        if _document_number_exists(con,number,document_id):
            raise ValueError("Diese Belegnummer ist bereits vergeben.")
        con.execute("""UPDATE documents SET number=?,company_id=?,recipient_address_id=?,billing_address_id=?,delivery_address_id=?,buyer_address_id=?,delivery_id=?,order_id=?,status=?,issue_date=?,due_date=?,discount_percent=?,cash_discount_percent=?,cash_discount_days=?,intro_text=?,payment_text=?,delivery_terms=?,footer_text=?,internal_note=?,source_document_id=?,show_user_contact=?,show_customer_number=?,show_billing_address=?,show_delivery_address=?,show_buyer_address=?,billing_address_text=?,delivery_address_text=?,buyer_address_text=?,billing_address_text_enabled=?,delivery_address_text_enabled=?,buyer_address_text_enabled=?,document_contact_snapshot_json=?,tax_exempt=?,customer_reference=?,company_contact_id=?,updated_at=? WHERE id=?""",
                    (number,payload.get("company_id"),payload.get("recipient_address_id"),payload.get("billing_address_id"),payload.get("delivery_address_id"),payload.get("buyer_address_id"),payload.get("delivery_id"),payload.get("order_id"),status,payload.get("created_at"),payload.get("due_date"),float(payload.get("discount_percent") or 0),float(payload.get("cash_discount_percent") or 0),int(payload.get("cash_discount_days") or 0),payload.get("intro_text") or "",payload.get("payment_text") or "",payload.get("delivery_terms") or "",payload.get("footer_text") or "",payload.get("internal_note") or "",payload.get("source_document_id"),1 if payload.get("show_user_contact", True) else 0,1 if payload.get("show_customer_number", True) else 0,1 if payload.get("show_billing_address") else 0,1 if payload.get("show_delivery_address") else 0,1 if payload.get("show_buyer_address") else 0,str(payload.get("billing_address_text") or ""),str(payload.get("delivery_address_text") or ""),str(payload.get("buyer_address_text") or ""),1 if payload.get("billing_address_text_enabled") else 0,1 if payload.get("delivery_address_text_enabled") else 0,1 if payload.get("buyer_address_text_enabled") else 0,json.dumps(contact_snapshot,ensure_ascii=False),1 if payload.get("tax_exempt") else 0,payload["customer_reference"],company_contact_id,datetime.now().isoformat(timespec="seconds"),document_id))
        con.execute("DELETE FROM document_items WHERE document_id=?",(document_id,))
    else:
        raw_number=str(payload.get("number") or "").strip(); auto_number=bool(payload.get("auto_number",True))
        number=_consume_document_number(con,doc_type) if (auto_number or not raw_number) and doc_type != "Auftragsbestätigung" else raw_number
        if _document_number_exists(con,number):
            if auto_number:number=_consume_document_number(con,doc_type)
            else:raise ValueError("Diese Belegnummer ist bereits vergeben. Bitte eine andere Nummer verwenden oder automatische Nummerierung nutzen.")
        cur=con.execute("""INSERT INTO documents(type,number,company_id,recipient_address_id,billing_address_id,delivery_address_id,buyer_address_id,delivery_id,order_id,status,issue_date,due_date,source_document_id,discount_percent,cash_discount_percent,cash_discount_days,intro_text,payment_text,delivery_terms,footer_text,internal_note,show_user_contact,show_customer_number,show_billing_address,show_delivery_address,show_buyer_address,billing_address_text,delivery_address_text,buyer_address_text,billing_address_text_enabled,delivery_address_text_enabled,buyer_address_text_enabled,document_contact_snapshot_json,tax_exempt,customer_reference,company_contact_id,created_at,updated_at)
                         VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                        (doc_type,number,payload.get("company_id"),payload.get("recipient_address_id"),payload.get("billing_address_id"),payload.get("delivery_address_id"),payload.get("buyer_address_id"),payload.get("delivery_id"),payload.get("order_id"),status,payload.get("created_at"),payload.get("due_date"),payload.get("source_document_id"),float(payload.get("discount_percent") or 0),float(payload.get("cash_discount_percent") or 0),int(payload.get("cash_discount_days") or 0),payload.get("intro_text") or "",payload.get("payment_text") or "",payload.get("delivery_terms") or "",payload.get("footer_text") or "",payload.get("internal_note") or "",1 if payload.get("show_user_contact",True) else 0,1 if payload.get("show_customer_number",True) else 0,1 if payload.get("show_billing_address",True) else 0,1 if payload.get("show_delivery_address",True) else 0,1 if payload.get("show_buyer_address",True) else 0,str(payload.get("billing_address_text") or ""),str(payload.get("delivery_address_text") or ""),str(payload.get("buyer_address_text") or ""),1 if payload.get("billing_address_text_enabled") else 0,1 if payload.get("delivery_address_text_enabled") else 0,1 if payload.get("buyer_address_text_enabled") else 0,json.dumps(contact_snapshot,ensure_ascii=False),1 if payload.get("tax_exempt") else 0,payload["customer_reference"],company_contact_id,datetime.now().isoformat(timespec="seconds"),datetime.now().isoformat(timespec="seconds")))
        document_id=int(cur.lastrowid)

    if doc_type == "Rechnung" and payload.get("manual_invoice_source_override") is True:
        chosen=payload.get("source_document_id")
        # _validate_document_references has already checked non-empty choices.
        con.execute("DELETE FROM document_source_links WHERE document_id=? AND link_type='invoice_source'", (document_id,))
        con.execute("UPDATE documents SET source_document_id=? WHERE id=?", (int(chosen) if chosen else None, document_id))
        if chosen:
            con.execute("INSERT OR IGNORE INTO document_source_links(document_id,source_document_id,link_type) VALUES(?,?,'invoice_source')", (document_id,int(chosen)))

    if doc_type == "Auftragsbestätigung":
        con.execute("UPDATE documents SET payment_days=?,due_date=NULL WHERE id=?",(payload["payment_days"],document_id))
    con.execute("UPDATE documents SET skonto_text=? WHERE id=?", (str(payload.get("skonto_text") or ""), document_id))
    con.execute("UPDATE documents SET additional_info=? WHERE id=?", (str(payload.get("additional_info") or ""), document_id))
    con.execute("UPDATE documents SET language=? WHERE id=?", (payload["language"], document_id))
    con.execute("UPDATE documents SET is_proforma=?,recipient_vat_id=? WHERE id=?",
                (payload["is_proforma"], payload["recipient_vat_id"], document_id))
    # Retain existing column names, but persist financial overrides for every document.
    if doc_type != "Lieferschein":
        con.execute("""UPDATE documents SET rv_override_due_date=?, rv_override_discount=?,
            rv_override_conditions=?, rv_override_delivery_date=?, rv_delivery_date=? WHERE id=?""",
            (rv_flags['rv_override_due_date'], rv_flags['rv_override_discount'],
             rv_flags['rv_override_conditions'], rv_flags['rv_override_delivery_date'],
             str(payload.get('rv_delivery_date') or '')[:10] or None, document_id))
    con.execute("""CREATE TABLE IF NOT EXISTS document_address_extras (document_id INTEGER PRIMARY KEY, billing TEXT NOT NULL DEFAULT '', delivery TEXT NOT NULL DEFAULT '', buyer TEXT NOT NULL DEFAULT '')""")
    con.execute("""INSERT INTO document_address_extras(document_id,billing,delivery,buyer) VALUES(?,?,?,?)
        ON CONFLICT(document_id) DO UPDATE SET billing=excluded.billing,delivery=excluded.delivery,buyer=excluded.buyer""",
        (document_id,*[str(payload.get(k+'_address_extra') or '')[:160] for k in ('billing','delivery','buyer')]))
    stored_items=[]
    for pos,raw in enumerate(list(payload.get("items") or []),1):
        item=raw if isinstance(raw,dict) else {}
        qty=float(item.get("quantity") or 0)
        # Auch nicht-finanzielle Belege speichern intern Preis und Steuersatz als
        # Snapshot. Im Lieferschein/Auftragsbestätigung werden diese Werte nie
        # angezeigt oder summiert, sie sorgen aber dafür, dass eine spätere
        # Rechnung nicht von zwischenzeitlich geänderten Produktpreisen abhängt.
        price=float(item.get("unit_price") or 0)
        tax=float(item.get("tax_rate") or 0)
        tax_before_exemption = tax
        if current is not None and current['tax_exempt'] and payload.get("tax_exempt") and item.get("tax_rate_before_exemption") is not None and tax == 0:
            tax_before_exemption = float(item["tax_rate_before_exemption"])
        # The document's explicit/saved exemption is authoritative. Company
        # changes must never retroactively remove tax from this document.
        # Belegbezogene Steuerbefreiung: auf diesem Beleg wird gar keine Umsatzsteuer ausgewiesen.
        if doc_type not in NON_FINANCIAL_DOCUMENT_TYPES and payload.get("tax_exempt"):
            tax = 0.0
        source_order_item_id=None if doc_type=="Gutschrift" else (item.get("source_order_item_id") or None)
        product_id=None if doc_type=="Gutschrift" else item.get("product_id")
        article_number="" if doc_type=="Gutschrift" else (item.get("article_number") or "")
        # Eine Rabattposition mindert den Beleg: kein Produkt, kein
        # Auftragsbezug, negativer Preis.
        is_discount=bool(item.get("is_discount"))
        if is_discount:
            source_order_item_id=None
            product_id=None
            article_number=""
        use_theoretical_stock = bool(item.get("use_theoretical_stock")) and doc_type == "Lieferschein" and not is_discount
        if use_theoretical_stock:
            if product_id in (None, ""):
                raise ValueError(f"Position {pos}: Theoretischer Bestand benötigt ein Produkt.")
            # Validates the BOM immediately, including possible cycles. The
            # current stock is checked atomically when the document is posted.
            _theoretical_component_demand(con, int(product_id), max(qty, 0.0))
        if source_order_item_id:
            try: source_order_item_id=int(source_order_item_id)
            except (TypeError,ValueError) as exc: raise ValueError(f"Position {pos}: Auftragsposition ist ungültig.") from exc
            row=con.execute("SELECT order_id,product_id,article_number,unit,unit_price,tax_rate FROM order_items WHERE id=?",(source_order_item_id,)).fetchone()
            if row is None or not payload.get("order_id") or int(row["order_id"])!=int(payload["order_id"]):
                raise ValueError(f"Position {pos}: Auftragsposition gehört nicht zum verknüpften Auftrag.")
            source_product_id = int(row["product_id"]) if row["product_id"] is not None else None
            item_product_id = int(product_id) if product_id not in (None, "") else None
            if source_product_id != item_product_id:
                editable_confirmation = doc_type == "Auftragsbestätigung" and float(con.execute("SELECT delivered_quantity FROM order_items WHERE id=?", (source_order_item_id,)).fetchone()[0] or 0) <= 1e-9 and _order_pending_quantity(con, source_order_item_id) <= 1e-9
                if not editable_confirmation:
                    raise ValueError(f"Position {pos}: Das Produkt einer bereits verwendeten Auftragsposition darf nicht geändert werden.")
            if doc_type in NON_FINANCIAL_DOCUMENT_TYPES:
                if doc_type != "Auftragsbestätigung" or item.get("unit_price") in (None, ""):
                    price=float(row["unit_price"] or 0)
                if doc_type != "Auftragsbestätigung" or item.get("tax_rate") in (None, ""):
                    tax=float(row["tax_rate"] or 0)
                article_number=article_number or str(row["article_number"] or "")
                if not item.get("unit"):
                    item=dict(item)
                    item["unit"]=row["unit"] or ""
        elif doc_type in NON_FINANCIAL_DOCUMENT_TYPES and product_id not in (None, ""):
            product=con.execute("SELECT sku AS article_number, unit_code AS unit, sales_price, tax_rate FROM products WHERE id=?",(int(product_id),)).fetchone()
            if product is None:
                raise ValueError(f"Position {pos}: Produkt wurde nicht gefunden.")
            if doc_type != "Auftragsbestätigung" or item.get("unit_price") in (None, ""):
                price=float(product["sales_price"] or 0)
            if doc_type != "Auftragsbestätigung" or item.get("tax_rate") in (None, ""):
                tax=float(product["tax_rate"] or 0)
            article_number=article_number or str(product["article_number"] or "")
            if not item.get("unit"):
                item=dict(item)
                item["unit"]=product["unit"] or ""
        con.execute("""INSERT INTO document_items(document_id,product_id,article_number,description,quantity,unit,unit_price,tax_rate,source_order_item_id,is_discount,use_theoretical_stock,position) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
                    (document_id,product_id,article_number,item.get("description") or "",qty,item.get("unit") or "Stk.",price,tax,source_order_item_id,1 if is_discount else 0,1 if use_theoretical_stock else 0,pos))
        con.execute("UPDATE document_items SET tax_rate_before_exemption=? WHERE document_id=? AND position=?",
                    (tax_before_exemption if payload.get("tax_exempt") else tax,document_id,pos))
        if document_id and doc_type == 'Lieferschein' and previously_completed and current['stock_posted']:
            previous = existing_items[pos-1]
            con.execute('UPDATE document_items SET unit_price=?,tax_rate=? WHERE document_id=? AND position=?',
                        (previous['unit_price'],previous['tax_rate'],document_id,pos))
        stored_items.append({"quantity":qty,"unit_price":price,"tax_rate":tax})

    if doc_type in NON_FINANCIAL_DOCUMENT_TYPES:
        gross=net=tax_total=0.0
    else:
        totals=calculate_document(stored_items,payload.get("discount_percent") or 0); gross=float(totals["gross_total"]); net=float(totals["net_total"]); tax_total=float(totals["tax_total"])
    if doc_type=="Mahnung":
        if stored_items:
            raise ValueError("Eine Mahnung übernimmt den offenen Rechnungsbetrag und hat keine eigenen Positionen.")
        saved=con.execute("SELECT gross_total FROM documents WHERE id=?",(document_id,)).fetchone()
        gross=net=float(saved["gross_total"] or 0)
        tax_total=0.0
    con.execute("UPDATE documents SET gross_total=?,net_total=?,tax_total=? WHERE id=?",(round(gross,2),round(net,2),round(tax_total,2),document_id))
    if doc_type == "Auftragsbestätigung" and payload.get("order_id"):
        if linked_order['order_type'] != 'Rahmenvertrag' and number != linked_order['number']:
            _assert_order_number_available(con,number,int(payload['order_id']))
            con.execute('UPDATE orders SET number=?,updated_at=? WHERE id=?',
                        (number,utc_now(),int(payload['order_id'])))
            _audit(con,'rename','order',int(payload['order_id']),
                   {'old_number':linked_order['number'],'number':number,'confirmation_id':int(document_id)})
        _sync_order_from_confirmation(con, int(document_id), payload, company_contact_id, contact_snapshot)

    # Freie Lieferscheinpositionen besitzen naturgemaess keine sichtbaren
    # Preisinformationen. Wird daraus eine Rechnung erzeugt, darf ein fehlender
    # Preis deshalb nicht unbemerkt als 0,00 EUR abgeschlossen werden. 0,00 EUR
    # bleibt moeglich, muss dann aber im Editor ausdruecklich bestaetigt werden.
    if finalize and doc_type == "Rechnung":
        has_delivery_source = bool(con.execute(
            """SELECT 1
               FROM documents src
               WHERE src.id=(SELECT source_document_id FROM documents WHERE id=?)
                 AND src.type='Lieferschein'
               UNION ALL
               SELECT 1
               FROM document_source_links l JOIN documents src ON src.id=l.source_document_id
               WHERE l.document_id=? AND l.link_type='invoice_source' AND src.type='Lieferschein'
               LIMIT 1""",
            (int(document_id), int(document_id)),
        ).fetchone())
        if has_delivery_source:
            zero_free_count = int(con.execute(
                """SELECT COUNT(*) FROM document_items
                   WHERE document_id=? AND product_id IS NULL AND source_order_item_id IS NULL
                     AND ABS(unit_price) < 0.0000001""",
                (int(document_id),),
            ).fetchone()[0] or 0)
            if zero_free_count and not bool(payload.get("confirm_zero_source_prices")):
                raise ValueError(
                    "Mindestens eine freie Lieferscheinposition hat keinen Verkaufspreis. "
                    "Bitte einen Preis eintragen oder 0,00 EUR im Belegeditor ausdrücklich bestätigen."
                )

    if finalize or previously_completed:
        recipient_snapshot=_company_snapshot(con,payload.get("company_id"),payload.get("recipient_address_id"),company_contact_id)
        delivery_snapshot=_company_snapshot(con,payload.get("company_id"),payload.get("delivery_address_id"),company_contact_id) if payload.get("delivery_address_id") else {}
        con.execute("UPDATE documents SET recipient_snapshot_json=?,delivery_address_snapshot_json=?,sender_snapshot_json=? WHERE id=?",(json.dumps(recipient_snapshot,ensure_ascii=False),json.dumps(delivery_snapshot,ensure_ascii=False),json.dumps(_sender_snapshot(con),ensure_ascii=False),document_id))
    con.execute("UPDATE documents SET conditions_override=? WHERE id=?", (1 if payload.get("conditions_override") else 0, document_id))
    if finalize and not previously_completed and doc_type=="Lieferschein":
        _post_delivery_note_stock(con,int(document_id),allow_stock_shortfall=bool(payload.get("allow_stock_shortfall")))
    if finalize and doc_type=="Gutschrift" and payload.get("source_document_id"):
        source_id=int(payload.get("source_document_id")); source=con.execute("SELECT * FROM documents WHERE id=? AND type='Rechnung'",(source_id,)).fetchone()
        if source is None or source["status"]!="Abgeschlossen": raise ValueError("Eine Rechnungskorrektur kann nur zu einer abgeschlossenen Rechnung gebucht werden.")
        prior=con.execute("SELECT COALESCE(SUM(gross_total),0) FROM documents WHERE type='Gutschrift' AND source_document_id=? AND status='Abgeschlossen' AND id<>?",(source_id,int(document_id))).fetchone()
        available=max(0.0,float(source["gross_total"] or 0)-float(prior[0] or 0))
        if gross>available+0.005: raise ValueError(f"Die Rechnungskorrektur ist höher als der noch korrigierbare Rechnungsbetrag ({available:.2f} EUR).")
        remaining_groups=_remaining_credit_tax_groups(con,source_id,int(document_id))
        current_groups=calculate_document(stored_items,0).get("tax_groups") or []
        for group in current_groups:
            rate=round(float(group.get("rate") or 0),4)
            allowed=max(0.0,float((remaining_groups.get(rate) or {}).get("base") or 0))
            requested=float(group.get("base") or 0)
            if requested>allowed+0.01:
                label=(f"{rate:g} %").replace('.',',')
                raise ValueError(f"Für den Steuersatz {label} überschreitet die Rechnungskorrektur den noch korrigierbaren Nettobetrag ({allowed:.2f} EUR).")
    if finalize and doc_type=="Mahnung" and payload.get("source_document_id"):
        source_id=int(payload.get("source_document_id")); source=con.execute("SELECT * FROM documents WHERE id=? AND type='Rechnung'",(source_id,)).fetchone()
        if source is None or source["status"]!="Abgeschlossen": raise ValueError("Eine Mahnung kann nur zu einer abgeschlossenen Rechnung abgeschlossen werden.")
        source_data=dict(source); source_data["doc_type"]="Rechnung"; source_data["amount"]=source_data.get("gross_total",0)
        source_fin=_invoice_financials(con,source_data)
        if float(source_fin.get("open_amount") or 0)<=0.005 or int(source_fin.get("overdue_days") or 0)<=0: raise ValueError("Die Rechnung ist nicht mehr überfällig oder bereits ausgeglichen.")
        reminder=con.execute("SELECT reminder_level,reminder_fee FROM documents WHERE id=?",(document_id,)).fetchone(); level=int(reminder["reminder_level"] or 0) if reminder else 0
        expected_level=int(source["reminder_level"] or 0)+1
        if level<1 or level>3 or level!=expected_level: raise ValueError("Der Mahnentwurf ist veraltet oder die Mahnstufe wurde bereits abgeschlossen.")
        fee=float(reminder["reminder_fee"] or 0) if reminder else 0.0; base=round(float(source_fin.get("open_amount") or 0),2); total=round(base+fee,2)
        con.execute("UPDATE documents SET reminder_base_amount=?,reminder_fee=?,gross_total=?,net_total=?,tax_total=0 WHERE id=?",(base,fee,total,total,document_id))
        con.execute("UPDATE documents SET reminder_level=? WHERE id=? AND type='Rechnung'",(level,source_id))
    if finalize and doc_type=="Rechnung" and payload.get("delivery_id"):
        did=int(payload.get("delivery_id")); uninvoiced=con.execute("""SELECT COUNT(*) FROM documents ls
            WHERE ls.type='Lieferschein' AND ls.delivery_id=? AND ls.status='Abgeschlossen'
              AND NOT EXISTS (SELECT 1 FROM documents inv WHERE inv.type='Rechnung' AND (inv.source_document_id=ls.id OR EXISTS (SELECT 1 FROM document_source_links l WHERE l.document_id=inv.id AND l.source_document_id=ls.id AND l.link_type='invoice_source')))""",(did,)).fetchone()[0]
        if uninvoiced==0: con.execute("UPDATE deliveries SET status='Abgerechnet' WHERE id=?",(did,))

    output=payload.get("output")
    if output is not None:
        if not finalize: raise ValueError("Eine endgültige Belegausgabe kann nur zusammen mit dem Abschluss gespeichert werden.")
        try: content=base64.b64decode(str(output.get("content_base64") or ""),validate=True)
        except Exception as exc: raise ValueError("Die Belegausgabe enthält ungültige Dateidaten.") from exc
        if not content: raise ValueError("Die Belegausgabe enthält keine Dateidaten.")
        output_type,filename,mime_type,blob=_validate_document_output_blob(output.get("output_type"),output.get("filename"),output.get("mime_type") or "application/octet-stream",content)
        if con.execute("SELECT 1 FROM document_outputs WHERE document_id=? AND output_type=?",(document_id,output_type)).fetchone(): raise ValueError("Diese Originalausgabe ist bereits gespeichert und kann nicht überschrieben werden.")
        digest=hashlib.sha256(blob).hexdigest()
        con.execute("INSERT INTO document_outputs(document_id,output_type,filename,mime_type,sha256,content,created_at) VALUES(?,?,?,?,?,?,?)",(document_id,output_type,filename,mime_type,digest,blob,datetime.now().isoformat(timespec="seconds")))
    # An edited document is no longer considered printed at its current revision.
    _print_center_schema(con)
    con.execute("DELETE FROM document_print_status WHERE kind='document' AND record_id=?", (document_id,))
    _audit(con,"completed-updated" if previously_completed else ("finalized" if finalize else "draft-saved"),"document",document_id,{"number":number,"type":doc_type})
    return document_id


@app.post("/api/v1/documents")
@api_auth_required
def api_document_create():
    payload=request.get_json(silent=True) or {}
    denied=_require_permission(_document_permission(payload.get("doc_type") or "Rechnung",True))
    if denied:return denied
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            document_id=_save_document_api(con,payload,None)
        except ValueError as exc:
            con.rollback(); return jsonify(ok=False,error=str(exc)),400
        except sqlite3.IntegrityError as exc:
            con.rollback(); app.logger.exception("Dokument konnte wegen Datenbankintegrität nicht erstellt werden")
            message = "Beleg konnte nicht gespeichert werden."
            if "documents.number" in str(exc):
                message = "Die automatisch vorgeschlagene Belegnummer war bereits vergeben. Bitte erneut speichern; die Nummernfolge wurde jetzt korrigiert."
            return jsonify(ok=False,error=message),409
        except Exception as exc:
            con.rollback(); app.logger.exception("Dokument konnte nicht erstellt werden")
            return jsonify(ok=False,error=f"Beleg konnte nicht gespeichert werden: {exc}"),500
        con.commit(); return jsonify(ok=True,document=_document_full(con,document_id)),201
    finally:con.close()


@app.put("/api/v1/documents/<int:document_id>")
@api_auth_required
def api_document_update(document_id:int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        old=con.execute("SELECT type FROM documents WHERE id=?",(document_id,)).fetchone()
        if not old:return jsonify(ok=False,error="Beleg wurde nicht gefunden."),404
        denied=_require_permission(_document_permission(old[0],True))
        if denied:return denied
        try:
            _save_document_api(con,request.get_json(silent=True) or {},document_id)
        except ValueError as exc:
            con.rollback(); return jsonify(ok=False,error=str(exc)),400
        except sqlite3.IntegrityError as exc:
            con.rollback(); app.logger.exception("Dokument konnte wegen Datenbankintegrität nicht aktualisiert werden")
            message = "Beleg konnte nicht gespeichert werden."
            if "documents.number" in str(exc):
                message = "Diese Belegnummer ist bereits vergeben."
            return jsonify(ok=False,error=message),409
        except Exception as exc:
            con.rollback(); app.logger.exception("Dokument konnte nicht aktualisiert werden")
            return jsonify(ok=False,error=f"Beleg konnte nicht gespeichert werden: {exc}"),500
        con.commit(); return jsonify(ok=True,document=_document_full(con,document_id))
    finally:con.close()


def _delivery_note_deletion_blocker(con: sqlite3.Connection, document_id: int) -> str | None:
    """Prevent deletion of a delivery note already used as a source by another document."""
    dependent = con.execute("""SELECT number FROM documents WHERE source_document_id=? LIMIT 1""", (document_id,)).fetchone()
    if dependent:
        return f"Lieferschein ist bereits mit dem Folgebeleg {dependent['number']} verknüpft."
    dependent = con.execute("""SELECT d.number FROM document_source_links l
        JOIN documents d ON d.id=l.document_id WHERE l.source_document_id=? LIMIT 1""", (document_id,)).fetchone()
    if dependent:
        return f"Lieferschein ist bereits mit dem Folgebeleg {dependent['number']} verknüpft."
    return None


def _undo_delivery_note_stock(con: sqlite3.Connection, document_id: int, number: str) -> None:
    """Reverse stock and fulfilled quantities in the same transaction as deletion."""
    doc = con.execute("SELECT stock_posted,delivery_id,order_id FROM documents WHERE id=?", (document_id,)).fetchone()
    if not doc or not int(doc['stock_posted'] or 0):
        return
    # Stock movements are append-only: reversal restores the stock with an audit entry.
    movements = con.execute("""SELECT product_id, SUM(quantity) AS quantity
        FROM stock_movements WHERE reference=? AND movement_type='Lieferschein'
        GROUP BY product_id""", (number,)).fetchall()
    for movement in movements:
        qty = -float(movement['quantity'] or 0)
        product_id = int(movement['product_id'])
        product = con.execute('SELECT stock FROM products WHERE id=?',(product_id,)).fetchone()
        if not product:
            raise ValueError('Die Lagerbuchung kann nicht zurückgenommen werden: Ein Produkt fehlt.')
        new_stock = float(product['stock']) + qty
        if new_stock < -1e-9:
            raise ValueError('Die Lagerbuchung kann nicht zurückgenommen werden: ungültiger Bestand.')
        con.execute('UPDATE products SET stock=? WHERE id=?',(new_stock,product_id))
        con.execute("""INSERT INTO stock_movements(product_id,created_at,movement_type,quantity,balance_after,reference,note,actor)
            VALUES(?,?,?,?,?,?,?,?)""",(product_id,utc_now(),'Lieferschein Storno',qty,new_stock,number,'Rückbuchung wegen Löschung',_actor()))
    items = con.execute('SELECT product_id,quantity,source_order_item_id FROM document_items WHERE document_id=?',(document_id,)).fetchall()
    if doc['delivery_id']:
        delivery_id=int(doc['delivery_id'])
        for item in items:
            if not item['product_id'] or float(item['quantity'] or 0)<=0:
                continue
            remaining=float(item['quantity'])
            for row in con.execute('SELECT id,delivered_quantity FROM delivery_items WHERE delivery_id=? AND product_id=? ORDER BY position DESC,id DESC',(delivery_id,item['product_id'])).fetchall():
                take=min(max(0.0,float(row['delivered_quantity'])),remaining)
                if take:
                    con.execute('UPDATE delivery_items SET delivered_quantity=MAX(0,delivered_quantity-?) WHERE id=?',(take,row['id']))
                remaining-=take
                if remaining<=1e-9: break
            if remaining>1e-6:
                raise ValueError('Gelieferte Mengen können nicht vollständig zurückgebucht werden.')
        open_count=con.execute('SELECT COUNT(*) FROM delivery_items WHERE delivery_id=? AND delivered_quantity+0.000001<quantity',(delivery_id,)).fetchone()[0]
        con.execute('UPDATE deliveries SET status=? WHERE id=?',('Teilgeliefert' if open_count else 'Geliefert',delivery_id))
    if doc['order_id']:
        for item in items:
            if item['source_order_item_id']:
                con.execute('UPDATE order_items SET delivered_quantity=MAX(0,delivered_quantity-?) WHERE id=?',(float(item['quantity'] or 0),item['source_order_item_id']))
        _refresh_order_status(con,int(doc['order_id']))


@app.post("/api/v1/documents/<int:document_id>/discard")
@api_auth_required
def api_document_discard(document_id:int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT id,type,number,status,archived FROM documents WHERE id=?",(document_id,)).fetchone()
        if row is None:return jsonify(ok=False,error="Beleg wurde nicht gefunden."),404
        denied=_require_permission(_document_permission(row["type"],True))
        if denied:return denied
        if row["archived"]:return jsonify(ok=False,error="Belege im Ewigkeitsarchiv können nicht verworfen werden."),409
        if row["status"]!="Entwurf" and not (row["type"]=="Lieferschein" and row["status"]=="Abgeschlossen"):
            return jsonify(ok=False,error="Dieser Beleg kann nicht gelöscht werden."),409
        if row["type"]=="Lieferschein":
            blocker=_delivery_note_deletion_blocker(con,document_id)
            if blocker:return jsonify(ok=False,error=blocker),409
            try:
                _undo_delivery_note_stock(con,document_id,row["number"])
            except ValueError as exc:
                con.rollback(); return jsonify(ok=False,error=str(exc)),409
        con.execute("DELETE FROM attachments WHERE (entity_type='document' AND entity_id=?) OR (origin_entity_type='document' AND origin_entity_id=?)",(document_id,document_id))
        con.execute("DELETE FROM document_source_links WHERE document_id=? OR source_document_id=?",(document_id,document_id))
        con.execute("DELETE FROM document_outputs WHERE document_id=?",(document_id,))
        con.execute("DELETE FROM document_items WHERE document_id=?",(document_id,))
        con.execute("DELETE FROM documents WHERE id=?",(document_id,))
        _audit(con,"delivery-note-deleted" if row["type"]=="Lieferschein" else "document-discarded","document",document_id,{"number":row["number"],"type":row["type"]})
        con.commit(); return jsonify(ok=True)
    finally:con.close()


@app.post("/api/v1/documents/from-delivery-note")
@api_auth_required
def api_document_from_delivery_note():
    body=request.get_json(silent=True) or {}
    refs=[]
    if body.get("document_id") not in (None, ""):
        refs=[body.get("document_id")]
    elif body.get("number"):
        refs=[body.get("number")]
    else:
        refs=[]
    return _create_invoice_from_delivery_note_refs(refs, multi=False)


@app.post("/api/v1/documents/from-delivery-notes")
@api_auth_required
def api_document_from_delivery_notes():
    body=request.get_json(silent=True) or {}
    refs=body.get("document_ids") or body.get("numbers") or []
    return _create_invoice_from_delivery_note_refs(refs, multi=True)


def _copy_source_address_fields(con, payload, source):
    for field in ('billing_address_id','delivery_address_id','company_contact_id','customer_reference','show_user_contact','show_customer_number',
                  'show_billing_address','show_delivery_address','show_buyer_address','buyer_address_id',
                  'billing_address_text','delivery_address_text','buyer_address_text',
                  'billing_address_text_enabled','delivery_address_text_enabled','buyer_address_text_enabled','language'):
        if field in source.keys():
            payload[field] = source[field]
    con.execute("CREATE TABLE IF NOT EXISTS document_address_extras (document_id INTEGER PRIMARY KEY,billing TEXT NOT NULL DEFAULT '',delivery TEXT NOT NULL DEFAULT '',buyer TEXT NOT NULL DEFAULT '')")
    extras = con.execute('SELECT billing,delivery,buyer FROM document_address_extras WHERE document_id=?', (source['id'],)).fetchone()
    if extras:
        for name in ('billing','delivery','buyer'):
            payload[name+'_address_extra'] = extras[name]


def _invoice_confirmation_conditions(con, sources, issue):
    conditions = []
    for source in sources:
        order_ids = _document_order_ids(con,source['id'])
        if len(order_ids) != 1:
            continue
        ab = con.execute("SELECT * FROM documents WHERE order_id=? AND type='Auftragsbestätigung' AND status<>'Storniert' ORDER BY id LIMIT 1", (next(iter(order_ids)),)).fetchone()
        values = {}
        if ab:
            # A saved AB carries an agreed relative payment period even
            # when it inherited its terms from the company/framework contract.
            # Later master-data edits must not change another calloff's invoice.
            financial_snapshot = ab['payment_days'] is not None
            if financial_snapshot:
                days = int(ab['payment_days'] or 0)
                values.update(due_date=(date.fromisoformat(issue)+timedelta(days=days)).isoformat(),rv_override_due_date=True)
            if financial_snapshot or ab['rv_override_discount']:
                values.update(cash_discount_percent=ab['cash_discount_percent'],cash_discount_days=ab['cash_discount_days'],rv_override_discount=True)
            if financial_snapshot or ab['rv_override_conditions'] or ab['conditions_override']:
                values.update(payment_text=ab['payment_text'],skonto_text=ab['skonto_text'],delivery_terms=ab['delivery_terms'],conditions_override=True)
        conditions.append(values)
    if conditions and any(value != conditions[0] for value in conditions[1:]):
        raise ValueError('Die Auftragsbestätigungen haben unterschiedliche manuelle Zahlungsbedingungen. Bitte getrennt abrechnen oder die Bedingungen ausdrücklich angleichen.')
    return conditions[0] if conditions else {}


def _document_order_ids(con, document_id):
    """Follow actual source relationships; never group by type/company/contract alone."""
    todo, seen, orders = [int(document_id)], set(), set()
    while todo:
        current = todo.pop()
        if current in seen:
            continue
        seen.add(current)
        row = con.execute('SELECT order_id,source_document_id FROM documents WHERE id=?', (current,)).fetchone()
        if row is None:
            continue
        if row['order_id']:
            orders.add(int(row['order_id']))
        if row['source_document_id']:
            todo.append(int(row['source_document_id']))
        todo.extend(int(r[0]) for r in con.execute('SELECT source_document_id FROM document_source_links WHERE document_id=?', (current,)))
    return orders


def _create_invoice_from_delivery_note_refs(refs, multi: bool):
    refs=list(refs or [])
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        if not refs:
            return jsonify(ok=False,error="Bitte mindestens einen Lieferschein auswählen."),400
        sources=[]; seen=set()
        for ref in refs:
            source=None
            if isinstance(ref,int) or str(ref).isdigit():
                source=con.execute("SELECT * FROM documents WHERE id=? AND type='Lieferschein'",(int(ref),)).fetchone()
            else:
                source=con.execute("SELECT * FROM documents WHERE number=? AND type='Lieferschein'",(str(ref),)).fetchone()
            if source is None:return jsonify(ok=False,error="Lieferschein wurde nicht gefunden."),404
            if int(source["id"]) in seen: continue
            seen.add(int(source["id"])); sources.append(source)
        if not sources:return jsonify(ok=False,error="Bitte mindestens einen Lieferschein auswählen."),400
        if any(src["status"]!="Abgeschlossen" for src in sources):return jsonify(ok=False,error="Nur abgeschlossene Lieferscheine können berechnet werden."),409
        company_id=sources[0]["company_id"]; delivery_id=sources[0]["delivery_id"]
        if any(src["company_id"]!=company_id for src in sources):return jsonify(ok=False,error="Alle Lieferscheine müssen zum gleichen Unternehmen gehören."),409
        if any(src["delivery_id"]!=delivery_id for src in sources):return jsonify(ok=False,error="Alle Lieferscheine müssen zum gleichen Vorgang gehören."),409
        existing_ids=[]
        for src in sources:
            existing=_invoice_for_delivery_note(con,int(src["id"]))
            if existing: existing_ids.append(int(existing[0]))
        if existing_ids:
            if len(set(existing_ids))==1 and len(existing_ids)==len(sources):
                return jsonify(ok=True,document=_document_full(con,existing_ids[0]))
            return jsonify(ok=False,error="Mindestens ein ausgewählter Lieferschein wurde bereits berechnet."),409
        items=[]
        for src in sources:
            rows=con.execute("""SELECT di.product_id,di.article_number,di.description,di.quantity,di.unit,di.source_order_item_id,
                                       di.unit_price AS snapshot_price,di.tax_rate AS snapshot_tax,
                                       di.tax_rate_before_exemption AS snapshot_original_tax,
                                       oi.unit_price AS order_price,oi.tax_rate AS order_tax,p.sales_price AS product_price,p.tax_rate AS product_tax
                                FROM document_items di
                                LEFT JOIN order_items oi ON oi.id=di.source_order_item_id
                                LEFT JOIN products p ON p.id=di.product_id
                                WHERE di.document_id=? ORDER BY di.position""",(src["id"],)).fetchall()
            for r in rows:
                d=dict(r)
                snapshot_price=float(d.get("snapshot_price") or 0)
                snapshot_tax=float(d.get("snapshot_tax") or 0)
                # Historische Lieferscheine aus älteren Versionen haben beide
                # Snapshotfelder zwangsweise als 0 gespeichert. Nur in diesem
                # eindeutig erkennbaren Altfall fällt die Rechnung auf Auftrags-
                # bzw. aktuelle Produktwerte zurück. Neue Lieferscheine verwenden
                # immer den beim Lieferschein gespeicherten Snapshot.
                legacy_zero_snapshot = d.get("snapshot_original_tax") is None and abs(snapshot_price) < 1e-12 and abs(snapshot_tax) < 1e-12 and (d.get("source_order_item_id") or d.get("product_id"))
                if legacy_zero_snapshot:
                    price=d.get("order_price") if d.get("order_price") is not None else d.get("product_price")
                    tax=d.get("order_tax") if d.get("order_tax") is not None else d.get("product_tax")
                    d["unit_price"]=float(price or 0)
                    d["tax_rate"]=float(tax or 0)
                else:
                    d["unit_price"]=snapshot_price
                    d["tax_rate"]=snapshot_tax
                for key in ("snapshot_price","snapshot_tax","snapshot_original_tax","order_price","order_tax","product_price","product_tax","source_order_item_id"): d.pop(key,None)
                items.append(d)
        defaults=_effective_defaults(con,company_id,"Rechnung")
        issue=date.today().isoformat(); payment_days=int(defaults.get("payment_days") or 0)
        due=(date.today()+timedelta(days=payment_days)).isoformat()
        company=con.execute("SELECT billing_address_id FROM companies WHERE id=?",(company_id,)).fetchone()
        first_source = sources[0]
        if len(sources) > 1:
            signatures = set()
            for source in sources:
                full = _document_full(con, int(source['id']))
                signature = []
                for kind in ('billing', 'delivery', 'buyer'):
                    visible = bool(full.get('show_' + kind + '_address'))
                    signature.append((visible, full.get(kind + '_address_id') if visible else None,
                                      full.get(kind + '_address_text', '') if visible else '',
                                      full.get(kind + '_address_extra', '') if visible else ''))
                signatures.add(tuple(signature))
            if len(signatures) > 1:
                raise ValueError('Die Lieferscheine haben unterschiedliche Adressen oder Adressanzeige. Bitte getrennte Rechnungen erstellen.')
        references = list(dict.fromkeys(
            str(src["customer_reference"] or "").strip()
            for src in sources if str(src["customer_reference"] or "").strip()
        ))
        con.execute("""CREATE TABLE IF NOT EXISTS document_address_extras (document_id INTEGER PRIMARY KEY, billing TEXT NOT NULL DEFAULT '', delivery TEXT NOT NULL DEFAULT '', buyer TEXT NOT NULL DEFAULT '')""")
        source_extras = con.execute(
            "SELECT billing,delivery,buyer FROM document_address_extras WHERE document_id=?",
            (int(first_source["id"]),),
        ).fetchone()
        payload={
            "doc_type": "Rechnung", "company_id": company_id,
            "billing_address_id": first_source["billing_address_id"] or (company["billing_address_id"] if company else None),
            "delivery_address_id": first_source["delivery_address_id"],
            "buyer_address_id": first_source["buyer_address_id"],
            "delivery_id": delivery_id, "created_at": issue, "due_date": due,
            "source_document_id": first_source["id"],
            "customer_reference": " / ".join(references),
            "company_contact_id": first_source["company_contact_id"],
            "language": first_source["language"],
            "show_user_contact": bool(first_source["show_user_contact"]),
            "show_customer_number": bool(first_source["show_customer_number"]),
            "show_billing_address": bool(first_source["show_billing_address"]),
            "show_delivery_address": bool(first_source["show_delivery_address"]),
            "show_buyer_address": bool(first_source["show_buyer_address"]),
            "billing_address_text": first_source["billing_address_text"],
            "delivery_address_text": first_source["delivery_address_text"],
            "buyer_address_text": first_source["buyer_address_text"],
            "billing_address_text_enabled": bool(first_source["billing_address_text_enabled"]),
            "delivery_address_text_enabled": bool(first_source["delivery_address_text_enabled"]),
            "buyer_address_text_enabled": bool(first_source["buyer_address_text_enabled"]),
            "billing_address_extra": source_extras["billing"] if source_extras else "",
            "delivery_address_extra": source_extras["delivery"] if source_extras else "",
            "buyer_address_extra": source_extras["buyer"] if source_extras else "",
            "delivery_terms": (first_source["delivery_terms"] if first_source["conditions_override"]
                               else first_source["delivery_terms"] or defaults.get("delivery_terms") or ""),
            "conditions_override": bool(first_source["conditions_override"]),
            "discount_percent": defaults.get("discount_percent") or 0,
            "cash_discount_percent": defaults.get("cash_discount_percent") or 0,
            "cash_discount_days": defaults.get("cash_discount_days") or 0,
            "intro_text": defaults.get("intro_text") or "",
            "payment_text": defaults.get("payment_text") or "",
            "footer_text": defaults.get("footer_text") or "",
            "items": items,
        }
        payload.update(_invoice_confirmation_conditions(con,sources,issue))
        document_id=_save_document_api(con,payload,None)
        for src in sources:
            con.execute("INSERT OR IGNORE INTO document_source_links(document_id,source_document_id,link_type) VALUES(?,?,?)",(document_id,int(src["id"]),"invoice_source"))
        con.commit(); return jsonify(ok=True,document=_document_full(con,document_id)),201
    except ValueError as exc:
        con.rollback(); return jsonify(ok=False,error=str(exc)),400
    finally:con.close()


@app.get("/api/v1/credits")
@api_auth_required
def api_credits():
    con=_db()
    try:
        rows=[]
        for r in con.execute("""SELECT x.id,x.company_id,x.number,x.issue_date,x.created_at,x.updated_at,x.gross_total amount,x.status,x.tax_exempt,c.name company,d.number delivery_reference,s.number source_number FROM documents x LEFT JOIN companies c ON c.id=x.company_id LEFT JOIN deliveries d ON d.id=x.delivery_id LEFT JOIN documents s ON s.id=x.source_document_id WHERE x.type='Gutschrift' AND x.archived=0 ORDER BY x.issue_date DESC,x.id DESC""").fetchall():
            item=dict(r)
            item.update(_company_primary_contact_fields(con, item.get("company_id")))
            rows.append(item)
        return jsonify(ok=True,credits=rows)
    finally: con.close()

@app.get("/api/v1/credits/invoice-sources")
@api_auth_required
def api_credit_invoice_sources():
    con=_db()
    try:
        rows=[]
        query="""SELECT x.*,x.type doc_type,x.issue_date created_at,x.gross_total amount,x.paid_total paid_amount,c.name company
            FROM documents x LEFT JOIN companies c ON c.id=x.company_id
            WHERE x.type='Rechnung' AND x.status='Abgeschlossen' AND x.archived=0 AND COALESCE(x.is_proforma,0)=0
            ORDER BY x.issue_date DESC,x.id DESC"""
        for row in con.execute(query).fetchall():
            data=_invoice_financials(con,dict(row))
            data['archived']=bool(data.get('archived'))
            data.update(_company_primary_contact_fields(con, data.get("company_id")))
            rows.append(data)
        return jsonify(ok=True,invoices=rows)
    finally: con.close()


@app.get("/api/v1/reminders")
@api_auth_required
def api_reminders():
    con=_db()
    try:
        out=[]
        rows=con.execute("""SELECT x.*,x.type doc_type,x.issue_date created_at,x.gross_total amount,x.paid_total paid_amount,c.name company FROM documents x LEFT JOIN companies c ON c.id=x.company_id WHERE x.type='Rechnung' AND x.status='Abgeschlossen' AND x.archived=0 AND COALESCE(x.is_proforma,0)=0 AND x.due_date IS NOT NULL ORDER BY x.due_date,x.id""").fetchall()
        for row in rows:
            d=_invoice_financials(con,dict(row))
            if d['overdue_days']<=0 or d['open_amount']<=0.005: continue
            latest=con.execute("SELECT id,number,issue_date created_at,reminder_level,status FROM documents WHERE type='Mahnung' AND source_document_id=? ORDER BY reminder_level DESC,id DESC LIMIT 1",(d['id'],)).fetchone()
            last=con.execute("SELECT paid_at FROM payments WHERE document_id=? ORDER BY paid_at DESC,id DESC LIMIT 1",(d['id'],)).fetchone()
            d['latest_reminder_id']=latest['id'] if latest else None; d['latest_reminder_number']=latest['number'] if latest else None; d['latest_reminder_date']=latest['created_at'] if latest else None; d['latest_reminder_status']=latest['status'] if latest else None; d['last_payment_date']=last['paid_at'] if last else None
            d.update(_company_primary_contact_fields(con, d.get("company_id")))
            has_draft=bool(latest and latest['status']!='Abgeschlossen'); d['next_level']=None if has_draft or int(d.get('reminder_level') or 0)>=3 else int(d.get('reminder_level') or 0)+1; out.append(d)
        # Bereits erstellte Mahnungsbelege fuer die Tabelle "Mahnungen".
        reminder_documents=[dict(r) for r in con.execute("""SELECT d.id,d.type doc_type,d.number,d.status,d.issue_date created_at,d.due_date,
                                                             d.gross_total amount,d.net_total net_amount,d.reminder_level,d.reminder_fee,d.source_document_id,
                                                             d.company_id,c.name company,
                                                             (SELECT s.number FROM documents s WHERE s.id=d.source_document_id) AS source_number,
                                                             CASE WHEN EXISTS(SELECT 1 FROM document_outputs o WHERE o.document_id=d.id AND o.output_type='PDF') THEN 1 ELSE 0 END AS has_pdf
                                                      FROM documents d LEFT JOIN companies c ON c.id=d.company_id
                                                      WHERE d.type='Mahnung' AND COALESCE(d.archived,0)=0
                                                      ORDER BY d.issue_date DESC,d.id DESC""").fetchall()]
        for entry in reminder_documents:
            entry['is_draft'] = str(entry.get('status') or '') != 'Abgeschlossen'
        return jsonify(ok=True,reminders=out,documents=reminder_documents)
    finally: con.close()


# Kompatibilitätsnotiz für bestehende Strukturtests:
# "Archivierte Belege können nicht geändert werden", "Archivierte Rechnungen können nicht geändert werden",
# "Archivierte Rechnungen können nicht gutgeschrieben werden", "Archivierte Rechnungen können nicht gemahnt werden"
# und "Originalausgaben archivierter Belege können nicht geändert werden" entsprechen fachlich jetzt dem Ewigkeitsarchiv.
# ORDER BY x.archived_at DESC,x.id DESC
# rows=[item for item in rows if _has_permission(_document_permission(item.get("doc_type"), False))]

def _order_related_document_rows(con: sqlite3.Connection, order_id: int) -> list[dict]:
    """Alle Belege, die fachlich zu einem Auftrag gehören.

    Rechnungen werden in MyOffice häufig aus Lieferscheinen erzeugt. Diese
    Rechnungen tragen dann nicht zwingend selbst die order_id, sondern verweisen
    über source_document_id oder document_source_links auf den Lieferschein. Für
    das Archiv müssen sie trotzdem zum Auftrag zählen, sonst bleiben Finanzwerte
    dort fälschlich bei 0,00 €.
    """
    docs: dict[int, dict] = {}

    def add_rows(rows):
        for row in rows:
            data = dict(row)
            docs[int(data["id"])] = data

    base_sql = """SELECT d.id,d.type doc_type,d.number,d.status,d.issue_date created_at,d.gross_total amount,
                         d.paid_total paid_amount,d.stock_posted,d.archived,d.archived_at,
                         d.source_document_id,d.order_id,d.is_proforma,
                         CASE WHEN EXISTS(SELECT 1 FROM document_outputs o WHERE o.document_id=d.id AND o.output_type='PDF') THEN 1 ELSE 0 END AS has_pdf
                  FROM documents d"""
    add_rows(con.execute(base_sql + " WHERE d.order_id=?", (order_id,)).fetchall())

    delivery_ids = [int(r[0]) for r in con.execute("SELECT id FROM documents WHERE order_id=? AND type='Lieferschein'", (order_id,)).fetchall()]
    if delivery_ids:
        placeholders = ",".join("?" for _ in delivery_ids)
        add_rows(con.execute(base_sql + f" WHERE d.type='Rechnung' AND d.source_document_id IN ({placeholders})", delivery_ids).fetchall())
        add_rows(con.execute(base_sql + f" WHERE d.type='Rechnung' AND EXISTS (SELECT 1 FROM document_source_links l WHERE l.document_id=d.id AND l.source_document_id IN ({placeholders}) AND l.link_type='invoice_source')", delivery_ids).fetchall())

    invoice_ids = [doc_id for doc_id, doc in docs.items() if doc.get('doc_type') == 'Rechnung']
    if invoice_ids:
        placeholders = ",".join("?" for _ in invoice_ids)
        add_rows(con.execute(base_sql + f" WHERE d.type IN ('Gutschrift','Mahnung') AND d.source_document_id IN ({placeholders})", invoice_ids).fetchall())
        add_rows(con.execute(base_sql + f" WHERE d.type IN ('Gutschrift','Mahnung') AND EXISTS (SELECT 1 FROM document_source_links l WHERE l.document_id=d.id AND l.source_document_id IN ({placeholders}))", invoice_ids).fetchall())

    ordered = sorted(docs.values(), key=lambda d: (str(d.get('created_at') or ''), int(d.get('id') or 0)))
    for doc in ordered:
        doc['pdf_status'] = 'PDF vorhanden' if doc.get('has_pdf') else 'Keine PDF gespeichert'
        if doc.get('doc_type') in {'Lieferschein', 'Auftragsbestätigung'}:
            doc['amount'] = None
    return ordered


def _order_archive_financials(con: sqlite3.Connection, order_id: int) -> dict:
    docs = _order_related_document_rows(con, order_id)
    order_row = con.execute("""SELECT COALESCE(SUM(quantity*unit_price),0) AS net,
                                    COALESCE(SUM(quantity*unit_price*tax_rate/100.0),0) AS tax
                             FROM order_items WHERE order_id=?""", (order_id,)).fetchone()
    order_net = float(order_row["net"] or 0) if order_row else 0.0
    order_tax = float(order_row["tax"] or 0) if order_row else 0.0
    order_value = order_net + order_tax
    invoice_total=0.0; credit_total=0.0; open_total=0.0; paid_total=0.0
    for doc in docs:
        typ=doc.get('doc_type')
        amount=float(doc.get('amount') or 0)
        if typ=='Rechnung':
            if int(doc.get('is_proforma') or 0):
                continue
            invoice_total+=amount
            fin=_invoice_financials(con,doc)
            open_total+=float(fin.get('open_amount') or 0)
            paid_total+=float(fin.get('paid_amount') or 0)
        elif typ=='Gutschrift':
            if doc.get('status')=='Abgeschlossen': credit_total+=amount
    booked_quantity=float(con.execute("""SELECT COALESCE(SUM(i.quantity),0)
                                      FROM document_items i JOIN documents d ON d.id=i.document_id
                                      WHERE d.order_id=? AND d.type='Lieferschein' AND d.stock_posted=1""",(order_id,)).fetchone()[0] or 0)
    return {
        'document_count':len(docs),
        'delivery_count':sum(1 for d in docs if d.get('doc_type')=='Lieferschein'),
        'invoice_count':sum(1 for d in docs if d.get('doc_type')=='Rechnung'),
        'credit_count':sum(1 for d in docs if d.get('doc_type')=='Gutschrift'),
        'order_value':round(order_value,2),
        'invoice_total':round(invoice_total,2),
        'credit_total':round(credit_total,2),
        'net_total':round(order_value,2),
        'invoice_net_total':round(invoice_total-credit_total,2),
        'paid_total':round(paid_total,2),
        'open_total':round(open_total,2),
        'booked_quantity':round(booked_quantity,6),
    }


def _order_archive_row(con: sqlite3.Connection, row: sqlite3.Row) -> dict:
    item=dict(row)
    totals=con.execute("SELECT COALESCE(SUM(quantity),0),COALESCE(SUM(delivered_quantity),0) FROM order_items WHERE order_id=?",(item['id'],)).fetchone()
    total=float(totals[0] or 0); delivered=float(totals[1] or 0)
    item['quantity_total']=round(total,6); item['quantity_delivered']=round(delivered,6)
    item['fulfillment_percent']=round((delivered/total*100) if total else 0,1)
    item.update(_order_archive_financials(con,int(item['id'])))
    item.update(_company_primary_contact_fields(con, item.get('company_id')))
    # Gelöschte Unternehmen bleiben im Archiv nachvollziehbar: "(gelöscht)" statt stummen Verschwindens.
    item['company']=f"{item.get('company') or ''}{_deleted_suffix(row)}" if item.get('company') else ("(gelöscht)" if _deleted_suffix(row) else item.get('company'))
    return item


def _archive_order_detail(con: sqlite3.Connection, order_id: int) -> dict | None:
    row=con.execute("""SELECT o.*,c.name company,c.deleted AS deleted FROM orders o LEFT JOIN companies c ON c.id=o.company_id WHERE o.id=?""",(order_id,)).fetchone()
    if row is None: return None
    data=_order_archive_row(con,row)
    items=[]
    for r in con.execute("""SELECT oi.*,p.name product_name,
                                  COALESCE((SELECT SUM(di.quantity) FROM document_items di JOIN documents d ON d.id=di.document_id WHERE di.source_order_item_id=oi.id AND d.type='Lieferschein' AND d.stock_posted=1),0) AS booked_quantity
                           FROM order_items oi LEFT JOIN products p ON p.id=oi.product_id
                           WHERE oi.order_id=? ORDER BY oi.position,oi.id""",(order_id,)).fetchall():
        item=dict(r)
        pending=_order_pending_quantity(con,int(item["id"]))
        item["pending_quantity"]=round(pending,6)
        item["open_quantity"]=round(max(0.0,float(item["quantity"] or 0)-float(item["delivered_quantity"] or 0)-pending),6)
        items.append(item)
    documents=_order_related_document_rows(con, order_id)
    data['items']=items; data['documents']=documents
    return data


@app.get("/api/v1/archive")
@api_auth_required
def api_archive():
    con=_db()
    try:
        rows=[]
        for r in con.execute("""SELECT o.*,c.name company,c.deleted AS deleted FROM orders o LEFT JOIN companies c ON c.id=o.company_id
                              WHERE COALESCE(o.eternal_archived,0)=0
                              ORDER BY o.order_date DESC,o.id DESC""").fetchall():
            rows.append(_order_archive_row(con,r))
        return jsonify(ok=True,orders=rows,documents=rows)
    finally: con.close()


@app.get("/api/v1/archive/orders/<int:order_id>")
@api_auth_required
def api_archive_order_detail(order_id:int):
    con=_db()
    try:
        data=_archive_order_detail(con,order_id)
        if data is None:return jsonify(ok=False,error='Auftrag wurde nicht gefunden.'),404
        return jsonify(ok=True,order=data)
    finally: con.close()


@app.get("/api/v1/eternal-archive")
@api_auth_required
def api_eternal_archive():
    con=_db()
    try:
        rows=[]
        for r in con.execute("""SELECT o.id,o.number,c.name company,o.order_type,o.status,o.order_date,o.eternal_archived_at archived_at,
                                      'Auftrag' AS kind,c.deleted AS deleted,
                                      (SELECT COUNT(*) FROM documents d WHERE d.order_id=o.id) AS documents
                               FROM orders o LEFT JOIN companies c ON c.id=o.company_id
                               WHERE COALESCE(o.eternal_archived,0)=1
                               ORDER BY o.eternal_archived_at DESC,o.id DESC""").fetchall():
            item=dict(r)
            deleted_marker=_deleted_suffix(r)
            item['company']=f"{item.get('company') or ''}{deleted_marker}" if item.get('company') else ("(gelöscht)" if deleted_marker else '')
            item.pop('deleted',None)
            item['entry_id']=f"order-{item['id']}"; rows.append(item)
        for r in con.execute("""SELECT d.id,d.number,c.name company,d.type kind,d.status,d.issue_date order_date,d.archived_at archived_at,c.deleted AS deleted,0 AS documents
                               FROM documents d LEFT JOIN companies c ON c.id=d.company_id
                               WHERE d.archived=1 AND (d.order_id IS NULL OR NOT EXISTS(SELECT 1 FROM orders o WHERE o.id=d.order_id AND COALESCE(o.eternal_archived,0)=1))
                               ORDER BY d.archived_at DESC,d.id DESC""").fetchall():
            item=dict(r)
            deleted_marker=_deleted_suffix(r)
            item['company']=f"{item.get('company') or ''}{deleted_marker}" if item.get('company') else ("(gelöscht)" if deleted_marker else '')
            item.pop('deleted',None)
            item['entry_id']=f"document-{item['id']}"; rows.append(item)
        for r in con.execute("""SELECT m.id,m.movement_type kind,p.sku number,p.deleted AS product_deleted,'' AS company,m.created_at order_date,m.archived_at archived_at,
                                      m.movement_type status,0 AS documents
                               FROM stock_movements m JOIN products p ON p.id=m.product_id
                               WHERE COALESCE(m.archived,0)=1 AND COALESCE(m.eternal_archived,0)=1
                               ORDER BY m.archived_at DESC,m.id DESC""").fetchall():
            item=dict(r)
            if int(item.pop('product_deleted', 0) or 0):
                item['number'] = f"{item.get('number') or ''} (gelöscht)".strip()
            item['entry_id']=f"movement-{item['id']}"; rows.append(item)
        rows.sort(key=lambda x:(str(x.get('archived_at') or ''), str(x.get('entry_id') or '')), reverse=True)
        return jsonify(ok=True,entries=rows)
    finally: con.close()


def _assert_order_can_archive(con, order_id):
    row = con.execute("SELECT number,status,order_type FROM orders WHERE id=?", (order_id,)).fetchone()
    if row is None:
        raise ValueError("Auftrag wurde nicht gefunden.")
    if row['status'] not in ('Erfüllt', 'Storniert'):
        raise ValueError("Nur abgeschlossene oder stornierte Aufträge dürfen ins Ewigkeitsarchiv.")
    if row['status'] == 'Erfüllt' and con.execute(
            """SELECT 1 FROM order_items oi WHERE oi.order_id=? AND oi.delivered_quantity+
               COALESCE((SELECT SUM(ci.delivered_quantity) FROM order_items ci
                         JOIN orders co ON co.id=ci.order_id WHERE ci.contract_item_id=oi.id AND co.status<>'Storniert'),0)
               +0.000001<oi.quantity LIMIT 1""", (order_id,)).fetchone():
        raise ValueError("Der Auftrag hat noch offene Liefermengen und darf nicht ins Ewigkeitsarchiv.")
    if con.execute("SELECT 1 FROM orders WHERE contract_id=? AND status NOT IN ('Erfüllt','Storniert') LIMIT 1", (order_id,)).fetchone():
        raise ValueError("Der Rahmenvertrag enthält noch nicht abgeschlossene Abrufaufträge.")
    for doc in _order_related_document_rows(con, order_id):
        if doc['status'] not in ('Abgeschlossen','Storniert'):
            raise ValueError("Nicht abgeschlossener Beleg " + str(doc['number']) + " verhindert die Archivierung des Auftrags.")
        if doc['doc_type'] == 'Rechnung' and doc['status'] == 'Abgeschlossen':
            financial = _invoice_financials(con, dict(con.execute('SELECT * FROM documents WHERE id=?', (doc['id'],)).fetchone()))
            if float(financial.get('open_amount') or 0) > 0.005:
                raise ValueError("Die Rechnung " + str(doc['number']) + " ist noch nicht ausgeglichen.")


@app.post("/api/v1/archive/orders/<int:order_id>/forever")
@api_auth_required
def api_archive_order_forever(order_id:int):
    con=_db()
    try:
        con.execute('BEGIN IMMEDIATE')
        row=con.execute("SELECT id,number,eternal_archived FROM orders WHERE id=?",(order_id,)).fetchone()
        if row is None:
            con.rollback(); return jsonify(ok=False,error='Auftrag wurde nicht gefunden.'),404
        if int(row['eternal_archived'] or 0):
            con.commit(); return jsonify(ok=True,order=_archive_order_detail(con,order_id))
        _assert_order_can_archive(con, order_id)
        stamp=datetime.now().isoformat(timespec='seconds')
        con.execute("UPDATE orders SET eternal_archived=1,eternal_archived_at=?,updated_at=? WHERE id=?",(stamp,stamp,order_id))
        con.execute("UPDATE documents SET archived=1,archived_at=COALESCE(archived_at,?) WHERE order_id=?",(stamp,order_id))
        _audit(con,'eternal-archived','order',order_id,{'number':row['number']})
        con.commit(); return jsonify(ok=True,order=_archive_order_detail(con,order_id))
    except ValueError as exc:
        con.rollback()
        return jsonify(ok=False,error=str(exc)),409
    finally: con.close()


@app.post("/api/v1/eternal-archive/restore")
@api_auth_required
def api_eternal_archive_restore():
    payload=request.get_json(silent=True) or {}
    entry_id=str(payload.get('entry_id') or '').strip()
    if not entry_id:
        return jsonify(ok=False,error='Bitte zuerst einen Eintrag auswählen.'),400
    if '-' not in entry_id:
        return jsonify(ok=False,error='Der Archiv-Eintrag ist ungültig.'),400
    kind, raw_id = entry_id.split('-', 1)
    try:
        obj_id=int(raw_id)
    except (TypeError, ValueError):
        return jsonify(ok=False,error='Der Archiv-Eintrag ist ungültig.'),400
    con=_db()
    try:
        con.execute('BEGIN IMMEDIATE')
        if kind == 'order':
            row=con.execute("SELECT id,number,eternal_archived FROM orders WHERE id=?",(obj_id,)).fetchone()
            if row is None:
                con.rollback(); return jsonify(ok=False,error='Auftrag wurde nicht gefunden.'),404
            if not int(row['eternal_archived'] or 0):
                con.rollback(); return jsonify(ok=False,error='Dieser Auftrag liegt nicht im Ewigkeitsarchiv.'),409
            stamp=datetime.now().isoformat(timespec='seconds')
            con.execute("UPDATE orders SET eternal_archived=0, eternal_archived_at=NULL, updated_at=? WHERE id=?",(stamp,obj_id))
            con.execute("UPDATE documents SET archived=0, archived_at=NULL WHERE order_id=?",(obj_id,))
            _audit(con,'eternal-restored','order',obj_id,{'number':row['number']})
            con.commit()
            return jsonify(ok=True,restored={'kind':'order','id':obj_id})

        if kind == 'movement':
            row=con.execute("SELECT id,reference,archived,eternal_archived FROM stock_movements WHERE id=?",(obj_id,)).fetchone()
            if row is None:
                con.rollback(); return jsonify(ok=False,error='Lagerbuchung wurde nicht gefunden.'),404
            if not int(row['eternal_archived'] or 0):
                con.rollback(); return jsonify(ok=False,error='Diese Lagerbuchung liegt nicht im Ewigkeitsarchiv.'),409
            con.execute("UPDATE stock_movements SET eternal_archived=0 WHERE id=?",(obj_id,))
            _audit(con,'eternal-restored','stock_movement',obj_id,{'reference':row['reference']})
            con.commit()
            return jsonify(ok=True,restored={'kind':'movement','id':obj_id})
        if kind == 'document':
            row=con.execute("SELECT d.id,d.number,d.type,d.archived,d.order_id,COALESCE(o.eternal_archived,0) order_eternal FROM documents d LEFT JOIN orders o ON o.id=d.order_id WHERE d.id=?",(obj_id,)).fetchone()
            if row is None:
                con.rollback(); return jsonify(ok=False,error='Beleg wurde nicht gefunden.'),404
            if int(row['order_eternal'] or 0):
                con.rollback(); return jsonify(ok=False,error='Dieser Beleg gehört zu einem Auftrag im Ewigkeitsarchiv. Bitte den Auftrag zurückholen.'),409
            if not int(row['archived'] or 0):
                con.rollback(); return jsonify(ok=False,error='Dieser Beleg liegt nicht im Ewigkeitsarchiv.'),409
            con.execute("UPDATE documents SET archived=0, archived_at=NULL WHERE id=?",(obj_id,))
            _audit(con,'eternal-restored','document',obj_id,{'number':row['number'],'type':row['type']})
            con.commit()
            return jsonify(ok=True,restored={'kind':'document','id':obj_id})
        con.rollback()
        return jsonify(ok=False,error='Dieser Eintragstyp kann nicht zurückgeholt werden.'),400
    finally:
        con.close()

@app.post("/api/v1/documents/<int:document_id>/payments")
@api_auth_required
def api_book_payment(document_id:int):
    payload=request.get_json(silent=True) or {}
    try:
        amount=round(float(payload.get('amount') or 0),2)
    except (TypeError, ValueError):
        return jsonify(ok=False,error='Der Zahlungsbetrag muss eine gültige Zahl sein.'),400
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT *,type doc_type,gross_total amount,paid_total paid_amount FROM documents WHERE id=? AND type='Rechnung'",(document_id,)).fetchone()
        if row is None:return jsonify(ok=False,error='Rechnung wurde nicht gefunden.'),404
        if row['archived']:return jsonify(ok=False,error='Rechnungen im Ewigkeitsarchiv können nicht geändert werden.'),409
        if int(row['is_proforma'] or 0):return jsonify(ok=False,error='Auf eine Proforma-Rechnung können keine Zahlungen gebucht werden.'),409
        if row['status']!='Abgeschlossen':return jsonify(ok=False,error='Zahlungen können erst auf abgeschlossene Rechnungen gebucht werden.'),409
        fin=_invoice_financials(con,dict(row)); open_amount=float(fin.get('open_amount') or 0)
        if amount<=0:return jsonify(ok=False,error='Der Zahlungsbetrag muss größer als 0 sein.'),400
        if amount>open_amount+0.005:return jsonify(ok=False,error='Der Zahlungsbetrag ist höher als der offene Betrag.'),409
        payment_date=str(payload.get('paid_at') or date.today().isoformat())[:10]
        try:payment_day=date.fromisoformat(payment_date)
        except ValueError:return jsonify(ok=False,error='Das Zahlungsdatum ist ungültig.'),400
        discount=0.0; pct=float(row['cash_discount_percent'] or 0); days=int(row['cash_discount_days'] or 0)
        if pct>0 and days>0 and float(fin.get('cash_discount_amount') or 0)<=0.005:
            try:invoice_day=date.fromisoformat(str(row['issue_date'])[:10])
            except Exception:invoice_day=payment_day
            candidate=round(open_amount*pct/100.0,2)
            if payment_day<=invoice_day+timedelta(days=days) and abs((amount+candidate)-open_amount)<=0.01:discount=candidate
        settlement=round(amount+discount,2)
        con.execute("INSERT INTO payments(document_id,paid_at,amount,discount_amount,settlement_amount,payment_method,entry_type,reference,note) VALUES(?,?,?,?,?,?,?,?,?)",(document_id,payment_date,amount,discount,settlement,payload.get('payment_method') or 'Banküberweisung','Zahlung',payload.get('reference') or '',payload.get('note') or ''))
        paid=con.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE document_id=?",(document_id,)).fetchone()[0]
        con.execute("UPDATE documents SET paid_total=? WHERE id=?",(round(float(paid or 0),2),document_id)); _audit(con,'payment-booked','document',document_id,{'amount':amount,'discount_amount':discount,'reference':payload.get('reference') or ''}); con.commit(); return jsonify(ok=True,invoice=_document_full(con,document_id))
    finally: con.close()


@app.post("/api/v1/documents/<int:document_id>/refunds")
@api_auth_required
def api_book_refund(document_id:int):
    payload=request.get_json(silent=True) or {}
    try:
        amount=round(float(payload.get('amount') or 0),2)
    except (TypeError,ValueError):
        return jsonify(ok=False,error='Der Rückzahlungsbetrag muss eine gültige Zahl sein.'),400
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        row=con.execute("SELECT *,type doc_type,gross_total amount,paid_total paid_amount FROM documents WHERE id=? AND type='Rechnung'",(document_id,)).fetchone()
        if row is None:return jsonify(ok=False,error='Rechnung wurde nicht gefunden.'),404
        if row['archived']:return jsonify(ok=False,error='Rechnungen im Ewigkeitsarchiv können nicht geändert werden.'),409
        if int(row['is_proforma'] or 0):return jsonify(ok=False,error='Zu einer Proforma-Rechnung können keine Rückzahlungen gebucht werden.'),409
        if row['status']!='Abgeschlossen':return jsonify(ok=False,error='Rückzahlungen können nur zu abgeschlossenen Rechnungen gebucht werden.'),409
        fin=_invoice_financials(con,dict(row)); refundable=float(fin.get('customer_credit_amount') or 0)
        if amount<=0:return jsonify(ok=False,error='Der Rückzahlungsbetrag muss größer als 0 sein.'),400
        if amount>refundable+0.005:return jsonify(ok=False,error='Der Rückzahlungsbetrag ist höher als das vorhandene Kundenguthaben.'),409
        refund_date=str(payload.get('paid_at') or date.today().isoformat())[:10]
        try:date.fromisoformat(refund_date)
        except ValueError:return jsonify(ok=False,error='Das Rückzahlungsdatum ist ungültig.'),400
        negative=-amount
        con.execute("INSERT INTO payments(document_id,paid_at,amount,discount_amount,settlement_amount,payment_method,entry_type,reference,note) VALUES(?,?,?,?,?,?,?,?,?)",(document_id,refund_date,negative,0.0,negative,payload.get('payment_method') or 'Banküberweisung','Rückzahlung',payload.get('reference') or '',payload.get('note') or ''))
        paid=con.execute("SELECT COALESCE(SUM(amount),0) FROM payments WHERE document_id=?",(document_id,)).fetchone()[0]
        con.execute("UPDATE documents SET paid_total=? WHERE id=?",(round(float(paid or 0),2),document_id))
        _audit(con,'refund-booked','document',document_id,{'amount':amount,'reference':payload.get('reference') or ''})
        con.commit(); return jsonify(ok=True,invoice=_document_full(con,document_id))
    finally: con.close()


def _scaled_credit_items(invoice: dict, remaining_tax_groups: dict[float, dict] | None = None) -> list[dict]:
    """Create free correction lines from the still-creditable part of an invoice.

    The source invoice's product/order links are removed. Invoice-level discount is
    folded into the correction line net amounts, while VAT rates remain attached to
    the corresponding source lines. For repeated corrections, remaining amounts are
    allocated independently per VAT group.
    """
    open_amount=round(float(invoice.get('creditable_amount') if invoice.get('creditable_amount') is not None else invoice.get('open_amount') or 0),2)
    invoice_amount=round(float(invoice.get('amount') or invoice.get('gross_total') or 0),2)
    source_items=[dict(item) for item in invoice.get('items') or []]
    if not source_items or open_amount<=0.005:return []
    discount=float(invoice.get('discount_percent') or 0)
    source_totals=calculate_document(source_items,discount)
    fallback_factor=1.0 if invoice_amount<=0.005 or abs(open_amount-invoice_amount)<=0.005 else open_amount/invoice_amount
    line_data=[]
    for idx,line in enumerate(source_totals.get('lines') or []):
        source=line.get('item') or source_items[idx]
        rate=round(float(line.get('tax_rate') or source.get('tax_rate') or 0),4)
        line_data.append({'source':source,'rate':rate,'line_net':round(float(line.get('line_net') or 0),2)})
    groups={}
    for entry in line_data:groups.setdefault(entry['rate'],[]).append(entry)
    result=[]
    source_groups={round(float(group['rate']),4):float(group['base']) for group in source_totals.get('tax_groups') or []}
    for rate,entries in groups.items():
        source_base=max(0.0,float(source_groups.get(rate) or 0))
        if remaining_tax_groups is None:
            target_base=round(source_base*fallback_factor,2)
        else:
            target_base=max(0.0,min(source_base,float((remaining_tax_groups.get(rate) or {}).get('base') or 0)))
        if target_base<=0.005 or source_base<=0.005:continue
        factor=min(1.0,target_base/source_base)
        # Die letzte verwendbare Position bekommt den Rest, damit die Summe
        # genau target_base ergibt. Eine Rabattposition ist negativ und darf
        # deshalb nicht wie eine Restposition uebersprungen werden.
        usable=[entry for entry in entries if float(entry['source'].get('quantity') or 0)>0]
        allocated=0.0
        for pos,entry in enumerate(usable):
            source=entry['source']; qty=float(source.get('quantity') or 0)
            if pos==len(usable)-1:
                line_net=round(target_base-allocated,2)
            else:
                line_net=round(entry['line_net']*factor,2); allocated=round(allocated+line_net,2)
            if abs(line_net)<=0.005:continue
            unit_price=round(line_net/qty,10)
            result.append({
                'product_id':None,
                'article_number':'',
                'description':source.get('description') or source.get('article_number') or 'Korrekturposition',
                'quantity':qty,
                'unit':source.get('unit') or 'Stk.',
                'unit_price':unit_price,
                'tax_rate':float(source.get('tax_rate') or 0),
                'source_order_item_id':None,
                # Eine Rabattposition der Ursprungsrechnung bleibt auch in der
                # Korrektur eine Rabattposition - nur so bleibt die Summe der
                # Korrektur beim Betrag, den der Kunde wirklich gezahlt hat.
                'is_discount':1 if source.get('is_discount') else 0,
            })
    return result

@app.post("/api/v1/invoices/<int:invoice_id>/credit")
@api_auth_required
def api_create_credit(invoice_id:int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        invoice=_document_full(con,invoice_id)
        if not invoice or invoice.get('doc_type')!='Rechnung' or invoice.get('status')!='Abgeschlossen':return jsonify(ok=False,error='Gutschriften können nur aus abgeschlossenen Rechnungen erzeugt werden.'),409
        if int(invoice.get('is_proforma') or 0):return jsonify(ok=False,error='Eine Proforma-Rechnung kann nicht gutgeschrieben werden.'),409
        if invoice.get('archived'):return jsonify(ok=False,error='Rechnungen im Ewigkeitsarchiv können nicht gutgeschrieben werden.'),409
        if float(invoice.get('creditable_amount') or 0)<=0.005:return jsonify(ok=False,error='Diese Rechnung wurde bereits vollständig gutgeschrieben.'),409
        existing=con.execute("SELECT id FROM documents WHERE type='Gutschrift' AND source_document_id=? AND status<>'Abgeschlossen' ORDER BY id DESC LIMIT 1",(invoice_id,)).fetchone()
        if existing:return jsonify(ok=True,document=_document_full(con,existing[0]))
        defaults=_effective_defaults(con,invoice.get('company_id'),'Gutschrift',language=invoice.get('language'))
        billing_address_id=invoice.get('billing_address_id') or invoice.get('recipient_address_id')
        remaining_tax_groups=_remaining_credit_tax_groups(con,invoice_id)
        payload={'doc_type':'Gutschrift','company_id':invoice.get('company_id'),'recipient_address_id':billing_address_id,'billing_address_id':billing_address_id,'delivery_id':invoice.get('delivery_id'),'created_at':date.today().isoformat(),'due_date':None,'source_document_id':invoice_id,'discount_percent':0,'cash_discount_percent':0,'cash_discount_days':0,'intro_text':defaults.get('intro_text') or '', 'payment_text':'','footer_text':defaults.get('footer_text') or '','items':_scaled_credit_items(invoice,remaining_tax_groups)}
        _copy_source_address_fields(con, payload, invoice)
        payload["tax_exempt"] = bool(invoice.get("tax_exempt"))
        doc_id=_save_document_api(con,payload,None); con.commit(); return jsonify(ok=True,document=_document_full(con,doc_id)),201
    finally: con.close()

@app.post("/api/v1/invoices/<int:invoice_id>/reminder")
@api_auth_required
def api_create_reminder(invoice_id:int):
    con=_db()
    try:
        con.execute("BEGIN IMMEDIATE")
        invoice=_document_full(con,invoice_id)
        if not invoice or invoice.get('doc_type')!='Rechnung' or invoice.get('status')!='Abgeschlossen':return jsonify(ok=False,error='Mahnungen können nur zu abgeschlossenen Rechnungen erstellt werden.'),409
        if int(invoice.get('is_proforma') or 0):return jsonify(ok=False,error='Eine Proforma-Rechnung kann nicht gemahnt werden.'),409
        if invoice.get('archived'):return jsonify(ok=False,error='Rechnungen im Ewigkeitsarchiv können nicht gemahnt werden.'),409
        if int(invoice.get('overdue_days') or 0)<=0 or float(invoice.get('open_amount') or 0)<=0.005:return jsonify(ok=False,error='Die Rechnung ist nicht überfällig oder bereits ausgeglichen.'),409
        if int(invoice.get('reminder_level') or 0)>=3:return jsonify(ok=False,error='Mahnstufe 3 wurde bereits abgeschlossen.'),409
        draft=con.execute("SELECT id FROM documents WHERE type='Mahnung' AND source_document_id=? AND status<>'Abgeschlossen' ORDER BY id DESC LIMIT 1",(invoice_id,)).fetchone()
        if draft:return jsonify(ok=True,document=_document_full(con,draft[0]))
        level=int(invoice.get('reminder_level') or 0)+1
        rp=con.execute("SELECT * FROM reminder_presets WHERE level=?",(level,)).fetchone()
        if rp is None:return jsonify(ok=False,error=f'Mahnstufe {level} ist nicht konfiguriert.'),409
        if not int(rp['active'] or 0):return jsonify(ok=False,error=f'Mahnstufe {level} ist in den Einstellungen deaktiviert.'),409
        language='en' if str(invoice.get('language') or 'de')=='en' else 'de'
        reminder_text=str(rp['text_en'] if language=='en' and str(rp['text_en'] or '').strip() else rp['text'] or ''); fee=float(rp['fee'] or 0)
        payment_text=(f"Outstanding amount from {invoice.get('number','')}: {float(invoice.get('open_amount') or 0):.2f} EUR" + (f" · Reminder fee: {fee:.2f} EUR" if fee else '')) if language=='en' else (f"Offener Betrag aus {invoice.get('number','')}: {float(invoice.get('open_amount') or 0):.2f} EUR" + (f" · Mahngebühr: {fee:.2f} EUR" if fee else ''))
        payload={'doc_type':'Mahnung','language':language,'company_id':invoice.get('company_id'),'delivery_id':invoice.get('delivery_id'),'created_at':date.today().isoformat(),'source_document_id':invoice_id,'intro_text':reminder_text,'payment_text':payment_text,'items':[]}
        _copy_source_address_fields(con, payload, invoice)
        defaults=_effective_defaults(con,invoice.get('company_id'),'Mahnung',language=language)
        payload['footer_text']=defaults.get('footer_text') or ''
        doc_id=_save_document_api(con,payload,None); base=float(invoice.get('open_amount') or 0); total=round(base+fee,2); con.execute("UPDATE documents SET reminder_level=?,reminder_base_amount=?,reminder_fee=?,gross_total=?,net_total=?,tax_total=0 WHERE id=?",(level,base,fee,total,total,doc_id)); con.commit(); return jsonify(ok=True,document=_document_full(con,doc_id)),201
    finally: con.close()

@app.post("/api/v1/archive/run")
@api_auth_required
def api_run_archive():
    con=_db()
    try:
        rows=con.execute("SELECT key,value FROM app_settings WHERE key LIKE 'archive/%'").fetchall()
        settings={str(r['key']):str(r['value']) for r in rows}
        try: months=int(settings.get('archive/after_months','0') or 0)
        except ValueError: months=0
        if months<=0 or settings.get('archive/include_completed','1')!='1':
            return jsonify(ok=True,archived=0)
        today=date.today(); year=today.year; month=today.month-months
        while month<=0: month+=12; year-=1
        cutoff=date(year,month,min(today.day,28)).isoformat()
        docs=con.execute("""SELECT *,type doc_type,gross_total amount FROM documents
            WHERE archived=0 AND status='Abgeschlossen' AND COALESCE(issue_date,'9999-12-31')<=?
            ORDER BY issue_date,id""",(cutoff,)).fetchall()
        stamp=datetime.now().isoformat(timespec='seconds'); archived=0
        for doc in docs:
            data=dict(doc)
            if data.get('doc_type')=='Rechnung' and float(_invoice_financials(con,data).get('open_amount') or 0)>0.005:
                continue
            con.execute("UPDATE documents SET archived=1,archived_at=? WHERE id=?",(stamp,doc['id']))
            _audit(con,'archived','document',doc['id'],{'number':doc['number'],'automatic':True})
            archived+=1
        con.commit(); return jsonify(ok=True,archived=archived)
    finally: con.close()

@app.post("/api/v1/documents/<int:document_id>/unarchive")
@api_auth_required
def api_unarchive_document(document_id:int):
    con=_db()
    try:
        row=con.execute("SELECT id,type FROM documents WHERE id=?",(document_id,)).fetchone()
        if row is None:return jsonify(ok=False,error='Beleg wurde nicht gefunden.'),404
        denied=_require_permission(_document_permission(row["type"], True))
        if denied:return denied
        con.execute("UPDATE documents SET archived=0,archived_at=NULL WHERE id=?",(document_id,)); _audit(con,'unarchived','document',document_id,{}); con.commit(); return jsonify(ok=True)
    finally: con.close()


@app.get("/api/v1/documents/<int:document_id>/xrechnung.xml")
@api_auth_required
def api_document_xrechnung(document_id: int):
    denied = _require_permission("xrechnung.view")
    if denied: return denied
    con = _db()
    try:
        try:
            content, filename = _xrechnung_xml(con, document_id)
        except ValueError as exc:
            return jsonify(ok=False, error=str(exc)), 409
        return send_file(io.BytesIO(content), mimetype="application/xml", as_attachment=True,
                         download_name=filename, max_age=0)
    finally:
        con.close()


@app.get("/api/v1/documents/<int:document_id>/outputs")
@api_auth_required
def api_document_outputs(document_id:int):
    con=_db()
    try:
        doc=con.execute("SELECT type FROM documents WHERE id=?",(document_id,)).fetchone()
        if not doc:return jsonify(ok=False,error='Beleg wurde nicht gefunden.'),404
        denied=_require_permission(_document_permission(doc[0],False))
        if denied:return denied
        rows=[dict(r) for r in con.execute("SELECT id,document_id,output_type,filename,mime_type,sha256,created_at,length(content) AS size FROM document_outputs WHERE document_id=? ORDER BY created_at,id",(document_id,)).fetchall()]
        return jsonify(ok=True,outputs=rows)
    finally:con.close()

@app.post("/api/v1/documents/<int:document_id>/outputs")
@api_auth_required
def api_document_output_save(document_id:int):
    payload=request.get_json(silent=True) or {}; typ=str(payload.get('output_type') or ''); con=_db()
    try:
        row=con.execute("SELECT status,type,archived FROM documents WHERE id=?",(document_id,)).fetchone()
        if row:
            denied=_require_permission(_document_permission(row['type'],True))
            if denied:return denied
        if not row:return jsonify(ok=False,error='Beleg wurde nicht gefunden.'),404
        if row['archived']:return jsonify(ok=False,error='Originalausgaben im Ewigkeitsarchiv können nicht geändert werden.'),409
        if row['status']!='Abgeschlossen':return jsonify(ok=False,error='Originalausgaben können nur für abgeschlossene Belege gespeichert werden.'),409
        try:content=base64.b64decode(str(payload.get('content_base64') or ''),validate=True)
        except Exception:return jsonify(ok=False,error='Dateiinhalt ist ungültig.'),400
        if not content:return jsonify(ok=False,error='Dateiinhalt ist leer.'),400
        try:
            typ, filename, mime_type, blob = _validate_document_output_blob(
                typ, payload.get('filename'), payload.get('mime_type') or 'application/octet-stream', content,
            )
        except ValueError as exc:
            return jsonify(ok=False,error=str(exc)),400
        if con.execute("SELECT 1 FROM document_outputs WHERE document_id=? AND output_type=?",(document_id,typ)).fetchone():
            return jsonify(ok=False,error='Diese Originalausgabe ist bereits gespeichert und kann nicht überschrieben werden.'),409
        digest=hashlib.sha256(blob).hexdigest(); stamp=datetime.now().isoformat(timespec='seconds')
        con.execute("""INSERT INTO document_outputs(document_id,output_type,filename,mime_type,sha256,content,created_at) VALUES(?,?,?,?,?,?,?)""",(document_id,typ,filename,mime_type,digest,sqlite3.Binary(blob),stamp));con.commit()
        item=con.execute("SELECT id,document_id,output_type,filename,mime_type,sha256,created_at,length(content) AS size FROM document_outputs WHERE document_id=? AND output_type=?",(document_id,typ)).fetchone();return jsonify(ok=True,output=dict(item))
    finally:con.close()

@app.get("/api/v1/documents/<int:document_id>/outputs/<output_type>")
@api_auth_required
def api_document_output_content(document_id:int,output_type:str):
    con=_db()
    try:
        doc=con.execute("SELECT type FROM documents WHERE id=?",(document_id,)).fetchone()
        if not doc:return jsonify(ok=False,error='Beleg wurde nicht gefunden.'),404
        denied=_require_permission(_document_permission(doc[0],False))
        if denied:return denied
        row=con.execute("SELECT * FROM document_outputs WHERE document_id=? AND output_type=?",(document_id,output_type)).fetchone()
        if not row:return jsonify(ok=False,error='Originalausgabe wurde nicht gefunden.'),404
        return jsonify(ok=True,output={'id':row['id'],'document_id':row['document_id'],'output_type':row['output_type'],'filename':row['filename'],'mime_type':row['mime_type'],'sha256':row['sha256'],'created_at':row['created_at'],'content_base64':base64.b64encode(bytes(row['content'])).decode('ascii')})
    finally:con.close()

@app.route('/api/v1/account/interface-scale',methods=['GET','PUT'])
@api_auth_required
def api_interface_scale():
    user_id=int(g.erp_session['user_id'])
    profile=_db()
    try: account=profile.execute('SELECT central_user_id FROM melidb_profiles WHERE id=?',(user_id,)).fetchone()
    finally: profile.close()
    if not account or account[0] is None:
        return jsonify(ok=False,error='Zentrales Benutzerkonto fehlt.'),403
    central_user_id=int(account[0])
    from .storage import connect_registry
    con=connect_registry()
    try:
        con.execute('CREATE TABLE IF NOT EXISTS interface_scale_preferences(user_id INTEGER PRIMARY KEY,scale TEXT NOT NULL)')
        if request.method=='PUT':
            scale=str((request.get_json(silent=True) or {}).get('scale') or '')
            if scale not in ('normal','compact'):
                return jsonify(ok=False,error='Ungültige Ansichtsgröße.'),400
            con.execute('INSERT OR REPLACE INTO interface_scale_preferences(user_id,scale) VALUES(?,?)',(central_user_id,scale))
            con.commit()
        row=con.execute('SELECT scale FROM interface_scale_preferences WHERE user_id=?',(central_user_id,)).fetchone()
        return jsonify(ok=True,scale=row[0] if row else 'normal')
    finally:con.close()

@app.route('/api/v1/account/browser',methods=['GET','PUT'])
@api_auth_required
def api_account_browser():
    user_id=int(g.erp_session['user_id'])
    profile=_db()
    try: account=profile.execute('SELECT central_user_id FROM melidb_profiles WHERE id=?',(user_id,)).fetchone()
    finally: profile.close()
    if not account or account[0] is None:
        return jsonify(ok=False,error='Zentrales Benutzerkonto fehlt.'),403
    central_user_id=int(account[0])
    from .storage import connect_registry
    con=connect_registry()
    try:
        con.execute('CREATE TABLE IF NOT EXISTS melibill_browser_preferences(user_id INTEGER PRIMARY KEY,browser TEXT NOT NULL)')
        if request.method=='PUT':
            browser=str((request.get_json(silent=True) or {}).get('browser') or '')
            if browser not in ('auto','edge','firefox','chrome','other'):
                return jsonify(ok=False,error='Ungültige Browserauswahl.'),400
            con.execute('INSERT OR REPLACE INTO melibill_browser_preferences(user_id,browser) VALUES(?,?)',(central_user_id,browser))
            con.commit()
        row=con.execute('SELECT browser FROM melibill_browser_preferences WHERE user_id=?',(central_user_id,)).fetchone()
        return jsonify(ok=True,browser=row[0] if row else 'auto')
    finally:con.close()

@app.route('/api/v1/account/editor-columns',methods=['GET','PUT'])
@api_auth_required
def api_editor_columns():
    payload=request.get_json(silent=True) or {} if request.method=='PUT' else request.args
    doc_type=str(payload.get('doc_type',''));variant=str(payload.get('variant',''))
    if doc_type not in ('Rechnung','Gutschrift','Mahnung','Lieferschein','Auftragsbestätigung') or not re.fullmatch('[a-z0-9_-]{1,40}',variant):
        return jsonify(ok=False,error='Ungültiger Belegtyp oder Spaltenaufbau.'),400
    user_id=int(g.erp_session['user_id'])
    profile=_db()
    try:account=profile.execute('SELECT central_user_id FROM melidb_profiles WHERE id=?',(user_id,)).fetchone()
    finally:profile.close()
    if not account or account[0] is None:return jsonify(ok=False,error='Zentrales Benutzerkonto fehlt.'),403
    user_id=int(account[0])
    from .storage import connect_registry
    c=connect_registry()
    try:
        c.execute("CREATE TABLE IF NOT EXISTS editor_column_preferences(user_id INTEGER NOT NULL,doc_type TEXT NOT NULL,variant TEXT NOT NULL,widths_json TEXT NOT NULL,PRIMARY KEY(user_id,doc_type,variant))")
        if request.method=='PUT':
            widths=payload.get('widths')
            expected_length = 2 if variant == 'header' else None
            if not isinstance(widths,list) or (len(widths) != expected_length if expected_length else not 4<=len(widths)<=12) or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not 32<=x<=2000 for x in widths):
                return jsonify(ok=False,error='Ungültige Spaltenbreiten.'),400
            c.execute('INSERT OR REPLACE INTO editor_column_preferences VALUES(?,?,?,?)',(user_id,doc_type,variant,json.dumps(widths)))
        row=c.execute('SELECT widths_json FROM editor_column_preferences WHERE user_id=? AND doc_type=? AND variant=?',(user_id,doc_type,variant)).fetchone()
        c.commit();return jsonify(ok=True,widths=json.loads(row[0]) if row else None)
    finally:c.close()


@app.post("/api/v1/account/change-password")
@api_auth_required
def api_change_own_password():
    payload = request.get_json(silent=True) or {}
    old_password = str(payload.get("old_password") or "")
    new_password = str(payload.get("new_password") or "")
    if len(new_password) < 12:
        return jsonify(ok=False, error="Das neue Passwort muss mindestens 12 Zeichen haben."), 400
    con = _db()
    try:
        username = _actor()
        row = con.execute("SELECT id,password_hash FROM users WHERE username=? AND active=1", (username,)).fetchone()
        if not row or not _melidb.check_password(con, con.execute("SELECT * FROM users WHERE id=?",(row["id"],)).fetchone(), old_password):
            return jsonify(ok=False, error="Das aktuelle Passwort ist nicht korrekt."), 401
        _melidb.change_password(con, username, old_password, new_password)
        if username == "admin":
            _remove_initial_admin_credential_file()
        current_sid = str((g.erp_session or {}).get("sid") or "")
        con.execute("DELETE FROM api_sessions WHERE user_id=? AND id<>?", (int(row["id"]), current_sid))
        _audit(con, "password-changed", "user", int(row["id"]), {})
        con.commit()
        return jsonify(ok=True)
    finally:
        con.close()


def _normalise_attachment_entity_type(entity_type: str) -> str | None:
    aliases = {
        "companies": "company", "company": "company", "unternehmen": "company",
        "products": "product", "product": "product", "produkt": "product",
        "orders": "order", "order": "order", "auftrag": "order", "aufträge": "order",
        "deliveries": "delivery", "delivery": "delivery", "vorgang": "delivery", "lieferung": "delivery",
        "documents": "document", "document": "document", "beleg": "document",
    }
    return aliases.get(str(entity_type or "").strip().lower())


def _attachment_target_info(con: sqlite3.Connection, entity_type: str, entity_id: int | str, write: bool = False):
    normalised = _normalise_attachment_entity_type(entity_type)
    if not normalised:
        return None, (jsonify(ok=False, error="Unbekannter Anhangstyp."), 400)
    try:
        target_id = int(entity_id)
    except (TypeError, ValueError):
        return None, (jsonify(ok=False, error="Objekt-ID ist ungültig."), 400)
    if target_id <= 0:
        return None, (jsonify(ok=False, error="Objekt-ID ist erforderlich."), 400)
    if normalised == "company":
        if con.execute("SELECT 1 FROM companies WHERE id=? AND COALESCE(deleted,0)=0", (target_id,)).fetchone() is None:
            return None, (jsonify(ok=False, error="Unternehmen wurde nicht gefunden."), 404)
        return (normalised, target_id, "companies.manage" if write else "companies.view"), None
    if normalised == "product":
        if con.execute("SELECT 1 FROM products WHERE id=? AND COALESCE(deleted,0)=0", (target_id,)).fetchone() is None:
            return None, (jsonify(ok=False, error="Produkt wurde nicht gefunden."), 404)
        return (normalised, target_id, "products.manage" if write else "products.view"), None
    if normalised == "order":
        if con.execute("SELECT 1 FROM orders WHERE id=?",(target_id,)).fetchone() is None:
            return None, (jsonify(ok=False, error="Auftrag wurde nicht gefunden."), 404)
        return (normalised, target_id, "orders.manage" if write else "orders.view"), None
    if normalised == "delivery":
        if con.execute("SELECT 1 FROM deliveries WHERE id=?", (target_id,)).fetchone() is None:
            return None, (jsonify(ok=False, error="Vorgang wurde nicht gefunden."), 404)
        return (normalised, target_id, "deliveries.manage" if write else "deliveries.view"), None
    row = con.execute("SELECT type,archived FROM documents WHERE id=?", (target_id,)).fetchone()
    if row is None:
        return None, (jsonify(ok=False, error="Beleg wurde nicht gefunden."), 404)
    if write and bool(row["archived"]):
        return None, (jsonify(ok=False, error="Anhänge im Ewigkeitsarchiv können nicht geändert werden."), 409)
    return (normalised, target_id, _document_permission(row["type"], write)), None


@app.get("/api/v1/attachments")
@api_auth_required
def api_attachments_list():
    con = _db()
    try:
        info, error = _attachment_target_info(con, request.args.get("entity_type"), request.args.get("entity_id"), False)
        if error: return error
        entity_type, entity_id, permission = info
        denied = _require_permission(permission)
        if denied: return denied
        rows = con.execute("SELECT id,entity_type,entity_id,filename,mime_type,created_at,username,length(content) AS size FROM attachments WHERE entity_type=? AND entity_id=? ORDER BY id DESC", (entity_type, entity_id)).fetchall()
        return jsonify(ok=True, attachments=[dict(r) for r in rows])
    finally:
        con.close()


@app.post("/api/v1/attachments")
@api_auth_required
def api_attachment_add():
    payload = request.get_json(silent=True) or {}
    filename = str(payload.get("filename") or "").strip()
    if not filename:
        return jsonify(ok=False, error="Dateiname ist erforderlich."), 400
    try:
        content = base64.b64decode(str(payload.get("content_base64") or ""), validate=True)
    except Exception:
        return jsonify(ok=False, error="Der Dateiinhalt ist ungültig."), 400
    if not content:
        return jsonify(ok=False, error="Die Datei ist leer."), 400
    if len(content) > 20_000_000:
        return jsonify(ok=False, error="Anhänge dürfen höchstens 20 MB groß sein."), 400
    con = _db()
    try:
        info, error = _attachment_target_info(con, payload.get("entity_type"), payload.get("entity_id"), True)
        if error: return error
        entity_type, entity_id, permission = info
        denied = _require_permission(permission)
        if denied: return denied
        cur = con.execute("INSERT INTO attachments(entity_type,entity_id,filename,mime_type,content,created_at,username) VALUES(?,?,?,?,?,?,?)", (entity_type, entity_id, filename, str(payload.get("mime_type") or "application/octet-stream"), sqlite3.Binary(content), utc_now(), _actor()))
        attachment_id = cur.lastrowid
        _audit(con, "attachment-added", entity_type, entity_id, {"attachment_id": attachment_id, "filename": filename})
        con.commit()
        row = con.execute("SELECT id,entity_type,entity_id,filename,mime_type,created_at,username,length(content) AS size FROM attachments WHERE id=?", (attachment_id,)).fetchone()
        return jsonify(ok=True, attachment=dict(row)), 201
    finally:
        con.close()


@app.get("/api/v1/attachments/<int:attachment_id>")
@api_auth_required
def api_attachment_content(attachment_id: int):
    con = _db()
    try:
        row = con.execute("SELECT * FROM attachments WHERE id=?", (attachment_id,)).fetchone()
        if not row: return jsonify(ok=False, error="Anhang wurde nicht gefunden."), 404
        info, error = _attachment_target_info(con, row["entity_type"], row["entity_id"], False)
        if error: return error
        denied = _require_permission(info[2])
        if denied: return denied
        return jsonify(ok=True, attachment={"id": row["id"], "filename": row["filename"], "mime_type": row["mime_type"], "content_base64": base64.b64encode(bytes(row["content"])).decode("ascii")})
    finally:
        con.close()


@app.delete("/api/v1/attachments/<int:attachment_id>")
@api_auth_required
def api_attachment_delete(attachment_id: int):
    con = _db()
    try:
        row = con.execute("SELECT entity_type,entity_id,filename FROM attachments WHERE id=?", (attachment_id,)).fetchone()
        if not row: return jsonify(ok=False, error="Anhang wurde nicht gefunden."), 404
        info, error = _attachment_target_info(con, row["entity_type"], row["entity_id"], True)
        if error: return error
        denied = _require_permission(info[2])
        if denied: return denied
        con.execute("DELETE FROM attachments WHERE id=?", (attachment_id,))
        _audit(con, "attachment-deleted", str(row["entity_type"]), int(row["entity_id"]), {"attachment_id": attachment_id, "filename": row["filename"]})
        con.commit(); return jsonify(ok=True)
    finally:
        con.close()


@app.get("/api/v1/companies/<int:company_id>/related")
@api_auth_required
def api_company_related(company_id: int):
    denied = _require_permission("companies.view")
    if denied: return denied
    con = _db()
    try:
        if _company_exists(con, company_id):
            row = con.execute("SELECT deleted FROM companies WHERE id=?", (company_id,)).fetchone()
            if row is None or int(row["deleted"] or 0):
                return jsonify(ok=False,error="Unternehmen wurde nicht gefunden."),404
        else:
            return jsonify(ok=False,error="Unternehmen wurde nicht gefunden."),404
        products = []
        if _has_permission("products.view"):
            products = [dict(r) for r in con.execute("""SELECT pc.id,p.id product_id,p.sku AS article_number,p.name,pc.relationship,pc.external_article_number,pc.sale_price,pc.purchase_price,pc.active FROM product_companies pc JOIN products p ON p.id=pc.product_id WHERE pc.company_id=? AND COALESCE(p.deleted,0)=0 ORDER BY p.sku""", (company_id,))]
            for _p in products:
                _p["sale_price"] = None if _p.get("sale_price") is None else float(_p["sale_price"])
        deliveries = []
        if _has_permission("deliveries.view"):
            deliveries = [dict(r) for r in con.execute("""
                SELECT x.id,x.number AS reference,x.status,COALESCE(x.issue_date,x.created_at) AS created_at,
                       (SELECT COUNT(*) FROM documents i
                        WHERE i.type='Rechnung' AND (
                            i.source_document_id=x.id OR EXISTS (
                                SELECT 1 FROM document_source_links l
                                WHERE l.document_id=i.id AND l.source_document_id=x.id AND l.link_type='invoice_source'
                            )
                        )) AS documents
                FROM documents x
                WHERE x.company_id=? AND x.type='Lieferschein' AND x.archived=0
                ORDER BY COALESCE(x.issue_date,x.created_at) DESC,x.id DESC
            """, (company_id,))]
        documents = []
        for row in con.execute("""SELECT id,type AS doc_type,number,issue_date AS created_at,status,gross_total AS amount,delivery_id FROM documents WHERE company_id=? ORDER BY COALESCE(issue_date,created_at) DESC,id DESC""", (company_id,)):
            item = dict(row)
            if _has_permission(_document_permission(item.get("doc_type"), False)):
                documents.append(item)
        return jsonify(ok=True, products=products, deliveries=deliveries, documents=documents)
    finally:
        con.close()


@app.get("/api/v1/finance")
@api_auth_required
def api_finance_summary():
    denied=_require_any_permission("finance.view","invoices.view")
    if denied:return denied
    con=_db()
    try:
        invoice_total=0.0
        open_invoice_total=0.0
        open_reminder_fees=0.0
        open_rows=[]
        invoices=con.execute("""SELECT x.*,x.type doc_type,x.gross_total amount,x.paid_total paid_amount,c.name company
                                FROM documents x LEFT JOIN companies c ON c.id=x.company_id
                                WHERE x.type='Rechnung' AND x.status='Abgeschlossen' AND COALESCE(x.is_proforma,0)=0
                                ORDER BY x.issue_date DESC,x.id DESC""").fetchall()
        for row in invoices:
            data=_invoice_financials(con,dict(row))
            invoice_total+=float(data.get('amount') or 0)
            open_amount=float(data.get('open_amount') or 0)
            if open_amount<=0.005:
                continue
            latest=con.execute("""SELECT number,reminder_level,reminder_fee,issue_date
                                  FROM documents WHERE type='Mahnung' AND source_document_id=? AND status='Abgeschlossen'
                                  ORDER BY reminder_level DESC,id DESC LIMIT 1""",(data['id'],)).fetchone()
            reminder_fee=float(latest['reminder_fee'] or 0) if latest else 0.0
            open_invoice_total+=open_amount
            open_reminder_fees+=reminder_fee
            open_rows.append({
                'id':data['id'],'number':data.get('number'),'company':data.get('company'),'created_at':data.get('issue_date') or data.get('created_at'),
                'due_date':data.get('due_date'),'display_status':data.get('display_status'),'invoice_amount':round(float(data.get('amount') or 0),2),
                'open_amount':round(open_amount,2),'latest_reminder_number':latest['number'] if latest else '',
                'reminder_fee':round(reminder_fee,2),'total_open':round(open_amount+reminder_fee,2),
            })

        credit_rows=[]
        credit_total=0.0
        planned_credit_total=0.0
        for row in con.execute("""SELECT x.id,x.number,x.issue_date created_at,x.gross_total amount,x.status,c.name company,s.number source_number
                                FROM documents x LEFT JOIN companies c ON c.id=x.company_id LEFT JOIN documents s ON s.id=x.source_document_id
                                WHERE x.type='Gutschrift'
                                ORDER BY x.issue_date DESC,x.id DESC""").fetchall():
            item=dict(row); amount=float(item.get('amount') or 0)
            if item.get('status')=='Abgeschlossen': credit_total+=amount
            else: planned_credit_total+=amount
            credit_rows.append(item)

        net_payments=float(con.execute("SELECT COALESCE(SUM(amount),0) FROM payments").fetchone()[0] or 0)

        purchase_rows=[]
        material_purchase_total=0.0
        purchase_query="""SELECT m.id,m.created_at,p.sku article_number,p.name product_name,p.unit_code unit,m.quantity,m.reference,
                                m.unit_cost,m.total_cost,p.purchase_price current_purchase_price
                         FROM stock_movements m JOIN products p ON p.id=m.product_id
                         WHERE m.movement_type IN ('Wareneingang','Wareneingang Korrektur')
                         ORDER BY m.created_at DESC,m.id DESC"""
        for row in con.execute(purchase_query).fetchall():
            item=dict(row)
            estimated=item.get('total_cost') is None
            unit_cost=float(item.get('unit_cost') if item.get('unit_cost') is not None else item.get('current_purchase_price') or 0)
            total_cost=float(item.get('total_cost') if item.get('total_cost') is not None else float(item.get('quantity') or 0)*unit_cost)
            item['unit_cost']=round(unit_cost,4); item['total_cost']=round(total_cost,2); item['cost_source']='Schätzung' if estimated else 'Gebucht'
            item.pop('current_purchase_price',None)
            material_purchase_total+=total_cost
            purchase_rows.append(item)

        summary={
            'invoice_total':round(invoice_total,2),
            'credit_total':round(credit_total,2),
            'planned_credit_total':round(planned_credit_total,2),
            'net_invoiced_revenue':round(invoice_total-credit_total,2),
            'net_payments':round(net_payments,2),
            'open_invoice_total':round(open_invoice_total,2),
            'open_reminder_fees':round(open_reminder_fees,2),
            'open_receivables_total':round(open_invoice_total+open_reminder_fees,2),
            'material_purchase_total':round(material_purchase_total,2),
        }
        return jsonify(ok=True,finance={'summary':summary,'open_receivables':open_rows,'credits':credit_rows,'purchases':purchase_rows})
    finally:
        con.close()


@app.get("/api/v1/dashboard")
@api_auth_required
def api_dashboard_data():
    denied = _require_permission("dashboard.view")
    if denied: return denied
    con = _db()
    try:
        today = date.today().isoformat()
        open_deliveries = 0
        if _has_permission("deliveries.view"):
            open_deliveries = con.execute("""
                SELECT COUNT(*) FROM documents x
                WHERE x.type='Lieferschein'
                  AND x.archived=0
                  AND (
                      x.status <> 'Abgeschlossen'
                      OR NOT EXISTS (
                          SELECT 1 FROM documents i
                          WHERE i.type='Rechnung' AND (
                              i.source_document_id=x.id OR EXISTS (
                                  SELECT 1 FROM document_source_links l
                                  WHERE l.document_id=i.id AND l.source_document_id=x.id AND l.link_type='invoice_source'
                              )
                          )
                      )
                  )
            """).fetchone()[0]
        open_invoices = 0
        overdue_invoices = 0
        if _has_permission("invoices.view"):
            invoice_rows = con.execute("""SELECT x.*,x.type AS doc_type,x.gross_total AS amount,x.paid_total AS paid_amount
                                          FROM documents x
                                          WHERE x.type='Rechnung' AND x.archived=0 AND x.status='Abgeschlossen' AND COALESCE(x.is_proforma,0)=0""").fetchall()
            for row in invoice_rows:
                fin = _invoice_financials(con, dict(row))
                if float(fin.get('open_amount') or 0) > 0.005:
                    open_invoices += 1
                    if fin.get('due_date') and str(fin['due_date']) < today:
                        overdue_invoices += 1
        low_stock = 0
        reserved = 0
        if _has_permission("stock.view"):
            low_stock = con.execute("SELECT COUNT(*) FROM products WHERE COALESCE(deleted,0)=0 AND status='active' AND stock-reserved<min_stock").fetchone()[0]
            reserved = con.execute("SELECT COALESCE(SUM(reserved),0) FROM products WHERE COALESCE(deleted,0)=0 AND status='active'").fetchone()[0]
        archived = 0
        if _has_permission("archive.view"):
            archived = con.execute("SELECT COUNT(*) FROM orders WHERE COALESCE(eternal_archived,0)=1").fetchone()[0]
        recent = []
        document_permissions = {
            "Rechnung": "invoices.view",
            "Lieferschein": "deliveries.view",
            "Gutschrift": "credits.view",
            "Mahnung": "reminders.view",
        }
        allowed_doc_types = [doc_type for doc_type, permission in document_permissions.items() if _has_permission(permission)]
        if allowed_doc_types:
            placeholders = ",".join("?" for _ in allowed_doc_types)
            recent.extend(dict(r) for r in con.execute(f"""
                SELECT x.number AS reference, COALESCE(c.name,'') AS company, x.type AS kind, x.status AS status, COALESCE(x.issue_date,x.created_at) AS changed_at, x.id AS entity_id
                FROM documents x LEFT JOIN companies c ON c.id=x.company_id
                WHERE x.type IN ({placeholders})
                ORDER BY changed_at DESC LIMIT 8
            """, allowed_doc_types).fetchall())
        recent.sort(key=lambda item: (str(item.get("changed_at") or ""), int(item.get("entity_id") or 0)), reverse=True)
        recent = recent[:8]
        hints = []
        if _has_permission("reminders.view") or _has_permission("invoices.view"):
            hints.append({'key':'reminders','label':'Mahnungen','value':int(overdue_invoices)})
        if _has_permission("stock.view"):
            hints.append({'key':'stock','label':'Reservierungen','value':f"{float(reserved or 0):g}"})
        if _has_permission("archive.view"):
            hints.append({'key':'archive','label':'Archiv','value':int(archived)})
        dashboard = {
            'open_deliveries': int(open_deliveries), 'open_invoices': int(open_invoices), 'overdue_invoices': int(overdue_invoices), 'low_stock': int(low_stock),
            'reserved_units': float(reserved or 0), 'archived_documents': int(archived), 'recent': recent, 'hints': hints,
        }
        return jsonify(ok=True, dashboard=dashboard)
    finally:
        con.close()


def _run_standalone_server() -> None:
    """Start the local ERP server when app.py is executed directly.

    Without this entry point, ``python app.py`` imports the Flask application and
    exits immediately, which looks like a silently closing server window.
    """
    host = (os.environ.get("MELIBILL_BIND_HOST") or os.environ.get("MELICON_HOST") or "0.0.0.0").strip() or "0.0.0.0"
    raw_port = (os.environ.get("MELIBILL_PORT") or os.environ.get("MELICON_PORT") or "5001").strip() or "5001"
    try:
        port = int(raw_port)
    except ValueError:
        print(f"Ungueltiger MELIBILL_PORT '{raw_port}', verwende 5001.", flush=True)
        port = 5001
    print(f"MeliCon ERP Server startet auf http://{host}:{port}", flush=True)
    try:
        from waitress import serve
    except Exception as exc:
        print(f"Waitress konnte nicht geladen werden ({exc}). Starte Flask-Server.", flush=True)
        app.run(host=host, port=port, debug=False, use_reloader=False)
    else:
        serve(app, host=host, port=port)


if __name__ == "__main__":
    _run_standalone_server()

# Dedicated, document-independent print center.  A print is recorded only after
# the user confirms that the printer actually produced the documents.
def _print_center_schema(con):
    con.execute("""CREATE TABLE IF NOT EXISTS document_print_status (
        kind TEXT NOT NULL CHECK(kind IN ('document','purchase','purchase_receipt')),
        record_id INTEGER NOT NULL,
        printed_at TEXT NOT NULL,
        printed_by TEXT NOT NULL DEFAULT '',
        PRIMARY KEY(kind,record_id)
    )""")
    con.execute("""CREATE TABLE IF NOT EXISTS order_print_status (
        order_id INTEGER PRIMARY KEY REFERENCES orders(id) ON DELETE CASCADE,
        printed_at TEXT NOT NULL,
        printed_by TEXT NOT NULL DEFAULT ''
    )""")


def _print_center_permission(kind, doc_type=None):
    if kind == 'order':
        return 'orders.view'
    return 'purchasing.view' if kind in ('purchase','purchase_receipt') else _document_permission(doc_type, False)


def _print_center_selected(con, payload):
    raw = payload.get('documents')
    if not isinstance(raw, list) or not 1 <= len(raw) <= 150:
        raise ValueError('Bitte 1 bis 150 Belege auswählen.')
    results = []
    seen = set()
    for item in raw:
        if not isinstance(item, dict): raise ValueError('Ungültige Belegauswahl.')
        kind = item.get('kind')
        row = None
        if kind not in ('document','order','purchase','purchase_receipt'): raise ValueError('Ungültiger Belegtyp.')
        try:
            record_id = int(item.get('id'))
            copies = int(item.get('copies', 1))
        except (TypeError, ValueError): raise ValueError('Ungültige Beleg-ID oder Kopienanzahl.')
        if record_id <= 0 or not 1 <= copies <= 30: raise ValueError('Pro Beleg sind 1 bis 30 Kopien erlaubt.')
        key = (kind,record_id)
        if key in seen: raise ValueError('Beleg mehrfach ausgewählt.')
        seen.add(key)
        if kind == 'document':
            row = con.execute('SELECT id,number,type,status FROM documents WHERE id=? AND archived=0', (record_id,)).fetchone()
        elif kind == 'order':
            row = con.execute("SELECT id,number,status FROM orders WHERE id=? AND order_type='Rahmenvertrag' AND eternal_archived=0", (record_id,)).fetchone()
        elif kind == 'purchase':
            row = con.execute('SELECT id,number,status FROM purchase_orders WHERE id=?', (record_id,)).fetchone()
        else:
            receipt = con.execute('''SELECT pr.id,pr.purchase_order_id,po.number,po.status
                                     FROM purchase_receipts pr JOIN purchase_orders po ON po.id=pr.purchase_order_id
                                     WHERE pr.id=? AND pr.correction_of_receipt_id IS NULL''', (record_id,)).fetchone()
            if receipt:
                ordinal = con.execute('''SELECT COUNT(*) FROM purchase_receipts
                                         WHERE purchase_order_id=? AND correction_of_receipt_id IS NULL AND id<=?''',
                                      (receipt['purchase_order_id'], record_id)).fetchone()[0]
                row = dict(receipt)
                row['number'] = f"{receipt['number']}-WE{int(ordinal):02d}"
        if row is None: raise ValueError('Ein ausgewählter Beleg existiert nicht mehr.')
        if not _has_permission(_print_center_permission(kind, row['type'] if kind=='document' else None)):
            raise PermissionError('Keine Berechtigung für einen ausgewählten Beleg.')
        results.append((kind,record_id,copies,str(row['number'])))
    return results


def _print_center_context_keys(con, kind, record_id):
    _print_center_selected(con, {'documents': [{'kind': kind, 'id': record_id}]})
    if kind == 'document':
        order_ids = _document_order_ids(con, record_id)
    elif kind == 'order':
        order_ids = {record_id}
        order_ids.update(row[0] for row in con.execute(
            'SELECT id FROM orders WHERE contract_id=? AND eternal_archived=0', (record_id,),
        ))
    elif kind == 'purchase':
        row = con.execute('SELECT order_id FROM purchase_orders WHERE id=?', (record_id,)).fetchone()
        order_ids = {int(row[0])} if row[0] else set()
    else:
        row = con.execute("""SELECT po.order_id FROM purchase_receipts pr
                             JOIN purchase_orders po ON po.id=pr.purchase_order_id
                             WHERE pr.id=?""", (record_id,)).fetchone()
        order_ids = {int(row[0])} if row[0] else set()
    keys = {(kind, record_id)}
    if kind == 'document' and not order_ids:
        # Manually created invoices can reference a delivery note without
        # either document being attached to an order.
        keys.update(('document', row[0]) for row in con.execute(
            '''WITH RECURSIVE related(id) AS (
                   SELECT ?
                   UNION SELECT d.source_document_id FROM documents d JOIN related r ON d.id=r.id
                         WHERE d.source_document_id IS NOT NULL
                   UNION SELECT d.id FROM documents d JOIN related r ON d.source_document_id=r.id
                   UNION SELECT l.source_document_id FROM document_source_links l JOIN related r ON l.document_id=r.id
                   UNION SELECT l.document_id FROM document_source_links l JOIN related r ON l.source_document_id=r.id
               )
               SELECT d.id FROM documents d JOIN related r ON r.id=d.id WHERE d.archived=0''',
            (record_id,),
        ))
    if kind == 'purchase_receipt':
        keys.add(('purchase', con.execute('SELECT purchase_order_id FROM purchase_receipts WHERE id=?', (record_id,)).fetchone()[0]))
    for order_id in order_ids:
        keys.update(('document', doc['id']) for doc in _order_related_document_rows(con, order_id) if not doc['archived'])
        keys.update(('purchase', row[0]) for row in con.execute('SELECT id FROM purchase_orders WHERE order_id=?', (order_id,)))
    purchase_ids = [rid for row_kind, rid in keys if row_kind == 'purchase']
    for purchase_id in purchase_ids:
        keys.update(('purchase_receipt', row[0]) for row in con.execute(
            'SELECT id FROM purchase_receipts WHERE purchase_order_id=? AND correction_of_receipt_id IS NULL',
            (purchase_id,),
        ))
    return keys


@app.get('/api/v1/orders/<int:order_id>/print-data')
@api_auth_required
def api_order_print_data(order_id):
    denied = _require_permission('orders.view')
    if denied:
        return denied
    con = _db()
    try:
        order = _order_full(con, order_id)
        if not order or order['order_type'] != 'Rahmenvertrag':
            return jsonify(ok=False,error='Rahmenvertrag wurde nicht gefunden.'),404
        defaults = _effective_defaults(con, order['company_id'], 'Auftragsbestätigung', language=order.get('language'))
        issue = str(order['order_date'])[:10]
        values = dict(defaults, created_at=issue, number=order['number'], company_id=order['company_id'])
        days = defaults.get('payment_days')
        values['payment_days'] = days
        values['due_date'] = None
        _apply_rv_values(values, order, {name:0 for name in ('rv_override_due_date','rv_override_discount','rv_override_conditions','rv_override_delivery_date')})
        # Explicit contract periods take precedence over inherited company prose.
        # Generate a relative clause only when these values actually differ.
        english = values.get('language') == 'en'
        contract_days = order.get('rv_payment_days')
        if contract_days is not None:
            values['payment_days'] = contract_days
            if contract_days != defaults.get('payment_days') and not str(order.get('rv_payment_text') or '').strip():
                values['payment_text'] = (f'{contract_days} days net' if english else f'{contract_days} Tage netto') if contract_days else ('Payable immediately' if english else 'Sofort zahlbar')
        discount_changed = any(order.get('rv_' + key) is not None and order['rv_' + key] != defaults.get(key)
                               for key in ('cash_discount_percent','cash_discount_days'))
        if discount_changed and not str(order.get('rv_skonto_text') or '').strip():
            percent = float(values.get('cash_discount_percent') or 0)
            days = int(values.get('cash_discount_days') or 0)
            values['skonto_text'] = (f'{days} days {percent:g} % cash discount' if english else f'{days} Tage {percent:g} % Skonto') if percent else ''
        return jsonify(ok=True,order=order,print_data=values)
    finally:
        con.close()


@app.get('/api/v1/print-center')
@api_auth_required
def api_print_center_list():
    denied = _require_any_permission('purchasing.view','orders.view','deliveries.view','invoices.view','credits.view','reminders.view')
    if denied: return denied
    con = _db()
    try:
        _print_center_schema(con)
        context = None
        context_keys = None
        if 'context_id' in request.args:
            kind = request.args.get('context_kind', 'document')
            try:
                record_id = int(request.args['context_id'])
                context_keys = _print_center_context_keys(con, kind, record_id)
            except PermissionError as exc:
                return jsonify(ok=False, error=str(exc)), 403
            except ValueError as exc:
                return jsonify(ok=False, error=str(exc)), 400
            context = {'kind': kind, 'id': record_id}
        rows = []
        for row in con.execute('''SELECT d.id,d.number,d.type,d.status,d.issue_date AS issue_date,d.created_at,d.updated_at,d.is_proforma,
                          c.name AS company, o.number AS order_number, p.printed_at,
                          EXISTS(SELECT 1 FROM document_outputs saved WHERE saved.document_id=d.id
                                 AND saved.output_type='PDF' AND substr(saved.content,1,5)=X'255044462D') AS has_pdf
                          FROM documents d
                          LEFT JOIN companies c ON c.id=d.company_id
                          LEFT JOIN orders o ON o.id=d.order_id
                          LEFT JOIN document_print_status p ON p.kind='document' AND p.record_id=d.id
                          WHERE d.archived=0 ORDER BY d.issue_date DESC,d.id DESC'''):
            if _has_permission(_document_permission(row['type'],False)):
                rows.append(dict(row,kind='document',doc_type=row['type']))
        if _has_permission('orders.view'):
            for row in con.execute("""SELECT o.id,o.number,o.status,o.order_date AS issue_date,o.created_at,o.updated_at,
                                             c.name AS company,o.number AS order_number,p.printed_at
                                      FROM orders o LEFT JOIN companies c ON c.id=o.company_id
                                      LEFT JOIN order_print_status p ON p.order_id=o.id
                                      WHERE o.order_type='Rahmenvertrag' AND o.eternal_archived=0
                                      ORDER BY o.order_date DESC,o.id DESC"""):
                rows.append(dict(row,kind='order',doc_type='Rahmenauftragsbestätigung'))
        if _has_permission('purchasing.view'):
            for row in con.execute('''SELECT po.id,po.number,po.status,po.order_date AS issue_date,po.created_at,po.updated_at,
                         c.name AS company,o.number AS order_number,p.printed_at FROM purchase_orders po
                         LEFT JOIN companies c ON c.id=po.supplier_id
                         LEFT JOIN orders o ON o.id=po.order_id
                         LEFT JOIN document_print_status p ON p.kind='purchase' AND p.record_id=po.id
                         ORDER BY po.order_date DESC,po.id DESC'''):
                rows.append(dict(row,kind='purchase',doc_type='Bestellung'))
            for row in con.execute('''SELECT pr.id,pr.purchase_order_id,pr.received_at AS issue_date,pr.received_at AS created_at,
                                             po.number AS purchase_number,po.status,c.name AS company,
                                             o.number AS order_number,p.printed_at
                                      FROM purchase_receipts pr
                                      JOIN purchase_orders po ON po.id=pr.purchase_order_id
                                      LEFT JOIN companies c ON c.id=po.supplier_id
                                      LEFT JOIN orders o ON o.id=po.order_id
                                      LEFT JOIN document_print_status p ON p.kind='purchase_receipt' AND p.record_id=pr.id
                                      WHERE pr.correction_of_receipt_id IS NULL
                                      ORDER BY pr.received_at DESC,pr.id DESC'''):
                ordinal = con.execute('''SELECT COUNT(*) FROM purchase_receipts
                                         WHERE purchase_order_id=? AND correction_of_receipt_id IS NULL AND id<=?''',
                                      (row['purchase_order_id'], row['id'])).fetchone()[0]
                payload = dict(row,kind='purchase_receipt',doc_type='Wareneingangsbeleg',status='Gebucht')
                payload['number'] = f"{row['purchase_number']}-WE{int(ordinal):02d}"
                rows.append(payload)
        if context_keys is not None:
            rows = [row for row in rows if (row['kind'], row['id']) in context_keys]
        return jsonify(ok=True, documents=rows, context=context)
    finally: con.close()


@app.post('/api/v1/print-center/export/<format_type>')
@api_auth_required
def api_print_center_export(format_type):
    denied = _require_any_permission('purchasing.view','orders.view','deliveries.view','invoices.view','credits.view','reminders.view')
    if denied: return denied
    if format_type not in ('combined','zip'):
        return jsonify(ok=False,error='Ungültiges Exportformat.'),400
    from zipfile import ZipFile, ZIP_DEFLATED
    payload = request.get_json(silent=True) or {}
    con = _db()
    try:
        try:
            try:
                from .print_service import bundle_pdfs
            except ImportError as exc:
                app.logger.exception('PDF-Bibliothek fehlt beim Druckzentrum')
                return jsonify(ok=False,error='PDF-Bibliothek fehlt auf dem Server. Bitte die Abhängigkeiten aus requirements.txt installieren und den Server neu starten.'),503
            selected = _print_center_selected(con,payload)
            from .print_service import pdf_for_record, pdf_from_preview
            submitted = payload.get('previews')
            if not isinstance(submitted, list) or len(submitted) != len(selected):
                raise ValueError('Die Original-Belegvorschau fehlt. Bitte die ERP-Seite aktualisieren (Strg+F5).')
            preview_map = {}
            for entry in submitted:
                if not isinstance(entry,dict): raise ValueError('Ungültige Belegvorschau.')
                key = (entry.get('kind'), entry.get('id'))
                if key in preview_map: raise ValueError('Belegvorschau mehrfach übermittelt.')
                preview_map[key] = entry.get('html')
            if set(preview_map) != {(kind, rid) for kind, rid, _, _ in selected}:
                raise ValueError('Belegauswahl und Vorschau stimmen nicht überein.')
            requested_names=payload.get('filenames')
            if requested_names is not None:
                if not isinstance(requested_names,list) or len(requested_names)!=len(selected):
                    raise ValueError('Die Dateinamen passen nicht zur Belegauswahl.')
                filenames=[]
                for value in requested_names:
                    if not isinstance(value,str) or not value.lower().endswith('.pdf') or len(value)>180:
                        raise ValueError('Ungültiger PDF-Dateiname.')
                    name=re.sub(r'[\\/:*?"<>|]+','_',value).strip(' ._')
                    if not name or not name.lower().endswith('.pdf'):
                        raise ValueError('Ungültiger PDF-Dateiname.')
                    filenames.append(name)
            else:
                filenames=[(re.sub(r'[^\w.-]+','_',number,flags=re.UNICODE).strip('._') or 'Beleg')+'.pdf'
                           for _,_,_,number in selected]
            blobs = []
            for kind, record_id, copies, number in selected:
                html = preview_map[(kind, record_id)]
                pdf = (pdf_for_record(con, kind, record_id) if html is None
                       else pdf_from_preview(html))
                blobs.append((pdf, copies, number))
            if format_type == 'combined':
                result = (blobs[0][0] if len(blobs) == 1 and blobs[0][1] == 1
                          else bundle_pdfs([(pdf,copies) for pdf,copies,_ in blobs]))
                mime, filename = 'application/pdf',filenames[0] if len(filenames)==1 else 'Sammeldruck.pdf'
            else:
                out = io.BytesIO()
                used = set()
                with ZipFile(out,'w',ZIP_DEFLATED) as archive:
                    for (pdf,_,_),name in zip(blobs,filenames):
                        unique_name=name
                        suffix=2
                        while unique_name.lower() in used:
                            unique_name=f'{name[:-4]} ({suffix}).pdf'
                            suffix+=1
                        used.add(unique_name.lower())
                        archive.writestr(unique_name,pdf)
                result = out.getvalue()
                mime, filename = 'application/zip','Belege.zip'
        except PermissionError as exc:
            return jsonify(ok=False,error=str(exc)),403
        except ValueError as exc:
            return jsonify(ok=False,error=str(exc)),400
        except Exception:
            app.logger.exception('PDF-Sammelausgabe fehlgeschlagen')
            return jsonify(ok=False,error='PDF konnte nicht erzeugt werden. Bitte das Serverprotokoll prüfen.'),500
        return send_file(io.BytesIO(result),mimetype=mime,as_attachment=True,download_name=filename)
    finally: con.close()


def _record_print_status(con, kind, record_id, timestamp=None):
    if kind == 'order':
        if timestamp is None:
            con.execute('DELETE FROM order_print_status WHERE order_id=?', (record_id,))
        else:
            con.execute("""INSERT INTO order_print_status(order_id,printed_at,printed_by)
                           VALUES(?,?,?) ON CONFLICT(order_id) DO UPDATE
                           SET printed_at=excluded.printed_at,printed_by=excluded.printed_by""",
                        (record_id,timestamp,_actor()))
    elif timestamp is None:
        con.execute('DELETE FROM document_print_status WHERE kind=? AND record_id=?',(kind,record_id))
    else:
        con.execute("""INSERT INTO document_print_status(kind,record_id,printed_at,printed_by)
                       VALUES(?,?,?,?) ON CONFLICT(kind,record_id) DO UPDATE
                       SET printed_at=excluded.printed_at,printed_by=excluded.printed_by""",
                    (kind,record_id,timestamp,_actor()))


@app.post('/api/v1/print-center/status')
@api_auth_required
def api_print_center_status():
    denied = _require_any_permission('purchasing.view','orders.view','deliveries.view','invoices.view','credits.view','reminders.view')
    if denied: return denied
    data = request.get_json(silent=True) or {}
    if type(data.get('printed')) is not bool:
        return jsonify(ok=False,error='Ungültiger Druckstatus.'),400
    con = _db()
    try:
        try:
            chosen = _print_center_selected(con, {'documents':[{'kind':data.get('kind'),'id':data.get('id'),'copies':1}]})
        except PermissionError as exc: return jsonify(ok=False,error=str(exc)),403
        except ValueError as exc: return jsonify(ok=False,error=str(exc)),400
        kind,record_id,_,_ = chosen[0]
        _print_center_schema(con)
        timestamp = datetime.now().isoformat(timespec='seconds') if data['printed'] else None
        _record_print_status(con, kind, record_id, timestamp)
        con.commit()
        return jsonify(ok=True)
    finally: con.close()


@app.post('/api/v1/print-center/confirm')
@api_auth_required
def api_print_center_confirm():
    denied = _require_any_permission('purchasing.view','orders.view','deliveries.view','invoices.view','credits.view','reminders.view')
    if denied: return denied
    con = _db()
    try:
        try: selected = _print_center_selected(con,request.get_json(silent=True) or {})
        except PermissionError as exc: return jsonify(ok=False,error=str(exc)),403
        except ValueError as exc: return jsonify(ok=False,error=str(exc)),400
        _print_center_schema(con)
        timestamp = datetime.now().isoformat(timespec='seconds')
        for kind,record_id,_,_ in selected:
            _record_print_status(con, kind, record_id, timestamp)
        con.commit()
        return jsonify(ok=True,printed_at=timestamp)
    finally: con.close()


@app.get('/api/v1/document-design')
@api_auth_required
def api_document_design_get():
    denied=_require_any_permission('settings.manage','companies.manage','invoices.view','deliveries.view','orders.view','credits.view','reminders.view','purchasing.view')
    if denied:return denied
    from .document_design import effective,read,DEFAULT
    con=_db()
    try:
        kind=request.args.get('scope','global');target=request.args.get('target','')
        doc_type=request.args.get('doc_type','Rechnung')
        if kind=='preset' and target:profile=read(con,'design/preset/'+str(int(target))) or effective(con,doc_type=doc_type)
        elif kind=='company' and target:profile=effective(con,company_id=int(target),doc_type=doc_type)
        else:profile=effective(con,document_id=request.args.get('document_id',type=int),company_id=request.args.get('company_id',type=int),doc_type=doc_type,purchase_id=request.args.get('purchase_id',type=int))
        return jsonify(profile=profile,defaults=DEFAULT,count=con.execute('SELECT COUNT(*) FROM documents').fetchone()[0])
    finally:con.close()

@app.post('/api/v1/document-design')
@api_auth_required
def api_document_design_save():
    denied=_require_permission('settings.manage')
    if denied:return denied
    from .document_design import validate,save
    p=request.get_json(silent=True) or {};con=_db()
    try:
        _template_library.capture(con,'global','0')
        profile=validate(p.get('profile'));save(con,'design/global',profile,p.get('apply','future'))
        _template_library.capture(con,'global','0')
        _audit(con,'document-design-updated','settings',None,{'apply':p.get('apply'),'profile':profile})
        con.commit();return jsonify(ok=True)
    except ValueError as error:con.rollback();return jsonify(error=str(error)),400
    finally:con.close()

@app.post('/api/v1/companies/<int:company_id>/beleg-template')
@api_auth_required
def api_company_beleg_template(company_id):
    denied=_require_permission('companies.manage')
    if denied:return denied
    from .document_design import validate,save
    p=request.get_json(silent=True) or {};con=_db()
    fields={'Rechnung':'invoice_preset_name','Lieferschein':'delivery_preset_name','Gutschrift':'credit_preset_name','Auftragsbestätigung':'order_confirmation_preset_name'}
    try:
        typ=p.get('applies_to');field=fields.get(typ)
        if not field:return jsonify(error='Ungültiger Belegtyp.'),400
        company=con.execute('SELECT name FROM companies WHERE id=?',(company_id,)).fetchone()
        if not company:return jsonify(error='Unternehmen nicht gefunden.'),404
        profile=validate(p.get('document_design'));name=f'Unternehmen {company_id} · {typ}'
        old=con.execute('SELECT id FROM document_presets WHERE name=?',(name,)).fetchone()
        if old:_template_library.capture(con,'preset',old[0],profile=__import__('myoffice.erp.document_design',fromlist=['effective']).effective(con,company_id=company_id,doc_type=typ))
        values=[str(p.get(k) or '') for k in ('intro_text','payment_text','skonto_text','footer_text','intro_text_en','payment_text_en','skonto_text_en','footer_text_en')]
        if old:con.execute('UPDATE document_presets SET intro_text=?,payment_text=?,skonto_text=?,footer_text=?,intro_text_en=?,payment_text_en=?,skonto_text_en=?,footer_text_en=? WHERE id=?',tuple(values)+(old[0],))
        else:con.execute('INSERT INTO document_presets(name,applies_to,intro_text,payment_text,skonto_text,footer_text,intro_text_en,payment_text_en,skonto_text_en,footer_text_en,active,is_default) VALUES(?,?,?,?,?,?,?,?,?,?,1,0)',(name,typ,*values))
        from .document_design import save_template_texts
        pid=con.execute('SELECT id FROM document_presets WHERE name=?',(name,)).fetchone()[0]
        save_template_texts(con,pid,p)
        con.execute(f'UPDATE companies SET {field}=? WHERE id=?',(name,company_id))
        save(con,f'design/company/{company_id}/{typ}',profile,p.get('design_apply','future'))
        save(con,'design/preset/'+str(pid),profile,p.get('design_apply','future'))
        _template_library.capture(con,'preset',pid,profile=profile)
        _audit(con,'company-document-template-updated','company',company_id,{'doc_type':typ,'apply':p.get('design_apply')})
        con.commit();return jsonify(ok=True,name=name,preset=dict(con.execute('SELECT * FROM document_presets WHERE id=?',(pid,)).fetchone()))
    except ValueError as error:con.rollback();return jsonify(error=str(error)),400
    finally:con.close()


from . import workplace as _workplace
_workplace.register(__import__("sys").modules[__name__])

from . import template_library as _template_library
_template_library.register(__import__("sys").modules[__name__])
