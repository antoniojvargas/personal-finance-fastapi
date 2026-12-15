import uuid
from datetime import UTC, datetime

from sqlalchemy import DateTime, MetaData
from sqlalchemy.dialects.postgresql import UUID as PG_UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

# Naming convention for constraints (required for stable Alembic migrations)
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


def generate_uuid7() -> uuid.UUID:
    """
    Generate a UUID v7 (timestamp-based, sortable).

    UUID v7 format: 48-bit Unix timestamp (ms) + 6-bit version/variant + 74 random bits.
    This provides better index locality than random UUIDs.
    """
    # Get current time in milliseconds since Unix epoch
    timestamp_ms = int(datetime.now(UTC).timestamp() * 1000)

    # UUID v7 structure:
    # bytes 0-5: 48-bit timestamp (big-endian)
    # byte 6: version (7) in upper 4 bits + top 4 bits of random
    # byte 7: variant (10) in upper 2 bits + rest of random
    # bytes 8-15: remaining 74 random bits

    # Pack timestamp into 6 bytes (48 bits)
    timestamp_bytes = timestamp_ms.to_bytes(6, byteorder="big")

    # Generate 10 random bytes for the rest
    random_bytes = uuid.uuid4().bytes[6:]

    # Construct UUID v7 bytes
    # byte 6: version (0111 = 7) << 4 | random[0] >> 4
    # byte 7: variant (10) << 6 | random[0] & 0x0F | random[1] >> 4
    version_byte = (7 << 4) | (random_bytes[0] >> 4)
    variant_byte = (0b10 << 6) | ((random_bytes[0] & 0x0F) << 2) | (random_bytes[1] >> 4)

    uuid_bytes = (
        timestamp_bytes
        + bytes([version_byte, variant_byte])
        + random_bytes[2:]
    )

    return uuid.UUID(bytes=uuid_bytes)


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    @declared_attr.directive
    def __tablename__(cls) -> str:
        return cls.__name__.lower()


class UUIDMixin:
    """Mixin for UUID v7 primary key (generated in application)."""

    id: Mapped[uuid.UUID] = mapped_column(
        PG_UUID(as_uuid=True),
        primary_key=True,
        default=generate_uuid7,
        init=False,
    )


class TimestampMixin:
    """Mixin for created_at and updated_at timestamps."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
        init=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        onupdate=lambda: datetime.now(UTC),
        nullable=False,
        init=False,
    )


class IDTimestampMixin(UUIDMixin, TimestampMixin):
    """Combined mixin for id, created_at, updated_at."""
    pass


# Optional: Base class with MappedAsDataclass for models that want dataclass behavior
class DataClassBase(Base):
    """Base class with MappedAsDataclass enabled for dataclass-like models."""

    __abstract__ = True

    # This enables dataclass-like behavior (auto __init__, __repr__, etc.)
    # Models inheriting from this will have dataclass features
    # Note: Requires SQLAlchemy 2.0+ and Python 3.10+
    # Enable per-model by inheriting from DataClassBase instead of Base