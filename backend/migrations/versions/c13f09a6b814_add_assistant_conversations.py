"""add local assistant conversations

Revision ID: c13f09a6b814
Revises: 7a72b7c1d9e3
Create Date: 2026-12-06
"""

from alembic import op
import sqlalchemy as sa


revision = "c13f09a6b814"
down_revision = "7a72b7c1d9e3"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "assistant_conversations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("context_evaluation_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["subject_id"], ["subjects.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["context_evaluation_id"], ["evaluations.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assistant_conversation_subject_updated",
        "assistant_conversations",
        ["subject_id", "updated_at"],
        unique=False,
    )
    op.create_table(
        "assistant_messages",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("conversation_id", sa.Uuid(), nullable=False),
        sa.Column("role", sa.String(length=16), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint(
            "role IN ('user', 'assistant')",
            name="ck_assistant_message_role",
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"], ["assistant_conversations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assistant_message_conversation_created",
        "assistant_messages",
        ["conversation_id", "created_at"],
        unique=False,
    )
    op.create_table(
        "assistant_message_references",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("message_id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("source_type", sa.String(length=40), nullable=False),
        sa.Column("source_key", sa.String(length=200), nullable=False),
        sa.Column("source_label", sa.String(length=200), nullable=False),
        sa.Column("view", sa.String(length=32), nullable=True),
        sa.ForeignKeyConstraint(
            ["message_id"], ["assistant_messages.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["evaluation_id"], ["evaluations.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_assistant_reference_message",
        "assistant_message_references",
        ["message_id"],
        unique=False,
    )
    op.create_index(
        "ix_assistant_reference_evaluation",
        "assistant_message_references",
        ["evaluation_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_assistant_reference_message",
        table_name="assistant_message_references",
    )
    op.drop_index(
        "ix_assistant_reference_evaluation",
        table_name="assistant_message_references",
    )
    op.drop_table("assistant_message_references")
    op.drop_index(
        "ix_assistant_message_conversation_created",
        table_name="assistant_messages",
    )
    op.drop_table("assistant_messages")
    op.drop_index(
        "ix_assistant_conversation_subject_updated",
        table_name="assistant_conversations",
    )
    op.drop_table("assistant_conversations")
