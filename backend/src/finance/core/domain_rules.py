"""Pure domain rules with no I/O or database dependencies."""

import re
import unicodedata
from uuid import UUID

from finance.core.errors import ValidationError

_WHITESPACE_RE = re.compile(r"\s+")


def validate_amount_sign_for_category(category_kind: str, amount_minor: int) -> None:
    """Validate that a transaction amount sign matches the category kind."""
    if category_kind == "expense" and amount_minor > 0:
        raise ValidationError("Expense category cannot have positive amount")
    if category_kind == "income" and amount_minor < 0:
        raise ValidationError("Income category cannot have negative amount")


def validate_transfer_accounts(from_account_id: UUID, to_account_id: UUID) -> None:
    """Ensure a transfer moves money between two distinct accounts."""
    if from_account_id == to_account_id:
        raise ValidationError("Cannot transfer to the same account")


def validate_transfer_amounts(
    from_amount_minor: int | None,
    to_amount_minor: int | None,
    *,
    include_direction_hint: bool = False,
) -> None:
    """Validate transfer leg signs (source negative, destination positive)."""
    if from_amount_minor is not None and from_amount_minor >= 0:
        message = (
            "from_amount_minor must be negative (money out)"
            if include_direction_hint
            else "from_amount_minor must be negative"
        )
        raise ValidationError(message)
    if to_amount_minor is not None and to_amount_minor <= 0:
        message = (
            "to_amount_minor must be positive (money in)"
            if include_direction_hint
            else "to_amount_minor must be positive"
        )
        raise ValidationError(message)


def validate_transfer_category_kind(category_kind: str) -> None:
    """Ensure a transfer category is not an income category."""
    if category_kind == "income":
        raise ValidationError("Transfer category must be an expense category")


def calculate_budget_remaining(limit_minor: int, spent_minor: int) -> int:
    """Calculate remaining budget in minor units (negative when overspent)."""
    return limit_minor - spent_minor


def normalize_description(description: str) -> str:
    """Normalize a description for import hash deduplication.

    Lowercases, strips outer whitespace, and collapses internal whitespace.
    Preserves accents so historical import hashes remain unchanged.
    """
    if not description:
        return ""
    return _WHITESPACE_RE.sub(" ", description.lower().strip())


def normalize_description_for_matching(text: str) -> str:
    """Normalize text for rule matching.

    Strips accents (NFD + remove combining marks), lowercases, collapses
    whitespace, and strips outer whitespace.
    """
    if not text:
        return ""
    decomposed = unicodedata.normalize("NFD", text)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return _WHITESPACE_RE.sub(" ", without_accents.lower()).strip()


__all__ = [
    "calculate_budget_remaining",
    "normalize_description",
    "normalize_description_for_matching",
    "validate_amount_sign_for_category",
    "validate_transfer_accounts",
    "validate_transfer_amounts",
    "validate_transfer_category_kind",
]
