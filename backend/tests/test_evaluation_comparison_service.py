from __future__ import annotations

from typing import Any

import pytest

from app.services.evaluation_comparison_service import (
    EvaluationComparisonService,
    EvaluationSubjectMismatchError,
)


def snapshot(
    evaluation_id: str,
    *,
    subject_code: str = "P-0000000000000001",
    created_at: str = "2026-01-01T00:00:00+00:00",
    method: str = "geometric_heuristic_v3",
    thresholds: dict[str, float] | None = None,
    metrics: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    return {
        "id": evaluation_id,
        "session_id": "session-" + evaluation_id,
        "subject_code": subject_code,
        "created_at": created_at,
        "method": method,
        "version": 1,
        "status": "ready",
        "thresholds": thresholds or {"maximum_tilt_degrees": 5.0},
        "metrics": metrics or [],
    }


def metric(
    name: str,
    value: float | None,
    *,
    status: str = "within_threshold",
    unit: str = "degrees",
    landmark_ids: list[int] | None = None,
) -> dict[str, Any]:
    return {
        "view": "front",
        "name": name,
        "value": value,
        "unit": unit,
        "threshold": 5.0,
        "status": status,
        "details": {
            "label": name.replace("_", " "),
            "landmark_ids": landmark_ids or [11, 12],
        },
    }


def test_comparison_reports_differences_and_heuristic_status_without_clinical_claim() -> None:
    older = snapshot(
        "old",
        created_at="2026-01-01T00:00:00+00:00",
        metrics=[
            metric("shoulder_tilt", 6.0, status="exceeds_threshold"),
            metric("pelvis_tilt", 0.0),
        ],
    )
    newer = snapshot(
        "new",
        created_at="2026-02-01T00:00:00+00:00",
        metrics=[
            metric("shoulder_tilt", 3.0),
            metric("new_metric", 2.0),
        ],
    )

    result = EvaluationComparisonService().compare([newer, older])
    by_name = {item["name"]: item for item in result["metrics"]}

    shoulder = by_name["shoulder_tilt"]["comparison"]
    assert shoulder["comparable"] is True
    assert shoulder["difference"] == -3.0
    assert shoulder["absolute_difference"] == 3.0
    assert shoulder["percentage_change"] == -50.0
    assert shoulder["direction"] == "heuristic_improvement"
    assert by_name["pelvis_tilt"]["comparison"]["direction"] == "missing"
    assert by_name["new_metric"]["comparison"]["direction"] == "new"
    assert "no constituye un diagnóstico" in result["medical_disclaimer"]


def test_comparison_rejects_incompatible_method_and_landmark_semantics() -> None:
    older = snapshot("old", metrics=[metric("shoulder_tilt", 4.0)])
    different_method = snapshot(
        "new",
        method="geometric_heuristic_v2",
        metrics=[metric("shoulder_tilt", 3.0)],
    )
    result = EvaluationComparisonService().compare([older, different_method])
    assert result["metrics"][0]["comparison"]["reason"] == "different_methods"

    newer = snapshot(
        "new",
        created_at="2026-02-01T00:00:00+00:00",
        metrics=[metric("shoulder_tilt", 3.0, landmark_ids=[23, 24])],
    )
    result = EvaluationComparisonService().compare([older, newer])
    assert result["metrics"][0]["comparison"]["reason"] == (
        "different_landmark_semantics"
    )


def test_comparison_does_not_infer_direction_from_raw_change_or_zero_baseline() -> None:
    older = snapshot(
        "old",
        metrics=[
            metric("measured_angle", 0.0, status="measured"),
            metric("same_status", 4.0),
        ],
    )
    newer = snapshot(
        "new",
        created_at="2026-02-01T00:00:00+00:00",
        metrics=[
            metric("measured_angle", 1.0, status="measured"),
            metric("same_status", 4.0),
        ],
    )
    result = EvaluationComparisonService().compare([older, newer])
    by_name = {item["name"]: item["comparison"] for item in result["metrics"]}
    assert by_name["measured_angle"]["direction"] == "changed_without_direction"
    assert by_name["measured_angle"]["percentage_change"] is None
    assert by_name["measured_angle"]["percentage_change_reason"] == "zero_baseline"
    assert by_name["same_status"]["direction"] == "stable"


def test_comparison_rejects_different_subjects() -> None:
    with pytest.raises(EvaluationSubjectMismatchError):
        EvaluationComparisonService().compare(
            [
                snapshot("first"),
                snapshot(
                    "second",
                    subject_code="P-0000000000000002",
                    created_at="2026-02-01T00:00:00+00:00",
                ),
            ]
        )


def test_metric_evolution_marks_incompatible_adjacent_points() -> None:
    older = snapshot(
        "old",
        metrics=[metric("shoulder_tilt", 2.0)],
    )
    newer = snapshot(
        "new",
        created_at="2026-02-01T00:00:00+00:00",
        thresholds={"maximum_tilt_degrees": 4.0},
        metrics=[metric("shoulder_tilt", 3.0)],
    )
    result = EvaluationComparisonService().metric_evolution(
        older["subject_code"], "front", "shoulder_tilt", [older, newer]
    )
    assert result["items"][0]["comparison_to_previous"] is None
    assert result["items"][1]["comparison_to_previous"]["reason"] == (
        "different_method_configuration"
    )
