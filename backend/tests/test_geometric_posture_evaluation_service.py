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


def aligned_profile_points() -> dict[int, tuple[float, float, float]]:
    return {
        7: (0.50, 0.1, 0.95),
        8: (0.50, 0.1, 0.2),
        11: (0.50, 0.2, 0.95),
        12: (0.50, 0.2, 0.2),
        23: (0.50, 0.5, 0.95),
        24: (0.50, 0.5, 0.2),
        25: (0.50, 0.7, 0.95),
        26: (0.50, 0.7, 0.2),
        27: (0.50, 0.9, 0.95),
        28: (0.50, 0.9, 0.2),
    }


def complete_pose_results() -> dict[str, dict[str, Any]]:
    frontal_and_back = pose_result(front_or_back_points())
    profiles = pose_result(aligned_profile_points())
    return {
        "front": frontal_and_back,
        "left": profiles,
        "back": frontal_and_back,
        "right": profiles,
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


@pytest.mark.parametrize("view", ("front", "back"))
@pytest.mark.parametrize("landmark_ids", ((11, 12), (23, 24)))
@pytest.mark.parametrize(
    ("first_x", "second_x", "second_y", "expected"),
    (
        (0.4, 0.6, 0.2, 0.0),
        (0.6, 0.4, 0.2, 0.0),
        (0.4, 0.6, 0.205, 1.07),
        (0.4, 0.6, 0.195, -1.07),
        (0.6, 0.4, 0.205, -1.07),
        (0.6, 0.4, 0.195, 1.07),
        (0.4, 0.6, 0.225, 5.36),
        (0.4, 0.6, 0.175, -5.36),
        (0.6, 0.4, 0.225, -5.36),
        (0.6, 0.4, 0.175, 5.36),
    ),
)
def test_horizontal_tilt_normalizes_zero_and_180_degree_lines(
    view: str,
    landmark_ids: tuple[int, int],
    first_x: float,
    second_x: float,
    second_y: float,
    expected: float,
) -> None:
    points = front_or_back_points()
    first_id, second_id = landmark_ids
    points[first_id] = (first_x, 0.2, 0.95)
    points[second_id] = (second_x, second_y, 0.95)
    report = GeometricPostureEvaluationService().evaluate(
        {view: pose_result(points)},
        capture_session_complete=True,
    )
    metric_name = "shoulder_tilt" if first_id == 11 else "pelvis_tilt"
    metric = metrics_by_name(report["views"][view])[metric_name]

    assert metric["value"] == pytest.approx(expected, abs=0.01)
    assert metric["status"] == (
        "exceeds_threshold" if abs(expected) > 5 else "within_threshold"
    )
    if expected > 0:
        assert "lado derecho de la imagen queda más bajo" in metric["observation"]
    elif expected < 0:
        assert "lado izquierdo de la imagen queda más bajo" in metric["observation"]
    else:
        assert "no se aprecia inclinación" in metric["observation"]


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
    points = profile_points()
    for landmark_id in (8, 12, 24, 26, 28):
        x, y, _ = points[landmark_id]
        points[landmark_id] = (x, y, 0.7)
    report = GeometricPostureEvaluationService().evaluate(
        {view: pose_result(points)},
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
    assert metrics["profile_segment_deviation_1"]["label"] == (
        "Cambio angular oreja-hombro / hombro-cadera"
    )
    assert metrics["profile_segment_deviation_2"]["label"] == (
        "Cambio angular hombro-cadera / cadera-rodilla"
    )
    assert metrics["profile_segment_deviation_3"]["label"] == (
        "Cambio angular cadera-rodilla / rodilla-tobillo"
    )
    assert "+0.017" in metrics["profile_shoulder_alignment"]["observation"]
    assert "derecha de la imagen" in metrics[
        "profile_shoulder_alignment"
    ]["observation"]


def test_negative_profile_alignment_explains_its_direction() -> None:
    points = profile_points()
    points[11] = (0.49, 0.2, 0.95)
    report = GeometricPostureEvaluationService().evaluate(
        {"left": pose_result(points)},
        capture_session_complete=True,
    )
    metric = metrics_by_name(report["views"]["left"])[
        "profile_shoulder_alignment"
    ]

    assert metric["value"] == pytest.approx(-0.0333, abs=0.0001)
    assert "-0.033" in metric["observation"]
    assert "izquierda de la imagen" in metric["observation"]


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
    assert result["selected_body_side"] is None
    assert metrics_by_name(result)["profile_knee_alignment"]["value"] is None


def test_profile_uses_only_valid_chain_when_other_side_has_higher_score() -> None:
    points = profile_points()
    for landmark_id in (7, 11, 23, 25, 27):
        x, y, _ = points[landmark_id]
        points[landmark_id] = (x, y, 1.0)
    points[27] = (points[27][0], points[27][1], 0.59)
    for landmark_id, coordinates in {
        8: (0.4, 0.1),
        12: (0.4, 0.2),
        24: (0.4, 0.5),
        26: (0.4, 0.7),
        28: (0.4, 0.9),
    }.items():
        points[landmark_id] = (*coordinates, 0.9)

    report = GeometricPostureEvaluationService().evaluate(
        {"left": pose_result(points)},
        capture_session_complete=True,
    )
    result = report["views"]["left"]

    assert result["selected_body_side"] == "right"
    assert result["status"] == "ready"
    assert metrics_by_name(result)["profile_shoulder_alignment"]["value"] == 0.0


def test_global_ready_when_all_view_metrics_are_within_thresholds() -> None:
    report = GeometricPostureEvaluationService().evaluate(
        complete_pose_results(),
        capture_session_complete=True,
    )

    assert report["capture_session_complete"] is True
    assert report["posture_evaluation_status"] == "ready"
    assert {view["status"] for view in report["views"].values()} == {"ready"}
    assert all(
        metric["status"] in {"within_threshold", "measured"}
        for view in report["views"].values()
        for metric in view["metrics"]
    )


def test_global_needs_review_when_a_view_exceeds_a_threshold() -> None:
    poses = complete_pose_results()
    points = front_or_back_points()
    points[12] = (0.6, 0.225, 0.95)
    poses["front"] = pose_result(points)

    report = GeometricPostureEvaluationService().evaluate(
        poses,
        capture_session_complete=True,
    )

    assert report["views"]["front"]["status"] == "needs_review"
    assert metrics_by_name(report["views"]["front"])["shoulder_tilt"][
        "status"
    ] == "exceeds_threshold"
    assert report["posture_evaluation_status"] == "needs_review"


def test_global_not_assessable_when_a_required_landmark_is_missing() -> None:
    poses = complete_pose_results()
    points = front_or_back_points()
    points.pop(12)
    poses["front"] = pose_result(points)

    report = GeometricPostureEvaluationService().evaluate(
        poses,
        capture_session_complete=True,
    )

    assert report["capture_session_complete"] is True
    assert report["views"]["front"]["status"] == "not_assessable"
    assert report["posture_evaluation_status"] == "not_assessable"


def test_incomplete_capture_is_not_a_ready_posture_evaluation() -> None:
    report = GeometricPostureEvaluationService().evaluate(
        complete_pose_results(),
        capture_session_complete=False,
    )

    assert report["capture_session_complete"] is False
    assert {view["status"] for view in report["views"].values()} == {"ready"}
    assert report["posture_evaluation_status"] == "not_assessable"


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
