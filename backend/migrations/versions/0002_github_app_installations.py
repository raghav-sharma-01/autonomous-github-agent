"""Persist GitHub App installation identifiers, never installation tokens.

Revision ID: 0002_github_app_installations
Revises: 0001_initial
"""
from alembic import op
import sqlalchemy as sa

revision = "0002_github_app_installations"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("github_connections", "user_id", existing_type=sa.UUID(), nullable=True)
    op.alter_column("github_connections", "credential_ref", existing_type=sa.String(length=300), nullable=True)
    op.add_column("github_connections", sa.Column("installation_id", sa.Integer(), nullable=True))
    op.add_column("github_connections", sa.Column("account_type", sa.String(length=30), server_default="Organization", nullable=False))
    op.create_index("ix_github_connections_installation_id", "github_connections", ["installation_id"], unique=True)
    op.add_column("repositories", sa.Column("github_connection_id", sa.UUID(), nullable=True))
    op.create_foreign_key("fk_repositories_github_connection_id", "repositories", "github_connections", ["github_connection_id"], ["id"], ondelete="CASCADE")
    op.create_index("ix_repositories_github_connection_id", "repositories", ["github_connection_id"])


def downgrade() -> None:
    op.drop_index("ix_repositories_github_connection_id", table_name="repositories")
    op.drop_constraint("fk_repositories_github_connection_id", "repositories", type_="foreignkey")
    op.drop_column("repositories", "github_connection_id")
    op.drop_index("ix_github_connections_installation_id", table_name="github_connections")
    op.drop_column("github_connections", "account_type")
    op.drop_column("github_connections", "installation_id")
    op.alter_column("github_connections", "credential_ref", existing_type=sa.String(length=300), nullable=False)
    op.alter_column("github_connections", "user_id", existing_type=sa.UUID(), nullable=False)
