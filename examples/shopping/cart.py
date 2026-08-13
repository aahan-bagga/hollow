"""Cart assembly for the example store."""

from typing import Dict, Iterator, List

from .pricing import apply_discount, format_price, shipping_cost, tax_for


class Cart:
    def __init__(self, state: str = "CA"):
        self.state = state
        self.items: List[Dict] = []

    def add(self, name: str, price: float, quantity: int = 1) -> None:
        """Put an item in the cart."""
        self.items.append({"name": name, "price": price, "quantity": quantity})

    def subtotal(self) -> float:
        """Sum of every line before tax and shipping."""
        return round(sum(item["price"] * item["quantity"] for item in self.items), 2)

    def line_items(self) -> Iterator[str]:
        """Yield one rendered line per item."""
        for item in self.items:
            line_total = item["price"] * item["quantity"]
            yield f"{item['quantity']} x {item['name']} — {format_price(line_total)}"


def build_summary(cart: Cart, discount_percent: float = 0.0) -> Dict:
    """Everything needed to render an order summary."""
    subtotal = cart.subtotal()
    discounted = apply_discount(subtotal, discount_percent)
    tax = tax_for(discounted, cart.state)
    shipping = shipping_cost(discounted)
    return {
        "subtotal": subtotal,
        "discounted": discounted,
        "tax": tax,
        "shipping": shipping,
        "total": round(discounted + tax + shipping, 2),
    }


def render_summary(cart: Cart, discount_percent: float = 0.0) -> str:
    """Human-readable order summary."""
    summary = build_summary(cart, discount_percent)
    lines = list(cart.line_items())
    lines.append(f"Subtotal: {format_price(summary['subtotal'])}")
    lines.append(f"Tax: {format_price(summary['tax'])}")
    lines.append(f"Total: {format_price(summary['total'])}")
    return "\n".join(lines)
