"""CRM core schema with forced tenant isolation and append-only history."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"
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
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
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


def tenant_fk(table, target, column):
    return sa.ForeignKeyConstraint(
        ["tenant_id", column],
        [f"{target}.tenant_id", f"{target}.id"],
        name=f"fk_{table}_tenant_{target.rstrip('s')}",
    )


def upgrade():
    op.create_unique_constraint(
        "uq_contacts_tenant_id_id", "contacts", ["tenant_id", "id"]
    )
    op.create_table(
        "deals",
        *common_columns(),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("company_id", sa.Uuid()),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("amount_cents", sa.Integer(), nullable=False),
        sa.Column(
            "currency", sa.String(3), nullable=False, server_default=sa.text("'USD'")
        ),
        sa.Column("stage_key", sa.String(50), nullable=False),
        sa.Column("owner_user_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("expected_close", sa.Date()),
        sa.Column(
            "custom",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("closed_at", sa.DateTime(timezone=True)),
        sa.Column("outcome", sa.String(4)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("tenant_id", "id", name="uq_deals_tenant_id_id"),
        tenant_fk("deals", "contacts", "contact_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name="fk_deals_tenant_company",
        ),
        sa.CheckConstraint("amount_cents >= 0", name="ck_deals_amount"),
        sa.CheckConstraint("currency ~ '^[A-Z]{3}$'", name="ck_deals_currency"),
        sa.CheckConstraint("outcome IN ('won', 'lost')", name="ck_deals_outcome"),
    )
    op.create_table(
        "activities",
        *common_columns(),
        sa.Column("contact_id", sa.Uuid()),
        sa.Column("deal_id", sa.Uuid()),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True)),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        sa.Column(
            "author_user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False
        ),
        sa.Column(
            "consent_warning",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        tenant_fk("activities", "contacts", "contact_id"),
        tenant_fk("activities", "deals", "deal_id"),
        sa.CheckConstraint(
            "contact_id IS NOT NULL OR deal_id IS NOT NULL", name="ck_activities_target"
        ),
        sa.CheckConstraint(
            "type IN ('note', 'call', 'email', 'task', 'stage_change')",
            name="ck_activities_type",
        ),
        sa.CheckConstraint("char_length(body) <= 10000", name="ck_activities_body"),
    )
    op.create_table(
        "consents",
        *common_columns(),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.String(5), nullable=False),
        sa.Column("status", sa.String(7), nullable=False),
        sa.Column("source", sa.String(100), nullable=False),
        sa.Column(
            "captured_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("captured_by", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        tenant_fk("consents", "contacts", "contact_id"),
        sa.CheckConstraint(
            "channel IN ('call', 'sms', 'email')", name="ck_consents_channel"
        ),
        sa.CheckConstraint(
            "status IN ('granted', 'revoked')", name="ck_consents_status"
        ),
    )
    op.create_table(
        "audit_log",
        *common_columns(),
        sa.Column("actor_user_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.Column("action", sa.String(50), nullable=False),
        sa.Column("entity", sa.String(50), nullable=False),
        sa.Column("entity_id", sa.Uuid()),
        sa.Column(
            "diff",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column(
            "at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    for table, columns, name in (
        ("deals", ["tenant_id", "stage_key"], "ix_deals_tenant_stage"),
        (
            "activities",
            ["tenant_id", "contact_id", "created_at"],
            "ix_activities_tenant_contact_created",
        ),
        (
            "consents",
            ["tenant_id", "contact_id", "channel", "captured_at"],
            "ix_consents_tenant_contact_channel_captured",
        ),
        ("audit_log", ["tenant_id", "at"], "ix_audit_log_tenant_at"),
    ):
        op.create_index(name, table, columns)
        predicate = (
            "tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_isolation ON {table} "
            f"USING ({predicate}) WITH CHECK ({predicate})"
        )
        # Explicitly remove write grants even if an installation uses default privileges.
        op.execute(f"REVOKE ALL ON TABLE {table} FROM nexo_app")
        privileges = (
            "SELECT, INSERT"
            if table in ("consents", "audit_log")
            else "SELECT, INSERT, UPDATE"
        )
        op.execute(f"GRANT {privileges} ON TABLE {table} TO nexo_app")


def downgrade():
    for table in ("audit_log", "consents", "activities", "deals"):
        op.drop_table(table)
    op.drop_constraint("uq_contacts_tenant_id_id", "contacts", type_="unique")
