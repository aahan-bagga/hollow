"""Pricing rules for the example store."""

FREE_SHIPPING_THRESHOLD = 50.0
TAX_RATES = {"CA": 0.0725, "NY": 0.04, "OR": 0.0}


def apply_discount(price: float, percent: float) -> float:
    """Take `percent` off `price`."""
    if percent < 0 or percent > 100:
        raise ValueError("percent must be between 0 and 100")
    return round(price * (1 - percent / 100), 2)


def tax_for(subtotal: float, state: str) -> float:
    """Sales tax owed on `subtotal` in `state`."""
    rate = TAX_RATES.get(state, 0.0)
    return round(subtotal * rate, 2)


def qualifies_for_free_shipping(subtotal: float) -> bool:
    """Whether this order ships free."""
    return subtotal >= FREE_SHIPPING_THRESHOLD


def shipping_cost(subtotal: float, express: bool = False) -> float:
    """Shipping charge for an order."""
    if qualifies_for_free_shipping(subtotal) and not express:
        return 0.0
    return 14.99 if express else 5.99


def format_price(amount: float) -> str:
    """Render an amount as a currency string."""
    return f"${amount:,.2f}"
