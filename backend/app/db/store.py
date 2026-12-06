from __future__ import annotations

import hashlib
import json
import logging
import math
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import create_engine, func, select, tuple_
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import joinedload, selectinload, sessionmaker

from app.db.models import (
    AssistantConversation,
    AssistantMessage,
    AssistantMessageReference,
    CaptureSession,
    Evaluation,
    EvaluationEmbedding,
    EvaluationPhoto,
    EvaluationPoseResult,
    EvaluationView,
    PostureMetric,
    PostureObservation,
    Subject,
    utc_now,
)
from app.services.evaluation_service import VIEWS

LOGGER = logging.getLogger(__name__)


class EvaluationPersistenceError(Exception):
    """A database operation for interactive evaluations failed."""


class SubjectNotFoundError(Exception):
    """A requested pseudonymous subject does not exist."""


class AssistantEvaluationNotFoundError(Exception):
    """A requested current evaluation is not part of the selected subject."""


class AssistantConversationNotFoundError(Exception):
    """A requested assistant conversation does not exist."""


class AssistantSubjectMismatchError(Exception):
    """A conversation or evaluation does not belong to the selected subject."""


class EvaluationPhotoVersionMismatchError(Exception):
    """The stored photo no longer matches the selected evaluation version."""


def parse_datetime(value: str | None) -> datetime:
    if not value:
        return datetime.now(timezone.utc)
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


class EvaluationStore:
    def __init__(self, database_url: str) -> None:
        options: dict[str, Any] = {"pool_pre_ping": True}
        if database_url.startswith("sqlite"):
            options["connect_args"] = {"check_same_thread": False}
        self.engine: Engine = create_engine(database_url, **options)
        self._sessions = sessionmaker(self.engine, expire_on_commit=False)

    def check_connection(self) -> None:
        try:
            with self.engine.connect() as connection:
                connection.exec_driver_sql("SELECT 1")
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo conectar con PostgreSQL."
            ) from error

    def close(self) -> None:
        self.engine.dispose()

    def create_capture_session(
        self,
        session_id: str,
        manifest: dict[str, Any],
        subject_code: str | None = None,
    ) -> str:
        try:
            session_uuid = UUID(session_id)
            with self._sessions.begin() as db:
                capture_session = db.get(CaptureSession, session_uuid)
                if capture_session is not None:
                    return capture_session.subject.pseudonym
                subject = (
                    db.scalar(
                        select(Subject).where(Subject.pseudonym == subject_code)
                    )
                    if subject_code
                    else None
                )
                if subject_code and subject is None:
                    raise SubjectNotFoundError(
                        "No existe un sujeto con ese código pseudónimo."
                    )
                if subject is None:
                    subject = self._create_unique_subject(db)
                created_at = parse_datetime(manifest.get("created_at"))
                capture_session = CaptureSession(
                    id=session_uuid,
                    subject_id=subject.id,
                    modality=manifest.get("modality", "standing"),
                    status=manifest.get("status", "in_progress"),
                    created_at=created_at,
                    updated_at=parse_datetime(manifest.get("updated_at")),
                )
                db.add(capture_session)
                return subject.pseudonym
        except SubjectNotFoundError:
            raise
        except (ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo registrar la sesión de evaluación."
            ) from error

    @staticmethod
    def _create_unique_subject(db: Any) -> Subject:
        for _ in range(32):
            pseudonym = f"P-{secrets.token_hex(8).lower()}"
            existing = db.scalar(
                select(Subject).where(Subject.pseudonym == pseudonym)
            )
            if existing is not None:
                continue
            subject = Subject(pseudonym=pseudonym)
            try:
                with db.begin_nested():
                    db.add(subject)
                    db.flush()
                return subject
            except IntegrityError:
                continue
        raise EvaluationPersistenceError(
            "No se pudo generar un código pseudónimo único."
        )

    def list_subjects(
        self, limit: int = 100, offset: int = 0
    ) -> tuple[list[dict[str, Any]], int]:
        try:
            with self._sessions() as db:
                total = db.scalar(select(func.count(Subject.id))) or 0
                subjects = db.scalars(
                    select(Subject)
                    .order_by(Subject.created_at.desc(), Subject.id.desc())
                    .offset(offset)
                    .limit(limit)
                ).all()
                return (
                    [
                        {
                            "subject_code": subject.pseudonym,
                            "created_at": subject.created_at.isoformat(),
                        }
                        for subject in subjects
                    ],
                    total,
                )
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudieron listar los sujetos pseudónimos."
            ) from error

    def record_photo(
        self,
        session_id: str,
        view: str,
        file_path: Path,
        storage_root: Path,
        captured_at: str,
    ) -> None:
        try:
            session_uuid = UUID(session_id)
            image_bytes = file_path.read_bytes()
            image_hash = hashlib.sha256(image_bytes).hexdigest()
            relative_path = file_path.resolve().relative_to(storage_root.resolve())
            with self._sessions.begin() as db:
                capture_session = db.get(CaptureSession, session_uuid)
                if capture_session is None:
                    raise EvaluationPersistenceError(
                        "No existe la sesión SQL vinculada a la fotografía."
                    )
                photo = db.scalar(
                    select(EvaluationPhoto).where(
                        EvaluationPhoto.session_id == session_uuid,
                        EvaluationPhoto.view == view,
                    )
                )
                if photo is None:
                    photo = EvaluationPhoto(
                        session_id=session_uuid,
                        view=view,
                        file_path=str(relative_path),
                        sha256=image_hash,
                        size_bytes=len(image_bytes),
                        captured_at=parse_datetime(captured_at),
                    )
                    capture_session.photos.append(photo)
                else:
                    photo.file_path = str(relative_path)
                    photo.sha256 = image_hash
                    photo.size_bytes = len(image_bytes)
                    photo.captured_at = parse_datetime(captured_at)
                capture_session.status = (
                    "completed"
                    if len(capture_session.photos) == len(VIEWS)
                    else "in_progress"
                )
                capture_session.updated_at = parse_datetime(captured_at)
        except EvaluationPersistenceError:
            raise
        except (OSError, ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo registrar la fotografía en PostgreSQL."
            ) from error

    def persist_evaluation(
        self,
        session_id: str,
        manifest: dict[str, Any],
        report: dict[str, Any],
        observation_report: dict[str, Any],
        storage_root: Path,
        *,
        legacy_snapshot: bool = False,
        pose_results: dict[str, dict[str, Any]] | None = None,
        detector_version: str | None = None,
    ) -> dict[str, Any]:
        captures = manifest.get("captures")
        if (
            manifest.get("status") != "completed"
            or not isinstance(captures, dict)
            or set(captures) != set(VIEWS)
            or report.get("capture_session_complete") is not True
        ):
            raise EvaluationPersistenceError(
                "Solo se persisten evaluaciones con las cuatro vistas completas."
            )
        fingerprint_source = {
            "method": report.get("method"),
            "thresholds": report.get("thresholds"),
            "source_sha256": report.get("source_sha256"),
        }
        source_fingerprint = hashlib.sha256(
            json.dumps(
                fingerprint_source, sort_keys=True, separators=(",", ":")
            ).encode("utf-8")
        ).hexdigest()
        try:
            session_uuid = UUID(session_id)
            with self._sessions.begin() as db:
                capture_session = db.get(CaptureSession, session_uuid)
                if capture_session is None:
                    subject = self._create_unique_subject(db)
                    capture_session = CaptureSession(
                        id=session_uuid,
                        subject_id=subject.id,
                        modality=manifest.get("modality", "standing"),
                        status="completed",
                        created_at=parse_datetime(manifest.get("created_at")),
                        updated_at=parse_datetime(manifest.get("updated_at")),
                    )
                    db.add(capture_session)
                    db.flush()

                existing = db.scalar(
                    select(Evaluation)
                    .where(
                        Evaluation.session_id == session_uuid,
                        Evaluation.source_fingerprint == source_fingerprint,
                    )
                    .options(joinedload(Evaluation.session).joinedload(CaptureSession.subject))
                )
                if existing is not None:
                    self._persist_pose_results(
                        db, existing, pose_results, detector_version
                    )
                    for current in db.scalars(
                        select(Evaluation).where(
                            Evaluation.session_id == session_uuid,
                            Evaluation.is_current.is_(True),
                        )
                    ):
                        current.is_current = current.id == existing.id
                    return {
                        "subject_code": existing.session.subject.pseudonym,
                        "evaluation_id": str(existing.id),
                        "evaluation_version": existing.version,
                        "evaluated_at": existing.created_at.isoformat(),
                    }

                previous = db.scalars(
                    select(Evaluation).where(
                        Evaluation.session_id == session_uuid,
                        Evaluation.is_current.is_(True),
                    )
                ).all()
                for evaluation in previous:
                    evaluation.is_current = False
                version = db.scalar(
                    select(func.max(Evaluation.version)).where(
                        Evaluation.session_id == session_uuid
                    )
                ) or 0
                evaluation = Evaluation(
                    session_id=session_uuid,
                    version=version + 1,
                    status=str(report.get("posture_evaluation_status", "not_assessable")),
                    method=str(report.get("method", "unknown")),
                    source_fingerprint=source_fingerprint,
                    is_current=True,
                    is_legacy_snapshot=legacy_snapshot,
                    report=report,
                    observation_report=observation_report,
                    created_at=datetime.now(timezone.utc),
                )
                db.add(evaluation)
                db.flush()

                for view_name in VIEWS:
                    view_details = report.get("views", {}).get(view_name, {})
                    view_result = EvaluationView(
                        evaluation_id=evaluation.id,
                        view=view_name,
                        status=str(view_details.get("status", "not_assessable")),
                        details=view_details,
                    )
                    db.add(view_result)
                    db.flush()
                    for metric in view_details.get("metrics", []):
                        db.add(
                            PostureMetric(
                                view_id=view_result.id,
                                name=str(metric.get("name", "unknown")),
                                value=metric.get("value"),
                                unit=metric.get("unit"),
                                threshold=metric.get("threshold"),
                                status=str(metric.get("status", "not_assessable")),
                                details=metric,
                            )
                        )
                    observation_view = observation_report.get("views", {}).get(
                        view_name, {}
                    )
                    for observation in observation_view.get("observations", []):
                        db.add(
                            PostureObservation(
                                view_id=view_result.id,
                                title=str(observation.get("title", "Observación")),
                                text=str(observation.get("description", "")),
                                severity=str(observation.get("severity", "info")),
                                related_metrics=observation.get(
                                    "related_metrics", []
                                ),
                                details=observation,
                            )
                        )

                    photo_path = storage_root / session_id / f"{view_name}.jpg"
                    photo_bytes = photo_path.read_bytes()
                    photo_hash = hashlib.sha256(photo_bytes).hexdigest()
                    expected_hash = report.get("source_sha256", {}).get(view_name)
                    if expected_hash != photo_hash:
                        raise EvaluationPersistenceError(
                            f"El hash de la fotografía {view_name} cambió durante el guardado."
                        )
                    photo = db.scalar(
                        select(EvaluationPhoto).where(
                            EvaluationPhoto.session_id == session_uuid,
                            EvaluationPhoto.view == view_name,
                        )
                    )
                    if photo is None:
                        photo = EvaluationPhoto(
                            session_id=session_uuid,
                            view=view_name,
                            file_path=str(
                                photo_path.resolve().relative_to(
                                    storage_root.resolve()
                                )
                            ),
                            sha256=photo_hash,
                            size_bytes=len(photo_bytes),
                            captured_at=parse_datetime(
                                captures[view_name].get("captured_at")
                            ),
                        )
                        db.add(photo)
                    photo.view_id = view_result.id
                    photo.sha256 = photo_hash
                    photo.size_bytes = len(photo_bytes)
                    photo.captured_at = parse_datetime(
                        captures[view_name].get("captured_at")
                    )

                db.flush()
                self._persist_pose_results(
                    db, evaluation, pose_results, detector_version
                )
                capture_session.status = "completed"
                capture_session.updated_at = parse_datetime(
                    manifest.get("updated_at")
                )
                db.flush()
                result = {
                    "subject_code": capture_session.subject.pseudonym,
                    "evaluation_id": str(evaluation.id),
                    "evaluation_version": evaluation.version,
                    "evaluated_at": evaluation.created_at.isoformat(),
                }
            return result
        except EvaluationPersistenceError:
            raise
        except IntegrityError as error:
            try:
                with self._sessions() as db:
                    existing = db.scalar(
                        select(Evaluation)
                        .join(CaptureSession)
                        .where(
                            CaptureSession.id == UUID(session_id),
                            Evaluation.source_fingerprint == source_fingerprint,
                        )
                        .options(
                            joinedload(Evaluation.session).joinedload(
                                CaptureSession.subject
                            )
                        )
                    )
                    if existing is not None:
                        return {
                            "subject_code": existing.session.subject.pseudonym,
                            "evaluation_id": str(existing.id),
                            "evaluation_version": existing.version,
                            "evaluated_at": existing.created_at.isoformat(),
                        }
            except SQLAlchemyError:
                LOGGER.exception("No se pudo recuperar el resultado de evaluación concurrente.")
            raise EvaluationPersistenceError(
                "No se pudo guardar la evaluación por conflicto de integridad."
            ) from error
        except (OSError, ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo guardar la evaluación en PostgreSQL."
            ) from error

    @staticmethod
    def _validated_pose_landmarks(
        view: str, pose_result: dict[str, Any]
    ) -> tuple[bool, list[dict[str, Any]]]:
        if not isinstance(pose_result, dict):
            raise EvaluationPersistenceError(
                f"El resultado de pose de {view} no es válido."
            )
        pose_detected = pose_result.get("pose_detected")
        landmarks = pose_result.get("landmarks")
        if not isinstance(pose_detected, bool) or not isinstance(landmarks, list):
            raise EvaluationPersistenceError(
                f"El resultado de pose de {view} no está completo."
            )
        if not pose_detected:
            if landmarks:
                raise EvaluationPersistenceError(
                    f"Hay landmarks inesperados para la vista {view}."
                )
            return False, []
        if len(landmarks) != 33:
            raise EvaluationPersistenceError(
                f"La vista {view} no contiene los 33 landmarks esperados."
            )

        validated: list[dict[str, Any]] = []
        for expected_id, landmark in enumerate(landmarks):
            if not isinstance(landmark, dict) or landmark.get("id") != expected_id:
                raise EvaluationPersistenceError(
                    f"El índice de landmark de la vista {view} no es válido."
                )
            point: dict[str, Any] = {"id": expected_id}
            for coordinate in ("x", "y", "z"):
                value = landmark.get(coordinate)
                if (
                    isinstance(value, bool)
                    or not isinstance(value, (int, float))
                    or not math.isfinite(float(value))
                ):
                    raise EvaluationPersistenceError(
                        f"Las coordenadas de la vista {view} no son válidas."
                    )
                point[coordinate] = float(value)
            for confidence_name in ("visibility", "presence"):
                if confidence_name not in landmark:
                    continue
                confidence = landmark[confidence_name]
                if (
                    isinstance(confidence, bool)
                    or not isinstance(confidence, (int, float))
                    or not math.isfinite(float(confidence))
                ):
                    raise EvaluationPersistenceError(
                        f"La confianza de la vista {view} no es válida."
                    )
                point[confidence_name] = float(confidence)
            validated.append(point)
        return True, validated

    def _persist_pose_results(
        self,
        db: Any,
        evaluation: Evaluation,
        pose_results: dict[str, dict[str, Any]] | None,
        detector_version: str | None,
    ) -> None:
        if pose_results is None:
            return
        if (
            set(pose_results) != set(VIEWS)
            or not isinstance(detector_version, str)
            or not detector_version.strip()
            or len(detector_version) > 200
        ):
            raise EvaluationPersistenceError(
                "No se pudo identificar la versión del detector y sus cuatro vistas."
            )

        expected_hashes = evaluation.report.get("source_sha256", {})
        photos = db.scalars(
            select(EvaluationPhoto).where(
                EvaluationPhoto.session_id == evaluation.session_id
            )
        ).all()
        photos_by_view = {photo.view: photo for photo in photos}
        if set(photos_by_view) != set(VIEWS):
            raise EvaluationPersistenceError(
                "No se encontraron las cuatro fotografías de la evaluación."
            )
        for view in VIEWS:
            photo = photos_by_view[view]
            expected_hash = (
                expected_hashes.get(view)
                if isinstance(expected_hashes, dict)
                else None
            )
            existing = db.scalar(
                select(EvaluationPoseResult).where(
                    EvaluationPoseResult.evaluation_id == evaluation.id,
                    EvaluationPoseResult.photo_id == photo.id,
                )
            )
            if existing is not None:
                continue
            if not expected_hash or photo.sha256 != expected_hash:
                raise EvaluationPersistenceError(
                    f"La fotografía {view} no corresponde a esta versión de evaluación."
                )
            pose_detected, landmarks = self._validated_pose_landmarks(
                view, pose_results[view]
            )
            db.add(
                EvaluationPoseResult(
                    evaluation_id=evaluation.id,
                    photo_id=photo.id,
                    view=view,
                    detector_version=detector_version,
                    photo_sha256=photo.sha256,
                    pose_detected=pose_detected,
                    landmarks=landmarks,
                )
            )

    def get_evaluation_photos(
        self,
        evaluation_id: str,
        subject_code: str,
        storage_root: Path,
    ) -> list[dict[str, Any]] | None:
        try:
            evaluation_uuid = UUID(evaluation_id)
            with self._sessions() as db:
                evaluation = db.scalar(
                    select(Evaluation)
                    .join(Evaluation.session)
                    .join(CaptureSession.subject)
                    .where(
                        Evaluation.id == evaluation_uuid,
                        Subject.pseudonym == subject_code,
                    )
                    .options(
                        joinedload(Evaluation.session).joinedload(
                            CaptureSession.subject
                        )
                    )
                )
                if evaluation is None:
                    return None
                photos = db.scalars(
                    select(EvaluationPhoto)
                    .where(EvaluationPhoto.session_id == evaluation.session_id)
                    .order_by(EvaluationPhoto.view)
                ).all()
                pose_results = db.scalars(
                    select(EvaluationPoseResult).where(
                        EvaluationPoseResult.evaluation_id == evaluation.id
                    )
                ).all()
                poses_by_photo = {result.photo_id: result for result in pose_results}
                source_hashes = evaluation.report.get("source_sha256", {})
                results: list[dict[str, Any]] = []
                storage_path = storage_root.resolve()
                for photo in photos:
                    path = (storage_path / photo.file_path).resolve()
                    if storage_path not in path.parents:
                        raise EvaluationPersistenceError(
                            "La ruta de la fotografía registrada no es válida."
                        )
                    file_hash_matches = (
                        path.is_file()
                        and hashlib.sha256(path.read_bytes()).hexdigest()
                        == photo.sha256
                    )
                    expected_hash = (
                        source_hashes.get(photo.view)
                        if isinstance(source_hashes, dict)
                        else None
                    )
                    photo_matches_evaluation = (
                        file_hash_matches
                        and (expected_hash is None or expected_hash == photo.sha256)
                    )
                    pose_result = poses_by_photo.get(photo.id)
                    pose_matches_photo = (
                        pose_result is not None
                        and file_hash_matches
                        and expected_hash is not None
                        and pose_result.view == photo.view
                        and pose_result.photo_sha256 == photo.sha256
                        and pose_result.photo_sha256 == expected_hash
                    )
                    landmarks = None
                    if pose_matches_photo and pose_result.pose_detected:
                        _, landmarks = self._validated_pose_landmarks(
                            photo.view,
                            {
                                "pose_detected": pose_result.pose_detected,
                                "landmarks": pose_result.landmarks,
                            },
                        )
                    results.append(
                        {
                            "view": photo.view,
                            "captured_at": photo.captured_at.isoformat(),
                            "size_bytes": photo.size_bytes,
                            "photo_sha256": photo.sha256,
                            "image_available": (
                                photo_matches_evaluation and path.is_file()
                            ),
                            "photo_hash_verified": (
                                expected_hash is not None
                                and expected_hash == photo.sha256
                                and file_hash_matches
                            ),
                            "pose_snapshot_stored": pose_result is not None,
                            "pose_snapshot_available": pose_matches_photo,
                            "pose_detected": (
                                pose_result.pose_detected
                                if pose_matches_photo
                                else None
                            ),
                            "landmarks_available": landmarks is not None,
                            "landmarks": landmarks,
                            "landmark_count": (
                                len(landmarks) if landmarks is not None else 0
                            ),
                            "detector_version": (
                                pose_result.detector_version
                                if pose_matches_photo
                                else None
                            ),
                        }
                    )
                return results
        except EvaluationPersistenceError:
            raise
        except (OSError, ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudieron consultar las fotografías de la evaluación."
            ) from error

    def get_evaluation_photo_path(
        self,
        evaluation_id: str,
        view: str,
        subject_code: str,
        storage_root: Path,
    ) -> Path | None:
        if view not in VIEWS:
            return None
        try:
            evaluation_uuid = UUID(evaluation_id)
            with self._sessions() as db:
                evaluation = db.scalar(
                    select(Evaluation)
                    .join(Evaluation.session)
                    .join(CaptureSession.subject)
                    .where(
                        Evaluation.id == evaluation_uuid,
                        Subject.pseudonym == subject_code,
                    )
                )
                if evaluation is None:
                    return None
                photo = db.scalar(
                    select(EvaluationPhoto).where(
                        EvaluationPhoto.session_id == evaluation.session_id,
                        EvaluationPhoto.view == view,
                    )
                )
                if photo is None:
                    return None
                source_hashes = evaluation.report.get("source_sha256", {})
                expected_hash = (
                    source_hashes.get(view)
                    if isinstance(source_hashes, dict)
                    else None
                )
                if expected_hash is not None and photo.sha256 != expected_hash:
                    raise EvaluationPhotoVersionMismatchError(
                        "La fotografía guardada ya no coincide con esta versión de evaluación."
                    )
                storage_path = storage_root.resolve()
                path = (storage_path / photo.file_path).resolve()
                if storage_path not in path.parents:
                    raise EvaluationPersistenceError(
                        "La ruta de la fotografía registrada no es válida."
                    )
                if not path.is_file():
                    raise EvaluationPersistenceError(
                        "El archivo fotográfico registrado no está disponible."
                    )
                if hashlib.sha256(path.read_bytes()).hexdigest() != photo.sha256:
                    raise EvaluationPhotoVersionMismatchError(
                        "El contenido de la fotografía cambió desde que se guardó."
                    )
                return path
        except (EvaluationPersistenceError, EvaluationPhotoVersionMismatchError):
            raise
        except (OSError, ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo consultar la fotografía de la evaluación."
            ) from error

    def get_current_detail(
        self,
        session_id: str,
        storage_root: Path,
        thresholds: dict[str, float],
    ) -> dict[str, Any] | None:
        try:
            session_uuid = UUID(session_id)
            with self._sessions() as db:
                capture_session = db.scalars(
                    select(CaptureSession)
                    .where(CaptureSession.id == session_uuid)
                    .options(
                        joinedload(CaptureSession.subject),
                        joinedload(CaptureSession.photos),
                        joinedload(CaptureSession.evaluations).joinedload(
                            Evaluation.views
                        ),
                    )
                ).unique().one_or_none()
                if capture_session is None:
                    return None
                evaluation = next(
                    (
                        item
                        for item in capture_session.evaluations
                        if item.is_current
                    ),
                    None,
                )
                if evaluation is None:
                    return None
                report = evaluation.report
                if not evaluation.is_legacy_snapshot and (
                    evaluation.method != "geometric_heuristic_v3"
                    or report.get("thresholds") != thresholds
                ):
                    return None
                if (
                    not isinstance(report.get("source_sha256"), dict)
                    or set(report["source_sha256"]) != set(VIEWS)
                ):
                    return None
                captures = {
                    photo.view: {
                        "captured_at": photo.captured_at.isoformat(),
                        "size_bytes": photo.size_bytes,
                    }
                    for photo in capture_session.photos
                }
                if set(captures) != set(VIEWS):
                    return None
                for photo in capture_session.photos:
                    image_path = (storage_root / photo.file_path).resolve()
                    if (
                        storage_root.resolve() not in image_path.parents
                        or not image_path.is_file()
                    ):
                        return None
                    if hashlib.sha256(image_path.read_bytes()).hexdigest() != (
                        report["source_sha256"].get(photo.view)
                    ):
                        return None
                return {
                    "id": str(capture_session.id),
                    "modality": capture_session.modality,
                    "status": capture_session.status,
                    "created_at": capture_session.created_at.isoformat(),
                    "updated_at": capture_session.updated_at.isoformat(),
                    "captures": captures,
                    "capture_session_complete": True,
                    "posture_evaluation_status": evaluation.status,
                    "posture_evaluation_available": True,
                    "posture_evaluation": report,
                    "posture_observations": evaluation.observation_report,
                    "next_view": None,
                    "guidance": None,
                    "view_order": VIEWS,
                    "subject_id": str(capture_session.subject.id),
                    "subject_code": capture_session.subject.pseudonym,
                    "evaluation_id": str(evaluation.id),
                    "evaluation_version": evaluation.version,
                    "evaluation_method": evaluation.method,
                    "evaluated_at": evaluation.created_at.isoformat(),
                }
        except ValueError:
            return None
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo leer la evaluación desde PostgreSQL."
            ) from error

    def import_legacy_evaluations(
        self, storage_root: Path, observation_service: Any
    ) -> None:
        for session_dir in storage_root.iterdir() if storage_root.exists() else ():
            manifest_path = session_dir / "evaluation.json"
            if not session_dir.is_dir() or not manifest_path.is_file():
                continue
            try:
                manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
                session_id = str(UUID(manifest["id"]))
                self.create_capture_session(session_id, manifest)
                for view in VIEWS:
                    capture = manifest.get("captures", {}).get(view)
                    if not isinstance(capture, dict):
                        continue
                    photo_path = session_dir / f"{view}.jpg"
                    if photo_path.is_file():
                        self.record_photo(
                            session_id,
                            view,
                            photo_path,
                            storage_root,
                            capture.get("captured_at"),
                        )

                report = manifest.get("posture_evaluation")
                if (
                    manifest.get("status") != "completed"
                    or not isinstance(report, dict)
                    or not isinstance(report.get("source_sha256"), dict)
                    or set(report["source_sha256"]) != set(VIEWS)
                    or set(manifest.get("captures", {})) != set(VIEWS)
                ):
                    continue
                observations = observation_service.generate(
                    report, posture_evaluation_available=True
                )
                self.persist_evaluation(
                    session_id,
                    manifest,
                    report,
                    observations,
                    storage_root,
                    legacy_snapshot=True,
                )
            except (
                EvaluationPersistenceError,
                OSError,
                ValueError,
                KeyError,
                TypeError,
                AttributeError,
                json.JSONDecodeError,
            ):
                LOGGER.exception(
                    "No se pudo importar la evaluación legada %s.",
                    manifest_path,
                )

    def list_evaluations(
        self,
        limit: int,
        offset: int,
        subject_code: str | None = None,
        only_evaluated: bool = False,
    ) -> tuple[list[dict[str, Any]], int]:
        try:
            with self._sessions() as db:
                query = (
                    select(CaptureSession)
                    .join(Subject)
                    .options(
                        joinedload(CaptureSession.subject),
                        joinedload(CaptureSession.photos),
                        joinedload(CaptureSession.evaluations),
                    )
                    .order_by(CaptureSession.created_at.desc(), CaptureSession.id.desc())
                )
                count_query = select(func.count(CaptureSession.id)).join(Subject)
                if subject_code:
                    query = query.where(Subject.pseudonym == subject_code)
                    count_query = count_query.where(Subject.pseudonym == subject_code)
                if only_evaluated:
                    query = query.where(
                        CaptureSession.evaluations.any(Evaluation.is_current.is_(True))
                    )
                    count_query = count_query.where(
                        CaptureSession.evaluations.any(Evaluation.is_current.is_(True))
                    )
                total = db.scalar(count_query) or 0
                sessions = db.scalars(query.offset(offset).limit(limit)).unique().all()
                results = []
                for capture_session in sessions:
                    evaluation = next(
                        (
                            item
                            for item in capture_session.evaluations
                            if item.is_current
                        ),
                        None,
                    )
                    captures = {
                        photo.view: {
                            "captured_at": photo.captured_at.isoformat(),
                            "size_bytes": photo.size_bytes,
                        }
                        for photo in capture_session.photos
                    }
                    metric_count = 0
                    if evaluation is not None:
                        metric_count = sum(
                            metric.get("status") == "exceeds_threshold"
                            for view in evaluation.report.get("views", {}).values()
                            for metric in view.get("metrics", [])
                        )
                    results.append(
                        {
                            "id": str(capture_session.id),
                            "modality": capture_session.modality,
                            "status": capture_session.status,
                            "created_at": capture_session.created_at.isoformat(),
                            "updated_at": capture_session.updated_at.isoformat(),
                            "captures": captures,
                            "capture_session_complete": set(captures) == set(VIEWS),
                            "posture_evaluation_status": (
                                evaluation.status if evaluation else "not_assessable"
                            ),
                            "posture_evaluation_available": evaluation is not None,
                            "subject_id": str(capture_session.subject.id),
                            "subject_code": capture_session.subject.pseudonym,
                            "evaluation_id": (
                                str(evaluation.id) if evaluation is not None else None
                            ),
                            "evaluation_version": (
                                evaluation.version if evaluation else None
                            ),
                            "evaluation_method": (
                                evaluation.method if evaluation else None
                            ),
                            "evaluated_at": (
                                evaluation.created_at.isoformat()
                                if evaluation
                                else None
                            ),
                            "exceeded_metric_count": metric_count,
                        }
                    )
                return results, total
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudieron listar las evaluaciones de PostgreSQL."
            ) from error

    def get_current_evaluations(
        self, evaluation_ids: list[UUID]
    ) -> list[dict[str, Any]]:
        try:
            with self._sessions() as db:
                evaluations = db.scalars(
                    select(Evaluation)
                    .where(
                        Evaluation.id.in_(evaluation_ids),
                        Evaluation.is_current.is_(True),
                    )
                    .options(
                        joinedload(Evaluation.session).joinedload(
                            CaptureSession.subject
                        ),
                        joinedload(Evaluation.views).joinedload(
                            EvaluationView.metrics
                        ),
                    )
                ).unique().all()
                return [
                    self._comparison_snapshot(evaluation)
                    for evaluation in evaluations
                ]
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudieron consultar las evaluaciones vigentes."
            ) from error

    def get_subject_metric_history(
        self,
        subject_code: str,
        view: str,
        metric_name: str,
        limit: int,
        offset: int,
    ) -> tuple[list[dict[str, Any]], int]:
        try:
            with self._sessions() as db:
                base_query = (
                    select(Evaluation)
                    .join(CaptureSession)
                    .join(Subject)
                    .where(
                        Subject.pseudonym == subject_code,
                        Evaluation.is_current.is_(True),
                    )
                )
                total = db.scalar(
                    select(func.count(Evaluation.id))
                    .select_from(Evaluation)
                    .join(CaptureSession)
                    .join(Subject)
                    .where(
                        Subject.pseudonym == subject_code,
                        Evaluation.is_current.is_(True),
                    )
                ) or 0
                evaluations = db.scalars(
                    base_query.options(
                        joinedload(Evaluation.session).joinedload(
                            CaptureSession.subject
                        ),
                        joinedload(Evaluation.views).joinedload(
                            EvaluationView.metrics
                        ),
                    )
                    .order_by(Evaluation.created_at.desc(), Evaluation.id.desc())
                    .offset(offset)
                    .limit(limit)
                ).unique().all()
                snapshots = [
                    self._comparison_snapshot(evaluation)
                    for evaluation in evaluations
                ]
                snapshots.reverse()
                for snapshot in snapshots:
                    snapshot["metrics"] = [
                        metric
                        for metric in snapshot["metrics"]
                        if metric["view"] == view and metric["name"] == metric_name
                    ]
                return snapshots, total
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo consultar la evolución de la métrica."
            ) from error

    def get_embedding_evaluation_batch(
        self,
        cursor: tuple[datetime, UUID] | None,
        limit: int,
    ) -> list[dict[str, Any]]:
        try:
            with self._sessions() as db:
                query = (
                    select(Evaluation)
                    .options(
                        joinedload(Evaluation.session).joinedload(
                            CaptureSession.subject
                        ),
                        selectinload(Evaluation.views).selectinload(
                            EvaluationView.observations
                        ),
                    )
                    .order_by(Evaluation.created_at.asc(), Evaluation.id.asc())
                    .limit(limit)
                )
                if cursor is not None:
                    query = query.where(
                        tuple_(Evaluation.created_at, Evaluation.id)
                        > tuple_(cursor[0], cursor[1])
                    )
                evaluations = db.scalars(query).unique().all()
                results = []
                for evaluation in evaluations:
                    summary = evaluation.report.get("summary", [])
                    if isinstance(summary, str):
                        summary = [summary]
                    if not isinstance(summary, list):
                        summary = []
                    results.append(
                        {
                            "id": evaluation.id,
                            "subject_id": evaluation.session.subject_id,
                            "created_at": evaluation.created_at,
                            "summary": summary,
                            "observations": [
                                {
                                    "id": observation.id,
                                    "view": view.view,
                                    "title": observation.title,
                                    "text": observation.text,
                                }
                                for view in evaluation.views
                                for observation in view.observations
                            ],
                        }
                    )
                return results
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudieron leer evaluaciones para indexación."
            ) from error

    def prepare_embedding_documents(
        self,
        documents: list[dict[str, Any]],
        evaluation_ids: list[UUID],
        model_name: str,
        model_revision: str,
        dimension: int,
    ) -> list[dict[str, Any]]:
        try:
            evaluation_ids = set(evaluation_ids)
            with self._sessions.begin() as db:
                existing_rows = (
                    db.scalars(
                        select(EvaluationEmbedding).where(
                            EvaluationEmbedding.evaluation_id.in_(evaluation_ids),
                            EvaluationEmbedding.model_name == model_name,
                            EvaluationEmbedding.model_revision == model_revision,
                        )
                    ).all()
                    if evaluation_ids
                    else []
                )
                rows_by_key = {
                    (
                        row.evaluation_id,
                        row.content_type,
                        row.source_key,
                    ): row
                    for row in existing_rows
                }
                desired_keys = {
                    (
                        document["evaluation_id"],
                        document["content_type"],
                        document["source_key"],
                    )
                    for document in documents
                }
                for key, row in rows_by_key.items():
                    if key not in desired_keys:
                        db.delete(row)

                pending = []
                for document in documents:
                    key = (
                        document["evaluation_id"],
                        document["content_type"],
                        document["source_key"],
                    )
                    row = rows_by_key.get(key)
                    if (
                        row is not None
                        and row.content_hash == document["content_hash"]
                        and row.dimension == dimension
                        and row.embedding is not None
                        and row.indexing_status == "ready"
                    ):
                        continue
                    if row is None:
                        row = EvaluationEmbedding(
                            evaluation_id=document["evaluation_id"],
                            subject_id=document["subject_id"],
                            content_type=document["content_type"],
                            source_key=document["source_key"],
                            view=document["view"],
                            model_name=model_name,
                            model_revision=model_revision,
                        )
                        db.add(row)
                    row.subject_id = document["subject_id"]
                    row.view = document["view"]
                    row.content = document["content"]
                    row.content_hash = document["content_hash"]
                    row.dimension = dimension
                    row.embedding = None
                    row.indexing_status = "pending"
                    row.error_message = None
                    row.updated_at = datetime.now(timezone.utc)
                    db.flush()
                    pending.append({"id": row.id, "content": row.content})
            return pending
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudieron preparar los documentos para embeddings."
            ) from error

    def save_embedding_vectors(
        self, vectors_by_id: dict[UUID, list[float]], dimension: int
    ) -> None:
        try:
            with self._sessions.begin() as db:
                for row_id, vector in vectors_by_id.items():
                    if len(vector) != dimension or not all(
                        math.isfinite(value) for value in vector
                    ):
                        raise EvaluationPersistenceError(
                            "El vector no tiene la dimensión esperada o contiene valores no finitos."
                        )
                    row = db.get(EvaluationEmbedding, row_id)
                    if row is None:
                        raise EvaluationPersistenceError(
                            "No se encontró el documento pendiente de indexación."
                        )
                    row.embedding = vector
                    row.dimension = dimension
                    row.indexing_status = "ready"
                    row.error_message = None
                    row.updated_at = datetime.now(timezone.utc)
        except EvaluationPersistenceError:
            raise
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudieron guardar los vectores en PostgreSQL."
            ) from error

    def mark_embeddings_failed(self, row_ids: list[UUID], message: str) -> None:
        try:
            with self._sessions.begin() as db:
                for row_id in row_ids:
                    row = db.get(EvaluationEmbedding, row_id)
                    if row is not None:
                        row.indexing_status = "failed"
                        row.error_message = message[:1000]
                        row.updated_at = datetime.now(timezone.utc)
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo registrar el fallo de indexación."
            ) from error

    def get_embedding_status(
        self, model_name: str, model_revision: str
    ) -> dict[str, int]:
        try:
            with self._sessions() as db:
                rows = db.execute(
                    select(
                        EvaluationEmbedding.indexing_status,
                        func.count(EvaluationEmbedding.id),
                    )
                    .where(
                        EvaluationEmbedding.model_name == model_name,
                        EvaluationEmbedding.model_revision == model_revision,
                    )
                    .group_by(EvaluationEmbedding.indexing_status)
                ).all()
                counts = {state: count for state, count in rows}
                return {
                    "pending": counts.get("pending", 0),
                    "ready": counts.get("ready", 0),
                    "failed": counts.get("failed", 0),
                    "total": sum(counts.values()),
                }
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo consultar el estado de indexación."
            ) from error

    def search_embeddings(
        self,
        subject_code: str,
        query_vector: list[float],
        model_name: str,
        model_revision: str,
        dimension: int,
        *,
        view: str | None,
        content_type: str | None,
        limit: int,
        current_only: bool = False,
        evaluation_id: UUID | None = None,
    ) -> list[dict[str, Any]]:
        try:
            with self._sessions() as db:
                query = (
                    select(EvaluationEmbedding, Evaluation, Subject)
                    .join(
                        Evaluation,
                        EvaluationEmbedding.evaluation_id == Evaluation.id,
                    )
                    .join(CaptureSession, Evaluation.session_id == CaptureSession.id)
                    .join(Subject, CaptureSession.subject_id == Subject.id)
                    .where(
                        Subject.pseudonym == subject_code,
                        EvaluationEmbedding.subject_id == Subject.id,
                        EvaluationEmbedding.model_name == model_name,
                        EvaluationEmbedding.model_revision == model_revision,
                        EvaluationEmbedding.dimension == dimension,
                        EvaluationEmbedding.indexing_status == "ready",
                        EvaluationEmbedding.embedding.is_not(None),
                    )
                )
                if view is not None:
                    query = query.where(EvaluationEmbedding.view == view)
                if content_type is not None:
                    query = query.where(EvaluationEmbedding.content_type == content_type)
                if current_only:
                    query = query.where(Evaluation.is_current.is_(True))
                if evaluation_id is not None:
                    query = query.where(Evaluation.id == evaluation_id)

                if self.engine.dialect.name == "postgresql":
                    distance = EvaluationEmbedding.embedding.cosine_distance(
                        query_vector
                    )
                    rows = db.execute(
                        query.add_columns(distance.label("distance"))
                        .order_by(distance.asc())
                        .limit(limit)
                    ).all()
                    return [
                        self._semantic_result(embedding, evaluation, subject, 1 - score)
                        for embedding, evaluation, subject, score in rows
                    ]

                rows = db.execute(query).all()
                scored = [
                    (
                        self._cosine_similarity(query_vector, embedding.embedding),
                        embedding,
                        evaluation,
                        subject,
                    )
                    for embedding, evaluation, subject in rows
                ]
                scored.sort(key=lambda result: result[0], reverse=True)
                return [
                    self._semantic_result(embedding, evaluation, subject, score)
                    for score, embedding, evaluation, subject in scored[:limit]
                ]
        except EvaluationPersistenceError:
            raise
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo ejecutar la búsqueda semántica."
            ) from error

    def get_assistant_context(
        self,
        subject_code: str,
        *,
        evaluation_id: UUID | None = None,
        evaluation_ids: list[UUID] | None = None,
        limit: int = 3,
    ) -> list[dict[str, Any]]:
        try:
            with self._sessions() as db:
                subject = db.scalar(
                    select(Subject).where(Subject.pseudonym == subject_code)
                )
                if subject is None:
                    raise SubjectNotFoundError(
                        "No existe un sujeto con ese código pseudónimo."
                    )
                query = (
                    select(Evaluation)
                    .join(CaptureSession)
                    .where(
                        CaptureSession.subject_id == subject.id,
                        Evaluation.is_current.is_(True),
                    )
                    .options(
                        selectinload(Evaluation.session),
                        selectinload(Evaluation.views).selectinload(
                            EvaluationView.metrics
                        ),
                        selectinload(Evaluation.views).selectinload(
                            EvaluationView.observations
                        ),
                    )
                    .order_by(Evaluation.created_at.desc(), Evaluation.id.desc())
                )
                if evaluation_id is not None:
                    query = query.where(Evaluation.id == evaluation_id)
                elif evaluation_ids is not None:
                    if not evaluation_ids:
                        return []
                    query = query.where(Evaluation.id.in_(evaluation_ids))
                else:
                    query = query.limit(limit)

                evaluations = db.scalars(query).unique().all()
                if evaluation_id is not None and not evaluations:
                    raise AssistantEvaluationNotFoundError(
                        "La evaluación no existe, ya no está vigente o pertenece "
                        "a otro sujeto."
                    )
                return [
                    self._assistant_evaluation_snapshot(evaluation, subject_code)
                    for evaluation in evaluations
                ]
        except (
            SubjectNotFoundError,
            AssistantEvaluationNotFoundError,
        ):
            raise
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo recuperar el contexto del asistente."
            ) from error

    def get_assistant_conversation(
        self,
        conversation_id: UUID,
        subject_code: str,
        message_limit: int = 12,
    ) -> dict[str, Any]:
        try:
            with self._sessions() as db:
                conversation = db.scalar(
                    select(AssistantConversation)
                    .join(Subject)
                    .where(
                        AssistantConversation.id == conversation_id,
                        Subject.pseudonym == subject_code,
                    )
                )
                if conversation is None:
                    exists = db.scalar(
                        select(AssistantConversation.id).where(
                            AssistantConversation.id == conversation_id
                        )
                    )
                    if exists is not None:
                        raise AssistantSubjectMismatchError(
                            "La conversación pertenece a otro sujeto."
                        )
                    raise AssistantConversationNotFoundError(
                        "No se encontró la conversación."
                    )
                messages = db.scalars(
                    select(AssistantMessage)
                    .where(AssistantMessage.conversation_id == conversation.id)
                    .order_by(
                        AssistantMessage.created_at.desc(),
                        AssistantMessage.id.desc(),
                    )
                    .limit(message_limit)
                ).all()
                messages.reverse()
                return {
                    "conversation_id": str(conversation.id),
                    "subject_code": subject_code,
                    "context_evaluation_id": (
                        str(conversation.context_evaluation_id)
                        if conversation.context_evaluation_id
                        else None
                    ),
                    "created_at": conversation.created_at.isoformat(),
                    "updated_at": conversation.updated_at.isoformat(),
                    "messages": [
                        {
                            "id": str(message.id),
                            "role": message.role,
                            "content": message.content,
                            "created_at": message.created_at.isoformat(),
                            "references": self._assistant_message_references(
                                db, message.id, subject_code
                            ),
                        }
                        for message in messages
                    ],
                }
        except (
            AssistantConversationNotFoundError,
            AssistantSubjectMismatchError,
        ):
            raise
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo consultar la conversación."
            ) from error

    def list_assistant_conversations(
        self, subject_code: str, limit: int = 50
    ) -> list[dict[str, Any]]:
        try:
            with self._sessions() as db:
                subject = db.scalar(
                    select(Subject).where(Subject.pseudonym == subject_code)
                )
                if subject is None:
                    raise SubjectNotFoundError(
                        "No existe un sujeto con ese código pseudónimo."
                    )
                conversations = db.scalars(
                    select(AssistantConversation)
                    .where(AssistantConversation.subject_id == subject.id)
                    .order_by(
                        AssistantConversation.updated_at.desc(),
                        AssistantConversation.id.desc(),
                    )
                    .limit(limit)
                ).all()
                result = []
                for conversation in conversations:
                    first_message = db.scalar(
                        select(AssistantMessage.content)
                        .where(
                            AssistantMessage.conversation_id == conversation.id,
                            AssistantMessage.role == "user",
                        )
                        .order_by(AssistantMessage.created_at, AssistantMessage.id)
                        .limit(1)
                    )
                    message_count = db.scalar(
                        select(func.count(AssistantMessage.id)).where(
                            AssistantMessage.conversation_id == conversation.id
                        )
                    ) or 0
                    result.append(
                        {
                            "conversation_id": str(conversation.id),
                            "subject_code": subject_code,
                            "context_evaluation_id": (
                                str(conversation.context_evaluation_id)
                                if conversation.context_evaluation_id
                                else None
                            ),
                            "preview": (first_message or "")[:200],
                            "message_count": message_count,
                            "created_at": conversation.created_at.isoformat(),
                            "updated_at": conversation.updated_at.isoformat(),
                        }
                    )
                return result
        except SubjectNotFoundError:
            raise
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo listar el historial del asistente."
            ) from error

    def save_assistant_exchange(
        self,
        *,
        subject_code: str,
        conversation_id: UUID | None,
        evaluation_id: UUID | None,
        user_content: str,
        assistant_content: str,
        references: list[dict[str, Any]],
    ) -> dict[str, Any]:
        try:
            with self._sessions.begin() as db:
                subject = db.scalar(
                    select(Subject).where(Subject.pseudonym == subject_code)
                )
                if subject is None:
                    raise SubjectNotFoundError(
                        "No existe un sujeto con ese código pseudónimo."
                    )
                if evaluation_id is not None:
                    valid_evaluation = db.scalar(
                        select(Evaluation.id)
                        .join(CaptureSession)
                        .where(
                            Evaluation.id == evaluation_id,
                            Evaluation.is_current.is_(True),
                            CaptureSession.subject_id == subject.id,
                        )
                    )
                    if valid_evaluation is None:
                        raise AssistantEvaluationNotFoundError(
                            "La evaluación de contexto ya no está disponible "
                            "para este sujeto."
                        )

                if conversation_id is None:
                    conversation = AssistantConversation(
                        subject_id=subject.id,
                        context_evaluation_id=evaluation_id,
                    )
                    db.add(conversation)
                    db.flush()
                else:
                    conversation = db.scalar(
                        select(AssistantConversation).where(
                            AssistantConversation.id == conversation_id
                        )
                    )
                    if conversation is None:
                        raise AssistantConversationNotFoundError(
                            "No se encontró la conversación."
                        )
                    if conversation.subject_id != subject.id:
                        raise AssistantSubjectMismatchError(
                            "La conversación pertenece a otro sujeto."
                        )
                    if evaluation_id is not None:
                        conversation.context_evaluation_id = evaluation_id
                    conversation.updated_at = utc_now()

                user_message = AssistantMessage(
                    conversation_id=conversation.id,
                    role="user",
                    content=user_content,
                )
                assistant_message = AssistantMessage(
                    conversation_id=conversation.id,
                    role="assistant",
                    content=assistant_content,
                )
                db.add_all((user_message, assistant_message))
                db.flush()

                referenced_ids = {
                    UUID(reference["evaluation_id"])
                    for reference in references
                    if reference.get("evaluation_id")
                }
                if referenced_ids:
                    valid_ids = set(
                        db.scalars(
                            select(Evaluation.id)
                            .join(CaptureSession)
                            .where(
                                Evaluation.id.in_(referenced_ids),
                                CaptureSession.subject_id == subject.id,
                            )
                        ).all()
                    )
                    if valid_ids != referenced_ids:
                        raise AssistantEvaluationNotFoundError(
                            "Una fuente dejó de estar disponible antes de guardar "
                            "la conversación."
                        )
                for reference in references:
                    reference_evaluation_id = reference.get("evaluation_id")
                    if not reference_evaluation_id:
                        continue
                    db.add(
                        AssistantMessageReference(
                            message_id=assistant_message.id,
                            evaluation_id=UUID(reference_evaluation_id),
                            source_type=reference["source_type"],
                            source_key=reference["source_key"],
                            source_label=reference["source_label"],
                            view=reference.get("view"),
                        )
                    )
                db.flush()
                return {
                    "conversation_id": str(conversation.id),
                    "created_at": assistant_message.created_at.isoformat(),
                }
        except (
            SubjectNotFoundError,
            AssistantEvaluationNotFoundError,
            AssistantConversationNotFoundError,
            AssistantSubjectMismatchError,
        ):
            raise
        except (ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo guardar la conversación del asistente."
            ) from error

    def delete_assistant_conversation(
        self, conversation_id: UUID, subject_code: str
    ) -> bool:
        try:
            with self._sessions.begin() as db:
                conversation = db.scalar(
                    select(AssistantConversation)
                    .join(Subject)
                    .where(
                        AssistantConversation.id == conversation_id,
                        Subject.pseudonym == subject_code,
                    )
                )
                if conversation is None:
                    exists = db.scalar(
                        select(AssistantConversation.id).where(
                            AssistantConversation.id == conversation_id
                        )
                    )
                    if exists is not None:
                        raise AssistantSubjectMismatchError(
                            "La conversación pertenece a otro sujeto."
                        )
                    return False
                db.delete(conversation)
                return True
        except AssistantSubjectMismatchError:
            raise
        except SQLAlchemyError as error:
            raise EvaluationPersistenceError(
                "No se pudo eliminar la conversación."
            ) from error

    @staticmethod
    def _assistant_evaluation_snapshot(
        evaluation: Evaluation, subject_code: str
    ) -> dict[str, Any]:
        metrics = [
            {
                "view": view.view,
                "view_status": view.status,
                "name": metric.name,
                "value": metric.value,
                "unit": metric.unit,
                "threshold": metric.threshold,
                "status": metric.status,
                "details": metric.details,
            }
            for view in evaluation.views
            for metric in view.metrics
        ]
        observations = [
            {
                "id": str(observation.id),
                "view": view.view,
                "view_status": view.status,
                "title": observation.title,
                "text": observation.text,
                "severity": observation.severity,
                "related_metrics": observation.related_metrics,
            }
            for view in evaluation.views
            for observation in view.observations
        ]
        return {
            "id": str(evaluation.id),
            "session_id": str(evaluation.session_id),
            "subject_code": subject_code,
            "created_at": evaluation.created_at.isoformat(),
            "method": evaluation.method,
            "version": evaluation.version,
            "status": evaluation.status,
            "thresholds": evaluation.report.get("thresholds"),
            "views": [
                {"view": view.view, "status": view.status}
                for view in evaluation.views
            ],
            "metrics": metrics,
            "observations": observations,
        }

    @staticmethod
    def _assistant_message_references(
        db: Any, message_id: UUID, subject_code: str
    ) -> list[dict[str, Any]]:
        rows = db.execute(
            select(AssistantMessageReference, Evaluation)
            .join(
                Evaluation,
                AssistantMessageReference.evaluation_id == Evaluation.id,
            )
            .join(CaptureSession, Evaluation.session_id == CaptureSession.id)
            .join(Subject, CaptureSession.subject_id == Subject.id)
            .where(
                AssistantMessageReference.message_id == message_id,
                Subject.pseudonym == subject_code,
            )
        ).all()
        return [
            {
                "evaluation_id": str(evaluation.id),
                "evaluation_date": evaluation.created_at.isoformat(),
                "view": reference.view,
                "source_type": reference.source_type,
                "source_key": reference.source_key,
                "source_label": reference.source_label,
            }
            for reference, evaluation in rows
        ]

    @staticmethod
    def _cosine_similarity(
        first: list[float], second: list[float] | None
    ) -> float:
        if second is None or len(first) != len(second):
            return -1.0
        dot = sum(left * right for left, right in zip(first, second, strict=True))
        first_norm = math.sqrt(sum(value * value for value in first))
        second_norm = math.sqrt(sum(value * value for value in second))
        if first_norm == 0 or second_norm == 0:
            return -1.0
        return dot / (first_norm * second_norm)

    @staticmethod
    def _semantic_result(
        embedding: EvaluationEmbedding,
        evaluation: Evaluation,
        subject: Subject,
        similarity: float,
    ) -> dict[str, Any]:
        return {
            "embedding_id": str(embedding.id),
            "evaluation_id": str(evaluation.id),
            "session_id": str(evaluation.session_id),
            "subject_code": subject.pseudonym,
            "evaluated_at": evaluation.created_at.isoformat(),
            "evaluation_version": evaluation.version,
            "evaluation_status": evaluation.status,
            "view": embedding.view,
            "content_type": embedding.content_type,
            "text": embedding.content,
            "similarity": max(-1.0, min(1.0, float(similarity))),
        }

    @staticmethod
    def _comparison_snapshot(evaluation: Evaluation) -> dict[str, Any]:
        return {
            "id": str(evaluation.id),
            "session_id": str(evaluation.session_id),
            "subject_code": evaluation.session.subject.pseudonym,
            "created_at": evaluation.created_at.isoformat(),
            "method": evaluation.method,
            "version": evaluation.version,
            "status": evaluation.status,
            "thresholds": evaluation.report.get("thresholds"),
            "metrics": [
                {
                    "view": view.view,
                    "view_status": view.status,
                    "name": metric.name,
                    "value": metric.value,
                    "unit": metric.unit,
                    "threshold": metric.threshold,
                    "status": metric.status,
                    "details": metric.details,
                }
                for view in evaluation.views
                for metric in view.metrics
            ],
        }

    def get_photo_path(
        self, session_id: str, view: str, storage_root: Path
    ) -> Path | None:
        try:
            with self._sessions() as db:
                photo = db.scalar(
                    select(EvaluationPhoto).where(
                        EvaluationPhoto.session_id == UUID(session_id),
                        EvaluationPhoto.view == view,
                    )
                )
                if photo is None:
                    return None
                path = (storage_root / photo.file_path).resolve()
                if storage_root.resolve() not in path.parents or not path.is_file():
                    raise EvaluationPersistenceError(
                        "El archivo fotográfico registrado no está disponible."
                    )
                return path
        except EvaluationPersistenceError:
            raise
        except (ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo consultar la fotografía registrada."
            ) from error

    def delete_session(self, session_id: str) -> bool:
        try:
            session_uuid = UUID(session_id)
            with self._sessions.begin() as db:
                capture_session = db.get(CaptureSession, session_uuid)
                if capture_session is None:
                    return False
                subject_id = capture_session.subject_id
                db.delete(capture_session)
                remaining = db.scalar(
                    select(func.count(CaptureSession.id)).where(
                        CaptureSession.subject_id == subject_id,
                        CaptureSession.id != session_uuid,
                    )
                )
                if not remaining:
                    subject = db.get(Subject, subject_id)
                    if subject is not None:
                        db.delete(subject)
            return True
        except (ValueError, SQLAlchemyError) as error:
            raise EvaluationPersistenceError(
                "No se pudo eliminar la evaluación de PostgreSQL."
            ) from error
