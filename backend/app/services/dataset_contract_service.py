from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable, Literal, Mapping

import cv2
import numpy as np
from jsonschema import Draft202012Validator, FormatChecker


VIEWS = ("front", "left_profile", "back", "right_profile")
IntegrityStatus = Literal["sha256_mismatch", "verification_error"]
EvaluationStatus = Literal["pending", "ready", "not_assessable"]


class DatasetIntegrityError(ValueError):
    def __init__(self, status: IntegrityStatus, message: str) -> None:
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    capture_id: str | None = None


@dataclass(frozen=True)
class SessionValidationResult:
    capture_session_complete: bool
    posture_evaluation_status: EvaluationStatus
    selected_captures: tuple[dict[str, str], ...]
    reason_codes: tuple[str, ...]
    issues: tuple[ValidationIssue, ...]

    @property
    def is_valid(self) -> bool:
        return not self.issues


def _resolve_dataset_path(dataset_root: Path, relative_path: str) -> Path:
    root = dataset_root.resolve(strict=True)
    relative = Path(relative_path)
    if relative.is_absolute():
        raise ValueError("La ruta debe ser relativa al directorio del dataset.")
    resolved = (root / relative).resolve(strict=True)
    if resolved == root or root not in resolved.parents:
        raise ValueError("La ruta debe permanecer dentro del directorio del dataset.")
    return resolved


def verify_stored_image(
    row: Mapping[str, Any], dataset_root: Path
) -> str:
    if (
        row.get("storage_status") != "stored"
        or row.get("integrity_status") != "verified"
    ):
        raise DatasetIntegrityError(
            "verification_error",
            "La fila del manifest no declara almacenamiento e integridad verificados.",
        )

    image_path = row.get("image_path")
    if not isinstance(image_path, str) or not image_path:
        raise DatasetIntegrityError(
            "verification_error", "La ruta del JPEG no está registrada."
        )
    try:
        path = _resolve_dataset_path(dataset_root, image_path)
        image_bytes = path.read_bytes()
    except (OSError, RuntimeError, TypeError, ValueError) as error:
        raise DatasetIntegrityError(
            "verification_error",
            f"No se pudo resolver o leer el JPEG almacenado: {error}",
        ) from error

    expected_sha256 = row.get("sha256")
    observed_sha256 = row.get("integrity_observed_sha256")
    if (
        not isinstance(expected_sha256, str)
        or re.fullmatch(r"[a-fA-F0-9]{64}", expected_sha256) is None
        or not isinstance(observed_sha256, str)
        or re.fullmatch(r"[a-fA-F0-9]{64}", observed_sha256) is None
    ):
        raise DatasetIntegrityError(
            "verification_error", "El manifest no contiene hashes SHA-256 válidos."
        )

    actual_sha256 = hashlib.sha256(image_bytes).hexdigest()
    if (
        actual_sha256 != expected_sha256.lower()
        or actual_sha256 != observed_sha256.lower()
    ):
        raise DatasetIntegrityError(
            "sha256_mismatch",
            "El SHA-256 recalculado no coincide con los hashes del manifest.",
        )

    size_bytes = row.get("size_bytes")
    if type(size_bytes) is not int or len(image_bytes) != size_bytes:
        raise DatasetIntegrityError(
            "verification_error",
            "El tamaño del JPEG no coincide con los metadatos del manifest.",
        )

    try:
        image = cv2.imdecode(
            np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR
        )
    except cv2.error as error:
        raise DatasetIntegrityError(
            "verification_error", "No se pudo decodificar el JPEG almacenado."
        ) from error
    if image is None:
        raise DatasetIntegrityError(
            "verification_error", "El archivo almacenado no es un JPEG decodificable."
        )

    width = row.get("width")
    height = row.get("height")
    if image.shape[1] != width or image.shape[0] != height:
        raise DatasetIntegrityError(
            "verification_error",
            "Las dimensiones decodificadas no coinciden con el manifest.",
        )
    return actual_sha256


def validate_capture_session(
    manifest_rows: Iterable[Mapping[str, Any]],
    session_record: Mapping[str, Any],
    dataset_root: Path,
) -> SessionValidationResult:
    manifest_rows = tuple(manifest_rows)
    participant_id = session_record.get("participant_id")
    session_id = session_record.get("session_id")
    references_value = session_record.get("selected_captures")
    references = (
        list(references_value)
        if isinstance(references_value, list)
        else []
    )
    capture_issues: list[ValidationIssue] = []
    evaluation_issues: list[ValidationIssue] = []
    reasons: set[str] = set()

    session_rows = [row for row in manifest_rows if row.get("session_id") == session_id]
    if any(row.get("participant_id") != participant_id for row in session_rows):
        capture_issues.append(
            ValidationIssue(
                "participant_mismatch",
                "El mismo session_id aparece asociado a participantes diferentes.",
            )
        )
    selected_rows = [
        row
        for row in session_rows
        if row.get("participant_id") == participant_id
        and row.get("selected_for_view") is True
    ]

    selected_by_view: dict[str, Mapping[str, Any]] = {}
    selected_ids: set[str] = set()
    for row in selected_rows:
        capture_id = row.get("capture_id")
        view = row.get("view")
        if not isinstance(capture_id, str) or capture_id in selected_ids:
            capture_issues.append(
                ValidationIssue(
                    "duplicate_capture_id",
                    "Las capturas seleccionadas deben tener capture_id únicos.",
                    capture_id if isinstance(capture_id, str) else None,
                )
            )
            continue
        selected_ids.add(capture_id)
        if view not in VIEWS or view in selected_by_view:
            capture_issues.append(
                ValidationIssue(
                    "duplicate_or_invalid_view",
                    "Debe haber como máximo una captura seleccionada por vista canónica.",
                    capture_id,
                )
            )
            continue
        selected_by_view[view] = row

    reference_by_view: dict[str, Mapping[str, Any]] = {}
    reference_ids: set[str] = set()
    valid_reference_ids: set[str] = set()
    verified_capture_ids: set[str] = set()
    manifest_by_id: dict[str, list[Mapping[str, Any]]] = {}
    for row in manifest_rows:
        capture_id = row.get("capture_id")
        if isinstance(capture_id, str):
            manifest_by_id.setdefault(capture_id, []).append(row)

    for reference in references:
        if not isinstance(reference, Mapping):
            capture_issues.append(
                ValidationIssue("invalid_reference", "La referencia no es un objeto.")
            )
            continue
        capture_id = reference.get("capture_id")
        view = reference.get("view")
        if not isinstance(capture_id, str) or capture_id in reference_ids:
            capture_issues.append(
                ValidationIssue(
                    "duplicate_capture_reference",
                    "Las referencias deben tener capture_id únicos.",
                    capture_id if isinstance(capture_id, str) else None,
                )
            )
            continue
        reference_ids.add(capture_id)
        if view not in VIEWS or view in reference_by_view:
            capture_issues.append(
                ValidationIssue(
                    "duplicate_or_invalid_reference_view",
                    "Las referencias deben cubrir vistas canónicas sin duplicados.",
                    capture_id,
                )
            )
            continue

        matches = manifest_by_id.get(capture_id, [])
        if len(matches) != 1:
            capture_issues.append(
                ValidationIssue(
                    "capture_not_found" if not matches else "duplicate_manifest_capture_id",
                    "La referencia debe corresponder a una única fila del manifest.",
                    capture_id,
                )
            )
            continue
        row = matches[0]
        reference_valid = True
        if row.get("participant_id") != participant_id:
            capture_issues.append(
                ValidationIssue("participant_mismatch", "El participante no coincide.", capture_id)
            )
            reference_valid = False
        if row.get("session_id") != session_id:
            capture_issues.append(
                ValidationIssue("session_mismatch", "La sesión no coincide.", capture_id)
            )
            reference_valid = False
        if row.get("view") != view:
            capture_issues.append(
                ValidationIssue("view_mismatch", "La vista no coincide con el manifest.", capture_id)
            )
            reference_valid = False
        reference_sha256 = reference.get("sha256")
        manifest_sha256 = row.get("sha256")
        if (
            not isinstance(reference_sha256, str)
            or not isinstance(manifest_sha256, str)
            or reference_sha256.lower() != manifest_sha256.lower()
        ):
            capture_issues.append(
                ValidationIssue("sha256_mismatch", "El SHA-256 no coincide con el manifest.", capture_id)
            )
            reference_valid = False
        if row.get("selected_for_view") is not True:
            capture_issues.append(
                ValidationIssue("capture_not_selected", "La captura no está seleccionada.", capture_id)
            )
            reference_valid = False
        if reference_valid:
            valid_reference_ids.add(capture_id)
        reference_by_view[view] = row

    if reference_ids != selected_ids:
        capture_issues.append(
            ValidationIssue(
                "selected_capture_reference_mismatch",
                "Las referencias deben enumerar exactamente las capturas seleccionadas.",
            )
        )

    for view, row in selected_by_view.items():
        capture_id = row.get("capture_id")
        if (
            row.get("capture_status") != "captured"
            or row.get("capture_quality_status") != "usable"
            or row.get("orientation_confirmed") is not True
        ):
            capture_issues.append(
                ValidationIssue(
                    "capture_not_usable",
                    "La captura seleccionada no cumple las condiciones de selección.",
                    capture_id if isinstance(capture_id, str) else None,
                )
            )
        try:
            verify_stored_image(row, dataset_root)
            if isinstance(capture_id, str):
                verified_capture_ids.add(capture_id)
        except DatasetIntegrityError as error:
            capture_issues.append(
                ValidationIssue(error.status, str(error), capture_id)
            )

    exact_views = (
        len(selected_rows) == len(VIEWS)
        and set(selected_by_view) == set(VIEWS)
        and len(references) == len(VIEWS)
        and set(reference_by_view) == set(VIEWS)
    )
    capture_session_complete = exact_views and not capture_issues
    if not capture_session_complete:
        reasons.add("capture_session_incomplete")
    if any(
        issue.code in {"sha256_mismatch", "verification_error"}
        for issue in capture_issues
    ):
        reasons.add("integrity_not_verified")

    if capture_session_complete:
        pending = False
        not_assessable = False
        selected_capture_records = tuple(
            {
                "capture_id": str(selected_by_view[view]["capture_id"]),
                "view": view,
                "sha256": str(selected_by_view[view]["sha256"]),
            }
            for view in VIEWS
        )
        for view in VIEWS:
            row = selected_by_view[view]
            landmark_status = row.get("landmark_status")
            capture_id = str(row.get("capture_id"))
            if landmark_status in {"not_run", "pending"}:
                pending = True
                reasons.add("landmark_processing_pending")
                continue
            if landmark_status == "no_pose":
                not_assessable = True
                reasons.add("pose_not_detected")
                _, issue = _validate_landmarks_record(
                    row, dataset_root, "no_pose"
                )
                if issue is not None:
                    evaluation_issues.append(issue)
                    reasons.add(
                        "landmarks_schema_invalid"
                        if issue.code == "landmarks_schema_invalid"
                        else "landmarks_reference_mismatch"
                    )
                continue
            if landmark_status == "error":
                not_assessable = True
                reasons.add("landmark_processing_error")
                if row.get("landmarks_path"):
                    _, issue = _validate_landmarks_record(
                        row, dataset_root, "error"
                    )
                    if issue is not None:
                        evaluation_issues.append(issue)
                        reasons.add(
                            "landmarks_schema_invalid"
                            if issue.code == "landmarks_schema_invalid"
                            else "landmarks_reference_mismatch"
                        )
                continue
            if landmark_status != "succeeded":
                not_assessable = True
                evaluation_issues.append(
                    ValidationIssue(
                        "invalid_landmark_status",
                        "La captura tiene un landmark_status no reconocido.",
                        capture_id,
                    )
                )
                reasons.add("landmarks_reference_mismatch")
                continue
            payload, issue = _validate_landmarks_record(
                row, dataset_root, "succeeded"
            )
            if issue is not None:
                not_assessable = True
                evaluation_issues.append(issue)
                reasons.add(
                    "landmarks_schema_invalid"
                    if issue.code == "landmarks_schema_invalid"
                    else "landmarks_reference_mismatch"
                )
                continue
            pose_result = payload.get("pose_result") if payload is not None else None
            if not isinstance(pose_result, Mapping) or pose_result.get("pose_detected") is not True:
                not_assessable = True
                reasons.add("pose_not_detected")
            elif not isinstance(pose_result.get("readiness"), Mapping) or (
                pose_result["readiness"].get("ready") is not True
            ):
                not_assessable = True
                reasons.add("pose_readiness_not_ready")

        if not_assessable:
            posture_status: EvaluationStatus = "not_assessable"
        elif pending:
            posture_status = "pending"
        else:
            posture_status = "ready"
    else:
        posture_status = "not_assessable"
        selected_capture_records = tuple(
            {
                "capture_id": str(row["capture_id"]),
                "view": str(view),
                "sha256": str(row["sha256"]),
            }
            for view, row in selected_by_view.items()
            if row.get("capture_id") in valid_reference_ids
            and row.get("capture_id") in verified_capture_ids
            and isinstance(row.get("capture_id"), str)
            and isinstance(row.get("sha256"), str)
            and row.get("storage_status") == "stored"
            and row.get("integrity_status") == "verified"
        )[:3]

    declared_complete = session_record.get("capture_session_complete")
    if declared_complete is not capture_session_complete:
        capture_issues.append(
            ValidationIssue(
                "capture_session_complete_mismatch",
                "El estado declarado no coincide con la validación del manifest y los archivos.",
            )
        )
    declared_status = session_record.get("posture_evaluation_status")
    if declared_status != posture_status:
        evaluation_issues.append(
            ValidationIssue(
                "posture_evaluation_status_mismatch",
                "El estado declarado no coincide con los landmarks validados.",
            )
        )
    declared_reasons = session_record.get("reason_codes")
    if (
        not isinstance(declared_reasons, list)
        or any(not isinstance(reason, str) for reason in declared_reasons)
        or set(declared_reasons) != reasons
    ):
        evaluation_issues.append(
            ValidationIssue(
                "reason_codes_mismatch",
                "Los reason_codes declarados no coinciden con los resultados validados.",
            )
        )

    return SessionValidationResult(
        capture_session_complete=capture_session_complete,
        posture_evaluation_status=posture_status,
        selected_captures=selected_capture_records,
        reason_codes=tuple(sorted(reasons)),
        issues=tuple(capture_issues + evaluation_issues),
    )


@lru_cache(maxsize=1)
def _landmarks_schema_validator() -> Draft202012Validator:
    schema_path = Path(__file__).resolve().parents[3] / "landmarks.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    return Draft202012Validator(schema, format_checker=FormatChecker())


def _validate_landmarks_record(
    row: Mapping[str, Any], dataset_root: Path, expected_status: str
) -> tuple[Mapping[str, Any] | None, ValidationIssue | None]:
    capture_id = row.get("capture_id")
    payload = _read_landmarks_record(row, dataset_root)
    if payload is None:
        return None, ValidationIssue(
            "landmarks_reference_mismatch",
            "El JSON de landmarks no existe, no se puede leer o no es un objeto JSON.",
            capture_id if isinstance(capture_id, str) else None,
        )

    schema_error = next(
        _landmarks_schema_validator().iter_errors(payload), None
    )
    if schema_error is not None:
        instance_path = ".".join(str(part) for part in schema_error.absolute_path)
        location = instance_path or "$"
        return None, ValidationIssue(
            "landmarks_schema_invalid",
            f"El JSON de landmarks incumple landmarks.schema.json en {location}: "
            f"{schema_error.message}",
            capture_id if isinstance(capture_id, str) else None,
        )

    for key in ("participant_id", "session_id", "capture_id", "view"):
        if payload.get(key) != row.get(key):
            return None, ValidationIssue(
                "landmarks_reference_mismatch",
                f"El campo {key} del JSON de landmarks no coincide con el manifest.",
                capture_id if isinstance(capture_id, str) else None,
            )

    image = payload.get("image")
    if not isinstance(image, Mapping):
        return None, ValidationIssue(
            "landmarks_reference_mismatch",
            "El campo image del JSON de landmarks no es un objeto.",
            capture_id if isinstance(capture_id, str) else None,
        )
    if image.get("path") != row.get("image_path"):
        return None, ValidationIssue(
            "landmarks_image_path_mismatch",
            "La ruta de imagen del JSON de landmarks no coincide con el manifest.",
            capture_id if isinstance(capture_id, str) else None,
        )
    image_sha256 = image.get("sha256")
    expected_sha256 = row.get("sha256")
    if (
        not isinstance(image_sha256, str)
        or not isinstance(expected_sha256, str)
        or image_sha256.lower() != expected_sha256.lower()
    ):
        return None, ValidationIssue(
            "landmarks_image_sha256_mismatch",
            "El SHA-256 de imagen del JSON de landmarks no coincide con el manifest.",
            capture_id if isinstance(capture_id, str) else None,
        )
    if image.get("width") != row.get("width") or image.get("height") != row.get("height"):
        return None, ValidationIssue(
            "landmarks_image_dimensions_mismatch",
            "Las dimensiones de imagen del JSON de landmarks no coinciden con el manifest.",
            capture_id if isinstance(capture_id, str) else None,
        )

    if expected_status == "error":
        if payload.get("processing_status") != "error":
            return None, ValidationIssue(
                "landmarks_processing_status_mismatch",
                "El JSON no registra el error de procesamiento declarado por el manifest.",
                capture_id if isinstance(capture_id, str) else None,
            )
        return payload, None

    pose_result = payload.get("pose_result")
    if payload.get("processing_status") != "succeeded" or not isinstance(
        pose_result, Mapping
    ):
        return None, ValidationIssue(
            "landmarks_processing_status_mismatch",
            "El JSON no registra un procesamiento exitoso como declara el manifest.",
            capture_id if isinstance(capture_id, str) else None,
        )

    if expected_status == "no_pose":
        readiness = pose_result.get("readiness")
        if not (
            pose_result.get("pose_detected") is False
            and pose_result.get("landmarks") == []
            and isinstance(readiness, Mapping)
            and readiness.get("ready") is False
            and readiness.get("state") == "no_person"
        ):
            return None, ValidationIssue(
                "landmarks_pose_result_mismatch",
                "El JSON no coincide con el estado no_pose del manifest.",
                capture_id if isinstance(capture_id, str) else None,
            )
        return payload, None

    landmarks = pose_result.get("landmarks")
    if (
        pose_result.get("pose_detected") is not True
        or not isinstance(landmarks, list)
        or len(landmarks) != 33
    ):
        return None, ValidationIssue(
            "landmarks_pose_result_mismatch",
            "El JSON no contiene una pose detectada con 33 landmarks.",
            capture_id if isinstance(capture_id, str) else None,
        )
    if {landmark["id"] for landmark in landmarks} != set(range(33)):
        return None, ValidationIssue(
            "landmarks_pose_result_mismatch",
            "Los IDs de landmarks deben ser únicos y cubrir los valores de 0 a 32.",
            capture_id if isinstance(capture_id, str) else None,
        )
    return payload, None


def _read_landmarks_record(
    row: Mapping[str, Any], dataset_root: Path
) -> Mapping[str, Any] | None:
    landmarks_path = row.get("landmarks_path")
    if not isinstance(landmarks_path, str) or not landmarks_path:
        return None
    try:
        path = _resolve_dataset_path(dataset_root, landmarks_path)
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, RuntimeError, TypeError, UnicodeDecodeError, ValueError):
        return None
    return payload if isinstance(payload, Mapping) else None
