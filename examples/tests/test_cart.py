from examples.shopping.cart import Cart, render_summary


def make_cart():
    cart = Cart(state="CA")
    cart.add("Notebook", 12.00, quantity=2)
    cart.add("Pen", 36.00)
    return cart


def test_subtotal():
    assert make_cart().subtotal() == 60.00


def test_line_items():
    lines = list(make_cart().line_items())
    assert len(lines) == 2
    assert "2 x Notebook" in lines[0]


def test_render_summary_includes_total():
    output = render_summary(make_cart(), discount_percent=10.0)
    assert "Total:" in output
    assert "Subtotal:" in output
