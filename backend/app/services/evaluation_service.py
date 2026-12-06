from __future__ import annotations

import json
import shutil
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4


VIEWS = ("front", "left", "back", "right")
VIEW_GUIDANCE = {
    "front": "Ponte frente a la cámara, mirando hacia ella.",
    "left": "Gira hasta quedar de perfil mirando hacia la izquierda de la imagen.",
    "back": "Gira hasta quedar de espaldas a la cámara.",
    "right": "Gira hasta quedar de perfil mirando hacia la derecha de la imagen.",
}


class EvaluationError(Exception):
    """Error operating on an evaluation session."""


class EvaluationNotFoundError(EvaluationError):
    """The evaluation or requested capture does not exist."""


class InvalidEvaluationViewError(EvaluationError):
    """The requested view is not part of the standing protocol."""


class EvaluationConflictError(EvaluationError):
    """The requested capture is not the next step in the protocol."""


class EvaluationStorageError(EvaluationError):
    """Evaluation data could not be read or written."""


class EvaluationService:
    def __init__(self, storage_dir: Path) -> None:
        self._storage_dir = storage_dir
        self._lock = threading.RLock()

    def create(self) -> dict[str, Any]:
        with self._lock:
            evaluation_id = str(uuid4())
            now = self._now()
            evaluation = {
                "id": evaluation_id,
                "modality": "standing",
                "status": "in_progress",
                "created_at": now,
                "updated_at": now,
                "captures": {},
            }
            session_dir = self._session_dir(evaluation_id)
            created = False
            try:
                session_dir.mkdir(parents=True, exist_ok=False)
                created = True
                self._write_manifest(session_dir, evaluation)
            except OSError as error:
                if created:
                    shutil.rmtree(session_dir)
                raise EvaluationStorageError(
                    "No se pudo crear la evaluación en el almacenamiento local."
                ) from error
            return self._with_progress(evaluation)

    def list(self) -> list[dict[str, Any]]:
        with self._lock:
            if not self._storage_dir.exists():
                return []
            evaluations = []
            try:
                for session_dir in self._storage_dir.iterdir():
                    if session_dir.is_dir() and (
                        session_dir / "evaluation.json"
                    ).is_file():
                        evaluation = self._read_manifest(session_dir.name)
                        posture_evaluation = evaluation.pop(
                            "posture_evaluation", None
                        )
                        if isinstance(posture_evaluation, dict):
                            evaluation["posture_evaluation_status"] = (
                                posture_evaluation.get(
                                    "posture_evaluation_status",
                                    "not_assessable",
                                )
                            )
                            evaluation["posture_evaluation_available"] = True
                        evaluations.append(
                            self._with_progress(evaluation)
                        )
            except OSError as error:
                raise EvaluationStorageError(
                    "No se pudieron listar las evaluaciones guardadas."
                ) from error
            return sorted(
                evaluations,
                key=lambda evaluation: evaluation["created_at"],
                reverse=True,
            )

    def get(self, evaluation_id: str) -> dict[str, Any]:
        with self._lock:
            return self._with_progress(self._read_manifest(evaluation_id))

    def save_posture_evaluation(
        self,
        evaluation_id: str,
        result: dict[str, Any],
    ) -> dict[str, Any]:
        with self._lock:
            evaluation = self._read_manifest(evaluation_id)
            if evaluation["status"] != "completed":
                raise EvaluationConflictError(
                    "No se puede evaluar una sesión fotográfica incompleta."
                )
            evaluation["posture_evaluation"] = result
            self._write_manifest(self._session_dir(evaluation_id), evaluation)
            return self._with_progress(evaluation)

    def save_capture(
        self, evaluation_id: str, view: str, image_bytes: bytes
    ) -> dict[str, Any]:
        if view not in VIEWS:
            raise InvalidEvaluationViewError(
                "La vista debe ser front, left, back o right."
            )
        if not image_bytes.startswith(b"\xff\xd8") or not image_bytes.endswith(
            b"\xff\xd9"
        ):
            raise EvaluationStorageError("La captura no es un JPEG válido.")

        with self._lock:
            evaluation = self._read_manifest(evaluation_id)
            if evaluation["status"] == "completed":
                raise EvaluationConflictError(
                    "La evaluación ya tiene sus cuatro vistas."
                )
            next_view = VIEWS[len(evaluation["captures"])]
            if view != next_view:
                raise EvaluationConflictError(
                    f"La siguiente vista solicitada es {next_view}."
                )

            session_dir = self._session_dir(evaluation_id)
            capture_path = session_dir / f"{view}.jpg"
            temporary_path = session_dir / f"{view}.jpg.tmp"
            capture_record = {
                "captured_at": self._now(),
                "size_bytes": len(image_bytes),
            }
            try:
                temporary_path.write_bytes(image_bytes)
                temporary_path.replace(capture_path)
                evaluation["captures"][view] = capture_record
                evaluation["status"] = (
                    "completed" if len(evaluation["captures"]) == len(VIEWS)
                    else "in_progress"
                )
                evaluation.pop("posture_evaluation", None)
                evaluation["updated_at"] = capture_record["captured_at"]
                self._write_manifest(session_dir, evaluation)
            except OSError as error:
                temporary_path.unlink(missing_ok=True)
                capture_path.unlink(missing_ok=True)
                raise EvaluationStorageError(
                    "No se pudo guardar la captura de la evaluación."
                ) from error
            return self._with_progress(evaluation)

    def get_capture(self, evaluation_id: str, view: str) -> Path:
        if view not in VIEWS:
            raise InvalidEvaluationViewError(
                "La vista debe ser front, left, back o right."
            )
        with self._lock:
            evaluation = self._read_manifest(evaluation_id)
            if view not in evaluation["captures"]:
                raise EvaluationNotFoundError(
                    "La captura solicitada todavía no existe."
                )
            capture_path = self._session_dir(evaluation_id) / f"{view}.jpg"
            if not capture_path.is_file():
                raise EvaluationStorageError(
                    "El archivo de captura registrado no está disponible."
                )
            return capture_path

    def delete(self, evaluation_id: str) -> None:
        with self._lock:
            session_dir = self._session_dir(evaluation_id)
            if not session_dir.is_dir():
                raise EvaluationNotFoundError("La evaluación no existe.")
            try:
                shutil.rmtree(session_dir)
            except OSError as error:
                raise EvaluationStorageError(
                    "No se pudo eliminar la evaluación y sus capturas."
                ) from error

    def stage_delete(self, evaluation_id: str) -> tuple[Path, Path]:
        with self._lock:
            session_dir = self._session_dir(evaluation_id)
            if not session_dir.is_dir():
                raise EvaluationNotFoundError("La evaluación no existe.")
            staged_dir = self._storage_dir / (
                f".{session_dir.name}.deleting-{uuid4().hex}"
            )
            try:
                session_dir.replace(staged_dir)
            except OSError as error:
                raise EvaluationStorageError(
                    "No se pudo preparar la eliminación de la evaluación."
                ) from error
            return session_dir, staged_dir

    @staticmethod
    def restore_staged_delete(
        session_dir: Path, staged_dir: Path
    ) -> None:
        try:
            if staged_dir.is_dir() and not session_dir.exists():
                staged_dir.replace(session_dir)
        except OSError as error:
            raise EvaluationStorageError(
                "No se pudo restaurar la evaluación tras cancelar su eliminación."
            ) from error

    @staticmethod
    def finalize_staged_delete(staged_dir: Path) -> None:
        try:
            shutil.rmtree(staged_dir)
        except OSError as error:
            raise EvaluationStorageError(
                "No se pudo eliminar el directorio de la evaluación."
            ) from error

    def _read_manifest(self, evaluation_id: str) -> dict[str, Any]:
        session_dir = self._session_dir(evaluation_id)
        manifest_path = session_dir / "evaluation.json"
        try:
            with manifest_path.open(encoding="utf-8") as manifest_file:
                evaluation = json.load(manifest_file)
        except FileNotFoundError as error:
            raise EvaluationNotFoundError("La evaluación no existe.") from error
        except (OSError, json.JSONDecodeError) as error:
            raise EvaluationStorageError(
                "No se pudo leer la evaluación del almacenamiento local."
            ) from error
        if not isinstance(evaluation, dict) or not isinstance(
            evaluation.get("captures"), dict
        ):
            raise EvaluationStorageError(
                "Los datos guardados de la evaluación no son válidos."
            )
        captures = evaluation["captures"]
        if (
            len(captures) > len(VIEWS)
            or any(view not in VIEWS for view in captures)
            or evaluation.get("status")
            not in {"in_progress", "completed"}
        ):
            raise EvaluationStorageError(
                "Los datos guardados de la evaluación no son válidos."
            )
        return evaluation

    def _session_dir(self, evaluation_id: str) -> Path:
        try:
            normalized_id = str(UUID(evaluation_id))
        except (ValueError, AttributeError) as error:
            raise EvaluationNotFoundError("La evaluación no existe.") from error
        return self._storage_dir / normalized_id

    @staticmethod
    def _write_manifest(session_dir: Path, evaluation: dict[str, Any]) -> None:
        temporary_path = session_dir / "evaluation.json.tmp"
        manifest_path = session_dir / "evaluation.json"
        temporary_path.write_text(
            json.dumps(evaluation, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        temporary_path.replace(manifest_path)

    @staticmethod
    def _with_progress(evaluation: dict[str, Any]) -> dict[str, Any]:
        captures = evaluation["captures"]
        next_index = len(captures)
        next_view = VIEWS[next_index] if next_index < len(VIEWS) else None
        posture_evaluation = evaluation.get("posture_evaluation")
        posture_evaluation_status = (
            posture_evaluation.get("posture_evaluation_status")
            if isinstance(posture_evaluation, dict)
            else evaluation.get(
                "posture_evaluation_status", "not_assessable"
            )
        )
        return {
            **evaluation,
            "capture_session_complete": (
                evaluation.get("status") == "completed"
                and set(captures) == set(VIEWS)
            ),
            "posture_evaluation_status": posture_evaluation_status,
            "posture_evaluation_available": (
                isinstance(posture_evaluation, dict)
                or evaluation.get("posture_evaluation_available") is True
            ),
            "next_view": next_view,
            "guidance": VIEW_GUIDANCE.get(next_view) if next_view else None,
            "view_order": VIEWS,
        }

    @staticmethod
    def _now() -> str:
        return datetime.now(timezone.utc).isoformat()
