"""Foundation schema with forced tenant row-level security."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def common_columns():
    return [
        sa.Column(
            "id",
            sa.Uuid(),
            primary_key=True,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    ]


def tenant_column():
    return sa.Column(
        "tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False
    )


def custom_column():
    return sa.Column(
        "custom",
        postgresql.JSONB(),
        nullable=False,
        server_default=sa.text("'{}'::jsonb"),
    )


def upgrade():
    op.execute("CREATE EXTENSION IF NOT EXISTS pgcrypto")
    op.create_table(
        "tenants",
        *common_columns(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("pack_key", sa.String(100), nullable=False),
        sa.Column(
            "default_locale",
            sa.String(2),
            nullable=False,
            server_default=sa.text("'en'"),
        ),
    )
    op.create_table(
        "users",
        *common_columns(),
        tenant_column(),
        sa.Column("auth0_sub", sa.String(255), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.UniqueConstraint("tenant_id", "auth0_sub", name="uq_users_tenant_sub"),
    )
    op.create_index("ix_users_tenant_id", "users", ["tenant_id"])
    op.create_table(
        "companies",
        *common_columns(),
        tenant_column(),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("website", sa.String(300)),
        custom_column(),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
    )
    op.create_table(
        "contacts",
        *common_columns(),
        tenant_column(),
        sa.Column("company_id", sa.Uuid(), sa.ForeignKey("companies.id")),
        sa.Column("first_name", sa.String(100), nullable=False),
        sa.Column("last_name", sa.String(100), nullable=False),
        sa.Column("email", sa.String(320)),
        sa.Column("phone", sa.String(32)),
        sa.Column(
            "preferred_language",
            sa.String(2),
            nullable=False,
            server_default=sa.text("'en'"),
        ),
        custom_column(),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint(
            "preferred_language IN ('en', 'es')", name="ck_contacts_language"
        ),
    )
    for table in ("companies", "contacts"):
        op.create_index(
            f"ix_{table}_tenant_deleted", table, ["tenant_id", "deleted_at"]
        )

    op.execute("GRANT USAGE ON SCHEMA public TO nexo_app")
    for table in ("tenants", "users", "companies", "contacts"):
        key = "id" if table == "tenants" else "tenant_id"
        predicate = f"{key} = nullif(current_setting('app.tenant_id', true), '')::uuid"
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
        privileges = "SELECT" if table == "tenants" else "SELECT, INSERT, UPDATE"
        op.execute(f"GRANT {privileges} ON TABLE {table} TO nexo_app")


def downgrade():
    for table in ("contacts", "companies", "users", "tenants"):
        op.drop_table(table)
    # pgcrypto and schema USAGE may be shared with other migrations; keep them.
