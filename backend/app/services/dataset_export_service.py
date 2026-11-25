from __future__ import annotations

import csv
import hashlib
import json
import logging
import os
import re
import threading
from datetime import datetime, timezone
from importlib.metadata import version
from pathlib import Path
from typing import Any, Mapping
from uuid import UUID, uuid4

import cv2
import numpy as np
from jsonschema import Draft202012Validator, FormatChecker, ValidationError

from app.services.dataset_contract_service import (
    DatasetIntegrityError,
    SessionValidationResult,
    validate_capture_session,
    verify_stored_image,
)
from app.services.pose_service import (
    InvalidPoseImageError,
    PoseModelUnavailableError,
    PoseService,
    PoseServiceError,
)

LOGGER = logging.getLogger(__name__)
SCHEMA_ROOT = Path(__file__).resolve().parents[3]
VIEWS = ("front", "left_profile", "back", "right_profile")
PARTICIPANT_ID_PATTERN = re.compile(r"P-[A-Za-z0-9_-]+")
CAPTURE_QUALITY_STATUSES = {
    "usable",
    "repeat_requested",
    "not_assessable",
    "needs_review",
    "pending",
}
ORIENTATION_SOURCES = {"participant", "operator", "not_confirmed"}


class DatasetExportError(Exception):
    """Base error for dataset sessions and export operations."""


class DatasetSessionNotFoundError(DatasetExportError):
    """The requested dataset session does not exist."""


class DatasetSessionConflictError(DatasetExportError):
    """The requested operation is not allowed for the session state."""


class DatasetExportValidationError(DatasetExportError):
    """The request or an export record violates the dataset contract."""


class DatasetExportStorageError(DatasetExportError):
    """A dataset artifact could not be read or written."""


class DatasetExportService:
    def __init__(
        self,
        storage_dir: Path,
        pose_service: PoseService,
        pose_model_path: Path,
        capture_software_version: str | None = None,
    ) -> None:
        self._storage_dir = storage_dir.resolve()
        self._pose_service = pose_service
        self._pose_model_path = pose_model_path
        self._capture_software_version = capture_software_version
        self._lock = threading.RLock()
        self._manifest_path = self._storage_dir / "metadata" / "manifest.csv"
        self._sessions_dir = self._storage_dir / "metadata" / "sessions"
        self._summaries_dir = self._storage_dir / "metadata" / "session_summaries"
        self._consents_dir = self._storage_dir / "metadata" / "consents"
        self._pending_captures_dir = (
            self._storage_dir / "metadata" / "pending_captures"
        )

        self._manifest_schema = self._load_schema("manifest.schema.json")
        self._landmarks_schema = self._load_schema("landmarks.schema.json")
        self._session_schema = self._load_schema("session.schema.json")
        format_checker = FormatChecker()
        self._manifest_validator = Draft202012Validator(
            self._manifest_schema, format_checker=format_checker
        )
        self._landmarks_validator = Draft202012Validator(
            self._landmarks_schema, format_checker=format_checker
        )
        self._session_validator = Draft202012Validator(
            self._session_schema, format_checker=format_checker
        )
        self._manifest_fields = list(self._manifest_schema["properties"])
        with self._lock:
            self._recover_pending_captures()
            self._report_orphaned_artifacts()

    def create_consent_record(
        self,
        participant_id: str,
        consent_form_version: str,
        written_authorization_confirmed: bool,
    ) -> dict[str, Any]:
        if PARTICIPANT_ID_PATTERN.fullmatch(participant_id) is None:
            raise DatasetExportValidationError("participant_id no es válido.")
        if not consent_form_version.strip():
            raise DatasetExportValidationError(
                "consent_form_version es obligatorio."
            )
        if written_authorization_confirmed is not True:
            raise DatasetExportValidationError(
                "Debe confirmarse que existe autorización escrita para usar imágenes."
            )

        with self._lock:
            consent = {
                "consent_id": str(uuid4()),
                "participant_id": participant_id,
                "consent_form_version": consent_form_version.strip(),
                "written_authorization_confirmed": True,
                "authorization_status": "authorized",
                "recorded_at_utc": self._now(),
            }
            try:
                self._atomic_write_json(
                    self._consent_path(consent["consent_id"]), consent
                )
            except OSError as error:
                raise DatasetExportStorageError(
                    "No se pudo registrar la autorización."
                ) from error
            return dict(consent)

    def create_session(
        self, participant_id: str, consent_id: str, protocol_version: str
    ) -> dict[str, Any]:
        if PARTICIPANT_ID_PATTERN.fullmatch(participant_id) is None:
            raise DatasetExportValidationError("participant_id no es válido.")
        if not protocol_version.strip():
            raise DatasetExportValidationError("protocol_version es obligatorio.")

        with self._lock:
            self._recover_pending_captures()
            consent = self._read_consent(consent_id)
            if (
                consent.get("participant_id") != participant_id
                or consent.get("written_authorization_confirmed") is not True
                or consent.get("authorization_status") != "authorized"
            ):
                raise DatasetExportValidationError(
                    "La autorización no corresponde al participante o no está vigente."
                )
            now = self._now()
            session = {
                "participant_id": participant_id,
                "session_id": str(uuid4()),
                "consent_ref": consent["consent_id"],
                "protocol_version": protocol_version,
                "created_at_utc": now,
                "closed_at_utc": None,
                "status": "open",
            }
            try:
                self._atomic_write_json(self._session_path(session["session_id"]), session)
            except OSError as error:
                raise DatasetExportStorageError(
                    "No se pudo crear la sesión del dataset."
                ) from error
            return self._public_session(session)

    def get_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            self._recover_pending_captures()
            session = self._read_session(session_id)
            session_id = session["session_id"]
            response = self._public_session(session)
            summary_path = self._summary_path(session_id)
            if summary_path.is_file() or session["status"] == "closed":
                response.update(self._refresh_session_summary(session))
            return response

    def validate_capture_request(
        self, session_id: str, view: str, metadata: Mapping[str, Any]
    ) -> None:
        if view not in VIEWS:
            raise DatasetExportValidationError(
                "view debe ser front, left_profile, back o right_profile."
            )
        with self._lock:
            self._recover_pending_captures()
            session = self._read_session(session_id)
            if session["status"] != "open":
                raise DatasetSessionConflictError("La sesión del dataset está cerrada.")
            self._validate_session_consent(session)
            self._validate_capture_metadata(metadata)

    def record_capture_failure(
        self,
        session_id: str,
        view: str,
        metadata: Mapping[str, Any],
        error_code: str,
    ) -> dict[str, Any]:
        if error_code not in {"camera_timeout", "invalid_jpeg", "other"}:
            raise DatasetExportValidationError("Código de error de captura no válido.")

        with self._lock:
            self._recover_pending_captures()
            session = self._read_session(session_id)
            session_id = session["session_id"]
            self._ensure_session_open(session)
            self._validate_session_consent(session)
            if view not in VIEWS:
                raise DatasetExportValidationError(
                    "view debe ser front, left_profile, back o right_profile."
                )
            self._validate_capture_metadata(metadata)
            attempt = self._next_attempt(session_id, view)
            capture_id = self._new_capture_id(
                session["participant_id"], session["session_id"], view
            )
            now = self._now()
            row = self._base_manifest_row(
                session, capture_id, view, attempt, metadata, now
            )
            row.update(
                capture_status="failed",
                capture_quality_status="not_assessable",
                selected_for_view=False,
                storage_status="not_received",
                integrity_status="not_applicable",
                integrity_observed_sha256=None,
                landmark_status="not_run",
                captured_at_utc=None,
                image_format=None,
                image_retention_status="not_received",
                image_path=None,
                sha256=None,
                width=None,
                height=None,
                size_bytes=None,
                landmarks_path=None,
                capture_error_code=error_code,
                storage_error_code=None,
                integrity_error_code=None,
                landmark_error_code=None,
                session_error_code=None,
            )
            self._commit_manifest_row(row)
            return dict(row)

    def capture(
        self,
        session_id: str,
        view: str,
        metadata: Mapping[str, Any],
        image_bytes: bytes,
    ) -> dict[str, Any]:
        with self._lock:
            self._recover_pending_captures()
            session = self._read_session(session_id)
            session_id = session["session_id"]
            self._ensure_session_open(session)
            self._validate_session_consent(session)
            self._validate_capture_metadata(metadata)
            if view not in VIEWS:
                raise DatasetExportValidationError(
                    "view debe ser front, left_profile, back o right_profile."
                )
            if not isinstance(image_bytes, bytes) or not image_bytes:
                raise DatasetExportValidationError(
                    "La captura debe contener bytes JPEG."
                )

            attempt = self._next_attempt(session_id, view)
            capture_id = self._new_capture_id(
                session["participant_id"], session_id, view
            )
            captured_at = self._now()
            row = self._base_manifest_row(
                session, capture_id, view, attempt, metadata, captured_at
            )
            decoded_input = self._decode_jpeg(image_bytes)
            if decoded_input is None:
                return self._record_discarded_jpeg(row)

            image_relative_path = (
                f"images/{session['participant_id']}/{session_id}/"
                f"{view}-{capture_id}.jpg"
            )
            image_path = self._storage_dir / image_relative_path
            expected_sha256 = hashlib.sha256(image_bytes).hexdigest()
            row.update(
                image_format="image/jpeg",
                image_retention_status="stored",
                image_path=image_relative_path,
                sha256=expected_sha256,
                width=decoded_input.shape[1],
                height=decoded_input.shape[0],
                size_bytes=len(image_bytes),
            )
            journal_path = self._pending_capture_path(capture_id)
            journal = {
                "capture_id": capture_id,
                "image_path": image_relative_path,
                "expected_sha256": expected_sha256,
                "width": decoded_input.shape[1],
                "height": decoded_input.shape[0],
                "size_bytes": len(image_bytes),
                "select_for_view": metadata["select_for_view"] is True,
                "row": row,
            }
            try:
                self._atomic_write_json(journal_path, journal)
            except OSError as error:
                raise DatasetExportStorageError(
                    "No se pudo iniciar la transacción de captura."
                ) from error

            if image_path.exists():
                self._remove_pending_capture(journal_path)
                raise DatasetSessionConflictError(
                    "La ruta de la captura ya existe; no se sobrescribió la fotografía."
                )
            try:
                self._atomic_write_bytes(image_path, image_bytes)
            except OSError:
                LOGGER.exception("Falló la escritura del JPEG capturado.")
                row.update(
                    capture_status="captured",
                    capture_quality_status=str(metadata["capture_quality_status"]),
                    selected_for_view=False,
                    storage_status="write_failed",
                    integrity_status="not_applicable",
                    integrity_observed_sha256=None,
                    landmark_status="not_run",
                    captured_at_utc=captured_at,
                    image_format=None,
                    image_retention_status=None,
                    image_path=None,
                    sha256=None,
                    width=None,
                    height=None,
                    size_bytes=None,
                    landmarks_path=None,
                    capture_error_code=None,
                    storage_error_code="storage_write_error",
                    integrity_error_code=None,
                    landmark_error_code=None,
                    session_error_code=None,
                )
                self._commit_capture_manifest_row(row)
                self._remove_pending_capture(journal_path)
                return dict(row)

            try:
                stored_bytes = image_path.read_bytes()
            except OSError:
                LOGGER.exception("No se pudo verificar el JPEG almacenado.")
                row.update(
                    capture_status="captured",
                    capture_quality_status=str(metadata["capture_quality_status"]),
                    selected_for_view=False,
                    storage_status="stored",
                    integrity_status="verification_error",
                    integrity_observed_sha256=None,
                    landmark_status="not_run",
                    captured_at_utc=captured_at,
                    image_format="image/jpeg",
                    image_retention_status="stored",
                    image_path=image_relative_path,
                    sha256=expected_sha256,
                    width=decoded_input.shape[1],
                    height=decoded_input.shape[0],
                    size_bytes=len(image_bytes),
                    landmarks_path=None,
                    capture_error_code=None,
                    storage_error_code=None,
                    integrity_error_code="integrity_verification_error",
                    landmark_error_code=None,
                    session_error_code=None,
                )
                self._commit_capture_manifest_row(row)
                self._remove_pending_capture(journal_path)
                return dict(row)

            observed_sha256 = hashlib.sha256(stored_bytes).hexdigest()
            stored_image = self._decode_jpeg(stored_bytes)
            if stored_image is None:
                integrity_status = "verification_error"
                observed_sha256_value = None
                width, height = decoded_input.shape[1], decoded_input.shape[0]
            else:
                width, height = stored_image.shape[1], stored_image.shape[0]
                integrity_status = (
                    "verified"
                    if stored_bytes == image_bytes
                    and expected_sha256 == observed_sha256
                    else "sha256_mismatch"
                )
                observed_sha256_value = observed_sha256

            row.update(
                capture_status="captured",
                capture_quality_status=str(metadata["capture_quality_status"]),
                selected_for_view=(
                    bool(metadata["select_for_view"])
                    and integrity_status == "verified"
                ),
                storage_status="stored",
                integrity_status=integrity_status,
                integrity_observed_sha256=observed_sha256_value,
                landmark_status="not_run",
                captured_at_utc=captured_at,
                image_format="image/jpeg",
                image_retention_status="stored",
                image_path=image_relative_path,
                sha256=expected_sha256,
                width=width,
                height=height,
                size_bytes=len(stored_bytes),
                landmarks_path=None,
                capture_error_code=None,
                storage_error_code=None,
                integrity_error_code=(
                    "sha256_mismatch"
                    if integrity_status == "sha256_mismatch"
                    else "integrity_verification_error"
                    if integrity_status == "verification_error"
                    else None
                ),
                landmark_error_code=None,
                session_error_code=None,
            )

            if integrity_status == "verified":
                try:
                    verify_stored_image(row, self._storage_dir)
                except DatasetIntegrityError as error:
                    row["selected_for_view"] = False
                    row["integrity_status"] = error.status
                    row["integrity_error_code"] = (
                        "sha256_mismatch"
                        if error.status == "sha256_mismatch"
                        else "integrity_verification_error"
                    )
                    if error.status == "verification_error":
                        row["integrity_observed_sha256"] = None
                else:
                    self._process_landmarks(row, stored_bytes)

            self._commit_capture_manifest_row(row)
            self._remove_pending_capture(journal_path)
            return dict(row)

    def close_session(self, session_id: str) -> dict[str, Any]:
        with self._lock:
            self._recover_pending_captures()
            session = self._read_session(session_id)
            session_id = session["session_id"]
            if session["status"] == "closed":
                return self._read_close_result(session_id)
            self._validate_session_consent(session)

            rows = self._load_manifest_rows()
            session_rows = [
                row
                for row in rows
                if row.get("participant_id") == session["participant_id"]
                and row.get("session_id") == session_id
            ]
            self._refresh_selected_integrity(session_rows)

            attempted_views = {row.get("view") for row in session_rows}
            for view in VIEWS:
                if view not in attempted_views:
                    missing_row = self._missing_manifest_row(session, view)
                    self._manifest_validator.validate(missing_row)
                    rows.append(missing_row)
                    session_rows.append(missing_row)
            self._write_manifest_rows(rows)

            references = [
                {
                    "capture_id": str(row["capture_id"]),
                    "view": str(row["view"]),
                    "sha256": str(row["sha256"]),
                }
                for row in sorted(
                    (
                        row
                        for row in session_rows
                        if row.get("selected_for_view") is True
                    ),
                    key=lambda item: VIEWS.index(item["view"]),
                )
                if isinstance(row.get("sha256"), str)
            ]
            provisional = {
                "schema_version": "1.0.0-draft",
                "participant_id": session["participant_id"],
                "session_id": session_id,
                "capture_session_complete": False,
                "selected_captures": references,
                "posture_evaluation_status": "not_assessable",
                "reason_codes": [],
            }
            derived = validate_capture_session(rows, provisional, self._storage_dir)
            summary = {
                "schema_version": "1.0.0-draft",
                "participant_id": session["participant_id"],
                "session_id": session_id,
                "capture_session_complete": derived.capture_session_complete,
                "selected_captures": list(derived.selected_captures),
                "posture_evaluation_status": derived.posture_evaluation_status,
                "reason_codes": list(derived.reason_codes),
            }
            self._session_validator.validate(summary)
            final_validation = validate_capture_session(
                rows, summary, self._storage_dir
            )
            try:
                self._atomic_write_json(self._summary_path(session_id), summary)
                session["status"] = "closed"
                session["closed_at_utc"] = self._now()
                self._atomic_write_json(self._session_path(session_id), session)
            except OSError as error:
                raise DatasetExportStorageError(
                    "No se pudo persistir el cierre de la sesión."
                ) from error
            return {
                "summary": summary,
                "is_valid": final_validation.is_valid,
                "issues": [
                    {
                        "code": issue.code,
                        "message": issue.message,
                        "capture_id": issue.capture_id,
                    }
                    for issue in final_validation.issues
                ],
            }

    def _process_landmarks(self, row: dict[str, Any], image_bytes: bytes) -> None:
        try:
            pose_result = self._pose_service.detect(image_bytes)
            processing_status = "succeeded"
            error = None
            if pose_result.get("pose_detected") is not True:
                landmark_status = "no_pose"
            else:
                landmark_status = "succeeded"
        except PoseModelUnavailableError:
            LOGGER.exception("Pose Landmarker no está disponible.")
            pose_result = None
            processing_status = "error"
            landmark_status = "error"
            error = {
                "code": "pose_model_unavailable",
                "message": "No se pudo cargar el modelo de pose.",
            }
        except InvalidPoseImageError:
            LOGGER.exception("Pose Landmarker no pudo decodificar el JPEG.")
            pose_result = None
            processing_status = "error"
            landmark_status = "error"
            error = {
                "code": "invalid_pose_image",
                "message": "Pose Landmarker no pudo decodificar la imagen.",
            }
        except PoseServiceError:
            LOGGER.exception("Pose Landmarker produjo un error de procesamiento.")
            pose_result = None
            processing_status = "error"
            landmark_status = "error"
            error = {
                "code": "pose_service_error",
                "message": "Falló el procesamiento de pose.",
            }
        except Exception:
            LOGGER.exception("Error inesperado procesando landmarks.")
            pose_result = None
            processing_status = "error"
            landmark_status = "error"
            error = {
                "code": "other",
                "message": "Error inesperado procesando landmarks.",
            }

        if processing_status == "succeeded":
            error = None
        payload = self._landmarks_payload(row, pose_result, processing_status, error)
        try:
            self._landmarks_validator.validate(payload)
        except ValidationError:
            LOGGER.exception("PoseService devolvió una respuesta fuera del schema.")
            landmark_status = "error"
            processing_status = "error"
            error = {
                "code": "other",
                "message": "La respuesta de pose no cumple el schema de landmarks.",
            }
            payload = self._landmarks_payload(row, None, processing_status, error)

        relative_path = (
            f"landmarks/mediapipe_pose_landmarker/"
            f"{row['participant_id']}/{row['session_id']}/{row['view']}"
            f"-{row['capture_id']}.json"
        )
        try:
            self._atomic_write_json(
                self._storage_dir / relative_path,
                payload,
            )
        except (OSError, TypeError, ValueError):
            LOGGER.exception("No se pudo guardar el JSON de landmarks.")
            row["landmark_status"] = "error"
            row["landmark_error_code"] = "other"
            row["landmarks_path"] = None
            row["quality_note"] = "No se pudo guardar el JSON de landmarks."
            return

        row["landmark_status"] = landmark_status
        row["landmark_error_code"] = (
            error["code"] if landmark_status == "error" and error else None
        )
        row["landmarks_path"] = relative_path

    def _landmarks_payload(
        self,
        row: Mapping[str, Any],
        pose_result: Mapping[str, Any] | None,
        processing_status: str,
        error: Mapping[str, str] | None,
    ) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0-draft",
            "participant_id": row["participant_id"],
            "session_id": row["session_id"],
            "capture_id": row["capture_id"],
            "view": row["view"],
            "image": {
                "path": row["image_path"],
                "sha256": row["sha256"],
                "width": row["width"],
                "height": row["height"],
            },
            "model": {
                "name": "MediaPipe Pose Landmarker",
                "model_version": None,
                "mediapipe_version": version("mediapipe"),
                "running_mode": "IMAGE",
                "num_poses": 1,
                "task_asset_sha256": self._model_sha256(),
            },
            "processed_at_utc": self._now(),
            "coordinate_semantics": {
                "x_y": "normalized_image_coordinates",
                "z": "model_relative_depth_estimate_not_metric",
                "world_landmarks_included": False,
            },
            "processing_status": processing_status,
            "pose_result": pose_result,
            "error": error,
        }

    def _model_sha256(self) -> str | None:
        try:
            model_bytes = self._pose_model_path.read_bytes()
        except OSError:
            return None
        return hashlib.sha256(model_bytes).hexdigest()

    def _base_manifest_row(
        self,
        session: Mapping[str, Any],
        capture_id: str,
        view: str,
        attempt: int,
        metadata: Mapping[str, Any],
        recorded_at: str,
    ) -> dict[str, Any]:
        orientation_source = str(metadata["orientation_confirmation_source"])
        camera_model = metadata.get("camera_model")
        firmware_version = metadata.get("firmware_version")
        capture_software_version = metadata.get(
            "capture_software_version", self._capture_software_version
        )
        setup_metadata_source = (
            "operator"
            if metadata.get("setup_measurement_status") != "not_recorded"
            or any(
                metadata.get(key) is not None
                for key in (
                    "camera_distance_m",
                    "camera_height_m",
                    "camera_pitch_deg",
                    "camera_roll_deg",
                    "lighting_note",
                    "background_note",
                    "clothing_or_occlusion_note",
                )
            )
            else "not_recorded"
        )
        return {
            "schema_version": "1.0.0-draft",
            "protocol_version": session["protocol_version"],
            "participant_id": session["participant_id"],
            "session_id": session["session_id"],
            "capture_id": capture_id,
            "view": view,
            "protocol_order": VIEWS.index(view) + 1,
            "attempt": attempt,
            "capture_status": "captured",
            "capture_quality_status": metadata["capture_quality_status"],
            "selected_for_view": False,
            "storage_status": "not_received",
            "integrity_status": "not_applicable",
            "integrity_observed_sha256": None,
            "landmark_status": "not_run",
            "orientation_confirmed": orientation_source != "not_confirmed",
            "orientation_confirmation_source": orientation_source,
            "recorded_at_utc": recorded_at,
            "captured_at_utc": recorded_at,
            "camera_model": camera_model,
            "firmware_version": firmware_version,
            "capture_software_version": capture_software_version,
            "camera_model_source": (
                "device_status"
                if isinstance(camera_model, str) and camera_model.strip()
                else "unavailable"
            ),
            "firmware_version_source": (
                "device_status"
                if isinstance(firmware_version, str) and firmware_version.strip()
                else "unavailable"
            ),
            "capture_software_version_source": (
                "backend_runtime"
                if isinstance(capture_software_version, str)
                and capture_software_version.strip()
                else "unavailable"
            ),
            "setup_metadata_source": setup_metadata_source,
            "setup_measurement_status": metadata.get(
                "setup_measurement_status", "not_recorded"
            ),
            "camera_distance_m": metadata.get("camera_distance_m"),
            "camera_height_m": metadata.get("camera_height_m"),
            "camera_pitch_deg": metadata.get("camera_pitch_deg"),
            "camera_roll_deg": metadata.get("camera_roll_deg"),
            "lighting_note": metadata.get("lighting_note"),
            "background_note": metadata.get("background_note"),
            "clothing_or_occlusion_note": metadata.get(
                "clothing_or_occlusion_note"
            ),
            "image_format": None,
            "image_retention_status": "not_received",
            "image_path": None,
            "sha256": None,
            "width": None,
            "height": None,
            "size_bytes": None,
            "landmarks_path": None,
            "consent_ref": session["consent_ref"],
            "capture_error_code": None,
            "storage_error_code": None,
            "integrity_error_code": None,
            "landmark_error_code": None,
            "session_error_code": None,
            "error_stage": None,
            "error_code": None,
            "quality_note": None,
        }

    def _record_discarded_jpeg(self, row: dict[str, Any]) -> dict[str, Any]:
        row.update(
            capture_status="captured",
            capture_quality_status="not_assessable",
            selected_for_view=False,
            storage_status="discarded_by_policy",
            integrity_status="not_applicable",
            integrity_observed_sha256=None,
            landmark_status="not_run",
            image_format=None,
            image_retention_status="discarded_by_policy",
            capture_error_code="invalid_jpeg",
            error_stage="capture",
            error_code="invalid_jpeg",
            quality_note="Los bytes recibidos no son un JPEG decodificable.",
        )
        self._commit_manifest_row(row)
        return dict(row)

    def _missing_manifest_row(
        self, session: Mapping[str, Any], view: str
    ) -> dict[str, Any]:
        return {
            "schema_version": "1.0.0-draft",
            "protocol_version": session["protocol_version"],
            "participant_id": session["participant_id"],
            "session_id": session["session_id"],
            "capture_id": self._new_capture_id(
                session["participant_id"], session["session_id"], view
            ),
            "view": view,
            "protocol_order": VIEWS.index(view) + 1,
            "attempt": 0,
            "capture_status": "missing",
            "capture_quality_status": "not_assessable",
            "selected_for_view": False,
            "storage_status": "not_attempted",
            "integrity_status": "not_applicable",
            "integrity_observed_sha256": None,
            "landmark_status": "not_run",
            "orientation_confirmed": False,
            "orientation_confirmation_source": "not_confirmed",
            "recorded_at_utc": self._now(),
            "captured_at_utc": None,
            "camera_model": None,
            "firmware_version": None,
            "capture_software_version": self._capture_software_version,
            "camera_model_source": "unavailable",
            "firmware_version_source": "unavailable",
            "capture_software_version_source": (
                "backend_runtime"
                if self._capture_software_version
                else "unavailable"
            ),
            "setup_metadata_source": "not_recorded",
            "setup_measurement_status": "not_recorded",
            "camera_distance_m": None,
            "camera_height_m": None,
            "camera_pitch_deg": None,
            "camera_roll_deg": None,
            "lighting_note": None,
            "background_note": None,
            "clothing_or_occlusion_note": None,
            "image_format": None,
            "image_retention_status": "not_received",
            "image_path": None,
            "sha256": None,
            "width": None,
            "height": None,
            "size_bytes": None,
            "landmarks_path": None,
            "consent_ref": session["consent_ref"],
            "capture_error_code": None,
            "storage_error_code": None,
            "integrity_error_code": None,
            "landmark_error_code": None,
            "session_error_code": "incomplete_session",
            "error_stage": "session",
            "error_code": "incomplete_session",
            "quality_note": None,
        }

    def _refresh_selected_integrity(
        self, session_rows: list[dict[str, Any]]
    ) -> bool:
        changed = False
        for row in session_rows:
            if row.get("selected_for_view") is not True:
                continue
            try:
                verify_stored_image(row, self._storage_dir)
            except DatasetIntegrityError as error:
                row["selected_for_view"] = False
                row["integrity_status"] = error.status
                row["integrity_error_code"] = (
                    "sha256_mismatch"
                    if error.status == "sha256_mismatch"
                    else "integrity_verification_error"
                )
                if error.status == "sha256_mismatch":
                    try:
                        image_path = self._storage_dir / str(row["image_path"])
                        observed = hashlib.sha256(image_path.read_bytes()).hexdigest()
                    except OSError:
                        row["integrity_status"] = "verification_error"
                        row["integrity_error_code"] = (
                            "integrity_verification_error"
                        )
                        row["integrity_observed_sha256"] = None
                    else:
                        row["integrity_observed_sha256"] = observed
                else:
                    row["integrity_observed_sha256"] = None
                changed = True
        return changed

    def _validate_capture_metadata(self, metadata: Mapping[str, Any]) -> None:
        quality = metadata.get("capture_quality_status")
        orientation_source = metadata.get("orientation_confirmation_source")
        if quality not in CAPTURE_QUALITY_STATUSES:
            raise DatasetExportValidationError(
                "capture_quality_status no es válido."
            )
        if orientation_source not in ORIENTATION_SOURCES:
            raise DatasetExportValidationError(
                "orientation_confirmation_source no es válido."
            )
        if metadata.get("select_for_view") is True and (
            quality != "usable" or orientation_source == "not_confirmed"
        ):
            raise DatasetExportValidationError(
                "Para seleccionar una vista se requiere calidad usable y orientación confirmada."
            )

    def _next_attempt(self, session_id: str, view: str) -> int:
        return 1 + max(
            (
                int(row["attempt"])
                for row in self._load_manifest_rows()
                if row.get("session_id") == session_id
                and row.get("view") == view
                and type(row.get("attempt")) is int
            ),
            default=0,
        )

    def _new_capture_id(
        self, participant_id: str, session_id: str, view: str
    ) -> str:
        existing_ids = {
            row.get("capture_id")
            for row in self._load_manifest_rows()
            if isinstance(row.get("capture_id"), str)
        }
        while True:
            capture_id = str(uuid4())
            image_path = (
                self._storage_dir
                / "images"
                / participant_id
                / session_id
                / f"{view}-{capture_id}.jpg"
            )
            landmarks_path = (
                self._storage_dir
                / "landmarks"
                / "mediapipe_pose_landmarker"
                / participant_id
                / session_id
                / f"{view}-{capture_id}.json"
            )
            if (
                capture_id not in existing_ids
                and not self._pending_capture_path(capture_id).exists()
                and not image_path.exists()
                and not landmarks_path.exists()
            ):
                return capture_id

    def _commit_manifest_row(self, row: dict[str, Any]) -> None:
        rows = self._load_manifest_rows()
        if any(existing.get("capture_id") == row.get("capture_id") for existing in rows):
            raise DatasetSessionConflictError("capture_id ya existe en el manifest.")
        rows.append(row)
        self._write_manifest_rows(rows)

    def _commit_capture_manifest_row(self, row: dict[str, Any]) -> None:
        rows = self._load_manifest_rows()
        if any(existing.get("capture_id") == row.get("capture_id") for existing in rows):
            raise DatasetSessionConflictError("capture_id ya existe en el manifest.")
        if row.get("selected_for_view") is True:
            for existing in rows:
                if (
                    existing.get("participant_id") == row.get("participant_id")
                    and existing.get("session_id") == row.get("session_id")
                    and existing.get("view") == row.get("view")
                    and existing.get("selected_for_view") is True
                ):
                    existing["selected_for_view"] = False
        rows.append(row)
        self._write_manifest_rows(rows)

    def _recover_pending_captures(self) -> None:
        if not self._pending_captures_dir.is_dir():
            return
        rows = self._load_manifest_rows()
        committed_ids = {
            row.get("capture_id")
            for row in rows
            if isinstance(row.get("capture_id"), str)
        }
        for journal_path in sorted(self._pending_captures_dir.glob("*.json")):
            try:
                journal = self._read_json(journal_path)
            except (OSError, json.JSONDecodeError, TypeError) as error:
                raise DatasetExportStorageError(
                    f"No se pudo leer la transacción pendiente {journal_path.name}."
                ) from error
            if not isinstance(journal, dict) or not isinstance(
                journal.get("row"), dict
            ):
                raise DatasetExportStorageError(
                    f"La transacción pendiente {journal_path.name} no es válida."
                )
            row = dict(journal["row"])
            capture_id = row.get("capture_id")
            if (
                not isinstance(capture_id, str)
                or journal.get("capture_id") != capture_id
                or journal_path.stem != capture_id
            ):
                raise DatasetExportStorageError(
                    f"La transacción pendiente {journal_path.name} no identifica su captura."
                )
            if capture_id in committed_ids:
                self._remove_pending_capture(journal_path)
                continue

            expected_path = self._capture_image_path(row)
            if journal.get("image_path") != expected_path:
                raise DatasetExportStorageError(
                    f"La ruta de la transacción {journal_path.name} no coincide con la captura."
                )
            image_path = self._storage_dir / expected_path
            image_temporary_path = image_path.with_name(image_path.name + ".tmp")
            expected_sha256 = journal.get("expected_sha256")
            width = journal.get("width")
            height = journal.get("height")
            if (
                not isinstance(expected_sha256, str)
                or re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256) is None
                or type(width) is not int
                or width < 1
                or type(height) is not int
                or height < 1
            ):
                raise DatasetExportStorageError(
                    f"Los metadatos de la transacción {journal_path.name} no son válidos."
                )

            if not image_path.is_file() and image_temporary_path.is_file():
                try:
                    temporary_bytes = image_temporary_path.read_bytes()
                except OSError:
                    temporary_bytes = b""
                temporary_image = self._decode_jpeg(temporary_bytes)
                if (
                    hashlib.sha256(temporary_bytes).hexdigest()
                    == expected_sha256
                    and temporary_image is not None
                    and temporary_image.shape[1] == width
                    and temporary_image.shape[0] == height
                ):
                    os.replace(image_temporary_path, image_path)
            if not image_path.is_file():
                row.update(
                    capture_status="captured",
                    selected_for_view=False,
                    storage_status="write_failed",
                    integrity_status="not_applicable",
                    integrity_observed_sha256=None,
                    storage_error_code="storage_write_error",
                    integrity_error_code=None,
                    landmark_status="not_run",
                    landmark_error_code=None,
                    image_format=None,
                    image_retention_status=None,
                    image_path=None,
                    sha256=None,
                    width=None,
                    height=None,
                    size_bytes=None,
                    landmarks_path=None,
                )
            else:
                self._recover_capture_artifacts(
                    row,
                    image_path,
                    expected_sha256,
                    width,
                    height,
                    journal.get("size_bytes"),
                    journal.get("select_for_view") is True,
                )
            self._commit_capture_manifest_row(row)
            committed_ids.add(capture_id)
            self._remove_pending_capture(journal_path)

    def _recover_capture_artifacts(
        self,
        row: dict[str, Any],
        image_path: Path,
        expected_sha256: str,
        expected_width: int,
        expected_height: int,
        expected_size: Any,
        select_for_view: bool,
    ) -> None:
        image_relative_path = self._capture_image_path(row)
        landmarks_relative_path = self._capture_landmarks_path(row)
        try:
            image_bytes = image_path.read_bytes()
        except OSError:
            LOGGER.exception("No se pudo leer una imagen durante la recuperación.")
            image_bytes = None

        observed_sha256 = (
            hashlib.sha256(image_bytes).hexdigest()
            if image_bytes is not None
            else None
        )
        decoded_image = (
            self._decode_jpeg(image_bytes) if image_bytes is not None else None
        )
        if image_bytes is None:
            integrity_status = "verification_error"
        elif observed_sha256 != expected_sha256:
            integrity_status = "sha256_mismatch"
        elif decoded_image is None:
            integrity_status = "verification_error"
        elif (
            decoded_image.shape[1] != expected_width
            or decoded_image.shape[0] != expected_height
        ):
            integrity_status = "verification_error"
        else:
            integrity_status = "verified"

        row.update(
            capture_status="captured",
            storage_status="stored",
            integrity_status=integrity_status,
            integrity_observed_sha256=(
                observed_sha256 if integrity_status == "sha256_mismatch" else
                expected_sha256 if integrity_status == "verified" else None
            ),
            selected_for_view=(
                select_for_view and integrity_status == "verified"
            ),
            image_format="image/jpeg",
            image_retention_status="stored",
            image_path=image_relative_path,
            sha256=expected_sha256,
            width=expected_width,
            height=expected_height,
            size_bytes=(
                len(image_bytes)
                if image_bytes is not None
                else expected_size
            ),
            landmarks_path=None,
            storage_error_code=None,
            integrity_error_code=(
                "sha256_mismatch"
                if integrity_status == "sha256_mismatch"
                else "integrity_verification_error"
                if integrity_status == "verification_error"
                else None
            ),
            landmark_status="not_run",
            landmark_error_code=None,
        )
        if integrity_status != "verified" or image_bytes is None:
            row["selected_for_view"] = False
            return

        if not isinstance(row.get("size_bytes"), int) or row["size_bytes"] < 1:
            raise DatasetExportStorageError(
                "El tamaño persistido de la captura no es válido."
            )
        if self._recover_landmarks_record(row, landmarks_relative_path):
            return
        self._process_landmarks(row, image_bytes)

    def _recover_landmarks_record(
        self, row: dict[str, Any], relative_path: str
    ) -> bool:
        path = self._storage_dir / relative_path
        if not path.is_file():
            self._remove_temporary_artifact(path)
            return False
        try:
            payload = self._read_json(path)
        except (OSError, json.JSONDecodeError, TypeError):
            payload = None
        if not isinstance(payload, dict):
            self._remove_temporary_artifact(path)
            path.unlink(missing_ok=True)
            return False
        try:
            self._landmarks_validator.validate(payload)
        except ValidationError:
            self._remove_temporary_artifact(path)
            path.unlink(missing_ok=True)
            return False
        image = payload.get("image")
        if (
            payload.get("participant_id") != row.get("participant_id")
            or payload.get("session_id") != row.get("session_id")
            or payload.get("capture_id") != row.get("capture_id")
            or payload.get("view") != row.get("view")
            or not isinstance(image, Mapping)
            or image.get("path") != row.get("image_path")
            or image.get("sha256") != row.get("sha256")
            or image.get("width") != row.get("width")
            or image.get("height") != row.get("height")
        ):
            self._remove_temporary_artifact(path)
            path.unlink(missing_ok=True)
            return False

        row["landmarks_path"] = relative_path
        if payload["processing_status"] == "error":
            error = payload.get("error")
            row["landmark_status"] = "error"
            row["landmark_error_code"] = (
                error.get("code") if isinstance(error, Mapping) else "other"
            )
        else:
            pose_result = payload.get("pose_result")
            row["landmark_status"] = (
                "succeeded"
                if isinstance(pose_result, Mapping)
                and pose_result.get("pose_detected") is True
                else "no_pose"
            )
            row["landmark_error_code"] = None
        return True

    def _report_orphaned_artifacts(self) -> None:
        rows = self._load_manifest_rows()
        referenced_images = {
            row.get("image_path")
            for row in rows
            if isinstance(row.get("image_path"), str)
        }
        referenced_landmarks = {
            row.get("landmarks_path")
            for row in rows
            if isinstance(row.get("landmarks_path"), str)
        }
        for folder, pattern, referenced in (
            (self._storage_dir / "images", "*.jpg", referenced_images),
            (self._storage_dir / "landmarks", "*.json", referenced_landmarks),
        ):
            if not folder.is_dir():
                continue
            for path in folder.rglob(pattern):
                relative_path = path.relative_to(self._storage_dir).as_posix()
                if relative_path not in referenced:
                    LOGGER.warning(
                        "Se detectó un artefacto del dataset sin referencia en el manifest: %s",
                        relative_path,
                    )
        for folder in (
            self._storage_dir / "images",
            self._storage_dir / "landmarks",
            self._pending_captures_dir,
            self._sessions_dir,
            self._summaries_dir,
            self._consents_dir,
        ):
            if not folder.is_dir():
                continue
            for path in folder.rglob("*.tmp"):
                LOGGER.warning(
                    "Se detectó un archivo temporal pendiente de recuperación: %s",
                    path.relative_to(self._storage_dir).as_posix(),
                )

    def _remove_pending_capture(self, path: Path) -> None:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            LOGGER.exception(
                "No se pudo limpiar la transacción de captura %s.", path.name
            )

    @staticmethod
    def _remove_temporary_artifact(path: Path) -> None:
        try:
            path.with_name(path.name + ".tmp").unlink(missing_ok=True)
        except OSError:
            LOGGER.exception("No se pudo limpiar el archivo temporal de %s.", path.name)

    @staticmethod
    def _capture_image_path(row: Mapping[str, Any]) -> str:
        return (
            f"images/{row['participant_id']}/{row['session_id']}/"
            f"{row['view']}-{row['capture_id']}.jpg"
        )

    @staticmethod
    def _capture_landmarks_path(row: Mapping[str, Any]) -> str:
        return (
            f"landmarks/mediapipe_pose_landmarker/"
            f"{row['participant_id']}/{row['session_id']}/"
            f"{row['view']}-{row['capture_id']}.json"
        )

    def _load_manifest_rows(self) -> list[dict[str, Any]]:
        if not self._manifest_path.exists():
            return []
        try:
            with self._manifest_path.open(
                encoding="utf-8", newline=""
            ) as manifest_file:
                reader = csv.DictReader(manifest_file)
                available_fields = set(reader.fieldnames or ())
                required_fields = set(self._manifest_schema["required"])
                if (
                    len(reader.fieldnames or ()) != len(available_fields)
                    or not required_fields <= available_fields
                    or not available_fields <= set(self._manifest_fields)
                ):
                    raise DatasetExportStorageError(
                        "El encabezado de manifest.csv no coincide con su schema."
                    )
                return [
                    self._deserialize_manifest_row(record)
                    for record in reader
                ]
        except OSError as error:
            raise DatasetExportStorageError(
                "No se pudo leer manifest.csv."
            ) from error

    def _deserialize_manifest_row(self, record: Mapping[str, str]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        if None in record:
            raise DatasetExportStorageError(
                "Una fila de manifest.csv contiene más valores que columnas."
            )
        for name in self._manifest_fields:
            value = record.get(name)
            if value == "":
                result[name] = None
                continue
            if value is None:
                result[name] = None
                continue
            property_schema = self._manifest_schema["properties"][name]
            field_type = property_schema.get("type")
            if isinstance(field_type, list):
                field_type = next(
                    (item for item in field_type if item != "null"), None
                )
            if field_type == "boolean":
                result[name] = value.lower() == "true"
            elif field_type == "integer":
                result[name] = int(value)
            elif field_type == "number":
                result[name] = float(value)
            else:
                result[name] = value
        return result

    def _write_manifest_rows(self, rows: list[dict[str, Any]]) -> None:
        for row in rows:
            self._manifest_validator.validate(row)
        self._manifest_path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = self._manifest_path.with_name("manifest.csv.tmp")
        try:
            with temporary_path.open(
                "w", encoding="utf-8", newline=""
            ) as manifest_file:
                writer = csv.DictWriter(
                    manifest_file,
                    fieldnames=self._manifest_fields,
                    extrasaction="raise",
                )
                writer.writeheader()
                writer.writerows(rows)
                manifest_file.flush()
                os.fsync(manifest_file.fileno())
            os.replace(temporary_path, self._manifest_path)
        except (OSError, ValueError) as error:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                LOGGER.exception("No se pudo limpiar el manifest temporal.")
            raise DatasetExportStorageError(
                "No se pudo actualizar manifest.csv."
            ) from error

    def _read_session(self, session_id: str) -> dict[str, Any]:
        try:
            normalized_id = str(UUID(session_id))
        except (ValueError, AttributeError) as error:
            raise DatasetSessionNotFoundError("La sesión no existe.") from error
        path = self._session_path(normalized_id)
        try:
            session = self._read_json(path)
        except FileNotFoundError as error:
            raise DatasetSessionNotFoundError("La sesión no existe.") from error
        except (OSError, json.JSONDecodeError, TypeError) as error:
            raise DatasetExportStorageError(
                "No se pudo leer la metadata de la sesión."
            ) from error
        if not isinstance(session, dict) or session.get("session_id") != normalized_id:
            raise DatasetExportStorageError(
                "La metadata de la sesión no es válida."
            )
        return session

    def _read_consent(self, consent_id: str) -> dict[str, Any]:
        try:
            normalized_id = str(UUID(consent_id))
        except (ValueError, AttributeError) as error:
            raise DatasetExportValidationError(
                "consent_id debe ser un identificador de autorización registrado."
            ) from error
        try:
            consent = self._read_json(self._consent_path(normalized_id))
        except FileNotFoundError as error:
            raise DatasetExportValidationError(
                "No existe una autorización registrada con ese consent_id."
            ) from error
        except (OSError, json.JSONDecodeError, TypeError) as error:
            raise DatasetExportStorageError(
                "No se pudo leer el registro de autorización."
            ) from error
        if (
            not isinstance(consent, dict)
            or consent.get("consent_id") != normalized_id
            or consent.get("written_authorization_confirmed") is not True
            or consent.get("authorization_status") != "authorized"
        ):
            raise DatasetExportValidationError(
                "El registro de autorización no es válido."
            )
        return consent

    def _validate_session_consent(self, session: Mapping[str, Any]) -> None:
        consent = self._read_consent(str(session.get("consent_ref", "")))
        if consent.get("participant_id") != session.get("participant_id"):
            raise DatasetExportValidationError(
                "La autorización no corresponde al participante de la sesión."
            )

    def _read_close_result(self, session_id: str) -> dict[str, Any]:
        session = self._read_session(session_id)
        return self._refresh_session_summary(session)

    def _refresh_session_summary(
        self, session: Mapping[str, Any]
    ) -> dict[str, Any]:
        session_id = str(session["session_id"])
        rows = self._load_manifest_rows()
        session_rows = [
            row
            for row in rows
            if row.get("participant_id") == session["participant_id"]
            and row.get("session_id") == session_id
        ]
        if self._refresh_selected_integrity(session_rows):
            self._write_manifest_rows(rows)

        selected_references = [
            {
                "capture_id": str(row["capture_id"]),
                "view": str(row["view"]),
                "sha256": str(row["sha256"]),
            }
            for row in session_rows
            if row.get("selected_for_view") is True
            and isinstance(row.get("capture_id"), str)
            and isinstance(row.get("view"), str)
            and isinstance(row.get("sha256"), str)
        ]
        provisional = {
            "schema_version": "1.0.0-draft",
            "participant_id": session["participant_id"],
            "session_id": session_id,
            "capture_session_complete": False,
            "selected_captures": selected_references,
            "posture_evaluation_status": "not_assessable",
            "reason_codes": [],
        }
        derived = validate_capture_session(rows, provisional, self._storage_dir)
        summary = {
            "schema_version": "1.0.0-draft",
            "participant_id": session["participant_id"],
            "session_id": session_id,
            "capture_session_complete": derived.capture_session_complete,
            "selected_captures": list(derived.selected_captures),
            "posture_evaluation_status": derived.posture_evaluation_status,
            "reason_codes": list(derived.reason_codes),
        }
        self._session_validator.validate(summary)
        validation = validate_capture_session(rows, summary, self._storage_dir)
        summary_path = self._summary_path(session_id)
        try:
            stored_summary = self._read_json(summary_path)
        except FileNotFoundError:
            stored_summary = None
        except (OSError, json.JSONDecodeError, TypeError) as error:
            raise DatasetExportStorageError(
                "No se pudo leer el resumen persistido de la sesión."
            ) from error
        if stored_summary != summary:
            try:
                self._atomic_write_json(summary_path, summary)
            except OSError as error:
                raise DatasetExportStorageError(
                    "No se pudo actualizar el resumen validado."
                ) from error
        return {
            "summary": summary,
            "is_valid": validation.is_valid,
            "issues": [
                {
                    "code": issue.code,
                    "message": issue.message,
                    "capture_id": issue.capture_id,
                }
                for issue in validation.issues
            ],
        }

    def _ensure_session_open(self, session: Mapping[str, Any]) -> None:
        if session.get("status") != "open":
            raise DatasetSessionConflictError("La sesión del dataset está cerrada.")

    def _session_path(self, session_id: str) -> Path:
        return self._sessions_dir / f"{session_id}.json"

    def _consent_path(self, consent_id: str) -> Path:
        return self._consents_dir / f"{consent_id}.json"

    def _pending_capture_path(self, capture_id: str) -> Path:
        return self._pending_captures_dir / f"{capture_id}.json"

    def _summary_path(self, session_id: str) -> Path:
        return self._summaries_dir / f"{session_id}.json"

    def _atomic_write_json(self, path: Path, payload: Any) -> None:
        self._atomic_write_bytes(
            path,
            json.dumps(
                payload, ensure_ascii=False, indent=2, allow_nan=False
            ).encode("utf-8"),
        )

    @staticmethod
    def _atomic_write_bytes(path: Path, content: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary_path = path.with_name(path.name + ".tmp")
        try:
            with temporary_path.open("wb") as file:
                file.write(content)
                file.flush()
                os.fsync(file.fileno())
            os.replace(temporary_path, path)
        except OSError:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                LOGGER.exception("No se pudo limpiar un archivo temporal.")
            raise

    @staticmethod
    def _read_json(path: Path) -> Any:
        with path.open(encoding="utf-8") as file:
            return json.load(file)

    @staticmethod
    def _decode_jpeg(image_bytes: bytes) -> np.ndarray | None:
        if not image_bytes.startswith(b"\xff\xd8") or not image_bytes.endswith(
            b"\xff\xd9"
        ):
            return None
        try:
            return cv2.imdecode(
                np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR
            )
        except cv2.error:
            return None

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")

    @staticmethod
    def _public_session(session: Mapping[str, Any]) -> dict[str, Any]:
        return {
            "participant_id": session["participant_id"],
            "session_id": session["session_id"],
            "consent_id": session["consent_ref"],
            "protocol_version": session["protocol_version"],
            "created_at_utc": session["created_at_utc"],
            "closed_at_utc": session["closed_at_utc"],
            "status": session["status"],
        }

    def _load_schema(self, filename: str) -> dict[str, Any]:
        schema_path = SCHEMA_ROOT / filename
        try:
            schema = json.loads(schema_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as error:
            raise DatasetExportStorageError(
                f"No se pudo cargar {filename}."
            ) from error
        Draft202012Validator.check_schema(schema)
        return schema
