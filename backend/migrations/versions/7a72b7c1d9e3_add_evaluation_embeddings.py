"""add local semantic embeddings

Revision ID: 7a72b7c1d9e3
Revises: bd8d31ebd450
Create Date: 2026-12-06
"""

from alembic import op
import sqlalchemy as sa
from pgvector.sqlalchemy import Vector


revision = "7a72b7c1d9e3"
down_revision = "bd8d31ebd450"
branch_labels = None
depends_on = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.execute("CREATE EXTENSION IF NOT EXISTS vector")
        embedding_type = Vector(384)
    else:
        embedding_type = sa.JSON()

    op.create_table(
        "evaluation_embeddings",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("subject_id", sa.Uuid(), nullable=False),
        sa.Column("content_type", sa.String(length=40), nullable=False),
        sa.Column("source_key", sa.String(length=200), nullable=False),
        sa.Column("view", sa.String(length=32), nullable=True),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("content_hash", sa.String(length=64), nullable=False),
        sa.Column("model_name", sa.String(length=200), nullable=False),
        sa.Column("model_revision", sa.String(length=80), nullable=False),
        sa.Column("dimension", sa.Integer(), nullable=False),
        sa.Column("embedding", embedding_type, nullable=True),
        sa.Column("indexing_status", sa.String(length=16), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("dimension = 384", name="ck_evaluation_embedding_dimension"),
        sa.ForeignKeyConstraint(
            ["evaluation_id"], ["evaluations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["subject_id"], ["subjects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "evaluation_id",
            "content_type",
            "source_key",
            "model_name",
            "model_revision",
            name="uq_evaluation_embedding_source_model",
        ),
    )
    op.create_index(
        op.f("ix_evaluation_embeddings_evaluation_id"),
        "evaluation_embeddings",
        ["evaluation_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_evaluation_embeddings_subject_id"),
        "evaluation_embeddings",
        ["subject_id"],
        unique=False,
    )
    op.create_index(
        "ix_evaluation_embedding_subject_search",
        "evaluation_embeddings",
        ["subject_id", "indexing_status", "content_type", "view"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_evaluation_embedding_subject_search",
        table_name="evaluation_embeddings",
    )
    op.drop_index(
        op.f("ix_evaluation_embeddings_subject_id"),
        table_name="evaluation_embeddings",
    )
    op.drop_index(
        op.f("ix_evaluation_embeddings_evaluation_id"),
        table_name="evaluation_embeddings",
    )
    op.drop_table("evaluation_embeddings")
