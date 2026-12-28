"""Fiktive Absenderdaten und Fusszeilen fuer die Testdatengenerierung.

Die Testdaten sollen einen vollstaendigen, aber erfundenen Absender zeigen:
Firma, Anschrift, Kontaktdaten des eigenen Ansprechpartners, Bankverbindung
und Registerangaben. Alle Werte sind frei erfunden, verwenden reservierte
Testdomains und koennen keine echten Kontakte erreichen.
"""
from __future__ import annotations

import random

# Frei erfundene Bausteine. Keine echten Firmen, Nummern oder Domains.
_COMPANY_HEADS = (
    "Nordlicht", "Sonnenhof", "Rheintal", "Alpenland", "Eichenweg", "Lauenburg",
    "Waldrand", "Moorblick", "Steinbach", "Hafenkante", "Brunnenweg", "Ackerhof",
    "Lindenhain", "Feldberg", "Kieselstrand", "Rotbuchen", "Weidengrund", "Torhaus",
)
# Die Rechtsform wird separat gewaehlt und angehaengt, damit der Firmenname
# nicht doppelt eine Rechtsform enthaelt.
_COMPANY_TAILS = (
    "Technik", "Anlagenbau", "Systeme", "Handel", "Werkzeuge",
    "Automation", "Industrietechnik", "Vertrieb", "Service",
    "Fördertechnik", "Messtechnik", "Komponenten",
)
_LEGAL_FORMS = ("GmbH", "AG", "KG", "GmbH & Co. KG", "SE")
_STREETS = (
    "Gewerbestraße", "Industriepark", "Rosenweg", "Am Zollstock", "Hafenstraße",
    "Mühlenberg", "Bahnhofstraße", "Feldstraße", "Siemensstraße", "Werkweg",
    "Alte Fabrik", "Nordring", "Uferpromenade", "Steinweg", "Birkenallee",
)
_CITIES = (
    ("41812", "Erkelenz"), ("41061", "Mönchengladbach"), ("52070", "Aachen"),
    ("40210", "Düsseldorf"), ("50667", "Köln"), ("34117", "Kassel"),
    ("28195", "Bremen"), ("90402", "Nürnberg"), ("04109", "Leipzig"),
    ("39104", "Magdeburg"), ("66111", "Saarbrücken"), ("24103", "Kiel"),
)
_FIRST_NAMES = (
    "Jonas", "Miriam", "Katrin", "Björn", "Sandra", "Tobias", "Heike", "Ralf",
    "Nina", "Sven", "Petra", "Lars", "Anke", "Thorsten", "Julia", "Markus",
    "Rebecca", "Christoph", "Daniela", "Stefan",
)
_LAST_NAMES = (
    "Brandt", "Köhler", "Lindemann", "Voss", "Reuter", "Sander", "Winter",
    "Hoffmann", "Kramer", "Peters", "Sauer", "Lange", "Böhm", "Kraus", "Engel",
    "Wendt", "Roth", "Beck", "Silva", "Neumann",
)
_FUNCTIONS = (
    "Kundenbetreuung", "Vertrieb", "Auftragsabwicklung", "Buchhaltung",
    "Technischer Service", "Geschäftsführung", "Kreditoren", "Einkauf",
)
_BANKS = (
    "Fiktionsbank", "Musterbank", "Testbank Nord", "Probebank", "Beispielbank",
)
# Namensraum, den es fuer echte Unternehmen nicht gibt.
_MAIL_DOMAIN = "example.test"


def _iban(rng: random.Random) -> str:
    """Fiktive, formal pruefbare IBAN (ISO 13616-Pruefziffer, Land DE)."""
    country = "DE"
    bank_code = f"{rng.randrange(100, 999)}"
    account = f"{rng.randrange(10_000_000, 99_999_999)}"
    body = f"{bank_code}{account}"
    # Pruefziffer: BBAN + Ländercode + "00" mit der Modulo-97-Methode prüfen.
    digits = "".join(str(int(ch, 36)) for ch in body + country + "00")
    remainder = 0
    for index, digit in enumerate(digits):
        remainder = (remainder + int(digit)) * (10 if index % 2 else 1) % 97
    return f"{country}{98 - remainder:02d}{body}"


def _bic(rng: random.Random) -> str:
    letters = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(4))
    location = "".join(rng.choice("ABCDEFGHIJKLMNOPQRSTUVWXYZ") for _ in range(2))
    return f"{letters}{location}DE{rng.randrange(10, 99)}{rng.choice(('XX', 'MB', 'PN'))}"


def _phone(rng: random.Random) -> str:
    return f"+49 2433 9{rng.randrange(10, 99)}{rng.randrange(100, 999)}-{rng.randrange(0, 99)}"


def build_fictional_sender(seed: int) -> tuple[dict, dict]:
    """Erzeugt einen vollstaendigen, erfundenen Absenderdatensatz.

    Zurueckgegeben werden die app_settings-Schluessel des Absenders und der
    eigene Ansprechpartner (Name, Funktion, E-Mail, Telefon). Der Name ist mit
    "TEST " gekennzeichnet, die E-Adressen liegen in der reservierten
    Testdomain example.test und sind damit nicht erreichbar.
    """
    rng = random.Random(seed ^ 0x5F3A_11C7)
    head = rng.choice(_COMPANY_HEADS)
    tail = rng.choice(_COMPANY_TAILS)
    legal_form = rng.choice(_LEGAL_FORMS)
    postal_code, city = rng.choice(_CITIES)
    first = rng.choice(_FIRST_NAMES)
    last = rng.choice(_LAST_NAMES)
    bank = rng.choice(_BANKS)
    contact_first = rng.choice(_FIRST_NAMES)
    contact_last = rng.choice(_LAST_NAMES)
    return {
        # "TEST " markiert den Datensatz eindeutig als erfunden. Die Rechtsform
        # steht bewusst nicht im Firmennamen: die Belegvorschau setzt sie aus
        # sender/legal_form selbst zusammen.
        "sender/company_name": f"TEST {head} {tail}",
        "sender/legal_form": legal_form,
        "sender/street": f"{rng.choice(_STREETS)} {rng.randrange(1, 240)}",
        "sender/postal_code": postal_code,
        "sender/city": city,
        "sender/country": "Deutschland",
        "sender/email": f"info@{head.lower()}-{tail.lower()}.{_MAIL_DOMAIN}",
        "sender/phone": _phone(rng),
        "sender/vat_id": f"DE{rng.randrange(100_000_000, 999_999_999)}",
        "sender/tax_number": f"{rng.randrange(100, 999)}/{rng.randrange(100_000_000, 999_999_999)}/{rng.randrange(100, 999)}",
        "sender/commercial_register": f"Amtsgericht {city} HRB {rng.randrange(10_000, 99_999)}",
        "sender/managing_director": f"{first} {last}",
        "sender/bank_name": bank,
        "sender/iban": _iban(rng),
        "sender/bic": _bic(rng),
        # Optionale zweite Bankverbindung: zeigt den 4-Spalten-Fussbereich.
        "sender/bank_name_2": f"{rng.choice(_BANKS)} (Depot)",
        "sender/iban_2": _iban(rng),
        "sender/bic_2": _bic(rng),
        "sender/bank_purpose_2": "Wertpapierdepot",
    }, {
        "name": f"{contact_first} {contact_last}",
        "function": rng.choice(_FUNCTIONS),
        "email": f"{contact_first.lower()}.{contact_last.lower()}@{head.lower()}.{_MAIL_DOMAIN}",
        "phone": _phone(rng),
    }


# Dreispaltiger Fussbereich. Die Reihenfolge entspricht der Vorschau: Kontakt
# (E-Mail ueber Telefon), Zahlungsinformationen, Registerangaben.
#
# Wichtig: {BANKDATEN} und {FIRMENANGABEN} liefern bereits fertig beschriftete
# Mehrzeiler ("Bank / IBAN ... / BIC ..." bzw. "USt-IdNr. ... / Handelsregister /
# GF: ..."). Deshalb werden hier keine Praefixe und keine Einzelplatzhalter
# darum herum gesetzt, sonst stuende jedes Praefix doppelt da. Platzhalter-
# Schluessel werden ausschliesslich in Grossschreibung erkannt.
_FOOTER_CONTACT = "{ABSENDER_FIRMA}\n{ABSENDER_STRASSE}\n{ABSENDER_ORTSZEILE}\n{ABSENDER_EMAIL}\nTel. {ABSENDER_TELEFON}"
_FOOTER_PAYMENT = "{BANKDATEN}"
# Vierte Spalte: zweite Bankverbindung. Die Testdaten liefern sie, damit
# der 4-Spalten-Fussbereich sichtbar wird.
_FOOTER_PAYMENT_2 = "{BANKDATEN2}"
_FOOTER_LEGAL = "{FIRMENANGABEN}"


def footer_columns_template() -> str:
    """Fussbereich im vierspaltigen System (Kontakt / Zahlung / Zahlung 2 / Register)."""
    return (
        "[[FOOTER_COLUMNS]]\n"
        f"[[COLUMN:Kontakt]]\n{_FOOTER_CONTACT}\n"
        f"[[COLUMN:Zahlungsinfos]]\n{_FOOTER_PAYMENT}\n"
        f"[[COLUMN:Zahlungsinfos2]]\n{_FOOTER_PAYMENT_2}\n"
        f"[[COLUMN:Handelsregister]]\n{_FOOTER_LEGAL}\n"
        "[[/FOOTER_COLUMNS]]"
    )
