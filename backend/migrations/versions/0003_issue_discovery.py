"""Persist issue discussions and polling state.

Revision ID: 0003_issue_discovery
Revises: 0002_github_app_installations
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0003_issue_discovery"
down_revision = "0002_github_app_installations"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("repositories", sa.Column("last_issue_sync_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("repositories", sa.Column("last_issue_sync_error", sa.Text(), nullable=True))
    op.add_column("issues", sa.Column("comments_json", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False))
    op.alter_column("issues", "comments_json", server_default=None)
    op.create_unique_constraint("uq_issues_repository_github_issue", "issues", ["repository_id", "github_issue_id"])


def downgrade() -> None:
    op.drop_constraint("uq_issues_repository_github_issue", "issues", type_="unique")
    op.drop_column("issues", "comments_json")
    op.drop_column("repositories", "last_issue_sync_error")
    op.drop_column("repositories", "last_issue_sync_at")
