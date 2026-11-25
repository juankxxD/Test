from __future__ import annotations

from collections.abc import Mapping
from math import isfinite
from typing import Any


VIEWS = ("front", "left", "back", "right")
VIEW_LABELS = {
    "front": "Frontal",
    "left": "Perfil izquierdo",
    "back": "Espalda",
    "right": "Perfil derecho",
}
EVALUATION_STATUSES = {"ready", "needs_review", "not_assessable"}

DISCLAIMER = (
    "Este análisis utiliza mediciones geométricas y reglas heurísticas "
    "experimentales. Sus resultados son orientativos y no constituyen un "
    "diagnóstico médico."
)

TILT_METRICS = {
    "shoulder_tilt": "la línea de los hombros",
    "pelvis_tilt": "la línea de la pelvis",
}
ALIGNMENT_METRICS = {
    "profile_ear_alignment": "de la oreja",
    "profile_shoulder_alignment": "del hombro",
    "profile_hip_alignment": "de la cadera",
    "profile_knee_alignment": "de la rodilla",
}
BILATERAL_METRICS = {
    "shoulder_to_hip_asymmetry": "la relación entre hombros y caderas",
    "hip_to_knee_asymmetry": "la relación entre caderas y rodillas",
    "knee_to_ankle_asymmetry": "la relación entre rodillas y tobillos",
}
SEGMENT_ANGLE_METRICS = {
    "profile_ear_to_shoulder_angle": "la oreja y el hombro",
    "profile_shoulder_to_hip_angle": "el hombro y la cadera",
    "profile_hip_to_knee_angle": "la cadera y la rodilla",
    "profile_knee_to_ankle_angle": "la rodilla y el tobillo",
}


class PostureObservationService:
    def generate(
        self,
        geometric_evaluation: Mapping[str, Any],
        *,
        posture_evaluation_available: bool,
    ) -> dict[str, Any]:
        capture_complete = (
            geometric_evaluation.get("capture_session_complete") is True
        )
        evaluation_available = posture_evaluation_available is True
        source_views = geometric_evaluation.get("views")
        source_views = source_views if isinstance(source_views, Mapping) else {}
        views: dict[str, dict[str, Any]] = {}
        metrics_by_view: dict[str, list[Mapping[str, Any]]] = {}

        for view in VIEWS:
            source = source_views.get(view)
            source = source if isinstance(source, Mapping) else {}
            source_status = source.get("status")
            metrics = source.get("metrics")
            metrics = metrics if isinstance(metrics, list) else []
            metrics_by_view[view] = [
                metric for metric in metrics if isinstance(metric, Mapping)
            ]

            if not capture_complete or not evaluation_available:
                status = "not_assessable"
                observations = [self._unavailable_view(view, source)]
            else:
                status = (
                    source_status
                    if source_status in EVALUATION_STATUSES
                    else "not_assessable"
                )
                observations = []
                for metric in metrics_by_view[view]:
                    observation = self._interpret_metric(metric, view)
                    if observation is not None:
                        observations.append(observation)
                if not observations:
                    observations.append(
                        self._observation(
                            title="Sin métricas disponibles",
                            description=(
                                "El informe no contiene métricas para esta "
                                "perspectiva."
                            ),
                            severity="info",
                            related_metrics=[],
                            view=view,
                        )
                    )
                if status == "needs_review":
                    causes = [
                        metric
                        for metric in metrics_by_view[view]
                        if metric.get("status")
                        in {"exceeds_threshold", "not_assessable"}
                    ]
                    related_metrics = [
                        metric["name"]
                        for metric in causes
                        if isinstance(metric.get("name"), str)
                    ]
                    observations.append(
                        self._observation(
                            title="Motivo de revisión",
                            description=self._review_description(causes),
                            severity="review",
                            related_metrics=related_metrics,
                            view=view,
                        )
                    )

            views[view] = {
                "label": VIEW_LABELS[view],
                "status": status,
                "observations": observations,
            }

        source_status = geometric_evaluation.get(
            "posture_evaluation_status"
        )
        if (
            not capture_complete
            or not evaluation_available
            or source_status not in EVALUATION_STATUSES
        ):
            status = "not_assessable"
        else:
            status = source_status

        exceeded_metric_count = sum(
            metric.get("status") == "exceeds_threshold"
            for metrics in metrics_by_view.values()
            for metric in metrics
        )
        review_view_count = sum(
            view_result["status"] == "needs_review"
            for view_result in views.values()
        )
        evaluable_view_count = sum(
            view_result["status"] in {"ready", "needs_review"}
            for view_result in views.values()
        )

        if not capture_complete:
            summary = (
                "La sesión de fotografías está incompleta; este resultado no "
                "representa una evaluación completa."
            )
        elif not evaluation_available:
            summary = (
                "El informe geométrico no está disponible; no se generan "
                "conclusiones posturales."
            )
        elif status == "ready":
            summary = (
                "Las métricas evaluables están "
                "dentro de los umbrales heurísticos configurados. Este "
                "resultado es orientativo."
            )
        elif status == "needs_review":
            if exceeded_metric_count == 1:
                metric_summary = (
                    "Se identificó 1 medición que supera el umbral heurístico."
                )
            elif exceeded_metric_count > 1:
                metric_summary = (
                    f"Se identificaron {exceeded_metric_count} mediciones "
                    "que superan los umbrales heurísticos."
                )
            else:
                metric_summary = (
                    "No se identificaron mediciones que superen los umbrales "
                    "heurísticos."
                )
            summary = (
                f"{metric_summary} Perspectivas evaluables: "
                f"{evaluable_view_count}; perspectivas que requieren "
                f"revisión: {review_view_count}."
            )
        else:
            unavailable_count = sum(
                view_result["status"] == "not_assessable"
                for view_result in views.values()
            )
            summary = (
                f"No fue posible evaluar completamente "
                f"{unavailable_count} de las {len(VIEWS)} perspectivas; "
                f"{evaluable_view_count} perspectivas fueron evaluables. "
                "No se presentan conclusiones para las mediciones no "
                "evaluables."
            )

        views_requiring_review = [
            VIEW_LABELS[view]
            for view in VIEWS
            if views[view]["status"] == "needs_review"
        ]
        aspects_observed = [
            f"{VIEW_LABELS[view]}: {observation['description']}"
            for view in VIEWS
            for observation in views[view]["observations"]
            if observation["severity"] == "attention"
        ]
        return {
            "status": status,
            "capture_session_complete": capture_complete,
            "posture_evaluation_available": evaluation_available,
            "summary": summary,
            "aspects_observed": aspects_observed,
            "views_requiring_review": views_requiring_review,
            "views": views,
            "disclaimer": DISCLAIMER,
        }

    def _interpret_metric(
        self,
        metric: Mapping[str, Any],
        view: str,
    ) -> dict[str, Any] | None:
        name = metric.get("name")
        name = name if isinstance(name, str) else ""
        label = metric.get("label")
        label = label if isinstance(label, str) and label else name
        related_metrics = [name] if name else []
        metric_status = metric.get("status")

        if metric_status == "not_assessable":
            return self._unavailable_metric(
                metric, label, related_metrics, view
            )

        value = metric.get("value")
        if not self._finite_number(value):
            return self._unavailable_metric(
                metric, label, related_metrics, view
            )

        if name in TILT_METRICS:
            if metric_status not in {"within_threshold", "exceeds_threshold"}:
                return self._unavailable_metric(
                    metric, label, related_metrics, view
                )
            side = (
                "con el lado derecho de la imagen más bajo"
                if value > 0
                else "con el lado izquierdo de la imagen más bajo"
                if value < 0
                else "sin inclinación respecto a la horizontal"
            )
            threshold_text = self._threshold_text(metric_status)
            description = (
                f"Se observa una inclinación de {value:+.2f}° en "
                f"{TILT_METRICS[name]}, {side}. La medición "
                f"{threshold_text}."
            )
            return self._observation(
                title=label,
                description=description,
                severity=self._metric_severity(metric_status),
                related_metrics=related_metrics,
                view=view,
            )

        if name in ALIGNMENT_METRICS:
            if metric_status not in {"within_threshold", "exceeds_threshold"}:
                return self._unavailable_metric(
                    metric, label, related_metrics, view
                )
            direction = (
                "hacia la derecha de la imagen"
                if value > 0
                else "hacia la izquierda de la imagen"
                if value < 0
                else "sin desviación horizontal respecto al tobillo"
            )
            description = (
                f"La posición horizontal {ALIGNMENT_METRICS[name]} "
                f"presenta una desviación de {value:+.4f} respecto al "
                f"tobillo, {direction}; la medición "
                f"{self._threshold_text(metric_status)}."
            )
            return self._observation(
                title=label,
                description=description,
                severity=self._metric_severity(metric_status),
                related_metrics=related_metrics,
                view=view,
            )

        if name in BILATERAL_METRICS:
            if metric_status not in {"within_threshold", "exceeds_threshold"}:
                return self._unavailable_metric(
                    metric, label, related_metrics, view
                )
            value_text = self._format_ratio(value, metric.get("unit"))
            description = (
                f"La diferencia geométrica bilateral en "
                f"{BILATERAL_METRICS[name]} es {value_text}; la medición "
                f"{self._threshold_text(metric_status)}."
            )
            return self._observation(
                title=label,
                description=description,
                severity=self._metric_severity(metric_status),
                related_metrics=related_metrics,
                view=view,
            )

        if name.startswith("profile_segment_deviation_"):
            if metric_status not in {"within_threshold", "exceeds_threshold"}:
                return self._unavailable_metric(
                    metric, label, related_metrics, view
                )
            comparison = self._segment_deviation_comparison(name, label)
            if comparison is None:
                return self._unavailable_metric(
                    metric, label, related_metrics, view
                )
            description = (
                f"El cambio angular entre los segmentos {comparison[0]} "
                f"y {comparison[1]} es {value:.2f}°. La medición "
                f"{self._threshold_text(metric_status)}."
            )
            return self._observation(
                title=label,
                description=description,
                severity=self._metric_severity(metric_status),
                related_metrics=related_metrics,
                view=view,
            )

        if name in SEGMENT_ANGLE_METRICS and metric_status == "measured":
            description = (
                f"La orientación geométrica del segmento entre "
                f"{SEGMENT_ANGLE_METRICS[name]} es {value:+.2f}° respecto "
                "a la vertical de la imagen. Esta lectura es informativa "
                "y no tiene un umbral configurado."
            )
            return self._observation(
                title=label,
                description=description,
                severity="info",
                related_metrics=related_metrics,
                view=view,
            )

        return self._unavailable_metric(metric, label, related_metrics, view)

    def _review_description(
        self,
        metrics: list[Mapping[str, Any]],
    ) -> str:
        causes = [self._review_cause(metric) for metric in metrics]
        if not causes:
            return (
                "Esta perspectiva requiere revisión, pero el informe no "
                "identifica qué medición originó este estado."
            )
        return (
            "Esta perspectiva requiere revisión porque "
            + "; además, ".join(causes)
            + "."
        )

    def _review_cause(self, metric: Mapping[str, Any]) -> str:
        name = metric.get("name")
        name = name if isinstance(name, str) else ""
        label = metric.get("label")
        label = label if isinstance(label, str) and label else name or "medición"

        if metric.get("status") == "exceeds_threshold":
            threshold = metric.get("threshold")
            unit = metric.get("unit")
            threshold_description = (
                f"el umbral heurístico de {self._format_threshold(threshold, unit)}"
                if self._finite_number(threshold)
                else "su umbral heurístico configurado"
            )
            comparison = self._segment_deviation_comparison(name, label)
            if comparison is not None:
                subject = (
                    f"el cambio angular entre {comparison[0]} y "
                    f"{comparison[1]}"
                )
            else:
                subject = f"la métrica «{label}»"
            return f"{subject} supera {threshold_description}"

        reason = metric.get("observation")
        reason = reason.strip() if isinstance(reason, str) else ""
        prefix = "No se calcula:"
        if reason.startswith(prefix):
            reason = reason[len(prefix):].strip()
        if reason:
            return (
                f"la medición «{label}» no pudo calcularse: "
                f"{reason.rstrip('.').lower()}"
            )
        return f"la medición «{label}» no pudo calcularse"

    @staticmethod
    def _segment_deviation_comparison(
        name: str,
        label: str,
    ) -> tuple[str, str] | None:
        prefix = "Cambio angular "
        if not name.startswith("profile_segment_deviation_") or not label.startswith(
            prefix
        ):
            return None
        segments = label[len(prefix):].split(" / ", maxsplit=1)
        if len(segments) != 2 or not all(segments):
            return None
        return segments[0], segments[1]

    @staticmethod
    def _format_threshold(value: float, unit: Any) -> str:
        if unit == "degrees":
            return f"{value:g}°"
        if unit == "torso_height_ratio":
            return f"{value:.3f} de la altura del torso"
        if unit == "body_height_ratio":
            return f"{value:.3f} de la altura visible"
        return f"{value:g} {unit}".strip()

    def _unavailable_metric(
        self,
        metric: Mapping[str, Any],
        label: str,
        related_metrics: list[str],
        view: str,
    ) -> dict[str, Any]:
        reason = metric.get("observation")
        description = (
            reason
            if isinstance(reason, str) and reason
            else (
                "No hay información suficiente para calcular la medición "
                f"«{label}»."
            )
        )
        return self._observation(
            title="Medición no disponible",
            description=description,
            severity="info",
            related_metrics=related_metrics,
            view=view,
        )

    def _unavailable_view(
        self,
        view: str,
        source: Mapping[str, Any],
    ) -> dict[str, Any]:
        source_observations = source.get("observations")
        reason = (
            source_observations[0]
            if isinstance(source_observations, list)
            and source_observations
            and isinstance(source_observations[0], str)
            else "No hay un informe geométrico disponible para esta perspectiva."
        )
        return self._observation(
            title="Perspectiva no evaluable",
            description=reason,
            severity="info",
            related_metrics=[],
            view=view,
        )

    @staticmethod
    def _threshold_text(metric_status: str) -> str:
        return (
            "supera el umbral heurístico configurado"
            if metric_status == "exceeds_threshold"
            else "está dentro del umbral heurístico configurado"
        )

    @staticmethod
    def _metric_severity(metric_status: str) -> str:
        return "attention" if metric_status == "exceeds_threshold" else "info"

    @staticmethod
    def _format_ratio(value: float, unit: Any) -> str:
        if unit == "torso_height_ratio":
            return f"{value:.4f} de la altura del torso"
        if unit == "body_height_ratio":
            return f"{value:.4f} de la altura visible"
        return f"{value:.4f}"

    @staticmethod
    def _observation(
        *,
        title: str,
        description: str,
        severity: str,
        related_metrics: list[str],
        view: str,
    ) -> dict[str, Any]:
        return {
            "title": title,
            "description": description,
            "severity": severity,
            "related_metrics": related_metrics,
            "view": view,
        }

    @staticmethod
    def _finite_number(value: Any) -> bool:
        return (
            isinstance(value, (int, float))
            and not isinstance(value, bool)
            and isfinite(value)
        )
