"""Checkout de um carrinho: preço, frete e confirmação.

Exemplo versionado para os testes de referência de hash.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

FREE_SHIPPING_FROM = Decimal("199.90")


@dataclass(frozen=True)
class Item:
    sku: str
    price: Decimal
    quantity: int = 1


def subtotal(items: list[Item]) -> Decimal:
    """Soma dos itens, sem frete."""

    return sum((item.price * item.quantity for item in items), Decimal("0"))


async def quote_shipping(zip_code: str, total: Decimal) -> Decimal:
    if total >= FREE_SHIPPING_FROM:
        return Decimal("0")
    return Decimal("19.90") if zip_code.startswith("0") else Decimal("29.90")


class Checkout:
    """Junta o carrinho, o frete e a confirmação."""

    def __init__(self, items: list[Item]) -> None:
        self.items = items
        self.confirmed = False

    @property
    def total(self) -> Decimal:
        return subtotal(self.items)

    async def confirm(self, zip_code: str) -> Decimal:
        shipping = await quote_shipping(zip_code, self.total)
        self.confirmed = True
        return self.total + shipping
