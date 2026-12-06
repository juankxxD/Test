from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from pathlib import Path

import numpy as np
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response

from app.config import Settings
from app.main import (
    create_app,
    get_camera_service,
    get_evaluation_service,
    get_pose_service,
)
from app.services.camera_service import (
    CameraService,
    CameraStateControlUnavailableError,
    CameraUnavailableError,
    InvalidCameraResponseError,
)
from app.services.evaluation_service import EvaluationService, VIEWS
from app.services.pose_service import PoseModelUnavailableError, PoseService


class FakeCapture:
    def __init__(self, opened: bool = True) -> None:
        self.opened = opened
        self.released = False

    def isOpened(self) -> bool:
        return self.opened

    def read(self) -> tuple[bool, np.ndarray]:
        return False, np.empty((0, 0, 3), dtype=np.uint8)

    def release(self) -> None:
        self.released = True


class FakeCameraService:
    def __init__(self) -> None:
        self.capture = FakeCapture()
        self.fail_to_open_stream = False
        self.fail_to_set_state = False
        self.device_states: list[str] = []

    async def get_status(self) -> dict[str, object]:
        return {
            "device": "ESP32-S3",
            "cameraReady": True,
            "state": "waiting",
        }

    async def get_snapshot(self) -> bytes:
        return b"\xff\xd8fake-jpeg\xff\xd9"

    async def set_operational_state(self, state: str) -> dict[str, object]:
        if self.fail_to_set_state:
            raise CameraStateControlUnavailableError(
                "El firmware no permite controlar los LEDs."
            )
        self.device_states.append(state)
        return {
            "state": state,
            "led": {"name": "Cian", "color": "#004040"},
        }

    def open_stream(self) -> FakeCapture:
        if self.fail_to_open_stream:
            raise CameraUnavailableError("El stream ya está ocupado.")
        return self.capture

    async def iter_snapshot_frames(
        self, first_frame: bytes
    ) -> AsyncIterator[bytes]:
        yield (
            b"--frame\r\n"
            b"Content-Type: image/jpeg\r\n"
            b"Content-Length: 13\r\n\r\n"
            + first_frame
            + b"\r\n"
        )

    @staticmethod
    def iter_mjpeg_frames(capture: FakeCapture) -> Iterator[bytes]:
        try:
            yield (
                b"--frame\r\nContent-Type: image/jpeg\r\nContent-Length: 5\r\n\r\nframe\r\n"
            )
        finally:
            capture.release()


class FakePoseService:
    def __init__(self) -> None:
        self.fail_with_missing_model = False
        self.received_image_bytes: bytes | None = None
        self.detect_calls = 0

    def detect(self, image_bytes: bytes) -> dict[str, object]:
        if self.fail_with_missing_model:
            raise PoseModelUnavailableError("No se encontró el modelo de pose.")
        self.detect_calls += 1
        self.received_image_bytes = image_bytes
        return {
            "pose_detected": True,
            "landmarks": [{"id": 0, "x": 0.5, "y": 0.25, "z": 0.0, "visibility": 0.9}],
            "connections": [],
            "readiness": {
                "ready": True,
                "state": "processing",
                "message": "Encuadre completo.",
            },
        }


@pytest.fixture
def camera_client(tmp_path: Path) -> Iterator[
    tuple[FastAPI, FakeCameraService, FakePoseService]
]:
    application = create_app()
    camera = FakeCameraService()
    pose = FakePoseService()
    application.dependency_overrides[get_camera_service] = lambda: camera
    application.dependency_overrides[get_pose_service] = lambda: pose
    application.dependency_overrides[get_evaluation_service] = lambda: EvaluationService(
        tmp_path / "evaluations"
    )
    application.state.test_evaluation_storage_dir = tmp_path / "evaluations"
    yield application, camera, pose
    application.dependency_overrides.clear()


def get(application: FastAPI, path: str) -> Response:
    return request(application, "GET", path)


def request(
    application: FastAPI,
    method: str,
    path: str,
    *,
    json: dict[str, str] | None = None,
) -> Response:
    async def send_request() -> Response:
        async with AsyncClient(
            transport=ASGITransport(app=application),
            base_url="http://testserver",
        ) as client:
            return await client.request(method, path, json=json)

    return asyncio.run(send_request())


def test_health_reports_backend_availability(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client

    response = get(application, "/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_preview_page_has_live_stream_and_status_script(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client

    response = get(application, "/legacy")

    assert response.status_code == 200
    assert 'src="/api/camera/stream"' in response.text
    assert "setInterval(updateStatus, 5000)" in response.text
    assert "Pulsa “Iniciar evaluación” una vez" in response.text
    assert "confirm-position" not in response.text
    assert "data.orientation !== expectedOrientation" in response.text
    assert "orientación estimada coincida" in response.text
    assert "if (readySampleCount >= REQUIRED_STABLE_SAMPLES)" in response.text
    assert 'id="capture-sound-status"' in response.text
    assert "function playCaptureSound()" in response.text
    assert "playCaptureSound();" in response.text
    assert "Eliminar evaluación y fotos" in response.text


def test_main_page_includes_posture_observation_section(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client

    response = get(application, "/legacy")

    assert response.status_code == 200
    html = response.text
    observation_section = html.index("Análisis postural y observaciones")
    technical_metrics = html.index("Métricas por vista")
    assert observation_section < technical_metrics
    assert (
        "Sus resultados son orientativos y no constituyen un diagnóstico médico."
        in html
    )
    assert 'id="observation-views"' in html
    assert 'id="views-requiring-review"' in html
    assert "Mediciones que requieren atención" in html
    assert "Perspectivas que requieren revisión" in html
    assert "Detalle por perspectiva" in html


def test_standing_evaluation_captures_four_views_and_can_be_deleted(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client

    created = request(application, "POST", "/api/evaluations")
    assert created.status_code == 201
    evaluation_id = created.json()["id"]
    assert created.json()["next_view"] == "front"
    assert created.json()["guidance"]

    wrong_order = request(
        application,
        "POST",
        f"/api/evaluations/{evaluation_id}/captures/left",
    )
    assert wrong_order.status_code == 409
    assert wrong_order.json()["detail"] == "La siguiente vista solicitada es front."

    for index, view in enumerate(VIEWS):
        response = request(
            application,
            "POST",
            f"/api/evaluations/{evaluation_id}/captures/{view}",
        )
        assert response.status_code == 200
        assert response.json()["status"] == (
            "completed" if index == len(VIEWS) - 1 else "in_progress"
        )
        assert response.json()["next_view"] == (
            VIEWS[index + 1] if index + 1 < len(VIEWS) else None
        )

    saved_capture = get(
        application,
        f"/api/evaluations/{evaluation_id}/captures/front",
    )
    assert saved_capture.status_code == 200
    assert saved_capture.headers["content-type"] == "image/jpeg"
    assert saved_capture.content == b"\xff\xd8fake-jpeg\xff\xd9"

    restarted_store = EvaluationService(
        application.state.test_evaluation_storage_dir
    )
    assert restarted_store.get(evaluation_id)["status"] == "completed"
    assert len(request(application, "GET", "/api/evaluations").json()) == 1

    deleted = request(application, "DELETE", f"/api/evaluations/{evaluation_id}")
    assert deleted.status_code == 204
    assert get(application, f"/api/evaluations/{evaluation_id}").status_code == 404
    assert request(application, "GET", "/api/evaluations").json() == []


def test_evaluation_endpoint_distinguishes_capture_completion_and_caches_result(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, pose = camera_client

    created = request(application, "POST", "/api/evaluations")
    evaluation_id = created.json()["id"]
    incomplete = get(application, f"/api/evaluations/{evaluation_id}").json()

    assert incomplete["capture_session_complete"] is False
    assert incomplete["posture_evaluation_status"] == "not_assessable"
    assert incomplete["posture_evaluation_available"] is False
    assert incomplete["posture_observations"]["status"] == "not_assessable"
    assert incomplete["posture_observations"]["capture_session_complete"] is False
    assert incomplete["posture_observations"]["aspects_observed"] == []
    assert pose.detect_calls == 0

    for view in VIEWS:
        captured = request(
            application,
            "POST",
            f"/api/evaluations/{evaluation_id}/captures/{view}",
        )
        assert captured.status_code == 200
        if view == VIEWS[-1]:
            completed_capture = captured.json()
            assert completed_capture["capture_session_complete"] is True
            assert completed_capture["posture_evaluation_available"] is False

    complete_but_unassessable = get(
        application, f"/api/evaluations/{evaluation_id}"
    ).json()
    assert complete_but_unassessable["capture_session_complete"] is True
    assert complete_but_unassessable["posture_evaluation_available"] is True
    assert complete_but_unassessable["posture_evaluation_status"] == (
        "not_assessable"
    )
    assert complete_but_unassessable["posture_observations"]["status"] == (
        "not_assessable"
    )
    assert complete_but_unassessable["posture_observations"][
        "posture_evaluation_available"
    ] is True
    assert complete_but_unassessable["posture_observations"][
        "aspects_observed"
    ] == []
    assert len(complete_but_unassessable["posture_evaluation"]["source_sha256"]) == 4
    assert complete_but_unassessable["posture_evaluation"]["thresholds"] == {
        "image_aspect_ratio": 4 / 3,
        "minimum_visibility": 0.6,
        "maximum_tilt_degrees": 5.0,
        "maximum_back_asymmetry_ratio": 0.1,
        "maximum_profile_alignment_ratio": 0.12,
        "maximum_profile_segment_deviation_degrees": 15.0,
    }
    assert pose.detect_calls == 4

    cached = get(application, f"/api/evaluations/{evaluation_id}").json()
    assert cached["posture_evaluation"] == complete_but_unassessable[
        "posture_evaluation"
    ]
    assert pose.detect_calls == 4

    manifest_path = (
        application.state.test_evaluation_storage_dir
        / evaluation_id
        / "evaluation.json"
    )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["posture_evaluation"]["method"] = "geometric_heuristic_v2"
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    recalculated_for_method = get(
        application, f"/api/evaluations/{evaluation_id}"
    ).json()
    assert recalculated_for_method["posture_evaluation"]["method"] == (
        "geometric_heuristic_v3"
    )
    assert pose.detect_calls == 8

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    manifest["posture_evaluation"]["thresholds"]["maximum_tilt_degrees"] = 4.0
    manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    recalculated_for_threshold = get(
        application, f"/api/evaluations/{evaluation_id}"
    ).json()
    assert recalculated_for_threshold["posture_evaluation"]["thresholds"][
        "maximum_tilt_degrees"
    ] == 5.0
    assert pose.detect_calls == 12

    stored_image = (
        application.state.test_evaluation_storage_dir / evaluation_id / "front.jpg"
    )
    stored_image.write_bytes(b"\xff\xd8changed-image\xff\xd9")
    recalculated = get(application, f"/api/evaluations/{evaluation_id}").json()
    assert recalculated["posture_evaluation"]["source_sha256"] != (
        complete_but_unassessable["posture_evaluation"]["source_sha256"]
    )
    assert pose.detect_calls == 16

    get(application, f"/api/evaluations/{evaluation_id}")
    assert pose.detect_calls == 16


def test_evaluation_capture_rejects_unknown_views(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client
    evaluation_id = request(application, "POST", "/api/evaluations").json()["id"]

    response = request(
        application,
        "POST",
        f"/api/evaluations/{evaluation_id}/captures/diagonal",
    )

    assert response.status_code == 422


def test_camera_status_is_forwarded(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client

    response = get(application, "/api/camera/status")

    assert response.status_code == 200
    assert response.json()["cameraReady"] is True
    assert response.json()["state"] == "waiting"


def test_camera_state_endpoint_updates_the_device_led(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, camera, _ = camera_client

    response = request(
        application,
        "POST",
        "/api/camera/state",
        json={"state": "capturing"},
    )

    assert response.status_code == 200
    assert response.json()["led"]["name"] == "Cian"
    assert camera.device_states == ["capturing"]


def test_camera_state_endpoint_reports_unsupported_firmware(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, camera, _ = camera_client
    camera.fail_to_set_state = True

    response = request(
        application,
        "POST",
        "/api/camera/state",
        json={"state": "capturing"},
    )

    assert response.status_code == 501
    assert "no permite controlar" in response.json()["detail"]


def test_camera_state_endpoint_rejects_unknown_states(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, camera, _ = camera_client

    response = request(
        application,
        "POST",
        "/api/camera/state",
        json={"state": "acceptable"},
    )

    assert response.status_code == 422
    assert camera.device_states == []


def test_pose_readiness_requires_visible_full_body_inside_frame() -> None:
    landmarks = [
        {"id": 7, "x": 0.5, "y": 0.08, "visibility": 0.9},
        {"id": 11, "x": 0.4, "y": 0.2, "visibility": 0.9},
        {"id": 12, "x": 0.6, "y": 0.2, "visibility": 0.9},
        {"id": 23, "x": 0.43, "y": 0.5, "visibility": 0.9},
        {"id": 24, "x": 0.57, "y": 0.5, "visibility": 0.9},
        {"id": 25, "x": 0.44, "y": 0.7, "visibility": 0.9},
        {"id": 26, "x": 0.56, "y": 0.7, "visibility": 0.9},
        {"id": 27, "x": 0.45, "y": 0.9, "visibility": 0.9},
        {"id": 28, "x": 0.55, "y": 0.9, "visibility": 0.9},
    ]

    assert PoseService.evaluate_readiness(landmarks)["ready"] is True
    landmarks[0]["y"] = 0.0
    cropped = PoseService.evaluate_readiness(landmarks)
    assert cropped["ready"] is False
    assert cropped["state"] == "poor_quality"


def pose_landmarks_for_orientation(orientation: str) -> list[dict[str, float | int]]:
    profile = orientation in {"left", "right"}
    near_side = "left" if orientation in {"left", "front", "back"} else "right"
    face_visibility = 0.9 if orientation in {"front", "left", "right"} else 0.1
    points = {
        0: (
            0.42 if orientation == "left" else 0.58 if orientation == "right" else 0.5,
            0.08,
            face_visibility,
        ),
        7: (0.49, 0.09, face_visibility),
        8: (0.51, 0.09, face_visibility),
        11: (0.49, 0.2, 0.95 if near_side == "left" else 0.2),
        12: (0.51, 0.2, 0.95 if near_side == "right" else 0.2),
        23: (0.49, 0.5, 0.95 if near_side == "left" else 0.2),
        24: (0.51, 0.5, 0.95 if near_side == "right" else 0.2),
        25: (0.49, 0.7, 0.95 if near_side == "left" else 0.2),
        26: (0.51, 0.7, 0.95 if near_side == "right" else 0.2),
        27: (0.49, 0.9, 0.95 if near_side == "left" else 0.2),
        28: (0.51, 0.9, 0.95 if near_side == "right" else 0.2),
    }
    if not profile:
        points.update(
            {
                11: (0.4, 0.2, 0.95),
                12: (0.6, 0.2, 0.95),
                23: (0.44, 0.5, 0.95),
                24: (0.56, 0.5, 0.95),
                25: (0.44, 0.7, 0.95),
                26: (0.56, 0.7, 0.95),
                27: (0.45, 0.9, 0.95),
                28: (0.55, 0.9, 0.95),
            }
        )
    return [
        {
            "id": index,
            "x": x,
            "y": y,
            "z": (
                -0.25
                if orientation == "front" and index == 0
                else 0.25
                if orientation == "back" and index == 0
                else 0.0
            ),
            "visibility": visibility,
        }
        for index, (x, y, visibility) in points.items()
    ]


@pytest.mark.parametrize(
    ("orientation", "expected"),
    (
        ("front", "front"),
        ("left", "left"),
        ("back", "back"),
        ("right", "right"),
    ),
)
def test_pose_orientation_matches_expected_view(
    orientation: str, expected: str
) -> None:
    landmarks = pose_landmarks_for_orientation(orientation)

    assert PoseService.classify_orientation(landmarks) == expected


def test_profile_readiness_allows_occluded_far_side_landmarks() -> None:
    landmarks = pose_landmarks_for_orientation("left")

    assert PoseService.classify_orientation(landmarks) == "left"
    assert PoseService.evaluate_readiness(landmarks)["ready"] is True


def test_pose_orientation_is_unknown_when_profile_side_is_ambiguous() -> None:
    landmarks = pose_landmarks_for_orientation("left")
    for point in landmarks:
        if point["id"] == 0:
            point["x"] = 0.5

    assert PoseService.classify_orientation(landmarks) == "unknown"


def test_pose_readiness_reports_missing_person_and_low_visibility() -> None:
    assert PoseService.evaluate_readiness([])["state"] == "no_person"

    landmarks = [
        {"id": index, "x": 0.5, "y": y, "visibility": 0.9}
        for index, y in (
            (0, 0.08),
            (11, 0.2),
            (12, 0.2),
            (23, 0.5),
            (24, 0.5),
            (25, 0.7),
            (26, 0.7),
            (27, 0.9),
            (28, 0.9),
        )
    ]
    landmarks.append({"id": 0, "x": 0.5, "y": 0.08, "visibility": 0.9})
    landmarks[3]["visibility"] = 0.2
    result = PoseService.evaluate_readiness(landmarks)
    assert result["ready"] is False
    assert result["state"] == "poor_quality"


def test_snapshot_is_returned_without_persisting_it(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, _ = camera_client

    response = get(application, "/api/camera/capture")

    assert response.status_code == 200
    assert response.headers["content-type"] == "image/jpeg"
    assert response.headers["cache-control"] == "no-store"
    assert response.content == b"\xff\xd8fake-jpeg\xff\xd9"


def test_stream_returns_mjpeg_and_releases_capture(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, camera, _ = camera_client

    response = get(application, "/api/camera/stream")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith(
        "multipart/x-mixed-replace"
    )
    assert b"--frame" in response.content
    assert camera.capture.released is True


def test_stream_falls_back_to_snapshots_when_esp32_stream_is_busy(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, camera, _ = camera_client
    camera.fail_to_open_stream = True

    response = get(application, "/api/camera/stream")

    assert response.status_code == 200
    assert response.headers["x-video-mode"] == "snapshot-fallback"
    assert b"\xff\xd8fake-jpeg\xff\xd9" in response.content


@pytest.mark.parametrize(
    ("error", "expected_detail"),
    [
        (CameraUnavailableError("Cámara desconectada."), "Cámara desconectada."),
        (
            InvalidCameraResponseError("JPEG inválido."),
            "JPEG inválido.",
        ),
    ],
)
def test_camera_errors_return_gateway_error(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
    monkeypatch: pytest.MonkeyPatch,
    error: Exception,
    expected_detail: str,
) -> None:
    application, camera, _ = camera_client

    async def fail() -> dict[str, object]:
        raise error

    monkeypatch.setattr(camera, "get_status", fail)

    response = get(application, "/api/camera/status")

    assert response.status_code == 502
    assert response.json()["detail"] == expected_detail


def test_pose_endpoint_returns_landmarks(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, camera, pose = camera_client

    response = get(application, "/api/camera/pose")

    assert response.status_code == 200
    assert response.json()["pose_detected"] is True
    assert response.json()["landmarks"][0]["id"] == 0
    assert pose.received_image_bytes == asyncio.run(camera.get_snapshot())


def test_pose_endpoint_reports_a_missing_model(
    camera_client: tuple[FastAPI, FakeCameraService, FakePoseService],
) -> None:
    application, _, pose = camera_client
    pose.fail_with_missing_model = True

    response = get(application, "/api/camera/pose")

    assert response.status_code == 503
    assert response.json()["detail"] == "No se encontró el modelo de pose."


def test_snapshot_fallback_emits_mjpeg_frame_and_stops_cleanly() -> None:
    async def read_first_frame() -> bytes:
        async with AsyncClient() as client:
            camera = CameraService(client, Settings())
            frames = camera.iter_snapshot_frames(b"\xff\xd8sample\xff\xd9")
            first_frame = await anext(frames)
            await frames.aclose()
            return first_frame

    frame = asyncio.run(read_first_frame())

    assert frame.startswith(b"--frame\r\n")
    assert b"Content-Type: image/jpeg" in frame
    assert b"Content-Length: 10" in frame
    assert b"\xff\xd8sample\xff\xd9" in frame
