"""Initial lifecycle schema.

Revision ID: 0001_initial
Revises:
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade() -> None:
    op.create_table("users", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("email", sa.String(320), nullable=False), sa.Column("display_name", sa.String(200)), sa.Column("is_active", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_users_email", "users", ["email"], unique=True)
    op.create_table("github_connections", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False), sa.Column("github_user_id", sa.Integer(), nullable=False), sa.Column("login", sa.String(100), nullable=False), sa.Column("credential_ref", sa.String(300), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_github_connections_user_id", "github_connections", ["user_id"])
    op.create_index("ix_github_connections_github_user_id", "github_connections", ["github_user_id"])
    op.create_table("organizations", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("connection_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("github_connections.id", ondelete="CASCADE"), nullable=False), sa.Column("github_org_id", sa.Integer(), nullable=False), sa.Column("login", sa.String(100), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_organizations_connection_id", "organizations", ["connection_id"])
    op.create_table("repositories", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("organization_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("organizations.id", ondelete="SET NULL")), sa.Column("github_repo_id", sa.Integer(), nullable=False), sa.Column("full_name", sa.String(300), nullable=False), sa.Column("default_branch", sa.String(200), nullable=False), sa.Column("is_enabled", sa.Boolean(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_repositories_github_repo_id", "repositories", ["github_repo_id"], unique=True)
    op.create_index("ix_repositories_full_name", "repositories", ["full_name"])
    op.create_index("ix_repositories_organization_id", "repositories", ["organization_id"])
    op.create_table("issues", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("repository_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("repositories.id", ondelete="CASCADE"), nullable=False), sa.Column("github_issue_id", sa.Integer(), nullable=False), sa.Column("number", sa.Integer(), nullable=False), sa.Column("title", sa.String(500), nullable=False), sa.Column("body", sa.Text()), sa.Column("state", sa.String(30), nullable=False), sa.Column("processing_status", sa.String(40), nullable=False), sa.Column("labels", postgresql.JSONB(), nullable=False), sa.Column("metadata_json", postgresql.JSONB(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_issues_repository_id", "issues", ["repository_id"])
    op.create_index("ix_issues_github_issue_id", "issues", ["github_issue_id"])
    op.create_index("ix_issues_processing_status", "issues", ["processing_status"])
    op.create_table("agent_executions", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("issue_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("issues.id", ondelete="CASCADE"), nullable=False), sa.Column("status", sa.String(40), nullable=False), sa.Column("current_stage", sa.String(80)), sa.Column("state_json", postgresql.JSONB(), nullable=False), sa.Column("error_summary", sa.Text()), sa.Column("started_at", sa.DateTime(timezone=True)), sa.Column("finished_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_agent_executions_issue_id", "agent_executions", ["issue_id"])
    op.create_index("ix_agent_executions_status", "agent_executions", ["status"])
    op.create_table("execution_logs", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False), sa.Column("level", sa.String(20), nullable=False), sa.Column("stage", sa.String(80)), sa.Column("message", sa.Text(), nullable=False), sa.Column("details", postgresql.JSONB(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_execution_logs_execution_id", "execution_logs", ["execution_id"])
    op.create_table("code_changes", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False), sa.Column("branch_name", sa.String(250), nullable=False), sa.Column("diff", sa.Text(), nullable=False), sa.Column("files_changed", postgresql.JSONB(), nullable=False), sa.Column("status", sa.String(30), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_code_changes_execution_id", "code_changes", ["execution_id"])
    op.create_table("test_results", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False), sa.Column("command", sa.Text(), nullable=False), sa.Column("exit_code", sa.Integer()), sa.Column("passed", sa.Boolean()), sa.Column("output", sa.Text(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_test_results_execution_id", "test_results", ["execution_id"])
    op.create_table("approval_records", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False), sa.Column("user_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("users.id"), nullable=False), sa.Column("decision", sa.String(20), nullable=False), sa.Column("scope", sa.String(40), nullable=False), sa.Column("comment", sa.Text()), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_approval_records_execution_id", "approval_records", ["execution_id"])
    op.create_index("ix_approval_records_user_id", "approval_records", ["user_id"])
    op.create_table("pull_requests", sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True), sa.Column("execution_id", postgresql.UUID(as_uuid=True), sa.ForeignKey("agent_executions.id", ondelete="CASCADE"), nullable=False), sa.Column("github_pr_id", sa.Integer()), sa.Column("number", sa.Integer()), sa.Column("url", sa.String(1000)), sa.Column("title", sa.String(500), nullable=False), sa.Column("status", sa.String(30), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False))
    op.create_index("ix_pull_requests_github_pr_id", "pull_requests", ["github_pr_id"], unique=True)
    op.create_index("ix_pull_requests_execution_id", "pull_requests", ["execution_id"])

def downgrade() -> None:
    for table in ("pull_requests", "approval_records", "test_results", "code_changes", "execution_logs", "agent_executions", "issues", "repositories", "organizations", "github_connections", "users"):
        op.drop_table(table)
