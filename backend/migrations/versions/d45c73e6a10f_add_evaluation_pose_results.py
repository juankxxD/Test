"""persist pose landmarks per evaluation photo version

Revision ID: d45c73e6a10f
Revises: c13f09a6b814
Create Date: 2026-12-06
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB


revision = "d45c73e6a10f"
down_revision = "c13f09a6b814"
branch_labels = None
depends_on = None


def upgrade() -> None:
    landmarks_type = sa.JSON().with_variant(JSONB(), "postgresql")
    op.create_table(
        "evaluation_pose_results",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("evaluation_id", sa.Uuid(), nullable=False),
        sa.Column("photo_id", sa.Uuid(), nullable=False),
        sa.Column("view", sa.String(length=32), nullable=False),
        sa.Column("detector_version", sa.String(length=200), nullable=False),
        sa.Column("photo_sha256", sa.String(length=64), nullable=False),
        sa.Column("pose_detected", sa.Boolean(), nullable=False),
        sa.Column("landmarks", landmarks_type, nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["evaluation_id"], ["evaluations.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["photo_id"], ["evaluation_photos.id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "evaluation_id",
            "photo_id",
            name="uq_evaluation_pose_result_photo_version",
        ),
    )
    op.create_index(
        op.f("ix_evaluation_pose_results_evaluation_id"),
        "evaluation_pose_results",
        ["evaluation_id"],
        unique=False,
    )
    op.create_index(
        "ix_evaluation_pose_result_photo",
        "evaluation_pose_results",
        ["photo_id"],
        unique=False,
    )


def downgrade() -> None:
    op.drop_index(
        "ix_evaluation_pose_result_photo",
        table_name="evaluation_pose_results",
    )
    op.drop_index(
        op.f("ix_evaluation_pose_results_evaluation_id"),
        table_name="evaluation_pose_results",
    )
    op.drop_table("evaluation_pose_results")
