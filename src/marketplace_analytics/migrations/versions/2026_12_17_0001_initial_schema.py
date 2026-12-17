"""initial schema

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op

revision: str = "0001"
down_revision: str | None = None
branch_labels: str | None = None
depends_on: str | None = None

# The only definition of profit in the system: one row is one sale. Cost and expenses are added up in subqueries
# before the join; joined directly, they would multiply each other's rows.
SALE_PROFIT_VIEW = """
CREATE VIEW sale_profit AS
SELECT
    s.id                                      AS sale_id,
    s.sold_on,
    s.product_id,
    p.name                                    AS product_name,
    s.marketplace_code,
    m.name                                    AS marketplace_name,
    s.external_id,
    s.quantity,
    s.unit_price,
    s.quantity * s.unit_price                 AS revenue,
    c.cost,
    COALESCE(e.commission, 0)                 AS commission,
    COALESCE(e.logistics, 0)                  AS logistics,
    COALESCE(e.advertising, 0)                AS advertising,
    s.quantity * s.unit_price - c.cost - COALESCE(e.total, 0) AS profit
FROM sales AS s
JOIN products AS p ON p.id = s.product_id
JOIN marketplaces AS m ON m.code = s.marketplace_code
LEFT JOIN (
    SELECT a.sale_id, SUM(a.quantity * r.unit_cost) AS cost
    FROM fifo_allocations AS a
    JOIN receipts AS r ON r.id = a.receipt_id
    GROUP BY a.sale_id
) AS c ON c.sale_id = s.id
LEFT JOIN (
    SELECT
        sale_id,
        SUM(CASE WHEN kind = 'commission' THEN amount ELSE 0 END)  AS commission,
        SUM(CASE WHEN kind = 'logistics' THEN amount ELSE 0 END)   AS logistics,
        SUM(CASE WHEN kind = 'advertising' THEN amount ELSE 0 END) AS advertising,
        SUM(amount)                                                AS total
    FROM expenses
    GROUP BY sale_id
) AS e ON e.sale_id = s.id
"""


def upgrade() -> None:
    """Apply the migration."""
    op.create_table(
        "marketplaces",
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.PrimaryKeyConstraint("code", name=op.f("pk_marketplaces")),
        sa.UniqueConstraint("name", name=op.f("uq_marketplaces_name")),
    )
    op.create_table(
        "products",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_products")),
        sa.UniqueConstraint("name", name=op.f("uq_products_name")),
    )
    op.create_table(
        "listings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("marketplace_code", sa.String(length=20), nullable=False),
        sa.Column("external_sku", sa.String(length=100), nullable=False),
        sa.ForeignKeyConstraint(
            ["marketplace_code"], ["marketplaces.code"], name=op.f("fk_listings_marketplace_code_marketplaces")
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name=op.f("fk_listings_product_id_products")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_listings")),
        sa.UniqueConstraint("marketplace_code", "external_sku", name=op.f("uq_listings_marketplace_code_external_sku")),
    )
    with op.batch_alter_table("listings", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_listings_product_id"), ["product_id"], unique=False)

    op.create_table(
        "receipts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("received_on", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_receipts_quantity_positive")),
        sa.CheckConstraint("unit_cost >= 0", name=op.f("ck_receipts_unit_cost_not_negative")),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name=op.f("fk_receipts_product_id_products")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_receipts")),
    )
    with op.batch_alter_table("receipts", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_receipts_product_id_received_on"), ["product_id", "received_on"], unique=False
        )

    op.create_table(
        "sales",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("product_id", sa.Integer(), nullable=False),
        sa.Column("marketplace_code", sa.String(length=20), nullable=False),
        sa.Column("sold_on", sa.Date(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price", sa.BigInteger(), nullable=False),
        sa.Column("external_id", sa.String(length=100), nullable=True),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_sales_quantity_positive")),
        sa.CheckConstraint("unit_price >= 0", name=op.f("ck_sales_unit_price_not_negative")),
        sa.ForeignKeyConstraint(
            ["marketplace_code"], ["marketplaces.code"], name=op.f("fk_sales_marketplace_code_marketplaces")
        ),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], name=op.f("fk_sales_product_id_products")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sales")),
        sa.UniqueConstraint("marketplace_code", "external_id", name=op.f("uq_sales_marketplace_code_external_id")),
    )
    with op.batch_alter_table("sales", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_sales_product_id_sold_on"), ["product_id", "sold_on"], unique=False)
        batch_op.create_index(batch_op.f("ix_sales_sold_on"), ["sold_on"], unique=False)

    op.create_table(
        "sync_runs",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("marketplace_code", sa.String(length=20), nullable=False),
        sa.Column("started_at", sa.DateTime(), nullable=False),
        sa.Column("date_from", sa.Date(), nullable=False),
        sa.Column("date_to", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("received", sa.Integer(), nullable=False),
        sa.Column("created", sa.Integer(), nullable=False),
        sa.Column("updated", sa.Integer(), nullable=False),
        sa.Column("unchanged", sa.Integer(), nullable=False),
        sa.Column("rejected", sa.Integer(), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["marketplace_code"], ["marketplaces.code"], name=op.f("fk_sync_runs_marketplace_code_marketplaces")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_sync_runs")),
    )
    op.create_table(
        "expenses",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sale_id", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(length=30), nullable=False),
        sa.Column("amount", sa.BigInteger(), nullable=False),
        sa.CheckConstraint("amount >= 0", name=op.f("ck_expenses_amount_not_negative")),
        sa.ForeignKeyConstraint(["sale_id"], ["sales.id"], name=op.f("fk_expenses_sale_id_sales"), ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_expenses")),
        sa.UniqueConstraint("sale_id", "kind", name=op.f("uq_expenses_sale_id_kind")),
    )
    op.create_table(
        "fifo_allocations",
        sa.Column("sale_id", sa.Integer(), nullable=False),
        sa.Column("receipt_id", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.CheckConstraint("quantity > 0", name=op.f("ck_fifo_allocations_quantity_positive")),
        sa.ForeignKeyConstraint(["receipt_id"], ["receipts.id"], name=op.f("fk_fifo_allocations_receipt_id_receipts")),
        sa.ForeignKeyConstraint(
            ["sale_id"], ["sales.id"], name=op.f("fk_fifo_allocations_sale_id_sales"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("sale_id", "receipt_id", name=op.f("pk_fifo_allocations")),
    )
    with op.batch_alter_table("fifo_allocations", schema=None) as batch_op:
        batch_op.create_index(batch_op.f("ix_fifo_allocations_receipt_id"), ["receipt_id"], unique=False)

    op.create_table(
        "raw_operations",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("sync_run_id", sa.Integer(), nullable=False),
        sa.Column("marketplace_code", sa.String(length=20), nullable=False),
        sa.Column("external_id", sa.String(length=100), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=20), nullable=False),
        sa.Column("error", sa.Text(), nullable=True),
        sa.Column("received_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(
            ["marketplace_code"], ["marketplaces.code"], name=op.f("fk_raw_operations_marketplace_code_marketplaces")
        ),
        sa.ForeignKeyConstraint(
            ["sync_run_id"], ["sync_runs.id"], name=op.f("fk_raw_operations_sync_run_id_sync_runs")
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_raw_operations")),
        sa.UniqueConstraint(
            "marketplace_code",
            "external_id",
            "version",
            name=op.f("uq_raw_operations_marketplace_code_external_id_version"),
        ),
    )
    op.execute(SALE_PROFIT_VIEW)


def downgrade() -> None:
    """Revert the migration."""
    op.execute("DROP VIEW sale_profit")
    op.drop_table("raw_operations")
    with op.batch_alter_table("fifo_allocations", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_fifo_allocations_receipt_id"))

    op.drop_table("fifo_allocations")
    op.drop_table("expenses")
    op.drop_table("sync_runs")
    with op.batch_alter_table("sales", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_sales_sold_on"))
        batch_op.drop_index(batch_op.f("ix_sales_product_id_sold_on"))

    op.drop_table("sales")
    with op.batch_alter_table("receipts", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_receipts_product_id_received_on"))

    op.drop_table("receipts")
    with op.batch_alter_table("listings", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_listings_product_id"))

    op.drop_table("listings")
    op.drop_table("products")
    op.drop_table("marketplaces")
