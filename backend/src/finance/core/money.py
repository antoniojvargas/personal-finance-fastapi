import re
from dataclasses import dataclass
from decimal import ROUND_HALF_EVEN, Decimal
from typing import ClassVar

_TRAILING_CURRENCY_RE = re.compile(r"^(.*\S)\s+([A-Za-z]{3})$")
_WHITESPACE_GROUPS = (" ", "\u00a0", "\u202f")
_APOSTROPHE_GROUPS = ("'", "\u2019")
_COMMA_DECIMAL_DOT_GROUP_LOCALES = frozenset(
    {
        "es-es",
        "es-ar",
        "es-cl",
        "es-co",
        "es-uy",
        "de-de",
        "de-at",
        "it-it",
        "pt-br",
        "pt-pt",
        "nl-nl",
        "da-dk",
    }
)
_COMMA_DECIMAL_SPACE_GROUP_LOCALES = frozenset(
    {
        "fr-fr",
        "fr-ca",
        "fr-be",
        "pl-pl",
        "sv-se",
        "fi-fi",
        "cs-cz",
        "ru-ru",
    }
)
_DOT_DECIMAL_APOSTROPHE_GROUP_LOCALES = frozenset({"de-ch", "fr-ch", "it-ch"})


def _get_locale_separators(locale: str) -> tuple[str, tuple[str, ...]]:
    """Return (decimal_separator, group_separators) for a locale tag."""
    normalized = locale.strip().replace("_", "-").lower()
    if normalized in _COMMA_DECIMAL_DOT_GROUP_LOCALES:
        return ",", (".",)
    if normalized in _COMMA_DECIMAL_SPACE_GROUP_LOCALES:
        return ",", _WHITESPACE_GROUPS
    if normalized in _DOT_DECIMAL_APOSTROPHE_GROUP_LOCALES:
        return ".", _APOSTROPHE_GROUPS
    return ".", (",",)


def _normalize_amount_for_locale(amount_str: str, locale: str) -> str:
    """Normalize a localized amount string to plain canonical decimal notation."""
    decimal_sep, group_seps = _get_locale_separators(locale)
    normalized = amount_str.strip()
    for sep in group_seps:
        normalized = normalized.replace(sep, "")
    if decimal_sep != ".":
        if "." in normalized:
            raise ValueError(f"Invalid amount format: {amount_str!r}")
        normalized = normalized.replace(decimal_sep, ".")
    if normalized.count(".") > 1:
        raise ValueError(f"Invalid amount format: {amount_str!r}")
    return normalized


@dataclass(frozen=True, slots=True)
class Money:
    """
    Immutable money value object.

    Amounts are stored in minor units (cents, eurocents, etc.) as integers
    to avoid floating-point precision errors. Currency is stored as ISO 4217
    3-letter code.

    The sign of amount_minor indicates direction:
    - positive = income/money in
    - negative = expense/money out
    """

    amount_minor: int
    currency: str

    # Currency decimal places (ISO 4217)
    _CURRENCY_DECIMALS: ClassVar[dict[str, int]] = {
        # 0 decimals
        "JPY": 0,
        "KRW": 0,
        "VND": 0,
        "CLP": 0,
        "PYG": 0,
        # 2 decimals (most currencies)
        "USD": 2,
        "EUR": 2,
        "GBP": 2,
        "CAD": 2,
        "AUD": 2,
        "CHF": 2,
        "CNY": 2,
        "MXN": 2,
        "BRL": 2,
        "ARS": 2,
        "COP": 2,
        "PEN": 2,
        "UYU": 2,
        # 3 decimals
        "KWD": 3,
        "BHD": 3,
        "OMR": 3,
        "JOD": 3,
        "TND": 3,
        "LYD": 3,
    }

    # Default decimals for unknown currencies
    _DEFAULT_DECIMALS: ClassVar[int] = 2

    def __post_init__(self) -> None:
        if isinstance(self.amount_minor, bool) or not isinstance(self.amount_minor, int):
            raise TypeError(f"amount_minor must be int, got {type(self.amount_minor).__name__}")
        if not isinstance(self.currency, str):
            raise TypeError(f"currency must be str, got {type(self.currency).__name__}")
        if len(self.currency) != 3:
            raise ValueError(f"currency must be 3-letter ISO 4217 code, got {self.currency!r}")
        object.__setattr__(self, "currency", self.currency.casefold().upper())

    @classmethod
    def get_decimals(cls, currency: str) -> int:
        """Get decimal places for a currency."""
        return cls._CURRENCY_DECIMALS.get(currency.casefold().upper(), cls._DEFAULT_DECIMALS)

    def __add__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            return NotImplemented
        if self.currency != other.currency:
            raise ValueError(
                f"Cannot add Money with different currencies: {self.currency} + {other.currency}"
            )
        return Money(self.amount_minor + other.amount_minor, self.currency)

    def __sub__(self, other: "Money") -> "Money":
        if not isinstance(other, Money):
            return NotImplemented
        if self.currency != other.currency:
            raise ValueError(
                "Cannot subtract Money with different currencies: "
                f"{self.currency} - {other.currency}"
            )
        return Money(self.amount_minor - other.amount_minor, self.currency)

    def __neg__(self) -> "Money":
        return Money(-self.amount_minor, self.currency)

    def __mul__(self, factor: int) -> "Money":
        if isinstance(factor, bool) or not isinstance(factor, int):
            return NotImplemented
        return Money(self.amount_minor * factor, self.currency)

    __rmul__ = __mul__

    def __truediv__(self, divisor: int) -> "Money":
        if isinstance(divisor, bool) or not isinstance(divisor, int):
            return NotImplemented
        if divisor == 0:
            raise ZeroDivisionError("Cannot divide Money by zero")
        # Exact decimal division with banker's rounding (round half to even).
        quotient = (Decimal(self.amount_minor) / Decimal(divisor)).quantize(
            Decimal("1"), rounding=ROUND_HALF_EVEN
        )
        return Money(int(quotient), self.currency)

    def abs(self) -> "Money":
        return Money(abs(self.amount_minor), self.currency)

    def is_positive(self) -> bool:
        return self.amount_minor > 0

    def is_negative(self) -> bool:
        return self.amount_minor < 0

    def is_zero(self) -> bool:
        return self.amount_minor == 0

    def format(self, locale: str = "en_US") -> str:
        """
        Format the amount according to locale and currency decimals.

        Uses Decimal for precise formatting with correct decimal places.
        """
        decimals = self.get_decimals(self.currency)
        if decimals == 0:
            return f"{self.amount_minor} {self.currency}"

        # Convert minor units to major units using Decimal for precision
        major = Decimal(self.amount_minor) / Decimal(10**decimals)
        # Format with exactly the required decimal places
        formatted = f"{major:.{decimals}f}"
        return f"{formatted} {self.currency}"

    @classmethod
    def parse(cls, text: str, currency: str | None = None, locale: str = "en-US") -> "Money":
        """
        Parse money from text string using locale-aware separators.

        Expected format: "<amount> [CURRENCY]" where amount may contain
        grouping and decimal separators according to locale.
        """
        text = text.strip()
        if not text:
            raise ValueError("Empty money string")

        # Peel trailing 3-letter currency code even when amount contains space grouping.
        match = _TRAILING_CURRENCY_RE.match(text)
        if match:
            amount_str = match.group(1)
            curr = match.group(2).casefold().upper()
            if currency is not None and curr != currency.casefold().upper():
                raise ValueError(f"Currency mismatch: {curr} != {currency}")
        else:
            if currency is None:
                raise ValueError("Currency must be provided when not in string")
            amount_str = text
            curr = currency.casefold().upper()

        # Reject unrelated whitespace inside amounts (only valid space grouping allowed).
        _decimal_sep, group_seps = _get_locale_separators(locale)
        if any(ch.isspace() and ch not in group_seps for ch in amount_str):
            raise ValueError(f"Invalid money format: {text!r}")

        decimals = cls.get_decimals(curr)
        normalized = _normalize_amount_for_locale(amount_str, locale)
        if not re.fullmatch(r"[+-]?\d+(?:\.\d+)?", normalized):
            raise ValueError(f"Invalid money format: {text!r}")

        try:
            amount = Decimal(normalized)
        except Exception as e:
            raise ValueError(f"Invalid amount format: {amount_str!r}") from e

        if decimals > 0:
            multiplier = Decimal(10**decimals)
            amount_minor = int(
                (amount * multiplier).quantize(Decimal("1"), rounding=ROUND_HALF_EVEN)
            )
        else:
            amount_minor = int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_EVEN))

        return cls(amount_minor, curr)

    def to_dict(self) -> dict[str, int | str]:
        """Serialize to dictionary for JSON."""
        return {
            "amount_minor": self.amount_minor,
            "currency": self.currency,
        }

    @classmethod
    def from_dict(cls, data: dict[str, int | str]) -> "Money":
        """Deserialize from dictionary."""
        return cls(int(data["amount_minor"]), str(data["currency"]))

    def __str__(self) -> str:
        return self.format()

    def __repr__(self) -> str:
        return f"Money(amount_minor={self.amount_minor}, currency={self.currency!r})"
