"""Drafts, approvals and the activity record."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0004"
down_revision = "0003"

CURRENT = "NULLIF(current_setting('app.workspace_id', true), '')::uuid"
TABLES = ("drafts", "approvals", "activities")


def _common():
    return (
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("workspace_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )


def _owned(table: str, column: str, target: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["workspace_id", column],
        [f"{target}.workspace_id", f"{target}.id"],
        name=f"fk_{table}_workspace_id_{column}",
        ondelete="CASCADE",
    )


def _workspace(table: str) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint(
        ["workspace_id"],
        ["workspaces.id"],
        name=f"fk_{table}_workspace_id",
        ondelete="CASCADE",
    )


def upgrade() -> None:
    op.create_table(
        "drafts",
        *_common(),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("execution_id", sa.Uuid(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("recipient", sa.Text()),
        sa.Column("subject", sa.Text()),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("evidence_ids", JSONB(), nullable=False),
        sa.Column("service_name", sa.Text(), nullable=False),
        _workspace("drafts"),
        _owned("drafts", "lead_id", "leads"),
        _owned("drafts", "execution_id", "executions"),
        sa.UniqueConstraint("workspace_id", "id", name="uq_drafts_workspace_id_id"),
        sa.UniqueConstraint(
            "workspace_id",
            "lead_id",
            "channel",
            "version",
            name="uq_drafts_workspace_id_lead_id_channel_version",
        ),  # fmt: skip
    )
    op.create_table(
        "approvals",
        *_common(),
        sa.Column("draft_id", sa.Uuid(), nullable=False),
        sa.Column("content_hash", sa.Text(), nullable=False),
        sa.Column("approved_by", sa.Uuid(), nullable=False),
        _workspace("approvals"),
        _owned("approvals", "draft_id", "drafts"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], name="fk_approvals_approved_by"),
        sa.UniqueConstraint("draft_id", name="uq_approvals_draft_id"),
        sa.UniqueConstraint("workspace_id", "id", name="uq_approvals_workspace_id_id"),
    )
    op.create_table(
        "activities",
        *_common(),
        sa.Column("lead_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("approval_id", sa.Uuid()),
        _workspace("activities"),
        _owned("activities", "lead_id", "leads"),
        _owned("activities", "approval_id", "approvals"),
        sa.UniqueConstraint("approval_id", name="uq_activities_approval_id"),
    )
    for table in TABLES:
        op.create_index(f"ix_{table}_workspace_id", table, ["workspace_id"])
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY workspace_only ON {table} "
            f"USING (workspace_id = {CURRENT}) WITH CHECK (workspace_id = {CURRENT})"
        )
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO ll_app, ll_worker")


def downgrade() -> None:
    for table in reversed(TABLES):
        op.drop_table(table)
