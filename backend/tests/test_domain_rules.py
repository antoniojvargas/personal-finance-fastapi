"""Table-driven tests for pure domain rules (no I/O)."""

from uuid import UUID

import pytest

from finance.core.domain_rules import (
    calculate_budget_remaining,
    normalize_description,
    normalize_description_for_matching,
    validate_amount_sign_for_category,
    validate_transfer_accounts,
    validate_transfer_amounts,
    validate_transfer_category_kind,
)
from finance.core.errors import ValidationError

ACC_A = UUID("00000000-0000-0000-0000-000000000001")
ACC_B = UUID("00000000-0000-0000-0000-000000000002")


@pytest.mark.parametrize(
    ("category_kind", "amount_minor", "expected_error"),
    [
        ("expense", -1500, None),
        ("expense", 0, None),
        ("expense", 1, "Expense category cannot have positive amount"),
        ("expense", 2500, "Expense category cannot have positive amount"),
        ("income", 2500, None),
        ("income", 0, None),
        ("income", -1, "Income category cannot have negative amount"),
        ("income", -500, "Income category cannot have negative amount"),
        ("other", -100, None),
        ("other", 100, None),
    ],
)
def test_validate_amount_sign_for_category(
    category_kind: str,
    amount_minor: int,
    expected_error: str | None,
) -> None:
    if expected_error is None:
        validate_amount_sign_for_category(category_kind, amount_minor)
    else:
        with pytest.raises(ValidationError, match=expected_error):
            validate_amount_sign_for_category(category_kind, amount_minor)


@pytest.mark.parametrize(
    ("from_account_id", "to_account_id", "expected_error"),
    [
        (ACC_A, ACC_B, None),
        (ACC_B, ACC_A, None),
        (ACC_A, ACC_A, "Cannot transfer to the same account"),
    ],
)
def test_validate_transfer_accounts(
    from_account_id: UUID,
    to_account_id: UUID,
    expected_error: str | None,
) -> None:
    if expected_error is None:
        validate_transfer_accounts(from_account_id, to_account_id)
    else:
        with pytest.raises(ValidationError, match=expected_error):
            validate_transfer_accounts(from_account_id, to_account_id)


@pytest.mark.parametrize(
    ("from_amount_minor", "to_amount_minor", "include_hint", "expected_error"),
    [
        (-1000, 1000, True, None),
        (-1000, 950, True, None),
        (None, None, False, None),
        (-500, None, False, None),
        (None, 500, False, None),
        (0, 1000, True, r"from_amount_minor must be negative \(money out\)"),
        (100, 1000, True, r"from_amount_minor must be negative \(money out\)"),
        (0, None, False, r"^from_amount_minor must be negative$"),
        (-1000, 0, True, r"to_amount_minor must be positive \(money in\)"),
        (-1000, -100, True, r"to_amount_minor must be positive \(money in\)"),
        (None, 0, False, r"^to_amount_minor must be positive$"),
    ],
)
def test_validate_transfer_amounts(
    from_amount_minor: int | None,
    to_amount_minor: int | None,
    include_hint: bool,
    expected_error: str | None,
) -> None:
    if expected_error is None:
        validate_transfer_amounts(
            from_amount_minor,
            to_amount_minor,
            include_direction_hint=include_hint,
        )
    else:
        with pytest.raises(ValidationError, match=expected_error):
            validate_transfer_amounts(
                from_amount_minor,
                to_amount_minor,
                include_direction_hint=include_hint,
            )


@pytest.mark.parametrize(
    ("category_kind", "expected_error"),
    [
        ("expense", None),
        ("income", "Transfer category must be an expense category"),
    ],
)
def test_validate_transfer_category_kind(
    category_kind: str,
    expected_error: str | None,
) -> None:
    if expected_error is None:
        validate_transfer_category_kind(category_kind)
    else:
        with pytest.raises(ValidationError, match=expected_error):
            validate_transfer_category_kind(category_kind)


@pytest.mark.parametrize(
    ("limit_minor", "spent_minor", "expected_remaining"),
    [
        (50000, 0, 50000),
        (50000, 12345, 37655),
        (50000, 50000, 0),
        (50000, 62500, -12500),
        (0, 0, 0),
        (0, 100, -100),
    ],
)
def test_calculate_budget_remaining(
    limit_minor: int,
    spent_minor: int,
    expected_remaining: int,
) -> None:
    assert calculate_budget_remaining(limit_minor, spent_minor) == expected_remaining


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("   ", ""),
        ("Coffee   Shop", "coffee shop"),
        ("  Super\t\tMarket\nS.L.  ", "super market s.l."),
        ("Café   Central", "café central"),
        ("AMAZON.ES", "amazon.es"),
    ],
)
def test_normalize_description(raw: str, expected: str) -> None:
    assert normalize_description(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("   ", ""),
        ("Café   Central", "cafe central"),
        ("  NÓMINA\tEMPRESA  S.L. ", "nomina empresa s.l."),
        ("ÁÉÍÓÚ ñ", "aeiou n"),
        ("Supermercado\nDía", "supermercado dia"),
    ],
)
def test_normalize_description_for_matching(raw: str, expected: str) -> None:
    assert normalize_description_for_matching(raw) == expected
