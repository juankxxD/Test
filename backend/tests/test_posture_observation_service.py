from __future__ import annotations

from typing import Any

import pytest

from app.services.posture_observation_service import (
    DISCLAIMER,
    VIEWS,
    PostureObservationService,
)


def metric(
    name: str,
    status: str,
    value: float | None,
    *,
    label: str | None = None,
    unit: str = "degrees",
    threshold: float | None = None,
    observation: str | None = None,
) -> dict[str, Any]:
    return {
        "name": name,
        "label": label or name,
        "value": value,
        "unit": unit,
        "threshold": threshold,
        "status": status,
        "observation": observation,
    }


def geometric_report(
    status: str,
    views: dict[str, dict[str, Any]],
    *,
    capture_session_complete: bool = True,
) -> dict[str, Any]:
    return {
        "capture_session_complete": capture_session_complete,
        "posture_evaluation_status": status,
        "views": views,
    }


def find_observation(
    result: dict[str, Any],
    view: str,
    related_metric: str,
) -> dict[str, Any]:
    return next(
        observation
        for observation in result["views"][view]["observations"]
        if related_metric in observation["related_metrics"]
    )


@pytest.mark.parametrize(
    ("value", "direction"),
    (
        (-7.97, "con el lado izquierdo de la imagen más bajo"),
        (7.97, "con el lado derecho de la imagen más bajo"),
    ),
)
def test_exceeded_tilt_interpretation_preserves_sign_and_view(
    value: float,
    direction: str,
) -> None:
    report = geometric_report(
        "needs_review",
        {
            "front": {
                "status": "needs_review",
                "metrics": [metric("shoulder_tilt", "exceeds_threshold", value)],
            }
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(result, "front", "shoulder_tilt")

    assert observation["severity"] == "attention"
    assert observation["view"] == "front"
    assert f"{value:+.2f}" in observation["description"]
    assert direction in observation["description"]
    assert "supera el umbral heurístico" in observation["description"]


def test_within_threshold_metric_is_informative_not_an_alert() -> None:
    report = geometric_report(
        "ready",
        {
            view: {
                "status": "ready",
                "metrics": (
                    [metric("pelvis_tilt", "within_threshold", -2.0)]
                    if view == "front"
                    else []
                ),
            }
            for view in VIEWS
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(result, "front", "pelvis_tilt")

    assert observation["severity"] == "info"
    assert "-2.00" in observation["description"]
    assert "dentro del umbral heurístico" in observation["description"]
    assert not any(
        item["severity"] == "attention"
        for view in result["views"].values()
        for item in view["observations"]
    )


@pytest.mark.parametrize(
    ("name", "label", "expected_phrase"),
    (
        (
            "profile_ear_alignment",
            "Alineación de oreja respecto al tobillo",
            "La posición horizontal de la oreja",
        ),
        (
            "profile_shoulder_alignment",
            "Alineación de hombro respecto al tobillo",
            "La posición horizontal del hombro",
        ),
        (
            "profile_hip_alignment",
            "Alineación de cadera respecto al tobillo",
            "La posición horizontal de la cadera",
        ),
        (
            "profile_knee_alignment",
            "Alineación de rodilla respecto al tobillo",
            "La posición horizontal de la rodilla",
        ),
    ),
)
def test_profile_alignment_descriptions_use_correct_grammatical_agreement(
    name: str,
    label: str,
    expected_phrase: str,
) -> None:
    report = geometric_report(
        "ready",
        {
            view: {
                "status": "ready",
                "metrics": (
                    [
                        metric(
                            name,
                            "within_threshold",
                            0.01,
                            label=label,
                            unit="body_height_ratio",
                        )
                    ]
                    if view == "left"
                    else []
                ),
            }
            for view in VIEWS
        }
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(result, "left", name)

    assert expected_phrase in observation["description"]
    assert "de la hombro" not in observation["description"]


@pytest.mark.parametrize(
    ("name", "expected_phrase"),
    (
        (
            "shoulder_to_hip_asymmetry",
            "la relación entre hombros y caderas",
        ),
        (
            "hip_to_knee_asymmetry",
            "la relación entre caderas y rodillas",
        ),
        (
            "knee_to_ankle_asymmetry",
            "la relación entre rodillas y tobillos",
        ),
    ),
)
def test_bilateral_descriptions_use_grammatical_relationships(
    name: str,
    expected_phrase: str,
) -> None:
    report = geometric_report(
        "ready",
        {
            view: {
                "status": "ready",
                "metrics": (
                    [
                        metric(
                            name,
                            "within_threshold",
                            0.02,
                            unit="torso_height_ratio",
                        )
                    ]
                    if view == "back"
                    else []
                ),
            }
            for view in VIEWS
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(result, "back", name)

    assert f"bilateral en {expected_phrase}" in observation["description"]


def test_profile_segment_deviation_description_names_both_segments() -> None:
    report = geometric_report(
        "ready",
        {
            view: {
                "status": "ready",
                "metrics": (
                    [
                        metric(
                            "profile_segment_deviation_1",
                            "within_threshold",
                            4.5,
                            label=(
                                "Cambio angular oreja-hombro / hombro-cadera"
                            ),
                            threshold=15.0,
                        )
                    ]
                    if view == "left"
                    else []
                ),
            }
            for view in VIEWS
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(
        result, "left", "profile_segment_deviation_1"
    )

    assert "entre los segmentos oreja-hombro y hombro-cadera" in (
        observation["description"]
    )
    assert "dentro del umbral heurístico" in observation["description"]


@pytest.mark.parametrize("view", ("left", "right"))
@pytest.mark.parametrize(
    ("value", "direction"),
    (
        (-0.1353, "hacia la izquierda de la imagen"),
        (0.1353, "hacia la derecha de la imagen"),
    ),
)
def test_profile_alignment_sign_refers_to_image_coordinates(
    view: str,
    value: float,
    direction: str,
) -> None:
    report = geometric_report(
        "needs_review",
        {
            view: {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "profile_ear_alignment",
                        "exceeds_threshold",
                        value,
                        label="Alineación de oreja respecto al tobillo",
                        unit="body_height_ratio",
                    )
                ],
            }
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(
        result, view, "profile_ear_alignment"
    )

    assert observation["view"] == view
    assert f"{value:+.4f}" in observation["description"]
    assert direction in observation["description"]
    assert "anatómica" not in observation["description"]


def test_not_assessable_metric_only_explains_missing_measurement() -> None:
    report = geometric_report(
        "not_assessable",
        {
            "front": {
                "status": "not_assessable",
                "metrics": [
                    metric(
                        "shoulder_tilt",
                        "not_assessable",
                        None,
                        observation=(
                            "Faltan landmarks visibles para calcular esta inclinación."
                        ),
                    )
                ],
            }
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    observation = find_observation(result, "front", "shoulder_tilt")

    assert observation["title"] == "Medición no disponible"
    assert observation["severity"] == "info"
    assert "Faltan landmarks visibles" in observation["description"]
    assert "supera el umbral" not in observation["description"]
    assert "se observa una inclinación" not in observation["description"].lower()


def test_multiple_views_create_a_dynamic_summary_and_grouped_observations() -> None:
    report = geometric_report(
        "needs_review",
        {
            "front": {
                "status": "ready",
                "metrics": [metric("shoulder_tilt", "within_threshold", 1.0)],
            },
            "left": {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "profile_ear_alignment",
                        "exceeds_threshold",
                        -0.1353,
                        label="Alineación de oreja respecto al tobillo",
                        unit="body_height_ratio",
                    )
                ],
            },
            "back": {
                "status": "needs_review",
                "metrics": [metric("pelvis_tilt", "exceeds_threshold", -10.24)],
            },
            "right": {"status": "ready", "metrics": []},
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )

    assert result["status"] == "needs_review"
    assert "2 mediciones que superan los umbrales heurísticos" in (
        result["summary"]
    )
    assert "Perspectivas evaluables: 4; perspectivas que requieren revisión: 2." in (
        result["summary"]
    )
    assert result["views_requiring_review"] == [
        "Perfil izquierdo",
        "Espalda",
    ]
    assert len(result["aspects_observed"]) == 2
    assert set(result["views"]) == set(VIEWS)
    assert find_observation(result, "left", "profile_ear_alignment")
    assert find_observation(result, "back", "pelvis_tilt")
    assert result["disclaimer"] == DISCLAIMER


def test_summary_counts_exceeded_metrics_and_review_views_separately() -> None:
    report = geometric_report(
        "needs_review",
        {
            "front": {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "shoulder_tilt",
                        "exceeds_threshold",
                        7.0,
                        label="Inclinación de hombros",
                        threshold=5.0,
                    ),
                    metric(
                        "pelvis_tilt",
                        "exceeds_threshold",
                        -6.0,
                        label="Inclinación de pelvis",
                        threshold=5.0,
                    ),
                ],
            },
            "left": {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "profile_segment_deviation_1",
                        "exceeds_threshold",
                        17.0,
                        label=(
                            "Cambio angular oreja-hombro / hombro-cadera"
                        ),
                        threshold=15.0,
                    )
                ],
            },
            "back": {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "pelvis_tilt",
                        "exceeds_threshold",
                        -8.0,
                        label="Inclinación de pelvis",
                        threshold=5.0,
                    )
                ],
            },
            "right": {
                "status": "ready",
                "metrics": [
                    metric(
                        "profile_ear_alignment",
                        "within_threshold",
                        0.01,
                        label="Alineación de oreja respecto al tobillo",
                        unit="body_height_ratio",
                    )
                ],
            },
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )

    assert result["summary"] == (
        "Se identificaron 4 mediciones que superan los umbrales heurísticos. "
        "Perspectivas evaluables: 4; perspectivas que requieren revisión: 3."
    )
    assert result["views_requiring_review"] == [
        "Frontal",
        "Perfil izquierdo",
        "Espalda",
    ]


def test_needs_review_explains_the_metric_and_threshold_that_caused_it() -> None:
    report = geometric_report(
        "needs_review",
        {
            "front": {"status": "ready", "metrics": []},
            "left": {"status": "ready", "metrics": []},
            "back": {"status": "ready", "metrics": []},
            "right": {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "profile_segment_deviation_1",
                        "exceeds_threshold",
                        16.4,
                        label=(
                            "Cambio angular oreja-hombro / hombro-cadera"
                        ),
                        threshold=15.0,
                    )
                ],
            },
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    review_reason = next(
        observation
        for observation in result["views"]["right"]["observations"]
        if observation["title"] == "Motivo de revisión"
    )

    assert review_reason["description"] == (
        "Esta perspectiva requiere revisión porque el cambio angular entre "
        "oreja-hombro y hombro-cadera supera el umbral heurístico de 15°."
    )
    assert review_reason["related_metrics"] == [
        "profile_segment_deviation_1"
    ]


def test_needs_review_explains_when_a_metric_could_not_be_calculated() -> None:
    report = geometric_report(
        "needs_review",
        {
            "right": {
                "status": "needs_review",
                "metrics": [
                    metric(
                        "profile_segment_deviation_1",
                        "not_assessable",
                        None,
                        label=(
                            "Cambio angular oreja-hombro / hombro-cadera"
                        ),
                        observation=(
                            "No se calcula: faltan landmarks visibles."
                        ),
                    )
                ],
            }
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )
    review_reason = next(
        observation
        for observation in result["views"]["right"]["observations"]
        if observation["title"] == "Motivo de revisión"
    )

    assert "no pudo calcularse" in review_reason["description"]
    assert "faltan landmarks visibles" in review_reason["description"]
    assert "supera el umbral" not in review_reason["description"]
    assert result["summary"].startswith(
        "No se identificaron mediciones que superen"
    )


def test_incomplete_evaluation_does_not_emit_postural_conclusions() -> None:
    report = geometric_report(
        "not_assessable",
        {
            "front": {
                "status": "ready",
                "metrics": [metric("shoulder_tilt", "within_threshold", 0.0)],
            }
        },
        capture_session_complete=False,
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=False,
    )

    assert result["capture_session_complete"] is False
    assert result["posture_evaluation_available"] is False
    assert result["status"] == "not_assessable"
    assert "incompleta" in result["summary"]
    assert result["aspects_observed"] == []
    assert result["views_requiring_review"] == []
    assert all(
        view["status"] == "not_assessable"
        for view in result["views"].values()
    )
    assert all(
        observation["title"] == "Perspectiva no evaluable"
        for view in result["views"].values()
        for observation in view["observations"]
    )


def test_missing_metric_lists_are_handled_without_conclusions() -> None:
    report = geometric_report(
        "not_assessable",
        {
            view: {"status": "not_assessable", "metrics": []}
            for view in VIEWS
        },
    )

    result = PostureObservationService().generate(
        report,
        posture_evaluation_available=True,
    )

    assert result["status"] == "not_assessable"
    assert all(
        view["observations"][0]["title"] == "Sin métricas disponibles"
        for view in result["views"].values()
    )
    assert "4 de las 4 perspectivas" in result["summary"]
