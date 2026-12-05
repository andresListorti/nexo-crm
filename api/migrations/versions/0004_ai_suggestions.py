"""Human-reviewed AI suggestions with forced tenant isolation."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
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
    # Neither constraint exists in revision 0003. This revision owns both,
    # so downgrade removes them after dropping the referencing table.
    for table in ("users", "activities"):
        op.create_unique_constraint(
            f"uq_{table}_tenant_id_id", table, ["tenant_id", "id"]
        )
    op.create_table(
        "ai_suggestions",
        *common_columns(),
        sa.Column("contact_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text()),
        sa.Column("language", sa.Text()),
        sa.Column("input_hash", sa.String(64), nullable=False),
        sa.Column("output", postgresql.JSONB(), nullable=False),
        sa.Column("provider", sa.Text(), nullable=False),
        sa.Column("model", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Text(), nullable=False),
        sa.Column(
            "status", sa.Text(), nullable=False, server_default=sa.text("'proposed'")
        ),
        sa.Column("created_by", sa.Uuid(), nullable=False),
        sa.Column("decided_by", sa.Uuid()),
        sa.Column("decided_at", sa.DateTime(timezone=True)),
        sa.Column("activity_id", sa.Uuid()),
        tenant_fk("ai_suggestions", "contacts", "contact_id"),
        sa.ForeignKeyConstraint(
            ["tenant_id", "activity_id"],
            ["activities.tenant_id", "activities.id"],
            name="fk_ai_suggestions_tenant_activity",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "created_by"],
            ["users.tenant_id", "users.id"],
            name="fk_ai_suggestions_tenant_created_by",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "decided_by"],
            ["users.tenant_id", "users.id"],
            name="fk_ai_suggestions_tenant_decided_by",
        ),
        sa.CheckConstraint(
            "kind IN ('summary', 'followup', 'score')", name="ck_ai_suggestions_kind"
        ),
        sa.CheckConstraint(
            "channel IN ('email', 'sms', 'call')", name="ck_ai_suggestions_channel"
        ),
        sa.CheckConstraint(
            "language IN ('en', 'es')", name="ck_ai_suggestions_language"
        ),
        sa.CheckConstraint(
            "status IN ('proposed', 'accepted', 'rejected')",
            name="ck_ai_suggestions_status",
        ),
    )
    op.create_index(
        "ix_ai_suggestions_tenant_created",
        "ai_suggestions",
        ["tenant_id", "created_at"],
    )
    op.create_index(
        "ix_ai_suggestions_tenant_contact_created",
        "ai_suggestions",
        ["tenant_id", "contact_id", "created_at"],
    )
    predicate = "tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
    op.execute("ALTER TABLE ai_suggestions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE ai_suggestions FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_isolation ON ai_suggestions "
        f"USING ({predicate}) WITH CHECK ({predicate})"
    )
    op.execute("REVOKE ALL ON TABLE ai_suggestions FROM nexo_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON TABLE ai_suggestions TO nexo_app")


def downgrade():
    op.drop_table("ai_suggestions")
    for table in ("activities", "users"):
        op.drop_constraint(f"uq_{table}_tenant_id_id", table, type_="unique")
