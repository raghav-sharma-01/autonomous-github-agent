"""Allow locally recorded human decisions before user login is implemented.

Revision ID: 0004_approval_actor_optional
Revises: 0003_issue_discovery
"""
from alembic import op
import sqlalchemy as sa

revision = "0004_approval_actor_optional"
down_revision = "0003_issue_discovery"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.alter_column("approval_records", "user_id", existing_type=sa.UUID(), nullable=True)


def downgrade() -> None:
    op.alter_column("approval_records", "user_id", existing_type=sa.UUID(), nullable=False)
