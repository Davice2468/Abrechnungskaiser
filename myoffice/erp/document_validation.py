from __future__ import annotations

from datetime import date
import math
from typing import Any

VALID_DOCUMENT_TYPES = {"Rechnung", "Lieferschein", "Gutschrift", "Mahnung", "Auftragsbestätigung"}
NON_FINANCIAL_DOCUMENT_TYPES = {"Lieferschein", "Auftragsbestätigung"}
NO_PAYMENT_TERMS_DOCUMENT_TYPES = {"Lieferschein", "Gutschrift"}
# Eine Gutschrift ist eine Rechnungskorrektur. Eine Korrekturposition darf nicht
# nur mindern, sondern auch erhoehen: ein negativer Positionspreis erhaelt bzw.
# erhoeht den offenen Betrag der Ursprungsrechnung. Auf allen anderen Belegen
# bleibt ein negativer Preis ein Fehler.
NEGATIVE_PRICES_ALLOWED_DOCUMENT_TYPES = {"Gutschrift"}


def _is_blank(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip())


def _as_float(value: Any, default: float = 0.0) -> tuple[float, bool]:
    if _is_blank(value):
        return default, True
    try:
        parsed = float(value)
        return parsed, math.isfinite(parsed)
    except (TypeError, ValueError):
        return default, False


def _as_int(value: Any, default: int = 0) -> tuple[int, bool]:
    if _is_blank(value):
        return default, True
    if isinstance(value, bool):
        return default, False
    try:
        if isinstance(value, int):
            return value, True
        text = str(value).strip()
        if not text or any(ch in text for ch in ".,"):
            return default, False
        return int(text), True
    except (TypeError, ValueError):
        return default, False


def validate_document(payload: dict, *, finalize: bool) -> list[dict]:
    """Return validation errors as {field, message, item_index?} dictionaries.

    Delivery notes omit prices. Order confirmations retain agreed prices and relative payment terms, but create no receivable.
    Order confirmations may carry payment terms inherited from framework contracts. Seller-issued credit corrections
    retain prices and VAT but intentionally contain no due date, cash discount or
    payment text. Drafts may be incomplete, while final documents enforce the
    fields relevant to their document type.
    """
    errors: list[dict] = []
    doc_type = str(payload.get("doc_type") or "").strip()
    if doc_type not in VALID_DOCUMENT_TYPES:
        errors.append({"field": "doc_type", "message": "Ungültiger Belegtyp."})

    company_id = payload.get("company_id")
    if finalize and not company_id:
        errors.append({"field": "company_id", "message": "Bitte einen Empfänger auswählen."})

    issue_raw = str(payload.get("created_at") or "").strip()
    due_raw = str(payload.get("due_date") or "").strip()
    issue_date = None
    due_date = None
    if issue_raw:
        try:
            issue_date = date.fromisoformat(issue_raw[:10])
        except ValueError:
            errors.append({"field": "created_at", "message": "Das Belegdatum ist ungültig."})
    if doc_type in {"Rechnung", "Mahnung"} and due_raw:
        try:
            due_date = date.fromisoformat(due_raw[:10])
        except ValueError:
            errors.append({"field": "due_date", "message": "Das Fälligkeitsdatum ist ungültig."})
    if issue_date and due_date and due_date < issue_date:
        errors.append({"field": "due_date", "message": "Die Fälligkeit darf nicht vor dem Belegdatum liegen."})

    if finalize and doc_type == "Lieferschein" and payload.get("show_delivery_address", True) and not (payload.get("delivery_address_id") or payload.get("recipient_address_id")):
        errors.append({"field": "delivery_address_id", "message": "Bitte eine Lieferadresse auswählen."})
    # Gutschriften können entweder aus einer Ursprungsrechnung erzeugt oder frei
    # erfasst werden. Falls eine Quelle gesetzt ist, prueft das Backend den
    # Quellbeleg; ohne Quelle gelten sie als freie Rechnungskorrektur.

    if doc_type not in NO_PAYMENT_TERMS_DOCUMENT_TYPES:
        discount, discount_ok = _as_float(payload.get("discount_percent"))
        if not discount_ok:
            errors.append({"field": "discount_percent", "message": "Der Rabatt muss eine gültige Zahl sein."})
        elif not 0 <= discount <= 100:
            errors.append({"field": "discount_percent", "message": "Der Rabatt muss zwischen 0 und 100 % liegen."})

    if doc_type not in NO_PAYMENT_TERMS_DOCUMENT_TYPES:
        cash_discount, cash_discount_ok = _as_float(payload.get("cash_discount_percent"))
        cash_days, cash_days_ok = _as_int(payload.get("cash_discount_days"))
        if not cash_discount_ok:
            errors.append({"field": "cash_discount_percent", "message": "Das Skonto muss eine gültige Zahl sein."})
        elif not 0 <= cash_discount <= 100:
            errors.append({"field": "cash_discount_percent", "message": "Das Skonto muss zwischen 0 und 100 % liegen."})
        if not cash_days_ok:
            errors.append({"field": "cash_discount_days", "message": "Die Skontofrist muss eine ganze Zahl sein."})
        elif cash_days < 0:
            errors.append({"field": "cash_discount_days", "message": "Die Skontofrist darf nicht negativ sein."})
        elif cash_discount > 0 and cash_days <= 0:
            errors.append({"field": "cash_discount_days", "message": "Bei Skonto muss eine positive Skontofrist angegeben werden."})

    items = list(payload.get("items") or [])
    if finalize and doc_type in {"Rechnung", "Lieferschein", "Gutschrift", "Auftragsbestätigung"} and not items:
        errors.append({"field": "items", "message": "Der Beleg benötigt mindestens eine Position."})
    for idx, item in enumerate(items):
        desc = str(item.get("description") or "").strip()
        qty, qty_ok = _as_float(item.get("quantity"))
        unit = str(item.get("unit") or "").strip()
        if not desc:
            errors.append({"field": "description", "item_index": idx, "message": f"Position {idx + 1}: Bitte eine Bezeichnung angeben."})
        if not qty_ok:
            errors.append({"field": "quantity", "item_index": idx, "message": f"Position {idx + 1}: Die Menge muss eine gültige Zahl sein."})
        elif qty <= 0:
            errors.append({"field": "quantity", "item_index": idx, "message": f"Position {idx + 1}: Die Menge muss größer als 0 sein."})
        if doc_type not in NON_FINANCIAL_DOCUMENT_TYPES and not unit:
            errors.append({"field": "unit", "item_index": idx, "message": f"Position {idx + 1}: Bitte eine Einheit angeben."})

        if doc_type != "Lieferschein":
            price, price_ok = _as_float(item.get("unit_price"))
            tax, tax_ok = _as_float(item.get("tax_rate"))
            if item.get("tax_rate_before_exemption") is not None:
                snapshot,snapshot_ok=_as_float(item["tax_rate_before_exemption"])
                if not snapshot_ok or not 0 <= snapshot <= 100:
                    errors.append({"field":"tax_rate", "item_index":idx, "message":f"Position {idx + 1}: Gespeicherter Steuersatz ist ungültig."})
            # Eine Rabattposition mindert den Beleg, ihr Preis ist deshalb negativ.
            is_discount = bool(item.get("is_discount"))
            if not price_ok:
                errors.append({"field": "unit_price", "item_index": idx, "message": f"Position {idx + 1}: Der Preis muss eine gültige Zahl sein."})
            elif price < 0 and not is_discount and doc_type not in NEGATIVE_PRICES_ALLOWED_DOCUMENT_TYPES:
                errors.append({"field": "unit_price", "item_index": idx, "message": f"Position {idx + 1}: Der Preis darf nicht negativ sein."})
            if is_discount and item.get("product_id"):
                errors.append({"field": "product_id", "item_index": idx, "message": f"Position {idx + 1}: Eine Rabattposition kann kein Produkt sein."})
            if is_discount and not str(item.get("description") or "").strip():
                errors.append({"field": "description", "item_index": idx, "message": f"Position {idx + 1}: Bitte die Rabattart angeben."})
            if not tax_ok:
                errors.append({"field": "tax_rate", "item_index": idx, "message": f"Position {idx + 1}: Der Steuersatz muss eine gültige Zahl sein."})
            elif not 0 <= tax <= 100:
                errors.append({"field": "tax_rate", "item_index": idx, "message": f"Position {idx + 1}: Der Steuersatz muss zwischen 0 und 100 % liegen."})
    # Ausserhalb der Schleife: sonst wuerde nach der ersten Position
    # zurueckgegeben und jede weitere Position ungeprueft bleiben.
    return errors


def raise_for_document(payload: dict, *, finalize: bool, error_type=ValueError) -> None:
    errors = validate_document(payload, finalize=finalize)
    if errors:
        raise error_type("\n".join(str(e["message"]) for e in errors))
