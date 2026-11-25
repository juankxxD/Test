import asyncio
import csv
import json
from copy import deepcopy
from pathlib import Path

import cv2
import numpy as np
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response

from app.config import Settings
from app.main import (
    create_app,
    get_camera_service,
    get_dataset_export_service,
)
from app.services.camera_service import CameraUnavailableError
from app.services.dataset_export_service import DatasetExportService

ROOT = Path(__file__).resolve().parents[2]
VIEWS = ("front", "left_profile", "back", "right_profile")


class FakeCameraService:
    def __init__(self, image_bytes):
        self.image_bytes = image_bytes
        self.error = None
        self.calls = 0

    async def get_snapshot(self):
        self.calls += 1
        if self.error is not None:
            raise self.error
        return self.image_bytes

    async def get_status(self):
        return {"device": "ESP32-S3", "camera": "OV5640"}


class FakePoseService:
    def __init__(self):
        self.received_images = []

    def detect(self, image_bytes):
        self.received_images.append(image_bytes)
        return deepcopy(
            json.loads(
                (ROOT / "landmarks_example.json").read_text(encoding="utf-8")
            )["pose_result"]
        )


def jpeg_bytes():
    encoded, buffer = cv2.imencode(
        ".jpg", np.full((32, 24, 3), 80, dtype=np.uint8)
    )
    assert encoded
    return buffer.tobytes()


def request(
    application: FastAPI,
    method: str,
    path: str,
    *,
    json_body: dict[str, object] | None = None,
) -> Response:
    async def send_request():
        async with AsyncClient(
            transport=ASGITransport(app=application),
            base_url="http://testserver",
        ) as client:
            return await client.request(method, path, json=json_body)

    return asyncio.run(send_request())


def create_api(tmp_path):
    image = jpeg_bytes()
    camera = FakeCameraService(image)
    pose = FakePoseService()
    application = create_app(
        Settings(dataset_storage_dir=tmp_path / "dataset")
    )
    exporter = DatasetExportService(
        tmp_path / "dataset",
        pose,
        tmp_path / "pose_landmarker.task",
    )
    application.dependency_overrides[get_camera_service] = lambda: camera
    application.dependency_overrides[get_dataset_export_service] = (
        lambda: exporter
    )
    return application, camera, pose


def consent_payload():
    return {
        "participant_id": "P-API-001",
        "consent_form_version": "consent-form-v1",
        "written_authorization_confirmed": True,
    }


def create_dataset_session(application):
    consent = request(
        application,
        "POST",
        "/api/dataset/consents",
        json_body=consent_payload(),
    )
    assert consent.status_code == 201
    return request(
        application,
        "POST",
        "/api/dataset/sessions",
        json_body={
            "participant_id": "P-API-001",
            "consent_id": consent.json()["consent_id"],
            "protocol_version": "capture-v1-draft",
        },
    )


def capture_payload():
    return {
        "capture_quality_status": "usable",
        "orientation_confirmation_source": "operator",
        "select_for_view": True,
        "setup_measurement_status": "not_recorded",
    }


def test_dataset_api_captures_four_views_and_closes_valid_session(tmp_path):
    application, camera, pose = create_api(tmp_path)
    created = create_dataset_session(application)
    assert created.status_code == 201
    session_id = created.json()["session_id"]

    for view in VIEWS:
        response = request(
            application,
            "POST",
            f"/api/dataset/sessions/{session_id}/captures/{view}",
            json_body=capture_payload(),
        )
        assert response.status_code == 201
        assert response.json()["selected_for_view"] is True
        assert response.json()["landmark_status"] == "succeeded"

    closed = request(
        application,
        "POST",
        f"/api/dataset/sessions/{session_id}/close",
    )
    assert closed.status_code == 200
    assert closed.json()["is_valid"] is True
    assert closed.json()["summary"]["capture_session_complete"] is True
    assert closed.json()["summary"]["posture_evaluation_status"] == "ready"
    assert camera.calls == 4
    assert pose.received_images == [camera.image_bytes] * 4


def test_dataset_api_records_camera_failure_as_failed_attempt(tmp_path):
    application, camera, _ = create_api(tmp_path)
    created = create_dataset_session(application)
    session_id = created.json()["session_id"]
    camera.error = CameraUnavailableError("Cámara no disponible.")

    response = request(
        application,
        "POST",
        f"/api/dataset/sessions/{session_id}/captures/front",
        json_body=capture_payload(),
    )

    assert response.status_code == 502
    detail = response.json()["detail"]
    assert detail["capture_status"] == "failed"
    assert detail["capture_error_code"] == "camera_timeout"
    with (
        (tmp_path / "dataset" / "metadata" / "manifest.csv").open(
            encoding="utf-8", newline=""
        ) as manifest_file
    ):
        recorded = next(csv.DictReader(manifest_file))
    assert recorded["capture_status"] == "failed"
    assert recorded["capture_error_code"] == "camera_timeout"
    saved = request(
        application, "GET", f"/api/dataset/sessions/{session_id}"
    )
    assert saved.status_code == 200
    assert saved.json()["status"] == "open"


def test_dataset_api_rejects_selection_without_orientation_confirmation(tmp_path):
    application, camera, _ = create_api(tmp_path)
    created = create_dataset_session(application)
    invalid_capture = {
        **capture_payload(),
        "orientation_confirmation_source": "not_confirmed",
    }

    response = request(
        application,
        "POST",
        f"/api/dataset/sessions/{created.json()['session_id']}/captures/front",
        json_body=invalid_capture,
    )

    assert response.status_code == 422
    assert camera.calls == 0


def test_dataset_api_requires_registered_written_authorization(tmp_path):
    application, _, _ = create_api(tmp_path)
    declined = request(
        application,
        "POST",
        "/api/dataset/consents",
        json_body={
            **consent_payload(),
            "written_authorization_confirmed": False,
        },
    )
    assert declined.status_code == 422

    unregistered = request(
        application,
        "POST",
        "/api/dataset/sessions",
        json_body={
            "participant_id": "P-API-001",
            "consent_id": "CONSENT-API-001",
            "protocol_version": "capture-v1-draft",
        },
    )
    assert unregistered.status_code == 422


def test_dataset_api_records_reported_and_unavailable_versions(tmp_path):
    application, _, _ = create_api(tmp_path)
    created = create_dataset_session(application)
    capture = request(
        application,
        "POST",
        f"/api/dataset/sessions/{created.json()['session_id']}/captures/front",
        json_body=capture_payload(),
    )

    assert capture.status_code == 201
    with (tmp_path / "dataset" / "metadata" / "manifest.csv").open(
        encoding="utf-8", newline=""
    ) as manifest_file:
        row = next(csv.DictReader(manifest_file))
    assert row["camera_model"] == "OV5640"
    assert row["camera_model_source"] == "device_status"
    assert row["firmware_version"] == ""
    assert row["firmware_version_source"] == "unavailable"
    assert row["capture_software_version"] == "0.1.0"
    assert row["capture_software_version_source"] == "backend_runtime"


def test_dataset_storage_directory_uses_environment_override(monkeypatch, tmp_path):
    monkeypatch.setenv("POSTURE_AI_DATASET_DIR", str(tmp_path))

    settings = Settings.from_environment()

    assert settings.dataset_storage_dir == tmp_path.resolve()
