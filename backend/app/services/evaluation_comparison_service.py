from __future__ import annotations

from math import isfinite
from typing import Any


MEDICAL_DISCLAIMER = (
    "Comparación descriptiva de métricas geométricas experimentales; "
    "no constituye un diagnóstico médico ni una recomendación clínica."
)


class EvaluationComparisonError(Exception):
    """A requested historical comparison cannot be completed."""


class EvaluationNotFoundForComparisonError(EvaluationComparisonError):
    """One or more requested current evaluations do not exist."""


class EvaluationSubjectMismatchError(EvaluationComparisonError):
    """The evaluations do not belong to the same pseudonymous subject."""


class EvaluationComparisonService:
    def compare(
        self, evaluations: list[dict[str, Any]]
    ) -> dict[str, Any]:
        if len(evaluations) != 2:
            raise ValueError("Se requieren exactamente dos evaluaciones.")

        older, newer = sorted(
            evaluations,
            key=lambda item: (item["created_at"], item["id"]),
        )
        if older["subject_code"] != newer["subject_code"]:
            raise EvaluationSubjectMismatchError(
                "Las evaluaciones deben pertenecer al mismo sujeto."
            )

        older_metrics = self._metric_map(older)
        newer_metrics = self._metric_map(newer)
        metric_keys = sorted(set(older_metrics) | set(newer_metrics))
        comparisons = [
            self._compare_metric(
                older,
                newer,
                key,
                older_metrics.get(key),
                newer_metrics.get(key),
            )
            for key in metric_keys
        ]
        return {
            "subject_code": older["subject_code"],
            "older_evaluation": self._evaluation_summary(older),
            "newer_evaluation": self._evaluation_summary(newer),
            "metrics": comparisons,
            "medical_disclaimer": MEDICAL_DISCLAIMER,
        }

    def metric_evolution(
        self,
        subject_code: str,
        view: str,
        metric_name: str,
        evaluations: list[dict[str, Any]],
    ) -> dict[str, Any]:
        points: list[dict[str, Any]] = []
        previous: dict[str, Any] | None = None
        for evaluation in evaluations:
            metric = next(
                (
                    item
                    for item in evaluation["metrics"]
                    if item["view"] == view and item["name"] == metric_name
                ),
                None,
            )
            point = {
                **self._evaluation_summary(evaluation),
                "metric": metric,
                "comparison_to_previous": None,
            }
            if previous is not None:
                previous_metric = previous.get("metric")
                point["comparison_to_previous"] = self._compare_metric(
                    previous,
                    point,
                    (view, metric_name),
                    previous_metric,
                    metric,
                )["comparison"]
            points.append(point)
            previous = point

        return {
            "subject_code": subject_code,
            "view": view,
            "metric_name": metric_name,
            "items": points,
            "medical_disclaimer": MEDICAL_DISCLAIMER,
        }

    @staticmethod
    def _metric_map(evaluation: dict[str, Any]) -> dict[tuple[str, str], dict[str, Any]]:
        return {
            (metric["view"], metric["name"]): metric
            for metric in evaluation["metrics"]
        }

    def _compare_metric(
        self,
        older: dict[str, Any],
        newer: dict[str, Any],
        key: tuple[str, str],
        older_metric: dict[str, Any] | None,
        newer_metric: dict[str, Any] | None,
    ) -> dict[str, Any]:
        view, name = key
        result: dict[str, Any] = {
            "view": view,
            "name": name,
            "label": (
                (newer_metric or older_metric or {}).get("details", {}).get("label")
                or name
            ),
            "older": self._metric_value(older_metric),
            "newer": self._metric_value(newer_metric),
            "comparison": {
                "comparable": False,
                "reason": None,
                "difference": None,
                "absolute_difference": None,
                "percentage_change": None,
                "percentage_change_reason": None,
                "direction": "not_comparable",
            },
        }
        comparison = result["comparison"]
        if older_metric is None:
            comparison.update(reason="metric_not_present_in_older_evaluation", direction="new")
            return result
        if newer_metric is None:
            comparison.update(reason="metric_not_present_in_newer_evaluation", direction="missing")
            return result
        if not older["method"] or older["method"] == "unknown":
            comparison["reason"] = "method_not_identified"
            return result
        if older["method"] != newer["method"]:
            comparison["reason"] = "different_methods"
            return result
        if not isinstance(older["thresholds"], dict) or not older["thresholds"]:
            comparison["reason"] = "method_configuration_unavailable"
            return result
        if older["thresholds"] != newer["thresholds"]:
            comparison["reason"] = "different_method_configuration"
            return result

        older_details = older_metric["details"]
        newer_details = newer_metric["details"]
        if not older_details.get("landmark_ids") or not newer_details.get(
            "landmark_ids"
        ):
            comparison["reason"] = "metric_semantics_unavailable"
            return result
        if older_metric["unit"] != newer_metric["unit"]:
            comparison["reason"] = "different_units"
            return result
        if older_metric["threshold"] != newer_metric["threshold"]:
            comparison["reason"] = "different_metric_thresholds"
            return result
        if older_details.get("landmark_ids") != newer_details.get("landmark_ids"):
            comparison["reason"] = "different_landmark_semantics"
            return result
        if (
            older_metric["status"] == "not_assessable"
            or newer_metric["status"] == "not_assessable"
            or older_metric["value"] is None
            or newer_metric["value"] is None
        ):
            comparison["reason"] = "metric_not_assessable"
            return result
        if not self._finite_number(older_metric["value"]) or not self._finite_number(
            newer_metric["value"]
        ):
            comparison["reason"] = "metric_value_not_finite"
            return result

        difference = newer_metric["value"] - older_metric["value"]
        comparison.update(
            comparable=True,
            reason=None,
            difference=difference,
            absolute_difference=abs(difference),
        )
        if older_metric["value"] == 0:
            comparison["percentage_change_reason"] = "zero_baseline"
        else:
            comparison["percentage_change"] = (
                difference / abs(older_metric["value"]) * 100
            )

        if difference == 0 and older_metric["status"] == newer_metric["status"]:
            comparison["direction"] = "stable"
        elif (
            older_metric["status"] == "exceeds_threshold"
            and newer_metric["status"] == "within_threshold"
        ):
            comparison["direction"] = "heuristic_improvement"
        elif (
            older_metric["status"] == "within_threshold"
            and newer_metric["status"] == "exceeds_threshold"
        ):
            comparison["direction"] = "heuristic_worsening"
        else:
            comparison["direction"] = "changed_without_direction"
        return result

    @staticmethod
    def _metric_value(metric: dict[str, Any] | None) -> dict[str, Any] | None:
        if metric is None:
            return None
        details = metric["details"]
        return {
            "value": metric["value"],
            "unit": metric["unit"],
            "threshold": metric["threshold"],
            "status": metric["status"],
            "landmark_ids": details.get("landmark_ids"),
        }

    @staticmethod
    def _evaluation_summary(evaluation: dict[str, Any]) -> dict[str, Any]:
        return {
            "id": evaluation["id"],
            "session_id": evaluation["session_id"],
            "subject_code": evaluation["subject_code"],
            "created_at": evaluation["created_at"],
            "method": evaluation["method"],
            "version": evaluation["version"],
            "status": evaluation["status"],
            "thresholds": evaluation["thresholds"],
        }

    @staticmethod
    def _finite_number(value: Any) -> bool:
        return isinstance(value, (int, float)) and isfinite(value)
