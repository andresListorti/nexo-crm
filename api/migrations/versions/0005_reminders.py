"""Reminder inbox, tenant timezones and restricted worker tenant discovery."""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("tenants", sa.Column(
        "timezone", sa.String(64), nullable=False,
        server_default=sa.text("'America/New_York'"),
    ))
    op.create_table(
        "reminders",
        sa.Column("id", sa.Uuid(), primary_key=True, server_default=sa.text("gen_random_uuid()")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("tenant_id", sa.Uuid(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("rule_key", sa.String(50)),
        sa.Column("deal_id", sa.Uuid()),
        sa.Column("contact_id", sa.Uuid()),
        sa.Column("activity_id", sa.Uuid()),
        sa.Column("due_on", sa.Date(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default=sa.text("'open'")),
        sa.Column("snoozed_until", sa.Date()),
        sa.Column("body", sa.Text()),
        sa.Column("provider", sa.String(50)),
        sa.Column("model", sa.String(100)),
        sa.Column("dedupe_key", sa.String(200), nullable=False),
        sa.Column("done_at", sa.DateTime(timezone=True)),
        sa.Column("done_by_user_id", sa.Uuid(), sa.ForeignKey("users.id")),
        sa.UniqueConstraint("tenant_id", "dedupe_key", name="uq_reminders_tenant_dedupe"),
        sa.ForeignKeyConstraint(["tenant_id", "deal_id"], ["deals.tenant_id", "deals.id"],
                                name="fk_reminders_tenant_deal"),
        sa.ForeignKeyConstraint(["tenant_id", "contact_id"], ["contacts.tenant_id", "contacts.id"],
                                name="fk_reminders_tenant_contact"),
        sa.ForeignKeyConstraint(["tenant_id", "activity_id"], ["activities.tenant_id", "activities.id"],
                                name="fk_reminders_tenant_activity"),
        sa.CheckConstraint("kind IN ('task_due', 'rule', 'digest')", name="ck_reminders_kind"),
        sa.CheckConstraint("status IN ('open', 'done', 'resolved')", name="ck_reminders_status"),
        sa.CheckConstraint("char_length(body) <= 4000", name="ck_reminders_body_length"),
        sa.CheckConstraint("body IS NULL OR kind = 'digest'", name="ck_reminders_digest_body"),
    )
    op.create_index("ix_reminders_tenant_status_due", "reminders", ["tenant_id", "status", "due_on"])
    predicate = "tenant_id = nullif(current_setting('app.tenant_id', true), '')::uuid"
    op.execute("ALTER TABLE reminders ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE reminders FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_isolation ON reminders USING ({predicate}) WITH CHECK ({predicate})")
    op.execute("GRANT SELECT, INSERT, UPDATE ON TABLE reminders TO nexo_app")
    # FORCE RLS also applies to the function owner; only the migration role
    # may enumerate tenants. The application role retains tenant isolation.
    op.execute("CREATE POLICY tenant_discovery ON tenants FOR SELECT TO CURRENT_USER USING (true)")
    op.execute("""
        CREATE FUNCTION nexo_tenant_ids() RETURNS SETOF uuid
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public
        AS $$ SELECT id FROM tenants ORDER BY id $$
    """)
    op.execute("REVOKE ALL ON FUNCTION nexo_tenant_ids() FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION nexo_tenant_ids() TO nexo_app")


def downgrade():
    op.execute("DROP FUNCTION nexo_tenant_ids()")
    op.execute("DROP POLICY tenant_discovery ON tenants")
    op.drop_table("reminders")
    op.drop_column("tenants", "timezone")
