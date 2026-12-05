"""Enforce company/contact tenant consistency at the database boundary."""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_unique_constraint(
        "uq_companies_tenant_id_id", "companies", ["tenant_id", "id"]
    )
    op.drop_constraint("contacts_company_id_fkey", "contacts", type_="foreignkey")
    op.create_foreign_key(
        "fk_contacts_tenant_company",
        "contacts",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
    )


def downgrade():
    op.drop_constraint("fk_contacts_tenant_company", "contacts", type_="foreignkey")
    op.create_foreign_key(
        "contacts_company_id_fkey", "contacts", "companies", ["company_id"], ["id"]
    )
    op.drop_constraint("uq_companies_tenant_id_id", "companies", type_="unique")
