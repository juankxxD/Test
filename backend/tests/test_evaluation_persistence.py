from __future__ import annotations

import asyncio
import hashlib
import importlib.util
import os
import re
from pathlib import Path
from uuid import UUID

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, Response
import pytest
import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from sqlalchemy import func, inspect, select

from app.config import Settings
from app.db.base import Base
from app.db.models import (
    CaptureSession,
    Evaluation,
    EvaluationPhoto,
    EvaluationPoseResult,
    EvaluationView,
    PostureMetric,
    PostureObservation,
    Subject,
)
from app.db.store import EvaluationStore
from app.main import (
    create_app,
    get_camera_service,
    get_evaluation_service,
    get_pose_service,
)
from app.services.evaluation_service import EvaluationService, VIEWS
from app.services.geometric_posture_evaluation_service import (
    GeometricPostureEvaluationService,
)
from app.services.posture_observation_service import PostureObservationService


class FakeCameraService:
    image = b"\xff\xd8database-test-image\xff\xd9"

    async def get_snapshot(self) -> bytes:
        return self.image


class FakePoseService:
    detector_version = "mediapipe-test"

    def __init__(self) -> None:
        self.detect_calls = 0

    def detect(self, image_bytes: bytes) -> dict[str, object]:
        self.detect_calls += 1
        return {
            "pose_detected": True,
            "landmarks": [
                {
                    "id": index,
                    "x": 0.5,
                    "y": index / 32,
                    "z": 0.0,
                    "visibility": 0.95,
                }
                for index in range(33)
            ],
            "connections": [],
            "readiness": {
                "ready": True,
                "state": "processing",
                "message": "Encuadre completo.",
            },
        }


def api_request(
    app: FastAPI,
    method: str,
    path: str,
    json_body: dict[str, object] | None = None,
) -> Response:
    async def send() -> Response:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://testserver"
        ) as client:
            return await client.request(method, path, json=json_body)

    return asyncio.run(send())


def create_database_app(
    tmp_path: Path, database_url: str | None = None
) -> tuple[FastAPI, EvaluationStore, FakePoseService]:
    storage_root = tmp_path / "evaluations"
    database_path = (tmp_path / "posture.sqlite").as_posix()
    app = create_app(
        Settings(
            evaluation_storage_dir=storage_root,
            database_url=database_url or f"sqlite:///{database_path}",
        )
    )
    store: EvaluationStore = app.state.evaluation_database
    Base.metadata.create_all(store.engine)
    pose = FakePoseService()
    app.dependency_overrides[get_camera_service] = FakeCameraService
    app.dependency_overrides[get_pose_service] = lambda: pose
    app.dependency_overrides[get_evaluation_service] = lambda: EvaluationService(
        storage_root
    )
    return app, store, pose


def test_postgres_store_connection_uses_isolated_sqlite(tmp_path: Path) -> None:
    database_path = (tmp_path / "connection.sqlite").as_posix()
    store = EvaluationStore(f"sqlite:///{database_path}")
    try:
        store.check_connection()
    finally:
        store.close()


def test_subject_auto_generation_reuse_and_listing(tmp_path: Path) -> None:
    app, store, _ = create_database_app(tmp_path)

    first = api_request(app, "POST", "/api/evaluations")
    second = api_request(app, "POST", "/api/evaluations")

    assert first.status_code == 201
    assert second.status_code == 201
    first_code = first.json()["subject_code"]
    second_code = second.json()["subject_code"]
    assert re.fullmatch(r"P-[0-9a-f]{16}", first_code)
    assert re.fullmatch(r"P-[0-9a-f]{16}", second_code)
    assert first_code != second_code

    reused = api_request(
        app,
        "POST",
        "/api/evaluations",
        {"subject_code": first_code},
    )
    assert reused.status_code == 201
    assert reused.json()["subject_code"] == first_code

    subjects = api_request(app, "GET", "/api/subjects?limit=100&offset=0")
    assert subjects.status_code == 200
    assert subjects.json()["total"] == 2
    listed_codes = {
        item["subject_code"] for item in subjects.json()["items"]
    }
    assert listed_codes == {first_code, second_code}

    unknown = api_request(
        app,
        "POST",
        "/api/evaluations",
        {"subject_code": "P-0000000000000000"},
    )
    assert unknown.status_code == 404

    store.close()


def test_evaluations_persist_restore_paginate_and_delete(tmp_path: Path) -> None:
    app, store, pose = create_database_app(tmp_path)
    created = api_request(app, "POST", "/api/evaluations")
    assert created.status_code == 201
    session_id = created.json()["id"]
    subject_code = created.json()["subject_code"]
    assert subject_code.startswith("P-")

    for view in VIEWS:
        response = api_request(
            app, "POST", f"/api/evaluations/{session_id}/captures/{view}"
        )
        assert response.status_code == 200

    first_report = api_request(app, "GET", f"/api/evaluations/{session_id}")
    assert first_report.status_code == 200
    report_body = first_report.json()
    assert report_body["posture_evaluation_available"] is True
    assert report_body["subject_code"] == subject_code
    assert report_body["evaluation_version"] == 1
    assert len(report_body["captures"]) == 4
    assert pose.detect_calls == 4

    with store._sessions() as db:
        saved = db.scalar(
            select(Evaluation).where(Evaluation.session_id == UUID(session_id))
        )
        assert saved is not None
        assert saved.report == report_body["posture_evaluation"]
        assert saved.observation_report == report_body["posture_observations"]
        assert db.scalar(select(func.count(EvaluationView.id))) == 4
        assert db.scalar(select(func.count(EvaluationPhoto.id))) == 4
        pose_results = db.scalars(select(EvaluationPoseResult)).all()
        assert len(pose_results) == 4
        assert all(result.photo_sha256 for result in pose_results)
        assert all(result.detector_version == "mediapipe-test" for result in pose_results)
        assert len(pose_results[0].landmarks) == 33
        assert pose_results[0].landmarks[0]["visibility"] == 0.95
        assert "presence" not in pose_results[0].landmarks[0]
        assert db.scalar(select(func.count(PostureMetric.id))) > 0
        assert db.scalar(select(func.count(PostureObservation.id))) > 0
        assert all(photo.sha256 for photo in db.scalars(select(EvaluationPhoto)))
        assert all(photo.view_id is not None for photo in db.scalars(select(EvaluationPhoto)))

    photos_response = api_request(
        app,
        "GET",
        f"/api/evaluations/{report_body['evaluation_id']}/photos"
        f"?subject_code={subject_code}",
    )
    assert photos_response.status_code == 200
    pose_photos = photos_response.json()["photos"]
    assert len(pose_photos) == 4
    assert {photo["view"] for photo in pose_photos} == set(VIEWS)
    front_photo = next(photo for photo in pose_photos if photo["view"] == "front")
    assert front_photo["landmarks_available"] is True
    assert len(front_photo["landmarks"]) == 33
    assert front_photo["landmarks"][0]["name"] == "nose"
    assert len(front_photo["connections"]) > 0
    assert api_request(
        app,
        "GET",
        f"/api/evaluations/{report_body['evaluation_id']}/photos"
        "?subject_code=P-not-the-owner",
    ).status_code == 404
    photo_response = api_request(
        app,
        "GET",
        f"/api/evaluations/{report_body['evaluation_id']}/photos/front"
        f"?subject_code={subject_code}",
    )
    assert photo_response.status_code == 200
    assert photo_response.content == FakeCameraService.image
    unauthorized_photo = api_request(
        app,
        "GET",
        f"/api/evaluations/{report_body['evaluation_id']}/photos/front"
        "?subject_code=P-not-the-owner",
    )
    assert unauthorized_photo.status_code == 404

    repeated = api_request(app, "GET", f"/api/evaluations/{session_id}")
    assert repeated.json()["posture_evaluation"] == report_body["posture_evaluation"]
    assert pose.detect_calls == 4
    with store._sessions() as db:
        assert db.scalar(select(func.count(Evaluation.id))) == 1
        assert db.scalar(select(func.count(EvaluationPoseResult.id))) == 4

    # A changed source image produces a new version while retaining the old one.
    changed_photo = tmp_path / "evaluations" / session_id / "front.jpg"
    changed_photo.write_bytes(b"\xff\xd8changed-source\xff\xd9")
    recalculated = api_request(app, "GET", f"/api/evaluations/{session_id}")
    assert recalculated.status_code == 200
    assert recalculated.json()["evaluation_version"] == 2
    assert pose.detect_calls == 8
    with store._sessions() as db:
        versions = db.scalars(
            select(Evaluation.version)
            .where(Evaluation.session_id == UUID(session_id))
            .order_by(Evaluation.version)
        ).all()
        assert versions == [1, 2]

    second_session = api_request(app, "POST", "/api/evaluations")
    assert second_session.status_code == 201
    with store._sessions() as db:
        assert db.scalar(
            select(func.count(Evaluation.id)).where(
                Evaluation.session_id == UUID(second_session.json()["id"])
            )
        ) == 0
    listed = api_request(app, "GET", "/api/evaluations?limit=1&offset=0")
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    assert listed.headers["X-Total-Count"] == "2"
    next_page = api_request(app, "GET", "/api/evaluations?limit=1&offset=1")
    assert len(next_page.json()) == 1

    by_subject = api_request(
        app, "GET", f"/api/subjects/{subject_code}/evaluations?limit=10"
    )
    assert by_subject.status_code == 200
    assert by_subject.json()["total"] == 1
    assert by_subject.json()["items"][0]["id"] == session_id

    # A new app/store instance reads the historical snapshot without inference.
    restarted, restarted_store, restarted_pose = create_database_app(tmp_path)
    restored = api_request(restarted, "GET", f"/api/evaluations/{session_id}")
    assert restored.status_code == 200
    assert restored.json()["posture_evaluation"] == recalculated.json()[
        "posture_evaluation"
    ]
    assert restarted_pose.detect_calls == 0
    version_two_photos = api_request(
        restarted,
        "GET",
        f"/api/evaluations/{recalculated.json()['evaluation_id']}/photos"
        f"?subject_code={subject_code}",
    )
    assert version_two_photos.status_code == 200
    current_front = next(
        photo for photo in version_two_photos.json()["photos"]
        if photo["view"] == "front"
    )
    assert current_front["landmarks_available"] is True
    assert restarted_pose.detect_calls == 0
    version_one_photos = api_request(
        restarted,
        "GET",
        f"/api/evaluations/{report_body['evaluation_id']}/photos"
        f"?subject_code={subject_code}",
    )
    assert version_one_photos.status_code == 200
    old_front = next(
        photo for photo in version_one_photos.json()["photos"]
        if photo["view"] == "front"
    )
    assert old_front["pose_snapshot_stored"] is True
    assert old_front["landmarks_available"] is False
    photo_response = api_request(
        restarted, "GET", f"/api/evaluations/{session_id}/captures/front"
    )
    assert photo_response.status_code == 200
    assert photo_response.content == b"\xff\xd8changed-source\xff\xd9"

    deleted = api_request(restarted, "DELETE", f"/api/evaluations/{session_id}")
    assert deleted.status_code == 204
    assert not (tmp_path / "evaluations" / session_id).exists()
    assert api_request(
        restarted, "GET", f"/api/evaluations/{session_id}"
    ).status_code == 404
    with restarted_store._sessions() as db:
        assert db.scalar(
            select(func.count(CaptureSession.id)).where(
                CaptureSession.id == UUID(session_id)
            )
        ) == 0
        assert db.scalar(select(func.count(EvaluationPoseResult.id))) == 0
        assert db.scalar(
            select(func.count(Subject.id)).where(Subject.pseudonym == subject_code)
        ) == 0


@pytest.mark.skipif(
    not os.getenv("POSTURE_AI_TEST_DATABASE_URL"),
    reason="PostgreSQL integration URL is not configured",
)
def test_postgresql_evaluation_round_trip(tmp_path: Path) -> None:
    app, store, pose = create_database_app(
        tmp_path, os.environ["POSTURE_AI_TEST_DATABASE_URL"]
    )
    store.check_connection()
    created = api_request(app, "POST", "/api/evaluations")
    assert created.status_code == 201
    session_id = created.json()["id"]
    for view in VIEWS:
        assert (
            api_request(
                app, "POST", f"/api/evaluations/{session_id}/captures/{view}"
            ).status_code
            == 200
        )
    report = api_request(app, "GET", f"/api/evaluations/{session_id}")
    assert report.status_code == 200
    assert report.json()["evaluation_version"] == 1
    assert pose.detect_calls == 4
    assert api_request(app, "GET", f"/api/evaluations/{session_id}").status_code == 200
    assert pose.detect_calls == 4
    assert api_request(app, "DELETE", f"/api/evaluations/{session_id}").status_code == 204


def test_legacy_json_report_import_keeps_original_method(tmp_path: Path) -> None:
    storage_root = tmp_path / "legacy"
    legacy_service = EvaluationService(storage_root)
    manifest = legacy_service.create()
    image = b"\xff\xd8legacy-photo\xff\xd9"
    for view in VIEWS:
        manifest = legacy_service.save_capture(manifest["id"], view, image)

    report = GeometricPostureEvaluationService().evaluate(
        {}, capture_session_complete=True
    )
    report["method"] = "geometric_heuristic_v2"
    report["source_sha256"] = {
        view: hashlib.sha256(image).hexdigest() for view in VIEWS
    }
    legacy_service.save_posture_evaluation(manifest["id"], report)

    store = EvaluationStore(f"sqlite:///{(tmp_path / 'legacy.sqlite').as_posix()}")
    Base.metadata.create_all(store.engine)
    try:
        store.import_legacy_evaluations(
            storage_root, PostureObservationService()
        )
        history = store.get_current_detail(
            manifest["id"],
            storage_root,
            GeometricPostureEvaluationService().threshold_configuration(),
        )
        assert history is not None
        assert history["posture_evaluation"] == report
        assert history["evaluation_method"] == "geometric_heuristic_v2"
        photos = store.get_evaluation_photos(
            history["evaluation_id"],
            history["subject_code"],
            storage_root,
        )
        assert photos is not None
        assert len(photos) == 4
        assert all(photo["image_available"] for photo in photos)
        assert all(not photo["pose_snapshot_available"] for photo in photos)
        assert all(photo["landmarks"] is None for photo in photos)
    finally:
        store.close()


def test_historical_photo_api_rejects_storage_path_traversal(tmp_path: Path) -> None:
    app, store, _ = create_database_app(tmp_path)
    created = api_request(app, "POST", "/api/evaluations")
    session_id = created.json()["id"]
    for view in VIEWS:
        api_request(app, "POST", f"/api/evaluations/{session_id}/captures/{view}")
    detail = api_request(app, "GET", f"/api/evaluations/{session_id}").json()
    with store._sessions.begin() as db:
        photo = db.scalar(
            select(EvaluationPhoto).where(EvaluationPhoto.view == "front")
        )
        assert photo is not None
        photo.file_path = "..\\..\\outside.jpg"

    response = api_request(
        app,
        "GET",
        f"/api/evaluations/{detail['evaluation_id']}/photos"
        f"?subject_code={detail['subject_code']}",
    )
    assert response.status_code == 503
    image_response = api_request(
        app,
        "GET",
        f"/api/evaluations/{detail['evaluation_id']}/photos/front"
        f"?subject_code={detail['subject_code']}",
    )
    assert image_response.status_code == 503


def test_historical_photo_hash_mismatch_hides_pose_overlay(tmp_path: Path) -> None:
    app, _, _ = create_database_app(tmp_path)
    created = api_request(app, "POST", "/api/evaluations")
    session_id = created.json()["id"]
    for view in VIEWS:
        api_request(app, "POST", f"/api/evaluations/{session_id}/captures/{view}")
    detail = api_request(app, "GET", f"/api/evaluations/{session_id}").json()
    photo_path = tmp_path / "evaluations" / session_id / "front.jpg"
    photo_path.write_bytes(b"\xff\xd8replacement-photo\xff\xd9")

    photos_response = api_request(
        app,
        "GET",
        f"/api/evaluations/{detail['evaluation_id']}/photos"
        f"?subject_code={detail['subject_code']}",
    )
    assert photos_response.status_code == 200
    front_photo = next(
        photo for photo in photos_response.json()["photos"]
        if photo["view"] == "front"
    )
    assert front_photo["image_available"] is False
    assert front_photo["landmarks_available"] is False
    assert front_photo["pose_snapshot_available"] is False
    assert front_photo["pose_snapshot_stored"] is True
    assert "no coinciden" in front_photo["landmarks_message"]
    image_response = api_request(
        app,
        "GET",
        f"/api/evaluations/{detail['evaluation_id']}/photos/front"
        f"?subject_code={detail['subject_code']}",
    )
    assert image_response.status_code == 409


def test_pose_results_migration_is_additive_and_reversible(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    migration_path = (
        backend_dir
        / "migrations"
        / "versions"
        / "d45c73e6a10f_add_evaluation_pose_results.py"
    )
    spec = importlib.util.spec_from_file_location("pose_migration", migration_path)
    assert spec is not None and spec.loader is not None
    migration = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(migration)

    engine = sa.create_engine(
        f"sqlite:///{(tmp_path / 'pose-migration.sqlite').as_posix()}"
    )
    try:
        with engine.begin() as connection:
            connection.exec_driver_sql(
                "CREATE TABLE evaluations (id CHAR(32) PRIMARY KEY)"
            )
            connection.exec_driver_sql(
                "CREATE TABLE evaluation_photos (id CHAR(32) PRIMARY KEY)"
            )
            context = MigrationContext.configure(connection)
            with Operations.context(context):
                migration.upgrade()
        table_names = set(inspect(engine).get_table_names())
        assert "evaluation_pose_results" in table_names
        columns = {
            column["name"]
            for column in inspect(engine).get_columns("evaluation_pose_results")
        }
        assert {
            "evaluation_id",
            "photo_id",
            "view",
            "photo_sha256",
            "detector_version",
            "landmarks",
        }.issubset(columns)

        with engine.begin() as connection:
            context = MigrationContext.configure(connection)
            with Operations.context(context):
                migration.downgrade()
        assert "evaluation_pose_results" not in set(inspect(engine).get_table_names())
        assert {"evaluations", "evaluation_photos"}.issubset(
            set(inspect(engine).get_table_names())
        )
    finally:
        engine.dispose()


def test_comparison_history_reuses_subject_and_only_includes_current_versions(
    tmp_path: Path,
) -> None:
    app, _, _ = create_database_app(tmp_path)
    first = api_request(app, "POST", "/api/evaluations")
    assert first.status_code == 201
    subject_code = first.json()["subject_code"]
    first_session_id = first.json()["id"]
    for view in VIEWS:
        assert (
            api_request(
                app, "POST", f"/api/evaluations/{first_session_id}/captures/{view}"
            ).status_code
            == 200
        )
    first_report = api_request(app, "GET", f"/api/evaluations/{first_session_id}")
    assert first_report.status_code == 200
    first_version_id = first_report.json()["evaluation_id"]

    second = api_request(
        app,
        "POST",
        "/api/evaluations",
        {"subject_code": subject_code},
    )
    assert second.status_code == 201
    assert second.json()["subject_code"] == subject_code
    second_session_id = second.json()["id"]
    for view in VIEWS:
        assert (
            api_request(
                app, "POST", f"/api/evaluations/{second_session_id}/captures/{view}"
            ).status_code
            == 200
        )
    second_report = api_request(app, "GET", f"/api/evaluations/{second_session_id}")
    assert second_report.status_code == 200

    subject_history = api_request(
        app, "GET", f"/api/subjects/{subject_code}/evaluations?limit=20"
    )
    assert subject_history.status_code == 200
    current_ids = {item["evaluation_id"] for item in subject_history.json()["items"]}
    assert len(current_ids) == 2
    assert first_version_id in current_ids

    comparison = api_request(
        app,
        "POST",
        "/api/evaluations/compare",
        {"evaluation_ids": [first_version_id, second_report.json()["evaluation_id"]]},
    )
    assert comparison.status_code == 200
    assert comparison.json()["subject_code"] == subject_code
    assert comparison.json()["older_evaluation"]["id"] == first_version_id
    assert comparison.json()["metrics"]

    evolution = api_request(
        app,
        "GET",
        f"/api/subjects/{subject_code}/metrics/shoulder_tilt/evolution?view=front",
    )
    assert evolution.status_code == 200
    assert evolution.json()["total"] == 2
    assert len(evolution.json()["items"]) == 2
    assert all(item["metric"] is not None for item in evolution.json()["items"])

    # A recalculation creates a new current version; the old snapshot remains stored
    # but is no longer eligible for the default comparison.
    changed_photo = (
        tmp_path / "evaluations" / first_session_id / "front.jpg"
    )
    changed_photo.write_bytes(b"\xff\xd8changed-for-comparison\xff\xd9")
    recalculated = api_request(app, "GET", f"/api/evaluations/{first_session_id}")
    assert recalculated.status_code == 200
    assert recalculated.json()["evaluation_version"] == 2
    stale_comparison = api_request(
        app,
        "POST",
        "/api/evaluations/compare",
        {
            "evaluation_ids": [
                first_version_id,
                second_report.json()["evaluation_id"],
            ]
        },
    )
    assert stale_comparison.status_code == 404

    refreshed_history = api_request(
        app, "GET", f"/api/subjects/{subject_code}/evaluations?limit=20"
    )
    assert refreshed_history.json()["total"] == 2
    assert recalculated.json()["evaluation_id"] in {
        item["evaluation_id"] for item in refreshed_history.json()["items"]
    }


def test_comparison_rejects_unknown_subject_code_and_identical_ids(
    tmp_path: Path,
) -> None:
    app, _, _ = create_database_app(tmp_path)
    unknown_subject = api_request(
        app,
        "POST",
        "/api/evaluations",
        {"subject_code": "P-0000000000000000"},
    )
    assert unknown_subject.status_code == 404
    malformed_subject = api_request(
        app,
        "POST",
        "/api/evaluations",
        {"subject_code": "not-a-pseudonym"},
    )
    assert malformed_subject.status_code == 422
    duplicate_ids = api_request(
        app,
        "POST",
        "/api/evaluations/compare",
        {
            "evaluation_ids": [
                "00000000-0000-0000-0000-000000000001",
                "00000000-0000-0000-0000-000000000001",
            ]
        },
    )
    assert duplicate_ids.status_code == 422
