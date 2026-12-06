from __future__ import annotations

from datetime import datetime, timezone
from uuid import UUID, uuid4

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    Uuid,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector

from app.db.base import Base

JSON_DOCUMENT = JSON().with_variant(JSONB(), "postgresql")
EMBEDDING_VECTOR = Vector(384).with_variant(JSON(), "sqlite")


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class Subject(Base):
    __tablename__ = "subjects"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    pseudonym: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    sessions: Mapped[list[CaptureSession]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )
    embeddings: Mapped[list[EvaluationEmbedding]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )
    assistant_conversations: Mapped[list[AssistantConversation]] = relationship(
        back_populates="subject", cascade="all, delete-orphan"
    )


class CaptureSession(Base):
    __tablename__ = "capture_sessions"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True)
    subject_id: Mapped[UUID] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    modality: Mapped[str] = mapped_column(String(40), nullable=False, default="standing")
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    subject: Mapped[Subject] = relationship(back_populates="sessions")
    evaluations: Mapped[list[Evaluation]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )
    photos: Mapped[list[EvaluationPhoto]] = relationship(
        back_populates="session", cascade="all, delete-orphan"
    )


class Evaluation(Base):
    __tablename__ = "evaluations"
    __table_args__ = (
        UniqueConstraint(
            "session_id", "source_fingerprint", name="uq_evaluation_source_version"
        ),
        Index(
            "uq_evaluation_current_per_session",
            "session_id",
            unique=True,
            postgresql_where=text("is_current"),
            sqlite_where=text("is_current = 1"),
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("capture_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str] = mapped_column(String(100), nullable=False)
    source_fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    is_current: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_legacy_snapshot: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    report: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    observation_report: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    session: Mapped[CaptureSession] = relationship(back_populates="evaluations")
    views: Mapped[list[EvaluationView]] = relationship(
        back_populates="evaluation", cascade="all, delete-orphan"
    )
    embeddings: Mapped[list[EvaluationEmbedding]] = relationship(
        back_populates="evaluation", cascade="all, delete-orphan"
    )
    assistant_conversations: Mapped[list[AssistantConversation]] = relationship(
        back_populates="context_evaluation"
    )
    assistant_references: Mapped[list[AssistantMessageReference]] = relationship(
        back_populates="evaluation", cascade="all, delete-orphan"
    )
    pose_results: Mapped[list[EvaluationPoseResult]] = relationship(
        back_populates="evaluation", cascade="all, delete-orphan"
    )


class EvaluationView(Base):
    __tablename__ = "evaluation_views"
    __table_args__ = (
        UniqueConstraint("evaluation_id", "view", name="uq_evaluation_view"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    view: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False)
    details: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)

    evaluation: Mapped[Evaluation] = relationship(back_populates="views")
    metrics: Mapped[list[PostureMetric]] = relationship(
        back_populates="view_result", cascade="all, delete-orphan"
    )
    observations: Mapped[list[PostureObservation]] = relationship(
        back_populates="view_result", cascade="all, delete-orphan"
    )
    photo: Mapped[EvaluationPhoto | None] = relationship(
        back_populates="view_result", uselist=False
    )


class PostureMetric(Base):
    __tablename__ = "posture_metrics"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    view_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluation_views.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    value: Mapped[float | None] = mapped_column(Float)
    unit: Mapped[str | None] = mapped_column(String(80))
    threshold: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(40), nullable=False)
    details: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)

    view_result: Mapped[EvaluationView] = relationship(back_populates="metrics")


class PostureObservation(Base):
    __tablename__ = "posture_observations"

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    view_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluation_views.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    severity: Mapped[str] = mapped_column(String(32), nullable=False)
    related_metrics: Mapped[list] = mapped_column(JSON_DOCUMENT, nullable=False)
    details: Mapped[dict] = mapped_column(JSON_DOCUMENT, nullable=False)

    view_result: Mapped[EvaluationView] = relationship(back_populates="observations")


class EvaluationEmbedding(Base):
    __tablename__ = "evaluation_embeddings"
    __table_args__ = (
        UniqueConstraint(
            "evaluation_id",
            "content_type",
            "source_key",
            "model_name",
            "model_revision",
            name="uq_evaluation_embedding_source_model",
        ),
        CheckConstraint("dimension = 384", name="ck_evaluation_embedding_dimension"),
        Index(
            "ix_evaluation_embedding_subject_search",
            "subject_id",
            "indexing_status",
            "content_type",
            "view",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    subject_id: Mapped[UUID] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False, index=True
    )
    content_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_key: Mapped[str] = mapped_column(String(200), nullable=False)
    view: Mapped[str | None] = mapped_column(String(32))
    content: Mapped[str] = mapped_column(Text, nullable=False)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    model_name: Mapped[str] = mapped_column(String(200), nullable=False)
    model_revision: Mapped[str] = mapped_column(String(80), nullable=False)
    dimension: Mapped[int] = mapped_column(Integer, nullable=False, default=384)
    embedding: Mapped[list[float] | None] = mapped_column(EMBEDDING_VECTOR)
    indexing_status: Mapped[str] = mapped_column(
        String(16), nullable=False, default="pending"
    )
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    evaluation: Mapped[Evaluation] = relationship(back_populates="embeddings")
    subject: Mapped[Subject] = relationship(back_populates="embeddings")


class EvaluationPhoto(Base):
    __tablename__ = "evaluation_photos"
    __table_args__ = (UniqueConstraint("session_id", "view", name="uq_session_photo"),)

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(
        ForeignKey("capture_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    view_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("evaluation_views.id", ondelete="CASCADE"), unique=True
    )
    view: Mapped[str] = mapped_column(String(32), nullable=False)
    file_path: Mapped[str] = mapped_column(String(500), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    captured_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    session: Mapped[CaptureSession] = relationship(back_populates="photos")
    view_result: Mapped[EvaluationView | None] = relationship(back_populates="photo")
    pose_results: Mapped[list[EvaluationPoseResult]] = relationship(
        back_populates="photo", cascade="all, delete-orphan"
    )


class EvaluationPoseResult(Base):
    __tablename__ = "evaluation_pose_results"
    __table_args__ = (
        UniqueConstraint(
            "evaluation_id",
            "photo_id",
            name="uq_evaluation_pose_result_photo_version",
        ),
        Index("ix_evaluation_pose_result_photo", "photo_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"), nullable=False, index=True
    )
    photo_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluation_photos.id", ondelete="CASCADE"), nullable=False
    )
    view: Mapped[str] = mapped_column(String(32), nullable=False)
    detector_version: Mapped[str] = mapped_column(String(200), nullable=False)
    photo_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    pose_detected: Mapped[bool] = mapped_column(Boolean, nullable=False)
    landmarks: Mapped[list] = mapped_column(JSON_DOCUMENT, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    evaluation: Mapped[Evaluation] = relationship(back_populates="pose_results")
    photo: Mapped[EvaluationPhoto] = relationship(back_populates="pose_results")


class AssistantConversation(Base):
    __tablename__ = "assistant_conversations"
    __table_args__ = (
        Index(
            "ix_assistant_conversation_subject_updated",
            "subject_id",
            "updated_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    subject_id: Mapped[UUID] = mapped_column(
        ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False
    )
    context_evaluation_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("evaluations.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )

    subject: Mapped[Subject] = relationship(back_populates="assistant_conversations")
    context_evaluation: Mapped[Evaluation | None] = relationship(
        back_populates="assistant_conversations"
    )
    messages: Mapped[list[AssistantMessage]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class AssistantMessage(Base):
    __tablename__ = "assistant_messages"
    __table_args__ = (
        CheckConstraint("role IN ('user', 'assistant')", name="ck_assistant_message_role"),
        Index(
            "ix_assistant_message_conversation_created",
            "conversation_id",
            "created_at",
        ),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )

    conversation: Mapped[AssistantConversation] = relationship(
        back_populates="messages"
    )
    references: Mapped[list[AssistantMessageReference]] = relationship(
        back_populates="message", cascade="all, delete-orphan"
    )


class AssistantMessageReference(Base):
    __tablename__ = "assistant_message_references"
    __table_args__ = (
        Index("ix_assistant_reference_message", "message_id"),
        Index("ix_assistant_reference_evaluation", "evaluation_id"),
    )

    id: Mapped[UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=uuid4)
    message_id: Mapped[UUID] = mapped_column(
        ForeignKey("assistant_messages.id", ondelete="CASCADE"),
        nullable=False,
    )
    evaluation_id: Mapped[UUID] = mapped_column(
        ForeignKey("evaluations.id", ondelete="CASCADE"),
        nullable=False,
    )
    source_type: Mapped[str] = mapped_column(String(40), nullable=False)
    source_key: Mapped[str] = mapped_column(String(200), nullable=False)
    source_label: Mapped[str] = mapped_column(String(200), nullable=False)
    view: Mapped[str | None] = mapped_column(String(32))

    message: Mapped[AssistantMessage] = relationship(back_populates="references")
    evaluation: Mapped[Evaluation] = relationship(back_populates="assistant_references")
