from __future__ import annotations

import hashlib
from pathlib import Path
from threading import Lock
from typing import Any

import cv2
import mediapipe as mp
import numpy as np
from mediapipe.tasks.python import BaseOptions, vision


class PoseServiceError(Exception):
    """Error loading the pose model or processing an image."""


class PoseModelUnavailableError(PoseServiceError):
    """The configured pose model is missing or cannot be loaded."""


class InvalidPoseImageError(PoseServiceError):
    """The input image cannot be decoded for pose estimation."""


POSE_CONNECTIONS = (
    (0, 1), (1, 2), (2, 3), (3, 7), (0, 4), (4, 5), (5, 6), (6, 8),
    (9, 10), (11, 12), (11, 13), (13, 15), (15, 17), (15, 19), (15, 21),
    (17, 19), (12, 14), (14, 16), (16, 18), (16, 20), (16, 22), (18, 20),
    (11, 23), (12, 24), (23, 24), (23, 25), (25, 27), (27, 29), (29, 31),
    (27, 31), (24, 26), (26, 28), (28, 30), (30, 32), (28, 32),
)
POSE_LANDMARK_NAMES = (
    "nose",
    "left_eye_inner",
    "left_eye",
    "left_eye_outer",
    "right_eye_inner",
    "right_eye",
    "right_eye_outer",
    "left_ear",
    "right_ear",
    "mouth_left",
    "mouth_right",
    "left_shoulder",
    "right_shoulder",
    "left_elbow",
    "right_elbow",
    "left_wrist",
    "right_wrist",
    "left_pinky",
    "right_pinky",
    "left_index",
    "right_index",
    "left_thumb",
    "right_thumb",
    "left_hip",
    "right_hip",
    "left_knee",
    "right_knee",
    "left_ankle",
    "right_ankle",
    "left_heel",
    "right_heel",
    "left_foot_index",
    "right_foot_index",
)
REQUIRED_LANDMARKS = (11, 12, 23, 24, 25, 26, 27, 28)
HEAD_LANDMARKS = (0, 7, 8)
MIN_LANDMARK_VISIBILITY = 0.6
FRAME_MARGIN = 0.03
MIN_BODY_HEIGHT = 0.55
MAX_BODY_HEIGHT = 0.94
PROFILE_WIDTH_RATIO = 0.35
MIN_ORIENTATION_VISIBILITY = 0.6
MIN_ORIENTATION_OFFSET_RATIO = 0.08
MIN_FACE_DEPTH_OFFSET = 0.08


class PoseService:
    def __init__(self, model_path: Path) -> None:
        self._model_path = model_path
        self._landmarker: Any | None = None
        self._detector_version: str | None = None
        self._lock = Lock()

    @property
    def detector_version(self) -> str:
        with self._lock:
            if self._detector_version is None:
                if not self._model_path.is_file():
                    raise PoseModelUnavailableError(
                        f"No se encontró el modelo de pose: {self._model_path}"
                    )
                model_hash = hashlib.sha256(
                    self._model_path.read_bytes()
                ).hexdigest()
                self._detector_version = (
                    f"mediapipe-{mp.__version__}:model-sha256-{model_hash}"
                )
            return self._detector_version

    def detect(self, image_bytes: bytes) -> dict[str, Any]:
        image = cv2.imdecode(
            np.frombuffer(image_bytes, dtype=np.uint8), cv2.IMREAD_COLOR
        )
        if image is None:
            raise InvalidPoseImageError("No se pudo decodificar la imagen para detectar pose.")

        with self._lock:
            landmarker = self._get_landmarker()
            rgb_image = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb_image)
            result = landmarker.detect(mp_image)

        if not result.pose_landmarks:
            return {
                "pose_detected": False,
                "landmarks": [],
                "orientation": "unknown",
                "connections": POSE_CONNECTIONS,
                "readiness": self.evaluate_readiness([]),
            }

        landmarks = []
        for index, landmark in enumerate(result.pose_landmarks[0]):
            point = {
                "id": index,
                "x": landmark.x,
                "y": landmark.y,
                "z": landmark.z,
            }
            for confidence_name in ("visibility", "presence"):
                if confidence_name == "presence":
                    list_fields = getattr(landmark, "ListFields", None)
                    if callable(list_fields):
                        try:
                            if not any(
                                field.name == confidence_name
                                for field, _ in list_fields()
                            ):
                                continue
                        except (TypeError, ValueError):
                            continue
                confidence = getattr(landmark, confidence_name, None)
                if confidence is not None:
                    point[confidence_name] = confidence
            landmarks.append(point)
        orientation = self.classify_orientation(landmarks)
        return {
            "pose_detected": True,
            "landmarks": landmarks,
            "orientation": orientation,
            "connections": POSE_CONNECTIONS,
            "readiness": self.evaluate_readiness(landmarks, orientation),
        }

    @staticmethod
    def classify_orientation(
        landmarks: list[dict[str, Any]],
    ) -> str:
        points = {point["id"]: point for point in landmarks}
        required_ids = (0, 11, 12, 23, 24)
        if any(index not in points for index in required_ids):
            return "unknown"

        shoulders_mid_y = (points[11]["y"] + points[12]["y"]) / 2
        hips_mid_y = (points[23]["y"] + points[24]["y"]) / 2
        torso_height = abs(hips_mid_y - shoulders_mid_y)
        if torso_height <= 0:
            return "unknown"

        shoulder_width_ratio = abs(points[11]["x"] - points[12]["x"]) / torso_height
        hip_width_ratio = abs(points[23]["x"] - points[24]["x"]) / torso_height
        if (
            shoulder_width_ratio < PROFILE_WIDTH_RATIO
            and hip_width_ratio < PROFILE_WIDTH_RATIO
        ):
            if points[0]["visibility"] < MIN_ORIENTATION_VISIBILITY:
                return "unknown"
            shoulders_mid_x = (points[11]["x"] + points[12]["x"]) / 2
            hips_mid_x = (points[23]["x"] + points[24]["x"]) / 2
            body_mid_x = (shoulders_mid_x + hips_mid_x) / 2
            facing_offset_ratio = (points[0]["x"] - body_mid_x) / torso_height
            if abs(facing_offset_ratio) < MIN_ORIENTATION_OFFSET_RATIO:
                return "unknown"
            return "right" if facing_offset_ratio > 0 else "left"

        # MediaPipe's z coordinate is smaller for points closer to the camera.
        face_depth_offset = points[0]["z"] - (
            points[11]["z"] + points[12]["z"]
        ) / 2
        if face_depth_offset < -MIN_FACE_DEPTH_OFFSET:
            return "front"
        if face_depth_offset > MIN_FACE_DEPTH_OFFSET:
            return "back"
        return "unknown"

    @staticmethod
    def evaluate_readiness(
        landmarks: list[dict[str, Any]],
        orientation: str | None = None,
    ) -> dict[str, Any]:
        if not landmarks:
            return {
                "ready": False,
                "state": "no_person",
                "message": "No se detectó una persona en la captura.",
            }

        points = {point["id"]: point for point in landmarks}
        detected_orientation = orientation or PoseService.classify_orientation(
            landmarks
        )
        if detected_orientation in {"left", "right"}:
            left_side_ids = (11, 23, 25, 27)
            right_side_ids = (12, 24, 26, 28)
            if any(
                index not in points
                for index in (*left_side_ids, *right_side_ids)
            ):
                return {
                    "ready": False,
                    "state": "poor_quality",
                    "message": "No se ve el cuerpo completo. Ajusta el encuadre.",
                }
            left_visibility = sum(
                points[index]["visibility"] for index in left_side_ids
            )
            right_visibility = sum(
                points[index]["visibility"] for index in right_side_ids
            )
            required_ids = (
                left_side_ids if left_visibility >= right_visibility
                else right_side_ids
            )
        else:
            required_ids = REQUIRED_LANDMARKS
        required_points = [points.get(index) for index in required_ids]
        if any(point is None for point in required_points):
            return {
                "ready": False,
                "state": "poor_quality",
                "message": "No se ve el cuerpo completo. Ajusta el encuadre.",
            }

        visible_points = [point for point in required_points if point is not None]
        head_candidates = [
            points[index]
            for index in HEAD_LANDMARKS
            if index in points
            and points[index]["visibility"] >= MIN_LANDMARK_VISIBILITY
        ]
        if not head_candidates:
            return {
                "ready": False,
                "state": "poor_quality",
                "message": "Asegúrate de que la cabeza se vea completa.",
            }
        visible_points.append(
            max(head_candidates, key=lambda point: point["visibility"])
        )
        if any(
            point["visibility"] < MIN_LANDMARK_VISIBILITY
            for point in visible_points
        ):
            return {
                "ready": False,
                "state": "poor_quality",
                "message": "Mejora la iluminación y deja visibles cabeza, hombros, cadera, rodillas y tobillos.",
            }

        if any(
            point["x"] < FRAME_MARGIN
            or point["x"] > 1 - FRAME_MARGIN
            or point["y"] < FRAME_MARGIN
            or point["y"] > 1 - FRAME_MARGIN
            for point in visible_points
        ):
            return {
                "ready": False,
                "state": "poor_quality",
                "message": "El cuerpo está cortado por el borde. Aléjate o ajusta la cámara.",
            }

        body_height = max(point["y"] for point in visible_points) - min(
            point["y"] for point in visible_points
        )
        if body_height < MIN_BODY_HEIGHT:
            return {
                "ready": False,
                "state": "too_far",
                "message": "Acércate un poco para que el cuerpo se vea más grande.",
            }
        if body_height > MAX_BODY_HEIGHT:
            return {
                "ready": False,
                "state": "poor_quality",
                "message": "El cuerpo queda demasiado cerca del borde. Aléjate un poco.",
            }

        return {
            "ready": True,
            "state": "processing",
            "message": "Encuadre completo. Mantén la posición para capturar automáticamente.",
        }

    def close(self) -> None:
        with self._lock:
            if self._landmarker is not None:
                self._landmarker.close()
                self._landmarker = None

    def _get_landmarker(self) -> Any:
        if self._landmarker is not None:
            return self._landmarker
        if not self._model_path.is_file():
            raise PoseModelUnavailableError(
                f"No se encontró el modelo de pose: {self._model_path}"
            )

        options = vision.PoseLandmarkerOptions(
            base_options=BaseOptions(model_asset_path=str(self._model_path)),
            running_mode=vision.RunningMode.IMAGE,
            num_poses=1,
        )
        try:
            self._landmarker = vision.PoseLandmarker.create_from_options(options)
        except (RuntimeError, ValueError) as error:
            raise PoseModelUnavailableError(
                f"No se pudo cargar el modelo de pose: {self._model_path}"
            ) from error
        return self._landmarker
