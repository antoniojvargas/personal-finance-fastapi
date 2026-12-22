"""Reusable SQLAlchemy timezone expressions for PostgreSQL queries."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Date, bindparam, case, func
from sqlalchemy.sql.elements import ColumnElement


def effective_local_date_expr(
    booked_on_col: ColumnElement[Any],
    created_at_col: ColumnElement[Any],
    user_tz: str,
) -> ColumnElement[Any]:
    """Return the transaction calendar date in ``user_tz`` using ``AT TIME ZONE``.

    ``transactions.booked_on`` is a ``DATE`` column without time information, while
    ``transactions.created_at`` is a ``TIMESTAMPTZ``. When ``booked_on`` matches
    the UTC calendar date of ``created_at``, convert ``created_at`` to ``user_tz``
    via PostgreSQL ``timezone(:tz, created_at)`` (equivalent to ``AT TIME ZONE :tz``)
    so late-night entries near month boundaries stay in the user's local month.
    Explicitly backdated entries keep ``booked_on`` unchanged.
    """
    tz_param: ColumnElement[str] = bindparam("user_tz", value=user_tz)
    local_ts = func.timezone(tz_param, created_at_col)
    utc_date = func.timezone("UTC", created_at_col).cast(Date)
    return case(
        (booked_on_col == utc_date, local_ts.cast(Date)),
        else_=booked_on_col,
    )
