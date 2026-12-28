from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP, InvalidOperation
from typing import Iterable

CENT = Decimal('0.01')


def dec(value) -> Decimal:
    try:
        return Decimal(str(value if value not in (None, '') else 0))
    except (InvalidOperation, ValueError, TypeError):
        return Decimal('0')


def money(value) -> Decimal:
    return dec(value).quantize(CENT, rounding=ROUND_HALF_UP)


def as_float(value) -> float:
    return float(money(value))


def calculate_document(items: Iterable[dict], discount_percent=0) -> dict:
    """Netto, Steuern und Summe eines Belegs.

    ``discount_percent`` mindert jede Position anteilig. Er stammt aus
    aelteren Belegen und wird im Editor nicht mehr angeboten.

    Eine *Rabattposition* ist einfach eine Position mit negativem Preis: sie
    laeuft durch dieselbe Steuersatzgruppe wie jede andere Position und
    mindert deshalb Netto und Umsatzsteuer gemeinsam. Das ist der Grund, warum
    sie im Beleg als eigene Zeile auftaucht und nicht als Abzug unter der
    Summe.
    """
    discount_rate = max(Decimal('0'), min(Decimal('100'), dec(discount_percent)))
    factor = Decimal('1') - discount_rate / Decimal('100')
    subtotal = Decimal('0')
    net_total = Decimal('0')
    groups: dict[Decimal, Decimal] = {}
    lines = []

    for item in items or []:
        qty = dec(item.get('quantity'))
        price = dec(item.get('unit_price'))
        rate = dec(item.get('tax_rate'))
        line_before_discount = money(qty * price)
        line_net = money(line_before_discount * factor)
        subtotal += line_before_discount
        net_total += line_net
        groups[rate] = groups.get(rate, Decimal('0')) + line_net
        lines.append({
            'item': dict(item),
            'line_net_before_discount': as_float(line_before_discount),
            'line_net': as_float(line_net),
            'net_after_discount': as_float(line_net),
            'tax_rate': float(rate),
        })

    subtotal = money(subtotal)
    net_total = money(net_total)
    discount_amount = money(subtotal - net_total)
    tax_groups = []
    tax_total = Decimal('0')
    for rate in sorted(groups):
        base = money(groups[rate])
        tax = money(base * rate / Decimal('100'))
        tax_total += tax
        tax_groups.append({'rate': float(rate), 'base': as_float(base), 'tax': as_float(tax)})
    tax_total = money(tax_total)
    gross_total = money(net_total + tax_total)
    return {
        'subtotal': as_float(subtotal),
        'discount_percent': float(discount_rate),
        'discount_amount': as_float(discount_amount),
        'net_total': as_float(net_total),
        'tax_total': as_float(tax_total),
        'gross_total': as_float(gross_total),
        'tax_groups': tax_groups,
        'lines': lines,
    }
