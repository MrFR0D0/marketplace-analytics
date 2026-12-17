"""Tables of goods accounting.

Money is stored in kopecks as an integer, so sums are always exact.
"""

from datetime import date
from enum import StrEnum
from typing import Annotated

from sqlalchemy import BigInteger, CheckConstraint, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from marketplace_analytics.core.orm import Base

Kopecks = Annotated[int, mapped_column(BigInteger)]
"""A column with an amount of money."""


class ExpenseKind(StrEnum):
    """Kinds of expenses that are attributed to a sale."""

    COMMISSION = "commission"
    LOGISTICS = "logistics"
    ADVERTISING = "advertising"


class Product(Base):
    """A product of the company. One row for all marketplaces."""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), unique=True)


class Marketplace(Base):
    """A marketplace. A new one is a new row, not a change of the schema."""

    __tablename__ = "marketplaces"

    code: Mapped[str] = mapped_column(String(20), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)


class Listing(Base):
    """The identifier that a marketplace uses for our product."""

    __tablename__ = "listings"
    __table_args__ = (UniqueConstraint("marketplace_code", "external_sku"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"), index=True)
    marketplace_code: Mapped[str] = mapped_column(ForeignKey("marketplaces.code"))
    external_sku: Mapped[str] = mapped_column(String(100))


class Receipt(Base):
    """A batch of one product bought at one price."""

    __tablename__ = "receipts"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_cost >= 0", name="unit_cost_not_negative"),
        Index(None, "product_id", "received_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    received_on: Mapped[date]
    quantity: Mapped[int]
    unit_cost: Mapped[Kopecks]


class Sale(Base):
    """A sale on a marketplace. `external_id` is empty for a sale entered by hand."""

    __tablename__ = "sales"
    __table_args__ = (
        CheckConstraint("quantity > 0", name="quantity_positive"),
        CheckConstraint("unit_price >= 0", name="unit_price_not_negative"),
        UniqueConstraint("marketplace_code", "external_id"),
        Index(None, "product_id", "sold_on"),
        Index(None, "sold_on"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    marketplace_code: Mapped[str] = mapped_column(ForeignKey("marketplaces.code"))
    sold_on: Mapped[date]
    quantity: Mapped[int]
    unit_price: Mapped[Kopecks]
    external_id: Mapped[str | None] = mapped_column(String(100))

    expenses: Mapped[list[Expense]] = relationship(cascade="all, delete-orphan")


class Expense(Base):
    """An expense that belongs to a sale."""

    __tablename__ = "expenses"
    __table_args__ = (
        CheckConstraint("amount >= 0", name="amount_not_negative"),
        UniqueConstraint("sale_id", "kind"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    amount: Mapped[Kopecks]


class FifoAllocation(Base):
    """How many items of a sale were taken from a receipt.

    The table is derived: it is rebuilt from receipts and sales and can be deleted without losing data.
    """

    __tablename__ = "fifo_allocations"
    __table_args__ = (CheckConstraint("quantity > 0", name="quantity_positive"),)

    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"), primary_key=True)
    receipt_id: Mapped[int] = mapped_column(ForeignKey("receipts.id"), primary_key=True, index=True)
    quantity: Mapped[int]
