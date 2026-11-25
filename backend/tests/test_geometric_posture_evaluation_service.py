from __future__ import annotations

from typing import Any

import pytest

from app.services.geometric_posture_evaluation_service import (
    GeometricEvaluationThresholds,
    GeometricPostureEvaluationService,
)


def pose_result(points: dict[int, tuple[float, float, float]]) -> dict[str, Any]:
    return {
        "pose_detected": True,
        "landmarks": [
            {
                "id": landmark_id,
                "x": x,
                "y": y,
                "visibility": visibility,
            }
            for landmark_id, (x, y, visibility) in points.items()
        ],
    }


def front_or_back_points() -> dict[int, tuple[float, float, float]]:
    return {
        11: (0.4, 0.2, 0.95),
        12: (0.6, 0.2, 0.95),
        23: (0.42, 0.5, 0.95),
        24: (0.58, 0.5, 0.95),
        25: (0.43, 0.7, 0.95),
        26: (0.57, 0.7, 0.95),
        27: (0.44, 0.9, 0.95),
        28: (0.56, 0.9, 0.95),
    }


def profile_points() -> dict[int, tuple[float, float, float]]:
    return {
        7: (0.50, 0.1, 0.95),
        8: (0.51, 0.1, 0.2),
        11: (0.52, 0.2, 0.95),
        12: (0.50, 0.2, 0.2),
        23: (0.51, 0.5, 0.95),
        24: (0.50, 0.5, 0.2),
        25: (0.52, 0.7, 0.95),
        26: (0.50, 0.7, 0.2),
        27: (0.51, 0.9, 0.95),
        28: (0.50, 0.9, 0.2),
    }


def metrics_by_name(view_result: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {metric["name"]: metric for metric in view_result["metrics"]}


def test_front_calculates_shoulder_and_pelvis_tilt() -> None:
    points = front_or_back_points()
    points[12] = (0.6, 0.225, 0.95)
    report = GeometricPostureEvaluationService().evaluate(
        {"front": pose_result(points)},
        capture_session_complete=True,
    )
    metrics = metrics_by_name(report["views"]["front"])

    assert metrics["shoulder_tilt"]["value"] == pytest.approx(5.36, abs=0.01)
    assert metrics["shoulder_tilt"]["status"] == "exceeds_threshold"
    assert metrics["pelvis_tilt"]["value"] == pytest.approx(0.0)


def test_front_tilt_threshold_is_configurable() -> None:
    points = front_or_back_points()
    points[12] = (0.6, 0.21, 0.95)
    service = GeometricPostureEvaluationService(
        GeometricEvaluationThresholds(maximum_tilt_degrees=1.0)
    )

    report = service.evaluate(
        {"front": pose_result(points)},
        capture_session_complete=True,
    )

    assert metrics_by_name(report["views"]["front"])["shoulder_tilt"][
        "status"
    ] == "exceeds_threshold"


def test_threshold_configuration_rejects_invalid_values() -> None:
    with pytest.raises(ValueError, match="image_aspect_ratio"):
        GeometricEvaluationThresholds(image_aspect_ratio=0)

    with pytest.raises(ValueError, match="minimum_visibility"):
        GeometricEvaluationThresholds(minimum_visibility=1.1)


def test_missing_or_low_visibility_front_landmarks_are_not_invented() -> None:
    points = front_or_back_points()
    points.pop(12)
    report = GeometricPostureEvaluationService().evaluate(
        {"front": pose_result(points)},
        capture_session_complete=True,
    )
    metric = metrics_by_name(report["views"]["front"])["shoulder_tilt"]

    assert metric["value"] is None
    assert metric["status"] == "not_assessable"
    assert report["posture_evaluation_status"] == "not_assessable"

    points = front_or_back_points()
    points[24] = (0.58, 0.5, 0.2)
    report = GeometricPostureEvaluationService().evaluate(
        {"front": pose_result(points)},
        capture_session_complete=True,
    )
    assert metrics_by_name(report["views"]["front"])["pelvis_tilt"][
        "value"
    ] is None


def test_back_calculates_normalized_bilateral_differences() -> None:
    points = front_or_back_points()
    points[26] = (0.75, 0.7, 0.95)
    report = GeometricPostureEvaluationService().evaluate(
        {"back": pose_result(points)},
        capture_session_complete=True,
    )
    metrics = metrics_by_name(report["views"]["back"])

    assert metrics["shoulder_to_hip_asymmetry"]["value"] == pytest.approx(0.0)
    assert metrics["hip_to_knee_asymmetry"]["value"] > 0.1
    assert metrics["hip_to_knee_asymmetry"]["status"] == "exceeds_threshold"
    assert metrics["knee_to_ankle_asymmetry"]["unit"] == "torso_height_ratio"


def test_back_skips_bilateral_metric_when_landmark_visibility_is_low() -> None:
    points = front_or_back_points()
    points[26] = (0.57, 0.7, 0.2)
    report = GeometricPostureEvaluationService().evaluate(
        {"back": pose_result(points)},
        capture_session_complete=True,
    )
    metric = metrics_by_name(report["views"]["back"])[
        "hip_to_knee_asymmetry"
    ]

    assert metric["value"] is None
    assert metric["status"] == "not_assessable"
    assert report["views"]["back"]["status"] == "needs_review"


@pytest.mark.parametrize("view", ("left", "right"))
def test_profile_uses_more_visible_side_and_normalized_alignment(
    view: str,
) -> None:
    report = GeometricPostureEvaluationService().evaluate(
        {view: pose_result(profile_points())},
        capture_session_complete=True,
    )
    result = report["views"][view]
    metrics = metrics_by_name(result)

    assert result["selected_body_side"] == "left"
    assert metrics["profile_shoulder_alignment"]["value"] == pytest.approx(
        0.0167, abs=0.0001
    )
    assert metrics["profile_ear_to_shoulder_angle"]["unit"] == (
        "degrees_from_vertical"
    )
    assert "profile_segment_deviation_1" in metrics


def test_profile_does_not_calculate_when_selected_chain_is_not_visible() -> None:
    points = profile_points()
    points[25] = (0.52, 0.7, 0.2)
    points[26] = (0.50, 0.7, 0.1)
    report = GeometricPostureEvaluationService().evaluate(
        {"left": pose_result(points)},
        capture_session_complete=True,
    )
    result = report["views"]["left"]

    assert result["status"] == "not_assessable"
    assert metrics_by_name(result)["profile_knee_alignment"]["value"] is None


def test_four_views_are_reported_and_incomplete_capture_is_not_assessable() -> None:
    service = GeometricPostureEvaluationService()
    pose = pose_result(front_or_back_points())
    profiles = pose_result(profile_points())
    complete_report = service.evaluate(
        {
            "front": pose,
            "left": profiles,
            "back": pose,
            "right": profiles,
        },
        capture_session_complete=True,
    )
    incomplete_report = service.evaluate(
        {"front": pose},
        capture_session_complete=False,
    )

    assert set(complete_report["views"]) == {"front", "left", "back", "right"}
    assert complete_report["capture_session_complete"] is True
    assert {
        metric["name"]
        for metric in complete_report["views"]["front"]["metrics"]
    } >= {"shoulder_tilt", "pelvis_tilt"}
    assert "shoulder_to_hip_asymmetry" in metrics_by_name(
        complete_report["views"]["back"]
    )
    assert "profile_ear_to_shoulder_angle" in metrics_by_name(
        complete_report["views"]["left"]
    )
    assert "profile_ear_to_shoulder_angle" in metrics_by_name(
        complete_report["views"]["right"]
    )
    assert incomplete_report["capture_session_complete"] is False
    assert incomplete_report["posture_evaluation_status"] == "not_assessable"
