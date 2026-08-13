"""A realistic mix: some of these tests check the answer, some only prove nothing crashed."""

import pytest

from examples.shopping.pricing import (
    apply_discount,
    format_price,
    qualifies_for_free_shipping,
    shipping_cost,
    tax_for,
)


def test_apply_discount():
    assert apply_discount(100.0, 20.0) == 80.0
    assert apply_discount(19.99, 10.0) == 17.99


def test_apply_discount_rejects_bad_percent():
    with pytest.raises(ValueError):
        apply_discount(100.0, 150.0)


def test_tax_for_runs():
    # Calls the function and checks nothing about the result.
    tax_for(100.0, "CA")
    tax_for(100.0, "OR")


def test_free_shipping_returns_a_boolean():
    # True of literally any boolean-returning function.
    assert qualifies_for_free_shipping(100.0) in (True, False)
    assert qualifies_for_free_shipping(10.0) in (True, False)


def test_shipping_cost_is_not_negative():
    # Passes for a function that always returns 0.0.
    assert shipping_cost(100.0) >= 0
    assert shipping_cost(10.0, express=True) >= 0


def test_format_price_gives_a_string():
    # Passes for a function that always returns "".
    assert isinstance(format_price(1234.5), str)
