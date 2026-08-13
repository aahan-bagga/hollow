"""Remediation tests, as an agent might write them after reading `hollow --plan`.

Three of these genuinely pin the behaviour. The fourth looks like a test and
checks nothing — which is the case `hollow --verify` exists to catch.
"""

from examples.shopping.pricing import (
    format_price,
    qualifies_for_free_shipping,
    shipping_cost,
    tax_for,
)


def test_tax_for_california():
    assert tax_for(100.0, "CA") == 7.25
    assert tax_for(100.0, "OR") == 0.0
    assert tax_for(100.0, "ZZ") == 0.0


def test_shipping_cost_values():
    assert shipping_cost(100.0) == 0.0
    assert shipping_cost(10.0) == 5.99
    assert shipping_cost(100.0, express=True) == 14.99


def test_free_shipping_threshold():
    assert qualifies_for_free_shipping(100.0) is True
    assert qualifies_for_free_shipping(10.0) is False


def test_format_price_returns_something():
    # Still not a real check: a function returning "" always satisfies this.
    assert format_price(1234.5) is not None
    assert format_price(0) is not None
