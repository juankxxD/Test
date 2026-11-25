from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import asdict, dataclass
from math import atan2, degrees, hypot, isfinite
from typing import Any


VIEWS = ("front", "left", "back", "right")


@dataclass(frozen=True)
class GeometricEvaluationThresholds:
    image_aspect_ratio: float = 4 / 3
    minimum_visibility: float = 0.6
    maximum_tilt_degrees: float = 5.0
    maximum_back_asymmetry_ratio: float = 0.1
    maximum_profile_alignment_ratio: float = 0.12
    maximum_profile_segment_deviation_degrees: float = 15.0

    def __post_init__(self) -> None:
        if not isfinite(self.image_aspect_ratio) or self.image_aspect_ratio <= 0:
            raise ValueError("image_aspect_ratio must be a positive finite number")
        if (
            not isfinite(self.minimum_visibility)
            or not 0 <= self.minimum_visibility <= 1
        ):
            raise ValueError("minimum_visibility must be between 0 and 1")
        for value in (
            self.maximum_tilt_degrees,
            self.maximum_back_asymmetry_ratio,
            self.maximum_profile_alignment_ratio,
            self.maximum_profile_segment_deviation_degrees,
        ):
            if not isfinite(value) or value < 0:
                raise ValueError("evaluation thresholds must be non-negative")


class GeometricPostureEvaluationService:
    def __init__(
        self,
        thresholds: GeometricEvaluationThresholds | None = None,
    ) -> None:
        self._thresholds = thresholds or GeometricEvaluationThresholds()

    def threshold_configuration(self) -> dict[str, float]:
        return asdict(self._thresholds)

    def evaluate(
        self,
        pose_results: Mapping[str, Any],
        *,
        capture_session_complete: bool,
        unavailable_reasons: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        reasons = unavailable_reasons or {}
        views = {
            view: self._evaluate_view(
                view,
                pose_results.get(view),
                reasons.get(view),
            )
            for view in VIEWS
        }
        view_statuses = [view_result["status"] for view_result in views.values()]
        if not capture_session_complete or "not_assessable" in view_statuses:
            status = "not_assessable"
        elif "needs_review" in view_statuses:
            status = "needs_review"
        else:
            status = "ready"

        if not capture_session_complete:
            summary = [
                "La sesión de fotografías no está completa; no se puede evaluar."
            ]
        elif status == "ready":
            summary = [
                "Las métricas disponibles están dentro de los umbrales geométricos heurísticos."
            ]
        elif status == "needs_review":
            summary = [
                "Hay métricas fuera del umbral heurístico o comprobaciones incompletas; revisa las vistas indicadas."
            ]
        else:
            summary = [
                "Faltan landmarks visibles para evaluar una o más vistas."
            ]

        return {
            "capture_session_complete": capture_session_complete,
            "posture_evaluation_status": status,
            "method": "geometric_heuristic_v3",
            "medical_disclaimer": (
                "Evaluación geométrica experimental; no es un diagnóstico médico "
                "ni una recomendación clínica."
            ),
            "thresholds": self.threshold_configuration(),
            "views": views,
            "summary": summary,
        }

    def _evaluate_view(
        self,
        view: str,
        pose_result: Any,
        unavailable_reason: str | None,
    ) -> dict[str, Any]:
        points = self._landmark_map(pose_result)
        metrics: list[dict[str, Any]] = []
        required_missing = False

        if view in {"front", "back"}:
            for name, label, left_id, right_id in (
                ("shoulder_tilt", "Inclinación de hombros", 11, 12),
                ("pelvis_tilt", "Inclinación de pelvis", 23, 24),
            ):
                metric = self._horizontal_angle_metric(
                    points, name, label, left_id, right_id
                )
                metrics.append(metric)
                required_missing |= metric["status"] == "not_assessable"
            if view == "back":
                asymmetry_metrics, asymmetry_missing = self._back_asymmetry_metrics(
                    points
                )
                metrics.extend(asymmetry_metrics)
                required_missing |= asymmetry_missing
        else:
            side_metrics, selected_side, chain_missing = self._profile_metrics(
                points
            )
            metrics.extend(side_metrics)
            required_missing |= chain_missing

        metric_statuses = [metric["status"] for metric in metrics]
        if required_missing:
            status = "not_assessable"
        elif (
            "exceeds_threshold" in metric_statuses
            or "not_assessable" in metric_statuses
        ):
            status = "needs_review"
        else:
            status = "ready"

        observations = [
            metric["observation"]
            for metric in metrics
            if metric.get("observation")
        ]
        if unavailable_reason:
            observations.insert(0, unavailable_reason)
        if not observations:
            observations.append(
                "Las métricas calculables están dentro de sus umbrales heurísticos."
            )

        result = {
            "status": status,
            "metrics": metrics,
            "observations": observations,
        }
        if view in {"left", "right"}:
            result["selected_body_side"] = selected_side
        return result

    def _horizontal_angle_metric(
        self,
        points: Mapping[int, Mapping[str, Any]],
        name: str,
        label: str,
        left_id: int,
        right_id: int,
    ) -> dict[str, Any]:
        pair = self._visible_points(points, (left_id, right_id))
        if pair is None:
            return self._unavailable_metric(
                name,
                label,
                "degrees",
                (left_id, right_id),
                "Faltan landmarks visibles para calcular esta inclinación.",
                threshold=self._thresholds.maximum_tilt_degrees,
            )
        left, right = pair
        dx = right["x"] - left["x"]
        dy = right["y"] - left["y"]
        if hypot(dx, dy) <= 1e-9:
            return self._unavailable_metric(
                name,
                label,
                "degrees",
                (left_id, right_id),
                "Los landmarks coinciden; no se puede calcular la inclinación.",
                threshold=self._thresholds.maximum_tilt_degrees,
            )
        raw_angle = degrees(
            atan2(dy / self._thresholds.image_aspect_ratio, dx)
        )
        value = (raw_angle + 90) % 180 - 90
        exceeded = abs(value) > self._thresholds.maximum_tilt_degrees
        lower_side = (
            "el lado derecho de la imagen queda más bajo"
            if value > 0
            else "el lado izquierdo de la imagen queda más bajo"
            if value < 0
            else "no se aprecia inclinación respecto a la horizontal"
        )
        threshold_observation = (
            f"supera el umbral heurístico de "
            f"{self._thresholds.maximum_tilt_degrees:.1f}°"
            if exceeded
            else "está dentro del umbral heurístico"
        )
        return self._metric(
            name,
            label,
            value,
            "degrees",
            self._thresholds.maximum_tilt_degrees,
            "exceeds_threshold" if exceeded else "within_threshold",
            (left_id, right_id),
            (
                f"{label}: inclinación {value:+.2f}°; {lower_side}; "
                f"{threshold_observation}."
            ),
        )

    def _back_asymmetry_metrics(
        self,
        points: Mapping[int, Mapping[str, Any]],
    ) -> tuple[list[dict[str, Any]], bool]:
        metrics: list[dict[str, Any]] = []
        scale_points = self._visible_points(points, (11, 12, 23, 24))
        if scale_points is None:
            scale = None
        else:
            shoulder_mid_y = (scale_points[0]["y"] + scale_points[1]["y"]) / 2
            hip_mid_y = (scale_points[2]["y"] + scale_points[3]["y"]) / 2
            scale = abs(hip_mid_y - shoulder_mid_y)
            if scale <= 1e-9:
                scale = None

        pairs = (
            ("shoulder_to_hip_asymmetry", "Diferencia hombro-cadera", (11, 23), (12, 24)),
            ("hip_to_knee_asymmetry", "Diferencia cadera-rodilla", (23, 25), (24, 26)),
            ("knee_to_ankle_asymmetry", "Diferencia rodilla-tobillo", (25, 27), (26, 28)),
        )
        for name, label, left_pair, right_pair in pairs:
            ids = (*left_pair, *right_pair)
            visible = self._visible_points(points, ids)
            if visible is None or scale is None:
                metrics.append(
                    self._unavailable_metric(
                        name,
                        label,
                        "torso_height_ratio",
                        ids,
                        "No se calcula: faltan landmarks bilaterales visibles.",
                        threshold=self._thresholds.maximum_back_asymmetry_ratio,
                    )
                )
                continue
            left_length = self._distance(visible[0], visible[1])
            right_length = self._distance(visible[2], visible[3])
            difference = abs(left_length - right_length) / scale
            exceeded = difference > self._thresholds.maximum_back_asymmetry_ratio
            metrics.append(
                self._metric(
                    name,
                    label,
                    difference,
                    "torso_height_ratio",
                    self._thresholds.maximum_back_asymmetry_ratio,
                    "exceeds_threshold" if exceeded else "within_threshold",
                    ids,
                    (
                        f"{label}: diferencia normalizada {difference:.3f}; "
                        f"supera el umbral heurístico de "
                        f"{self._thresholds.maximum_back_asymmetry_ratio:.3f}."
                        if exceeded
                        else f"{label}: diferencia normalizada {difference:.3f}, "
                        "dentro del umbral heurístico."
                    ),
                )
            )
        return metrics, False

    def _profile_metrics(
        self,
        points: Mapping[int, Mapping[str, Any]],
    ) -> tuple[list[dict[str, Any]], str | None, bool]:
        side_landmarks = {
            "left": (7, 11, 23, 25, 27),
            "right": (8, 12, 24, 26, 28),
        }
        valid_sides: dict[
            str, tuple[float, list[Mapping[str, Any]]]
        ] = {}
        for side, landmark_ids in side_landmarks.items():
            chain = self._visible_points(points, landmark_ids)
            if chain is not None:
                score = sum(float(point["visibility"]) for point in chain)
                valid_sides[side] = (score, chain)

        selected_side = (
            max(valid_sides, key=lambda side: valid_sides[side][0])
            if valid_sides
            else None
        )
        selected = valid_sides[selected_side][1] if selected_side else None
        ids = side_landmarks[selected_side or "left"]
        names = ("ear", "shoulder", "hip", "knee", "ankle")
        labels = ("Oreja", "Hombro", "Cadera", "Rodilla", "Tobillo")
        metrics: list[dict[str, Any]] = []
        if selected is None:
            for name, label in zip(names, labels, strict=True):
                metrics.append(
                    self._unavailable_metric(
                        f"profile_{name}_alignment",
                        f"Alineación de {label.lower()}",
                        "body_height_ratio",
                        ids,
                        "No se calcula: falta un landmark visible del perfil.",
                        threshold=self._thresholds.maximum_profile_alignment_ratio,
                    )
                )
            return metrics, selected_side, True

        body_span = abs(selected[4]["y"] - selected[0]["y"])
        if body_span <= 1e-9:
            return [
                self._unavailable_metric(
                    "profile_alignment",
                    "Alineación del perfil",
                    "body_height_ratio",
                    ids,
                    "No se calcula: la altura visible del cuerpo es cero.",
                    threshold=self._thresholds.maximum_profile_alignment_ratio,
                )
            ], selected_side, True

        for index, (name, label) in enumerate(zip(names[:-1], labels[:-1], strict=True)):
            offset = (
                (selected[index]["x"] - selected[4]["x"])
                * self._thresholds.image_aspect_ratio
                / body_span
            )
            exceeded = abs(offset) > self._thresholds.maximum_profile_alignment_ratio
            direction = (
                "hacia la derecha de la imagen"
                if offset > 0
                else "hacia la izquierda de la imagen"
                if offset < 0
                else "sin desviación horizontal"
            )
            threshold_observation = (
                "supera el umbral heurístico"
                if exceeded
                else "está dentro del umbral heurístico"
            )
            metrics.append(
                self._metric(
                    f"profile_{name}_alignment",
                    f"Alineación de {label.lower()} respecto al tobillo",
                    offset,
                    "body_height_ratio",
                    self._thresholds.maximum_profile_alignment_ratio,
                    "exceeds_threshold" if exceeded else "within_threshold",
                    (ids[index], ids[4]),
                    (
                        f"{label}: desviación horizontal normalizada "
                        f"{offset:+.3f}, {direction} respecto al tobillo; "
                        f"{threshold_observation}."
                    ),
                )
            )

        segment_names = (
            "ear_to_shoulder",
            "shoulder_to_hip",
            "hip_to_knee",
            "knee_to_ankle",
        )
        segment_angles: list[float | None] = []
        segment_comparisons = (
            ("oreja-hombro", "hombro-cadera"),
            ("hombro-cadera", "cadera-rodilla"),
            ("cadera-rodilla", "rodilla-tobillo"),
        )
        for index, segment_name in enumerate(segment_names):
            upper = selected[index]
            lower = selected[index + 1]
            dx = lower["x"] - upper["x"]
            dy = lower["y"] - upper["y"]
            if hypot(dx, dy) <= 1e-9:
                segment_angles.append(None)
                metrics.append(
                    self._unavailable_metric(
                        f"profile_{segment_name}_angle",
                        f"Inclinación {segment_name.replace('_', ' ')}",
                        "degrees_from_vertical",
                        (ids[index], ids[index + 1]),
                        "No se calcula: los landmarks del segmento coinciden.",
                        threshold=None,
                    )
                )
                continue
            angle = degrees(
                atan2(
                    dx * self._thresholds.image_aspect_ratio,
                    dy,
                )
            )
            segment_angles.append(angle)
            metrics.append(
                self._metric(
                    f"profile_{segment_name}_angle",
                    f"Inclinación {segment_name.replace('_', ' ')}",
                    angle,
                    "degrees_from_vertical",
                    None,
                    "measured",
                    (ids[index], ids[index + 1]),
                    f"Inclinación del segmento: {angle:.1f}° respecto a la vertical.",
                )
            )

        required_missing = False
        for index in range(len(segment_angles) - 1):
            first = segment_angles[index]
            second = segment_angles[index + 1]
            name = f"profile_segment_deviation_{index + 1}"
            first_segment, second_segment = segment_comparisons[index]
            label = f"Cambio angular {first_segment} / {second_segment}"
            if first is None or second is None:
                metrics.append(
                    self._unavailable_metric(
                        name,
                        label,
                        "degrees",
                        (ids[index], ids[index + 1], ids[index + 2]),
                        "No se calcula: falta la inclinación de un segmento.",
                        threshold=self._thresholds.maximum_profile_segment_deviation_degrees,
                    )
                )
                required_missing = True
                continue
            deviation = abs((first - second + 180) % 360 - 180)
            exceeded = (
                deviation
                > self._thresholds.maximum_profile_segment_deviation_degrees
            )
            metrics.append(
                self._metric(
                    name,
                    label,
                    deviation,
                    "degrees",
                    self._thresholds.maximum_profile_segment_deviation_degrees,
                    "exceeds_threshold" if exceeded else "within_threshold",
                    (ids[index], ids[index + 1], ids[index + 2]),
                    (
                        f"{label}: {deviation:.1f}°; supera el umbral heurístico."
                        if exceeded
                        else f"{label}: {deviation:.1f}°, dentro del umbral heurístico."
                    ),
                )
            )
        return metrics, selected_side, required_missing

    def _visible_points(
        self,
        points: Mapping[int, Mapping[str, Any]],
        ids: Sequence[int],
    ) -> list[Mapping[str, Any]] | None:
        selected = []
        for landmark_id in ids:
            point = points.get(landmark_id)
            if point is None:
                return None
            visibility = point.get("visibility")
            x = point.get("x")
            y = point.get("y")
            if (
                not self._finite_number(visibility)
                or visibility < self._thresholds.minimum_visibility
                or not self._finite_number(x)
                or not self._finite_number(y)
            ):
                return None
            selected.append(point)
        return selected

    @staticmethod
    def _landmark_map(pose_result: Any) -> dict[int, Mapping[str, Any]]:
        if not isinstance(pose_result, Mapping) or pose_result.get(
            "pose_detected"
        ) is not True:
            return {}
        landmarks = pose_result.get("landmarks")
        if not isinstance(landmarks, Sequence) or isinstance(
            landmarks, (str, bytes)
        ):
            return {}
        return {
            point["id"]: point
            for point in landmarks
            if isinstance(point, Mapping)
            and isinstance(point.get("id"), int)
        }

    def _distance(
        self,
        first: Mapping[str, Any],
        second: Mapping[str, Any],
    ) -> float:
        return hypot(
            (first["x"] - second["x"])
            * self._thresholds.image_aspect_ratio,
            first["y"] - second["y"],
        )

    @staticmethod
    def _finite_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and isfinite(value)

    @staticmethod
    def _metric(
        name: str,
        label: str,
        value: float,
        unit: str,
        threshold: float | None,
        status: str,
        landmark_ids: Sequence[int],
        observation: str,
    ) -> dict[str, Any]:
        return {
            "name": name,
            "label": label,
            "value": round(value, 4 if "ratio" in unit else 2),
            "unit": unit,
            "threshold": threshold,
            "status": status,
            "landmark_ids": list(landmark_ids),
            "observation": observation,
        }

    @staticmethod
    def _unavailable_metric(
        name: str,
        label: str,
        unit: str,
        landmark_ids: Sequence[int],
        reason: str,
        *,
        threshold: float | None,
    ) -> dict[str, Any]:
        return {
            "name": name,
            "label": label,
            "value": None,
            "unit": unit,
            "threshold": threshold,
            "status": "not_assessable",
            "landmark_ids": list(landmark_ids),
            "observation": reason,
        }
