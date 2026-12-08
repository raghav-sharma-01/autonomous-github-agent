"""Add GitHub identity and revocable browser sessions.

Revision ID: 0005_auth_sessions
Revises: 0004_approval_actor_optional
"""
from alembic import op
import sqlalchemy as sa

revision = "0005_auth_sessions"
down_revision = "0004_approval_actor_optional"
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.drop_index("ix_users_email", table_name="users")
    op.create_index("ix_users_email", "users", ["email"], unique=False)
    op.add_column("users", sa.Column("github_user_id", sa.Integer(), nullable=True))
    op.execute("UPDATE users SET github_user_id = -row_number FROM (SELECT id, row_number() OVER (ORDER BY id) AS row_number FROM users) legacy WHERE users.id = legacy.id")
    op.alter_column("users", "github_user_id", nullable=False)
    op.create_index("ix_users_github_user_id", "users", ["github_user_id"], unique=True)
    op.create_table("auth_sessions",
        sa.Column("id", sa.UUID(), nullable=False),
        sa.Column("user_id", sa.UUID(), nullable=False),
        sa.Column("token_hash", sa.String(length=64), nullable=False),
        sa.Column("csrf_token", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"))
    op.create_index("ix_auth_sessions_user_id", "auth_sessions", ["user_id"])
    op.create_index("ix_auth_sessions_token_hash", "auth_sessions", ["token_hash"], unique=True)
    op.create_index("ix_auth_sessions_expires_at", "auth_sessions", ["expires_at"])

def downgrade() -> None:
    op.drop_index("ix_auth_sessions_expires_at", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_token_hash", table_name="auth_sessions")
    op.drop_index("ix_auth_sessions_user_id", table_name="auth_sessions")
    op.drop_table("auth_sessions")
    op.drop_index("ix_users_github_user_id", table_name="users")
    op.drop_column("users", "github_user_id")
    op.drop_index("ix_users_email", table_name="users")
    op.create_index("ix_users_email", "users", ["email"], unique=True)
