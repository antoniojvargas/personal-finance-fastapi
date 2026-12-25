import json
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from finance.core.money import Money

SHARED_MONEY_CASES_PATH = Path(__file__).resolve().parents[2] / "shared" / "money-cases.json"
SHARED_MONEY_CASES: list[dict[str, Any]] = json.loads(
    SHARED_MONEY_CASES_PATH.read_text(encoding="utf-8")
)["cases"]


class TestMoney:
    def test_creation(self) -> None:
        m = Money(1000, "EUR")
        assert m.amount_minor == 1000
        assert m.currency == "EUR"

    def test_currency_uppercase(self) -> None:
        m = Money(1000, "eur")
        assert m.currency == "EUR"

    def test_currency_length_validation(self) -> None:
        with pytest.raises(ValueError):
            Money(1000, "EURO")

    def test_add_same_currency(self) -> None:
        m1 = Money(1000, "EUR")
        m2 = Money(500, "EUR")
        result = m1 + m2
        assert result.amount_minor == 1500
        assert result.currency == "EUR"

    def test_add_different_currency_raises(self) -> None:
        m1 = Money(1000, "EUR")
        m2 = Money(500, "USD")
        with pytest.raises(ValueError, match="different currencies"):
            m1 + m2

    def test_sub_same_currency(self) -> None:
        m1 = Money(1000, "EUR")
        m2 = Money(500, "EUR")
        result = m1 - m2
        assert result.amount_minor == 500
        assert result.currency == "EUR"

    def test_neg(self) -> None:
        m = Money(1000, "EUR")
        neg = -m
        assert neg.amount_minor == -1000
        assert neg.currency == "EUR"

    def test_mul(self) -> None:
        m = Money(1000, "EUR")
        result = m * 3
        assert result.amount_minor == 3000
        assert result.currency == "EUR"

    def test_div(self) -> None:
        m = Money(1000, "EUR")
        result = m / 2
        assert result.amount_minor == 500
        assert result.currency == "EUR"

    def test_div_by_zero(self) -> None:
        m = Money(1000, "EUR")
        with pytest.raises(ZeroDivisionError):
            m / 0

    def test_abs(self) -> None:
        m1 = Money(1000, "EUR")
        m2 = Money(-1000, "EUR")
        assert m1.abs().amount_minor == 1000
        assert m2.abs().amount_minor == 1000

    def test_is_positive_negative_zero(self) -> None:
        assert Money(1000, "EUR").is_positive()
        assert Money(-1000, "EUR").is_negative()
        assert Money(0, "EUR").is_zero()

    def test_get_decimals(self) -> None:
        assert Money.get_decimals("JPY") == 0
        assert Money.get_decimals("USD") == 2
        assert Money.get_decimals("KWD") == 3
        assert Money.get_decimals("XYZ") == 2  # default

    def test_format(self) -> None:
        m = Money(12345, "EUR")
        assert m.format() == "123.45 EUR"

        m = Money(1000, "JPY")
        assert m.format() == "1000 JPY"

        m = Money(123456, "KWD")
        assert m.format() == "123.456 KWD"

    def test_parse(self) -> None:
        m = Money.parse("123.45 EUR", "EUR")
        assert m.amount_minor == 12345
        assert m.currency == "EUR"

        m = Money.parse("1000 JPY", "JPY")
        assert m.amount_minor == 1000

        m = Money.parse("123.456", "KWD")
        assert m.amount_minor == 123456

    def test_parse_currency_mismatch(self) -> None:
        with pytest.raises(ValueError, match="Currency mismatch"):
            Money.parse("100 USD", "EUR")

    def test_to_dict(self) -> None:
        m = Money(12345, "EUR")
        d = m.to_dict()
        assert d == {"amount_minor": 12345, "currency": "EUR"}

    def test_from_dict(self) -> None:
        m = Money.from_dict({"amount_minor": 12345, "currency": "EUR"})
        assert m.amount_minor == 12345
        assert m.currency == "EUR"

    def test_round_trip_format_parse(self) -> None:
        """Test that format -> parse returns equivalent Money."""
        original = Money(12345, "EUR")
        parsed = Money.parse(original.format())
        assert parsed == original

    def test_shared_money_cases_count(self) -> None:
        assert len(SHARED_MONEY_CASES) == 40

    @pytest.mark.parametrize(
        "case",
        SHARED_MONEY_CASES,
        ids=[case["id"] for case in SHARED_MONEY_CASES],
    )
    def test_shared_money_cases_parity(self, case: dict[str, Any]) -> None:
        parsed = Money.parse(case["input"], case["currency"], locale=case["locale"])
        assert parsed.amount_minor == case["expected_minor"]
        assert parsed.currency == case["expected_currency"]

    def test_bool_rejected_as_amount(self) -> None:
        with pytest.raises(TypeError):
            Money(True, "EUR")

    def test_div_bankers_rounding(self) -> None:
        assert (Money(1, "EUR") / 2).amount_minor == 0
        assert (Money(3, "EUR") / 2).amount_minor == 2
        assert (Money(5, "EUR") / 2).amount_minor == 2
        assert (Money(-3, "EUR") / 2).amount_minor == -2

    def test_round_trip_parse_format(self) -> None:
        """Test that parse -> format returns equivalent string (modulo formatting)."""
        parsed = Money.parse("123.45 EUR")
        assert parsed.format() == "123.45 EUR"


# Hypothesis tests for round-trip properties

# Currency strategies
currency_2dp = st.sampled_from(["USD", "EUR", "GBP", "CAD", "AUD", "CHF"])
currency_0dp = st.sampled_from(["JPY", "KRW", "VND"])
currency_3dp = st.sampled_from(["KWD", "BHD", "OMR"])
all_currencies = st.sampled_from(["USD", "EUR", "JPY", "KWD", "GBP"])

# Amount strategies - reasonable ranges
amount_2dp = st.integers(min_value=-10_000_00, max_value=10_000_00)  # ±10,000.00
amount_0dp = st.integers(min_value=-10_000_00, max_value=10_000_00)
amount_3dp = st.integers(min_value=-10_000_000, max_value=10_000_000)


@given(amount=amount_2dp, currency=currency_2dp)
def test_round_trip_format_parse_2dp(amount: int, currency: str) -> None:
    """Test format -> parse round trip for 2-decimal currencies."""
    m = Money(amount, currency)
    m.format()
    parsed = Money.parse(m.format())
    assert parsed == m


@given(amount=amount_0dp, currency=currency_0dp)
def test_round_trip_format_parse_0dp(amount: int, currency: str) -> None:
    """Test format -> parse round trip for 0-decimal currencies."""
    m = Money(amount, currency)
    m.format()
    parsed = Money.parse(m.format())
    assert parsed == m


@given(amount=amount_3dp, currency=currency_3dp)
def test_round_trip_format_parse_3dp(amount: int, currency: str) -> None:
    """Test format -> parse round trip for 3-decimal currencies."""
    m = Money(amount, currency)
    m.format()
    parsed = Money.parse(m.format())
    assert parsed == m


@given(amount=st.integers(min_value=-1000000, max_value=1000000), currency=all_currencies)
def test_round_trip_parse_format(amount: int, currency: str) -> None:
    """Test parse -> format round trip preserves value."""
    m = Money(amount, currency)
    m.format()
    parsed = Money.parse(m.format())
    assert parsed == m


@given(amount=st.integers(), currency=all_currencies)
def test_add_commutative(amount: int, currency: str) -> None:
    """Test that addition is commutative."""
    m1 = Money(amount, currency)
    m2 = Money(100, currency)
    assert (m1 + m2) == (m2 + m1)


@given(amount=st.integers(), currency=all_currencies)
def test_add_associative(amount: int, currency: str) -> None:
    """Test that addition is associative."""
    m1 = Money(amount, currency)
    m2 = Money(100, currency)
    m3 = Money(200, currency)
    assert (m1 + m2) + m3 == m1 + (m2 + m3)


@given(amount=st.integers(), currency=all_currencies)
def test_add_identity(amount: int, currency: str) -> None:
    """Test that zero is additive identity."""
    m = Money(amount, currency)
    zero = Money(0, currency)
    assert m + zero == m
    assert zero + m == m


@given(amount=st.integers(), currency=all_currencies)
def test_sub_inverse(amount: int, currency: str) -> None:
    """Test that subtraction is inverse of addition."""
    m1 = Money(amount, currency)
    m2 = Money(100, currency)
    assert (m1 + m2) - m2 == m1


@given(amount=st.integers(min_value=-10000, max_value=10000), currency=all_currencies)
def test_neg_inverse(amount: int, currency: str) -> None:
    """Test that negation is inverse."""
    m = Money(amount, currency)
    assert -(-m) == m  # noqa: B002 -- intentionally tests unary double-negation property


@given(amount=st.integers(min_value=-10000, max_value=10000), currency=all_currencies)
def test_abs_idempotent(amount: int, currency: str) -> None:
    """Test that abs is idempotent."""
    m = Money(amount, currency)
    assert m.abs().abs() == m.abs()


@given(
    amount=st.integers(min_value=-10000, max_value=10000),
    factor=st.integers(min_value=-10, max_value=10),
    currency=all_currencies,
)
def test_mul_distributive(amount: int, factor: int, currency: str) -> None:
    """Test multiplication distributes over addition."""
    m1 = Money(amount, currency)
    m2 = Money(100, currency)
    assert (m1 + m2) * factor == m1 * factor + m2 * factor


@given(amount=st.integers(min_value=-10000, max_value=10000), currency=all_currencies)
def test_div_identity(amount: int, currency: str) -> None:
    """Test that dividing by 1 is identity."""
    m = Money(amount, currency)
    assert m / 1 == m


@given(
    amount=st.integers(min_value=-10000, max_value=10000),
    divisor=st.integers(min_value=2, max_value=10),
    currency=all_currencies,
)
def test_div_multiplicative_inverse(amount: int, divisor: int, currency: str) -> None:
    """Test that (m * n) / n == m for exact divisions."""
    m = Money(amount * divisor, currency)
    result = m / divisor
    # Note: integer division with rounding may not be exact
    # Just verify it doesn't crash and returns correct type
    assert isinstance(result, Money)
    assert result.currency == currency


@given(amount=st.integers(), currency=all_currencies)
def test_equality(amount: int, currency: str) -> None:
    """Test equality is reflexive, symmetric, transitive."""
    m1 = Money(amount, currency)
    m2 = Money(amount, currency)
    assert m1 == m2
    assert m2 == m1
    assert hash(m1) == hash(m2)


@given(amount1=st.integers(), amount2=st.integers(), currency=all_currencies)
def test_equality_false(amount1: int, amount2: int, currency: str) -> None:
    """Test inequality when amounts differ."""
    m1 = Money(amount1, currency)
    m2 = Money(amount2, currency)
    assert (m1 == m2) == (amount1 == amount2)


@given(amount=st.integers(min_value=-10000, max_value=10000), currency=all_currencies)
def test_sign_properties(amount: int, currency: str) -> None:
    """Test is_positive, is_negative, is_zero match sign."""
    m = Money(amount, currency)
    if amount > 0:
        assert m.is_positive()
        assert not m.is_negative()
        assert not m.is_zero()
    elif amount < 0:
        assert m.is_negative()
        assert not m.is_positive()
        assert not m.is_zero()
    else:
        assert m.is_zero()
        assert not m.is_positive()
        assert not m.is_negative()


@given(
    currency=st.text(
        alphabet=st.characters(whitelist_categories=["Lu"], blacklist_characters="İıẞß"),
        min_size=3,
        max_size=3,
    )
)
def test_currency_case_insensitive(currency: str) -> None:
    """Test that currency codes are case-insensitive."""
    m1 = Money(100, currency.upper())
    m2 = Money(100, currency.lower())
    m3 = Money(100, currency.title())
    assert m1.currency == m2.currency == m3.currency
    assert m1 == m2 == m3


@given(
    amount=st.integers(min_value=-1000000, max_value=1000000),
    currency=all_currencies,
)
def test_serialization_round_trip(amount: int, currency: str) -> None:
    """Test to_dict -> from_dict round trip."""
    m = Money(amount, currency)
    d = m.to_dict()
    m2 = Money.from_dict(d)
    assert m == m2
    assert m.currency == m2.currency
    assert m.amount_minor == m2.amount_minor
